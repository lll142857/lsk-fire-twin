from motion import *


class Yield:
    def __init__(self):
        self.way = np.zeros((1000, 2))
        self.end = np.zeros(1000)
        self.events = []
        self.inner = walk.buffer(-0.209, quad_segs=10)
        sh.prepare(self.inner)
        self.angle = np.deg2rad(
            np.array(
                [
                    0,
                    8,
                    -8,
                    17,
                    -17,
                    28,
                    -28,
                    40,
                    -40,
                    55,
                    -55,
                    70,
                    -70,
                    87,
                    -87,
                    105,
                    -105,
                    125,
                    -125,
                    150,
                    -150,
                    180,
                ]
            )
        )
        self.rot = np.stack([np.cos(self.angle), np.sin(self.angle)], axis=1)

    def handle(self, t, ids, p, aim, stalled, drv, g, n, waiting):
        dist = np.linalg.norm(self.way[ids] - p, axis=1)
        running = (self.end[ids] > t) & (dist > 0.04) & ~waiting
        aim[running] = self.way[ids[running]]
        if round(t * 10) % 4:
            return running
        indices = np.flatnonzero(stalled & ~running & ~waiting)
        if len(indices) == 0:
            return running
        tree = cKDTree(p)
        ds, j = tree.query(p[indices], k=9, distance_upper_bound=1.0)
        ds = ds[:, 1:]
        j = j[:, 1:]
        delta = np.vstack([p, [-999.0, -999.0]])[j] - p[indices, None]
        vec = aim[indices] - p[indices]
        vec /= np.maximum(1e-6, np.linalg.norm(vec, axis=1))[:, None]
        # Directions at which the leading person can separate without forcing a contact.
        dirs = (
            vec[:, None] * self.rot[None, :, 0, None]
            + np.stack((-vec[:, 1], vec[:, 0]), axis=1)[:, None] * self.rot[None, :, 1, None]
        )
        forward = delta @ dirs.transpose(0, 2, 1)
        blocked = (forward > 0.0001) & (ds[:, :, None] ** 2 - forward**2 < 0.4001**2)
        gap = np.min(np.where(blocked, ds[:, :, None] - 0.40, 1.0), axis=1)
        # Prefer forward clearance. Permit a single back-step when opposing bodies must unzip.
        reach = np.clip(gap * 0.76, 0.088, 0.30)
        pts = p[indices, None] + reach[:, :, None] * dirs
        valid = gap > 0.040
        a, b = np.nonzero(valid)
        clear = legclear(drv.nav, p[indices[a]], pts[a, b])
        # JuPedSim's extra geometry margin is 40 mm. Use the ORIGINAL walk domain with
        # 209 mm disk clearance for returning to the stricter navigation envelope.
        edge = ~sh.contains_xy(drv.nav, *p[indices].T)
        use = edge[a]
        if use.any():
            q = pts[a[use], b[use]]
            start = p[indices[a[use]]]
            clear[use] = legclear(self.inner, start, q) & sh.contains_xy(drv.nav, *q.T)
        valid[a, b] = clear
        score = reach * (0.4 + self.rot[None, :, 0]) + np.minimum(gap, 0.65) * 0.16
        score[~valid] = -1e5
        best = score.argmax(1)
        wins = score[np.arange(len(best)), best]
        selected = indices[wins > -1.0e4]
        targets = pts[np.arange(len(best)), best][wins > -1.0e4]
        ok = np.ones(len(selected), bool)
        if len(selected):
            # Keep a single release order for converging short legs.
            pairs = cKDTree(targets).query_pairs(0.405, output_type="ndarray")
            costs = drv.c.m[g[selected], n[selected]]
            for u, v in pairs:
                if ok[u] and ok[v]:
                    ok[u if costs[u] > costs[v] else v] = False
            sel = selected[ok]
            uid = ids[sel]
            aim[sel] = targets[ok]
            self.way[uid] = aim[sel]
            self.end[uid] = t + 0.7
            running[sel] = True
            self.events.append([round(t, 2), (uid + 1).tolist()])
        return running
