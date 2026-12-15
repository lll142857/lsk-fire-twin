from model import *


class Fair:
    def __init__(self):
        self.since = np.full(1000, np.inf)
        self.dose = np.zeros(1000)
        self.cleared = np.zeros(1000, bool)
        self.used = np.zeros(4, int)
        self.events = []
        self.prev = None

    def sample(self, c, t, ids, pos):
        temp, _, co = c.f.values[:, *c.f.guard.cells_at(pos).T][:3]
        weight = co * 1e6 / cfg["co_limit_ppm"] + np.maximum(temp - 20, 0) / 40
        if self.prev is not None:
            self.dose[ids] += np.nan_to_num(weight, nan=1.0) * (t - self.prev)
        self.prev = t

    def update(self, c, g, t, idx, zone, blocked):
        count = len(c.service[g])
        credit = count - self.used[g]
        self.used[g] = count
        new = idx[zone & ~self.cleared[idx] & ~np.isfinite(self.since[idx])]
        if blocked:
            self.since[new] = t
        q = idx[np.isfinite(self.since[idx]) & ~self.cleared[idx]]
        if not len(q):
            return
        age = t - self.since[q]
        priority = age + np.minimum(self.dose[q], cfg["dose_priority_max_s"])
        for j in np.lexsort((q, -age, -priority)):
            u = q[j]
            if not blocked:
                reason = "recovered"
            elif age[j] >= cfg["hold_limit_s"]:
                reason = "limit"
            elif credit > 0:
                reason = "passage"
                credit -= 1
            else:
                c.hold[u] = True
                continue
            self.cleared[u] = True
            self.events.append(
                dict(
                    person_id=int(u + 1),
                    exit=stairs[g],
                    start_s=self.since[u],
                    release_s=t,
                    wait_s=age[j],
                    normalized_exposure_s=self.dose[u],
                    priority=priority[j],
                    reason=reason,
                )
            )
