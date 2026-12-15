from model import *

q = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "result"
# Optional paired D3–D4 comparison from the original study workspace.
lines = []
comparison = q / "occupant_comparison_D3_D4.csv"
if comparison.exists():
    p = list(csv.reader(comparison.open(encoding="utf-8-sig")))[1:]
    assert all(i[2] == i[3] for i in p)
    lines = [
        "## Exposure by assigned stair",
        "",
        "Totals cover the entire journey, including rooms and queues.",
        "",
        "| Stair | D3 CO (ppm s) | D4 CO (ppm s) | Change (ppm s) | Change in heat dose (C s) |",
        "|---|---:|---:|---:|---:|",
    ]
    for g in stairs:
        x = np.array([[float(row[j]) for j in (6, 7, 8, 9)] for row in p if row[3] == g])
        b, d, h, k = x.sum(0)
        lines.append(f"| {g} | {b:.1f} | {d:.1f} | {d - b:+.1f} | {k - h:+.1f} |")
raw = defaultdict(list)
for t, door, i in read(q / "native_crossings.json"):
    raw[door, i].append(t)
# Only a fresh D4 run includes the controller's deduplicated passage log.
done = None
if (q / "completed_passages.json").is_file():
    done = Counter((z["door"], z["person_id"]) for z in read(q / "completed_passages.json"))
    assert max(done.values(), default=0) <= 1
with (q / "repeat_crossings.csv").open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["door_id", "person_id", "crossings", "first_s", "last_s", "unique_completions"])
    for key, ts in sorted(raw.items(), key=lambda row: -len(row[1])):
        if len(ts) > 1:
            w.writerow([*key, len(ts), min(ts), max(ts), done[key] if done is not None else None])
m = np.load(q / "motion_0p02s.npz")["xy_m"]
f = np.load(ROOT / "check_next/prior.npz")["forbidden"] & ~prior["forbidden"]
origin = [min(o["indices"][k] for o in case["meshes"]) for k in [0, 2]]
hits = 0
for k in range(0, len(m), 250):
    x = m[k : k + 250]
    ix, iy = (np.floor(x[np.isfinite(x[:, :, 0])].astype(float) / 0.405).astype(int) - origin).T
    hits += int(f[ix, iy].sum())
lines += [
    "",
    f"The updated forecast added {int(f.sum())} excluded cells. Occupant centers entered those cells in {hits} position samples at the 0.02 s time step.",
]
(q / "additional_checks.md").write_text("\n".join(lines) + "\n", "utf8")
