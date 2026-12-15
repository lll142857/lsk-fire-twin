"""Audit the archived FDS panel history independently of demand, with native crossing clocks."""

from model import *

o = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "result"
v = read(o / "summary.json")
m = np.load(o / "motion_0p02s.npz")["xy_m"]
assert len(m) == round(v["end_s"] * 50) + 1
assert np.allclose(m[0], xyz, rtol=0, atol=2e-5)
timeline = sim.PanelTimeline(o / "lsk250.smv", case["doors"], case["meshes"])
timeline.refresh()
phys = timeline.history()
assert phys == read(o / "fds_door_events.json")
events = read(o / "evacuations.json")
finish = {e["person_id"]: e["time_s"] for e in events}
assert len(finish) == len(events) == v["arrivals"]
assert np.array_equal(
    np.isfinite(m[:, :, 0]).sum(0),
    np.rint([finish.get(i, v["end_s"]) * 50 for i in range(1, 1001)]).astype(int) + 1,
)
ex = read(o / "exchanges.json")
assert all(r["field_time_s"] <= r["pedestrian_time_s"] + 1e-5 <= r["fds_time_s"] + 2e-5 for r in ex)
assert v["fds_end_s"] >= v["end_s"] - 1e-5 and all(
    x["fds_time_s"] < y["fds_time_s"] for x, y in zip(ex, ex[1:])
)
rows = np.loadtxt(
    o / "trajectories.csv", skiprows=1, delimiter=",", usecols=(0, 1, 3, 4, 7, 8, 9, 10, 13)
)
assert np.isfinite(rows).all() and (rows[:, 4] <= rows[:, 0] + 1e-5).all()
assert (
    np.max(
        np.abs(m[np.rint(rows[:, 0] * 50).astype(int), rows[:, 1].astype(int) - 1] - rows[:, 2:4])
    )
    < 0.0001
)
state = defaultdict(list)
changes = defaultdict(list)
for r in phys:
    state[r["door"]].append(r["time_s"])
    changes[r["door"]].append(r["open"])


def opened(door, t):
    j = np.searchsorted(state[door], t + 1e-6, side="right") - 1
    return j >= 0 and changes[door][j]


cross = read(o / "door_passages.json")
closed = [r for r in cross if not opened(r["door"], r["time_s"])]
# Check every native step near every opening including passages shorter than 0.1 s.
d = sim.Doors(case["doors"])
tree = cKDTree(d.centers)
hits = []
invalid = []
mindist = 1e8
for start in range(1250, len(m) - 1, 100):
    p = m[start : start + 101].astype("f8")
    x, y = p.transpose(2, 0, 1)
    mindist = min(
        mindist,
        float(
            np.nanmin(
                np.hypot(
                    np.maximum(0, np.maximum(166.86 - x, x - 168.075)),
                    np.maximum(0, np.maximum(63.99 - y, y - 64.8)),
                )
            )
        ),
    )
    i, u = np.where(np.isfinite(p[1:, :, 0]))
    if not len(i):
        continue
    near = cKDTree(p[i, u]).sparse_distance_matrix(
        tree, float(np.hypot(d.width, d.depth).max() + 0.05), output_type="ndarray"
    )
    ix, j = near["i"], near["j"]
    a = i[ix]
    b = u[ix]
    first = p[a, b] - d.centers[j]
    last = p[a + 1, b] - d.centers[j]
    ya = (first * d.normal[j]).sum(1)
    yb = (last * d.normal[j]).sum(1)
    ok = (
        ((ya <= 0) & (yb > 0) | (ya >= 0) & (yb < 0))
        & (abs((first * d.tangent[j]).sum(1)) < d.width[j])
        & (abs((last * d.tangent[j]).sum(1)) < d.width[j])
    )
    for k in np.flatnonzero(ok):
        t = round((start + a[k] + ya[k] / (ya[k] - yb[k])) * 0.02, 6)
        hit = [float(t), d.ids[j[k]], int(b[k] + 1)]
        hits.append(hit)
        if not opened(hit[1], t):
            invalid.append(hit)
flow = [p for p in hits if p[1] == "D432233"]
frames = read(o / "led_frames.json")
summary = dict(
    fds_last_s=v["fds_end_s"],
    pedestrian_end_s=v["end_s"],
    remaining=len(v["remaining"]),
    exchanges=len(ex),
    door_events=len(phys),
    raw_panel_changes=len(timeline.events),
    requested_doors=len({i for e in ex for i in e["open_requests"]}),
    crossings_0p1=len(cross),
    closed_0p1=len(closed),
    native_hits=len(hits),
    native_closed=len(invalid),
    invalid_hits=invalid,
    E4_gate_hits=len(flow),
    E4_gate_people=len({r[2] for r in flow}),
    upper_1003=sum(r[1] == "D435276" for r in hits),
    min_center_m=mindist,
    max_sample_lag=float(max(rows[:, 0] - rows[:, 4])),
    n_rows=len(rows),
    steps_without_continuity=[
        t for t, items in frames if not all(r[:3] == [1, 1, "E4"] for r in items[26:40])
    ],
)
summary["passed"] = not invalid and not closed and mindist >= 4.19997 and bool(phys)
save(o / "native_crossings.json", hits)
save(o / "coupling_audit.json", summary)
print(json.dumps(summary, default=float)[:750])
