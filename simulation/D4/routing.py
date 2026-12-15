from model import *


class Control:
    def __init__(self, f, limit=1000):
        self.f = f
        a = np.load(getattr(f, "plan_dir", ROOT) / "network.npz")
        self.nodes = a["nodes"]
        self.pre = a["pre"]
        self.m = a["metres"]
        self.cost = a["dist"]
        self.nav = sh.from_wkb(a["area"].item())
        sh.prepare(self.nav)
        self.tree = cKDTree(self.nodes)
        self.start = self.tree.query(xyz)[1]
        self.cap = np.array(cfg["flow_prior_per_s"])
        self.lam = read(ROOT / "lights.json")
        self.line = sh.linestrings([[l["a"], l["b"]] for l in self.lam])
        self.treeLED = sh.STRtree(self.line)
        mid = sh.get_coordinates(sh.centroid(self.line))
        self.anchor = self.tree.query(mid)[1]
        self.axes = np.array([np.subtract(l["b"], l["a"]) for l in self.lam])
        self.axes /= np.linalg.norm(self.axes, axis=1)[:, None]
        self.delta = np.where(np.isfinite(self.cost[:2]), self.cost[:2], self.cost[2:])
        self.delta = self.delta[0] - self.delta[1]
        self.group = np.where(np.isfinite(self.cost[0]), 0, 2)
        self.alloc = np.zeros(len(xyz), int)
        self.cuts = [0.0, 0.0]
        self.trials = []
        self.commands = []
        self.contacts = []
        self.ever = {}
        self.review = []
        self.lanes = np.array([[129.12, 70.9], [159.1, 78.5], [163.8, 42.1], [196.0, 42.7]])
        self.waitsite = np.array(
            [np.linspace(p, g, 0.0 if False else 8) for p, g in zip(self.lanes, self.lanes)]
        )
        self.east = np.array(cfg["east_corridor_ids"]) - 1
        self.west = cfg["upstream_branch"] - 1
        if getattr(f, "training", False):
            self.optimize()
        else:
            self.cuts = prior["cuts"].tolist()
            self.qdose = prior["qdose"]
            self.costInt = prior["costInt"]
            self.alloc = prior["alloc"].copy()
            self.trials = read(ROOT / "splits.json")
        assert np.array_equal(self.assigned(self.start), self.alloc)
        self.route_cells = []
        for g, n in zip(
            self.lampGoal if hasattr(self, "lampGoal") else self.assigned(self.anchor), self.anchor
        ):
            route = [n]
            while self.pre[g, n] != n:
                n = self.pre[g, n]
                route.append(n)
            self.route_cells.append(f.guard.cells_at(self.nodes[route]))
        self.lampGoal = self.assigned(self.anchor)
        self.dir = np.zeros(len(mid), int)
        for i, (g, n) in enumerate(zip(self.lampGoal, self.anchor)):
            j = n
            for _ in range(16):
                j = self.pre[g, j]
            vec = self.nodes[j] - self.nodes[n]
            dot = self.axes[i] @ vec / max(0.001, np.linalg.norm(vec))
            if abs(dot) > 0.5 and math.dist(mid[i], self.nodes[n]) < 1.0:
                self.dir[i] = 1 if dot > 0 else -1
        self.committed = np.zeros(1000, bool)
        self.shifts = []
        self.tail = np.zeros(4)
        self.blocked = np.zeros(4, bool)
        self.actual = self.cap.copy()
        self.known = [[] for _ in range(4)]
        self.log = []

    def assigned(self, idx):
        g = self.group[idx]
        return g + (self.delta[idx] > np.asarray(self.cuts)[g // 2]).astype(int)

    def optimize(self):
        # Forecast cost along the path and at the holding area at each downstream bottleneck.
        f = self.f
        self.estimate = np.zeros((4, 1000))
        self.costInt = np.zeros((4, 1000))
        t = f.times
        self.qdose = []
        for g in range(4):
            ids = np.flatnonzero(np.isfinite(self.m[g, self.start]))
            n = self.start[ids].copy()
            start_m = self.m[g, n]
            self.estimate[g, ids] = 25 + start_m / 1.05
            cells = f.guard.cells_at(self.nodes)
            for _ in range(600):
                nxt = self.pre[g, n]
                if (nxt == n).all():
                    break
                k = t.searchsorted(25 + (start_m - self.m[g, n]) / 1.05)
                x, y = cells[n].T
                values = f.values_all[k, :, x, y]
                self.costInt[g, ids] += (
                    np.nan_to_num(
                        values[:, 2] * 1e6 / 20 + np.maximum(values[:, 0] - 20, 0) / 40, nan=10.0
                    )
                    * (self.m[g, n] - self.m[g, nxt])
                    / 1.05
                )
                n = nxt
            # Estimate waiting exposure at three points on the actual upstream queue.
            loc = np.array(
                [
                    [[129.1, 70.9], [129.7, 71.4], [128.8, 72.0]],
                    [[159.1, 78.5], [159.6, 79.2], [159.8, 80.1]],
                    [[163.8, 42.1], [164.6, 42.0], [165.7, 42.5]],
                    [[197.5, 42.7], [196.0, 42.7], [194.0, 42.7]],
                ]
            )[g]
            x, y = f.guard.cells_at(loc).T
            v = f.values_all[:, :, x, y]
            hazard = np.nanmean(v[:, 2, :] * 1e6 / 20 + np.maximum(v[:, 0, :] - 20, 0) / 40, axis=1)
            self.qdose.append(np.cumsum(np.nan_to_num(hazard, nan=10.0) * np.diff(t, prepend=0)))
        for group in [0, 2]:
            ids = np.flatnonzero(self.group[self.start] == group)
            diff = self.delta[self.start[ids]]
            best = None
            for cut in np.arange(-32, 15.1, 0.5):
                if group == 2 and not self.valid_boundary(cut):
                    continue
                assigned = group + (diff > cut).astype(int)
                cost = []
                tails = []
                counts = []
                for g in [group, group + 1]:
                    people = ids[assigned == g]
                    counts.append(len(people))
                    if not len(people):
                        break
                    arr = self.estimate[g, people]
                    order = np.argsort(arr)
                    arr = arr[order]
                    person = people[order]
                    steps = np.arange(len(arr)) / self.cap[g]
                    finish = np.maximum.accumulate(arr - steps) + steps + 1 / self.cap[g]
                    delay = np.interp(finish, t, self.qdose[g]) - np.interp(arr, t, self.qdose[g])
                    cost.extend(delay + self.costInt[g, person])
                    tails.append(finish[-1])
                if len(tails) != 2:
                    continue
                # Prefer a feasible, balanced tail and lower predicted exposure.
                score = (
                    1e5 * max(0, max(tails) + 5 - t[-1])
                    + max(tails)
                    + 0.28 * abs(tails[1] - tails[0])
                    + 1.7 * np.mean(cost)
                    + 0.7 * np.percentile(cost, 95)
                )
                rec = dict(
                    group=group,
                    cut=cut,
                    loads=counts,
                    tail_s=tails,
                    score=score,
                    mean_dose=np.mean(cost),
                )
                self.trials.append(rec)
                if best is None or (score, abs(cut)) < (best["score"], abs(best["cut"])):
                    best = rec
            self.cuts[group // 2] = best["cut"]
        self.alloc = self.assigned(self.start)
        print("initial cuts, demand", self.cuts, np.bincount(self.alloc), flush=True)

    def valid_boundary(self, cut):
        # An incoming cohort can diverge upstream of the continuous eastbound run.
        return (
            self.delta[self.anchor[self.west]] <= cut < np.min(self.delta[self.anchor[self.east]])
        )

    def display(self, t):
        items = []
        for i, (n, g, d) in enumerate(zip(self.anchor, self.lampGoal, self.dir)):
            eta = max(self.tail[g], t + self.m[g, n] / 1.05)
            if i + 1 in cfg["red_entry_ids"]:
                item = [2, 0, None, "FIRE_ENTRY", None]
            elif i + 1 in cfg["unmapped_ids"]:
                item = [0, 0, None, "UNKNOWN_MAPPING", None]
            elif self.f.blocked[tuple(self.route_cells[i].T)].any():
                item = [0, 0, None, "LIVE_BLOCK", None]
            elif not d:
                item = [0, 0, None, "TRANSVERSE", None]
            elif not np.isfinite(self.m[g, n]):
                item = [0, 0, None, "NO_PATH", None]
            elif eta + 5 > self.f.times[-1]:
                item = [0, 0, None, "UNKNOWN_HORIZON", None]
            elif self.blocked[g]:
                item = [1, int(d), stairs[g], "KEEP_ROUTE", round(eta, 2)]
            else:
                item = [1, int(d), stairs[g], "ROUTE", round(eta, 2)]
            items.append(item)
        self.commands.append([round(t, 2), items])
        return items

    def receive(self, ids, p, t, items):
        pp = sh.points(p)
        a, b = self.treeLED.query(pp, predicate="dwithin", distance=3.2)
        if not len(a):
            return
        lit = np.array([z[0] == 1 for z in items])
        # A single ordered LED catchment per branch. Do not issue opposite arrows to a committed stream.
        ok = lit[b] & (self.lampGoal[b] == self.alloc[ids[a]])
        a, b = a[ok], b[ok]
        lines = sh.shortest_line(pp[a], self.line[b])
        vis = sh.covers(walk, lines)
        di, dj = self.doors.query(lines, predicate="intersects")
        vis[di] = False
        seen = set()
        for j in np.argsort(sh.length(lines)):
            if not vis[j]:
                continue
            i = ids[a[j]]
            if i in seen:
                continue
            seen.add(i)
            self.committed[i] = True
            k = b[j]
            if self.ever.get(i) != k:
                self.contacts.append(
                    [
                        t,
                        int(i + 1),
                        int(k + 1),
                        int(self.dir[k]),
                        stairs[self.alloc[i]],
                        stairs[self.alloc[i]],
                    ]
                )
                self.ever[i] = k
