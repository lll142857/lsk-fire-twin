"""Motion audit for the two long pauses. Does not change any simulation output."""

from model import *

q = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "result"
holds = (
    {r["person_id"]: r for r in read(q / "fair_events.json")}
    if (q / "fair_events.json").exists()
    else None
)
m = np.load(q / "motion_0p02s.npz")["xy_m"]
a = read(q / "evacuations.json")
ev = {r["person_id"]: r for r in a}
tail = {r[0]: r for r in read(q / "tail_forecast.json") if r[1] == "E4"}
net = np.load(ROOT / "network.npz")
tree = cKDTree(net["nodes"])
lengths = net["metres"][3]
records = []
for i, x in enumerate(m[1250::5].transpose(1, 0, 2)):
    breaks = np.flatnonzero(np.r_[True, (np.diff(x, axis=0) != 0).any(1), True])
    for s, e in zip(breaks, breaks[1:]):
        if e - s - 1 <= 300:
            continue
        u = i + 1
        start = 25 + s / 10
        end = 25 + (e - 1) / 10
        p = x[s].astype(float)
        gap = lengths[tree.query(p)[1]] - 8.1
        mask = ev[u]["exit"] == "E4" and 9 <= gap <= 9.7 and p[0] > 186 and 41.35 < p[1] < 43.5
        h = holds.get(u) if holds is not None else None
        hold = max(0, min(end, h["release_s"]) - max(start, h["start_s"])) if h else 0
        pos = m[round(50 * start) : round(50 * end) + 1, i]
        records.append(
            [
                u,
                ev[u]["room"],
                ev[u]["exit"],
                start,
                end,
                round(end - start, 1),
                *p,
                round(hold, 1) if holds is not None else None,
                float(np.max(np.linalg.norm(pos - p, axis=1))),
                ev[u]["time_s"],
            ]
        )
records.sort(key=lambda r: -r[5])
with (q / "stationary_over_30s.csv").open("w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(
        [
            "person_id",
            "room",
            "stair",
            "start_s",
            "end_s",
            "duration_s",
            "x_m",
            "y_m",
            "controller_hold_s",
            "max_displacement_m",
            "arrival_s",
        ]
    )
    w.writerows(records)
print([(r[0], r[5], r[8], r[9]) for r in records])
with (q / "queue.csv").open("w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(
        [
            "time_s",
            "exit",
            "remaining",
            "near_count",
            "unique_last20s",
            "service_person_per_s",
            "tail_s",
            "congested",
            "paused",
        ]
    )
    w.writerows(read(q / "tail_forecast.json"))
with (q / "fds_door_states.csv").open("w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["FDS_time_s", "door_id", "open"])
    w.writerows(
        [[e["time_s"], e["door"], int(e["open"])] for e in read(q / "fds_door_events.json")]
    )
