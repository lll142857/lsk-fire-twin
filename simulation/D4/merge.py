from motion import *


class Merge:
    def __init__(self):
        self.owner = None
        self.events = []
        self.since = np.full(1000, np.inf)
        self.room = np.array([str(e["room"]) == "1011" for e in layout["people"]])

    def guide(self, t, ids, p, aim, drv):
        wait = np.zeros(len(ids), bool)
        direct = wait.copy()
        point = np.array([127.652, 77.112])
        use = np.flatnonzero(self.room[ids] & (np.linalg.norm(p - point, axis=1) < 1.06))
        if not len(use):
            self.owner = None
            return wait, direct
        delta = p[use] - point
        along = delta @ np.array([0.292, -0.956])
        radius = np.linalg.norm(delta, axis=1)
        contenders = use[(along < 0.25) & (radius < 0.88)]
        self.since[ids[contenders]] = np.minimum(self.since[ids[contenders]], t)
        if not len(contenders):
            self.owner = None
            return wait, direct
        near = np.linalg.norm(p[contenders] - point, axis=1)
        if self.owner not in ids[contenders]:
            cost = near - 0.025 * np.minimum(t - self.since[ids[contenders]], 4)
            self.owner = ids[contenders[np.argmin(cost)]]
            self.events.append([t, int(self.owner + 1)])
        leader = contenders[ids[contenders] == self.owner][0]
        if t - self.events[-1][0] >= 4:
            # Temporarily defer to ordinary contact resolution if a claimant is physically trapped.
            if t - self.events[-1][0] >= 7:
                self.owner = None
            return wait, direct
        wait[contenders[near < 0.70]] = True
        wait[leader] = False
        for q in ([127.85, 76.33], [127.74, 76.91], [127.663, 77.089], [127.59, 77.183]):
            if math.dist(p[leader], q) > 0.048 and legclear(drv.nav, p[[leader]], np.array([q]))[0]:
                aim[leader] = q
                direct[leader] = True
                break
        return wait, direct
