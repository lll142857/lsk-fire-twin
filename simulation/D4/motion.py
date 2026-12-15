from routing import *


class Gates:
    def __init__(self):
        d = sim.Doors(case["doors"], 3.0)
        self.d = d
        self.tree = cKDTree(d.centers)
        self.open = np.zeros(len(d.ids), bool)
        self.hold = np.zeros(len(d.ids))
        self.done = set()
        self.waiting = {}
        self.passes = []
        self.changes = []
        self.complete = []
        self.active = set()
        self.peak = np.zeros(len(d.ids))
        self.term = [d.ids.index(n) for n in stairs]
        self.e4 = d.ids.index("D432233")
        self.sign = np.sign(((goals - d.centers[self.term]) * d.normal[self.term]).sum(1))
        self.bound = d.depth[self.term] + 0.22
        self.r = np.hypot(d.width, d.depth).max() + 0.95

    def nearby(self, p):
        pairs = cKDTree(p).sparse_distance_matrix(self.tree, self.r, output_type="ndarray")
        i, j = pairs["i"], pairs["j"]
        return i, j

    def approach(self, p, aim, t, ids):
        d = self.d
        i, j = self.nearby(p)
        delta = p[i] - d.centers[j]
        x = (delta * d.tangent[j]).sum(1)
        y = (delta * d.normal[j]).sum(1)
        gaps = np.hypot(np.maximum(0, abs(x) - d.width[j]), np.maximum(0, abs(y) - d.depth[j]))
        if round(t * 10) % 5 == 0:
            move = aim[i] - p[i]
            travel = (move * d.normal[j]).sum(1)
            approach = ((y * travel < 0) & (gaps <= 0.6)) | (gaps <= 0.28)
            demanded = np.zeros(len(d.ids), bool)
            demanded[j[approach]] = True
            self.hold[demanded] = t + 3
            new = d.latched | demanded | (d.delayed_exit & (self.hold > t))
            for n in np.flatnonzero(new != self.open):
                self.changes.append(dict(time_s=t, door=d.ids[n], open=bool(new[n])))
            self.open = new
        cap = np.full(len(p), 1.2)
        closed = ~(self.open[j] & self.physical[j])
        np.minimum.at(cap, i[closed], np.maximum(0, gaps[closed] - 0.26) / 0.10)
        self.snapshot = i, j, x, y
        return cap

    def cross(self, p, ids, t):
        d = self.d
        i, j, x, y = self.snapshot
        delta = p[i] - d.centers[j]
        a = (delta * d.tangent[j]).sum(1)
        b = (delta * d.normal[j]).sum(1)
        crossed = (
            ((y <= 0) & (b > 0) | (y >= 0) & (b < 0))
            & (abs(x) < d.width[j])
            & (abs(a) < d.width[j])
        )
        for k in np.flatnonzero(crossed):
            n = j[k]
            u = int(ids[i[k]])
            if not (self.open[n] and self.physical[n]):
                raise RuntimeError(("closed", t, n, u))
            if d.ordinary[n]:
                d.latched[n] = True
            self.passes.append(
                dict(time_s=t, door=d.ids[n], person_id=u + 1, direction=int(np.sign(b[k])))
            )
            sign = int(np.sign(b[k]))
            if n == self.e4 and sign > 0:
                self.waiting.pop((n, u), None)
                continue
            if (n, u) not in self.done:
                self.waiting[n, u] = (sign, t)
        if self.waiting:
            lookup = {u: k for k, u in enumerate(ids)}
            for key, (sign, stamp) in list(self.waiting.items()):
                n, u = key
                if u not in lookup:
                    del self.waiting[key]
                    continue
                pos = p[lookup[u]]
                along = sign * ((pos - d.centers[n]) @ d.normal[n])
                if along < -0.04:
                    del self.waiting[key]
                    continue
                if along > d.depth[n] + (0.55 if n == self.e4 else 0.21):
                    self.done.add(key)
                    del self.waiting[key]
                    self.complete.append(
                        dict(
                            time_s=t,
                            door=d.ids[n],
                            person_id=u + 1,
                            entered_s=stamp,
                            direction=sign,
                        )
                    )

    def arrived(self, g, p):
        n = np.asarray(self.term)[g]
        d = self.d
        far = self.sign[g] * ((p - d.centers[n]) * d.normal[n]).sum(1) > self.bound[g]
        return far & (((p - goals[g]) ** 2).sum(1) < 0.39**2)


def create(points):
    j = sim.jps
    s = j.Simulation(model=j.CollisionFreeSpeedModelV2(), geometry=geom, dt=0.02)
    stage = s.add_direct_steering_stage()
    journey = s.add_journey(j.JourneyDescription([stage]))
    for u, q in enumerate(points):
        a = s.add_agent(
            j.CollisionFreeSpeedModelV2AgentParameters(
                position=tuple(q),
                journey_id=journey,
                stage_id=stage,
                radius=0.2,
                desired_speed=1.2,
                time_gap=1.0,
            )
        )
        assert a == u + 1
    return s


def legclear(domain, p, q):
    return sh.covers(domain, sh.linestrings(np.stack((p, q), 1)))


class Drive:
    def __init__(self, c):
        self.c = c
        self.n = c.nodes
        self.hops = []
        self.nav = c.nav
        sh.prepare(self.nav)
        self.clear = geom.buffer(-0.195, quad_segs=6)
        sh.prepare(self.clear)
        self.slow = np.zeros(1000, int)
        self.guided = np.zeros(1000, bool)
        self.tube = geom.buffer(-0.228)
        sh.prepare(self.tube)
        for g in range(4):
            curr = np.arange(len(c.nodes))
            arr = [curr]
            for _ in range(12):
                curr = c.pre[g, curr]
                arr.append(curr)
            self.hops.append(np.array(arr).T)
        self.hops = np.array(self.hops)

    def zipper(self, p, ids, gate, aim, relief=False):
        x, y = p.T
        # One claimant in the 0.90 m throat. The next one can follow when the first has cleared.
        wait = np.zeros(len(p), bool)
        ix = np.flatnonzero(gate & (x < 198.61))
        if len(ix):
            leader = ix[np.lexsort((ids[ix], abs(y[ix] - 42.77) - 2 * x[ix]))[0]]
            if relief:
                # A claimant must have space to advance. Prefer those aligned with the gate.
                d = aim[ix] - p[ix]
                d /= np.maximum(np.linalg.norm(d, axis=1), 0.00001)[:, None]
                r = p[ix][None, :, :] - p[ix][:, None, :]
                proj = (d[:, None] * r).sum(2)
                sq = (r * r).sum(2)
                ahead = (proj > 0.000001) & (sq - proj**2 < 0.4001**2)
                space = np.sqrt(np.where(ahead, sq, 4.0).min(axis=1)) - 0.4
                cost = np.hypot(x[ix] - 198.45, y[ix] - 42.77) + 0.40 * abs(y[ix] - 42.77)
                cost += (space < 0.025) * 4.0 + (aim[ix, 0] < 198.1) * 0.28
                leader = ix[np.argmin(cost)]
                # If the normal approach is obstructed, search a short arc that can
                # physically clear the head of the queue before moving to the doorway.
                if space[np.argmin(cost)] < 0.045:
                    candidates = ix[x[ix] > x[ix].max() - 0.85]
                    theta = np.linspace(-math.pi, math.pi, 64, endpoint=False)
                    vec = np.stack([np.cos(theta), np.sin(theta)], axis=1)
                    r = p[ix][None, :, :] - p[candidates][:, None, :]
                    proj = r @ vec.T
                    sq = (r * r).sum(2)[:, :, None]
                    obstacle = (proj > 0.000001) & (sq - proj**2 < 0.401**2)
                    safe = np.where(obstacle, np.sqrt(sq) - 0.4, 1.0).min(1)
                    step = np.minimum(0.15, safe * 0.8)
                    q = p[candidates, None, :] + step[:, :, None] * vec
                    a, b = np.where(step > 0.025)
                    clear = legclear(self.nav, p[candidates[a]], q[a, b])
                    a = a[clear]
                    b = b[clear]
                    if len(a):
                        dest = np.array([198.16, 42.77])
                        gain = np.linalg.norm(p[candidates[a]] - dest, axis=1) - np.linalg.norm(
                            q[a, b] - dest, axis=1
                        )
                        j = np.argmax(gain - 0.07 * np.linalg.norm(q[a, b] - dest, axis=1))
                        leader = candidates[a[j]]
                        aim[leader] = q[a[j], b[j]]
            wait[ix[(x[ix] > 197.12) & (x[ix] > x[leader] - 0.68)]] = True
            wait[leader] = False
        return wait

    def target(self, ids, p, n, g, stalled):
        inside = sh.contains_xy(self.nav, *p.T)
        choices = self.hops[g, n]
        aim = self.n[n].copy()
        # Progress along a directed tree without reconsidering the exit at every step.
        left = np.arange(len(p))
        for j in [10, 7, 4, 2, 1, 0]:
            if not len(left):
                break
            q = self.n[choices[left, j]]
            ok = legclear(self.nav, p[left], q)
            aim[left[ok]] = q[ok]
            left = left[~ok]
        atEnd = self.c.m[g, n] < 1.7
        target = goals[g]
        near = np.flatnonzero(atEnd)
        if len(near):
            ok = legclear(self.nav, p[near], target[near])
            aim[near[ok]] = target[near[ok]]
        # Positive commitment through the narrow E4 doorway followed by a downstream landing.
        x, y = p.T
        gate = (g == 3) & (x > 196.4) & (x < 198.93) & (y > 41.25) & (y < 43.6)
        q = np.full_like(p, [199.0, 42.77])
        ix = np.flatnonzero(gate)
        if len(ix):
            ok = legclear(self.nav, p[ix], q[ix])
            aim[ix[ok]] = q[ix[ok]]
            before = ix[~ok & (x[ix] < 198.10)]
            aim[before] = [197.72, 42.77]
        # If native avoidance pressed a body against the routing envelope, steer back into it.
        bad = np.flatnonzero((~inside) | (((aim - p) ** 2).sum(1) < 0.001))
        if len(bad):
            _, neigh = self.c.tree.query(p[bad], k=22)
            forward = self.n[self.hops[g[bad, None], neigh, 2]]
            points = np.concatenate([forward, self.n[neigh]], axis=1)
            pp = np.broadcast_to(p[bad, None], points.shape)
            ok = legclear(self.clear, pp.reshape(-1, 2), points.reshape(-1, 2)).reshape(
                len(bad), -1
            )
            ok &= np.linalg.norm(points - pp, axis=2) > 0.035
            valid = ok.any(1)
            aim[bad[valid]] = points[np.arange(len(bad)), ok.argmax(1)][valid]
            aim[bad[~valid]] = self.n[n[bad[~valid]]]
        return aim, gate, ~inside
