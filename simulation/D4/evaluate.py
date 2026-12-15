"""Independent trajectory, display, crossing and exposure checks for the F01 pilot."""

from model import *
from collections import Counter, defaultdict
from scipy.spatial import cKDTree
import csv, math
from shapely.geometry import shape

walk = shape(layout["walking"])
sh.prepare(walk)
room = [p["room"] for p in layout["people"]]
out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "result"


def get_data(folder):
    arr = read(folder / "evacuations.json")
    events = {r["person_id"]: r for r in arr}
    assert len(events) == len(arr)
    isD = folder == out
    end = read(folder / "summary.json")["end_s" if isD else "pedestrian_end_s"]
    finishes = np.array([events.get(i, {}).get("time_s", end) for i in range(1, 1001)])
    with np.load(folder / "motion_0p02s.npz") as m:
        assert np.array_equal(m["person_id"], np.arange(1, 1001)) and float(m["step_s"]) == 0.02
        xy = m["xy_m"]
    assert len(xy) == round(end * 50) + 1
    assert np.max(np.abs(xy[0] - np.array([p["position"][:2] for p in layout["people"]]))) < 0.00002
    assert np.max(abs(xy[:1251] - xy[0])) < 0.00002
    a = np.loadtxt(
        folder / "trajectories.csv",
        delimiter=",",
        skiprows=1,
        usecols=(0, 1, 3, 4, 7, 8, 9, 10, 13),
    )
    t = a[:, 0]
    idx = a[:, 1].astype(int) - 1
    assert np.all(a[:, 4] <= t + 1e-7) and np.isfinite(a).all()
    assert np.max(abs(xy[np.rint(t * 50).astype(int), idx] - a[:, 2:4])) < 0.0001
    assert np.all(np.diff(t) >= 0)
    for i in range(1000):
        ts = t[idx == i]
        assert ts[0] == 0 and np.allclose(np.diff(ts), 0.5) and 0 <= finishes[i] - ts[-1] <= 0.50001
    # All stored native steps must be present up to each recorded arrival, none after.
    assert np.array_equal(np.isfinite(xy[:, :, 0]).sum(0), np.rint(finishes * 50).astype(int) + 1)
    for i, e in events.items():
        assert (
            np.linalg.norm(xy[round(e["time_s"] * 50), i - 1] - case["goals"][e["exit"]]) < 0.3901
        )
    mins = np.full(1000, np.inf)
    bad = np.zeros(1000, int)
    maxstep = 0
    outside = 0
    ambiguous = 0
    max_offset = 0.0
    area = sh.box(166.86, 63.99, 168.075, 64.8)
    f = prior["forbidden"]
    orig = [min(m["indices"][k] for m in case["meshes"]) for k in [0, 2]]
    for k in range(0, len(xy), 250):
        a0 = xy[k : k + 250]
        u, v = a0.transpose(2, 0, 1)
        dist = np.hypot(
            np.maximum(0, np.maximum(166.86 - u, u - 168.075)),
            np.maximum(0, np.maximum(63.99 - v, v - 64.8)),
        )
        mins = np.minimum(mins, np.where(np.isfinite(dist), dist, np.inf).min(0))
        i, j = np.where(np.isfinite(u))
        pts = a0[i, j]
        if isD:
            # Promote saved positions before dividing, so 59.53499985 m stays below 59.535 m.
            ix, iy = (np.floor(pts.astype(np.float64) / 0.405).astype(int) - orig).T
            blocked = f[ix, iy]
            bad += np.bincount(j[blocked], minlength=1000)
            if blocked.any():
                # Keep the raw discrepancy and classify it only if a clear cell lies within
                # the rounding interval of the float32 stored coordinate.
                suspect = pts[blocked]
                half = np.spacing(suspect).astype("f8") / 2
                boundary = suspect.astype("f8") - np.rint(suspect.astype("f8") / 0.405) * 0.405
                max_offset = max(max_offset, float(np.abs(boundary).min(axis=1).max()))
                offsets = np.array([[1, 1], [-1, -1], [1, -1], [-1, 1]])
                idx2 = (
                    np.floor((suspect[:, None, :] + half[:, None, :] * offsets) / 0.405).astype(int)
                    - orig
                )
                ambiguous += int((~f[idx2[:, :, 0], idx2[:, :, 1]]).any(axis=1).sum())
            outside += int((~sh.contains_xy(walk, *pts.T)).sum())
        diff = np.diff(xy[k : k + 251], axis=0)
        if len(diff):
            maxstep = max(maxstep, float(np.nanmax(np.linalg.norm(diff, axis=2))))
        if isD:
            q, w = np.where((dist < 4.24) & (dist >= 0))
            if len(q):
                legs = np.stack([a0[q, w], xy[np.minimum(k + q + 1, len(xy) - 1), w]], axis=1)
                legs = legs[np.isfinite(legs).all(axis=(1, 2))]
                assert not (sh.distance(area, sh.linestrings(legs)) < 4.19997).any()
    x = xy[::25]
    # Local encounter proxy: pairs within 1.2 m travelling at >0.15 m/s with >120 degrees separation over one second.
    encounters = 0
    conflicted = set()
    turns = np.zeros(1000, int)
    for j in range(52, len(x)):
        pos = x[j]
        vec = x[j] - x[j - 2]
        norm = np.linalg.norm(vec, axis=1)
        ids = np.flatnonzero(norm > 0.15)
        if len(ids) < 2:
            continue
        pp = ids[cKDTree(pos[ids]).query_pairs(1.2, output_type="ndarray")]
        if not len(pp):
            continue
        i1, i2 = pp.T
        ok = (vec[i1] * vec[i2]).sum(1) < -0.5 * norm[i1] * norm[i2]
        pp = pp[ok]
        if len(pp):
            pp = pp[sh.covers(walk, sh.linestrings(pos[pp]))]
            encounters += len(pp)
            conflicted.update(pp.ravel())
    # Two consecutive two-second displacements both over 0.5 m in near-opposite directions. Merge adjoining detections.
    v = x[54:] - x[50:-4]
    l = np.linalg.norm(v, axis=-1)
    flag = (l[4:] > 0.5) & (l[:-4] > 0.5) & ((v[4:] * v[:-4]).sum(2) < -0.5 * l[4:] * l[:-4])
    turns = (flag & ~np.vstack([np.zeros((1, 1000), bool), flag[:-1]])).sum(0)

    def dose(until):
        duration = np.clip(np.minimum(finishes[idx], until) - t, 0, 0.5)

        def total(values):
            return np.bincount(idx, weights=values * duration, minlength=1000)

        assert np.max(np.abs(total(1) - np.minimum(finishes, until))) < 1e-5
        return total(a[:, 7] * 1e6), total(np.maximum(a[:, 5] - 20.0, 0.0))

    def summary(values):
        return dict(
            mean=np.mean(values),
            p95=np.percentile(values, 95),
            max=np.max(values),
            max_id=int(np.argmax(values)) + 1,
            sum=values.sum(),
        )

    dc, dh = dose(end)
    pc, ph = dose(300)
    arrivals = sorted(e["time_s"] for e in arr)

    def nth(n):
        return arrivals[n - 1] if len(arrivals) >= n else None

    changes = read(folder / "exit_switch_events.json")
    result = dict(
        end_s=end,
        n=len(events),
        stair_counts=Counter(e["exit"] for e in arr),
        arrived={
            str(z): sum(t0 <= z for t0 in arrivals)
            for z in [60, 100, 150, 200, 250, 300, 350, 400, 444.5]
        },
        t50=nth(500),
        t95=nth(950),
        t100=nth(1000),
        last_recorded_arrival_s=max(arrivals),
        co_ppm_s=summary(dc),
        heat_C_s=summary(dh),
        co_at300=summary(pc),
        heat_at300=summary(ph),
        max_co_ppm=float(a[:, 7].max() * 1e6),
        max_T_C=float(a[:, 5].max()),
        min_visibility_m=float(a[:, 6].min()),
        samples=len(a),
        estimated=int(a[:, 8].sum()),
        co_samples_above={str(th): int((a[:, 7] * 1e6 >= th).sum()) for th in [5, 10, 15, 20]},
        min_center_m=mins.min(),
        inside4m=int((mins < 4).sum()),
        body_intersects_zone=int((mins < 4.19997).sum()),
        exit_changes=len(changes),
        exit_change_people=len(set(e["person_id"] for e in changes)),
        turns=int(turns.sum()),
        people_turned=int((turns > 0).sum()),
        opposing_pair_s=encounters * 0.5,
        opposing_people=len(conflicted),
        max_step_m=maxstep,
    )
    if isD:
        result.update(
            outside_walk=outside,
            predicted_forbidden_sample_steps=int(bad.sum()),
            flagged_ids=(np.flatnonzero(bad) + 1).tolist(),
            float32_boundary_ambiguous_steps=ambiguous,
            max_flagged_boundary_offset_m=max_offset,
            unambiguous_forbidden_steps=int(bad.sum()) - ambiguous,
        )
    people = [
        dict(
            id=i + 1,
            origin=room[i],
            exit=events.get(i + 1, {}).get("exit", ""),
            arrival_s=events.get(i + 1, {}).get("time_s", ""),
            co_ppm_s=dc[i],
            heat_C_s=dh[i],
            min_dist_m=mins[i],
            turns=turns[i],
        )
        for i in range(1000)
    ]
    return result, people


def validate_led():
    frames = read(out / "led_frames.json")
    contacts = read(out / "led_contacts.json")
    assert frames[0][0] == 22 and frames[1][0] == 25
    assert np.allclose(np.diff([x[0] for x in frames[1:]]), 0.5)
    states = dict(frames)
    codes = Counter()
    green = defaultdict(set)
    for t, signals in frames:
        assert len(signals) == 99
        for j, (s, d, g, reason, eta) in enumerate(signals, 1):
            codes[reason] += 1
            assert (s, d) in [(0, 0), (2, 0), (1, 1), (1, -1)]
            assert (s == 2) == (j in cfg["red_entry_ids"])
            if j in cfg["unmapped_ids"]:
                assert s == 0
            if s == 1:
                green[j].add((d, g))
                assert g in case["goals"] and eta + 5 <= 444.52 and eta >= t
    assert all(len(s) == 1 for s in green.values())
    changes = read(out / "exit_switch_events.json")
    for t, uid, j, d, g, old in contacts:
        assert states[t][j - 1][:3] == [1, d, g]
    count = Counter(i[1] for i in contacts)
    # Check the actual target exit in each recorded sampling step, not only command emission.
    actual = {}
    with (out / "trajectories.csv").open() as fh:
        for row in csv.DictReader(fh):
            if int(row["person_id"]) in count:
                actual[float(row["time_s"]), int(row["person_id"])] = row["chosen_exit"]
    missed = [row for row in contacts if actual.get((row[0], row[1])) != row[4]]
    save(out / "contact_mismatch.json", missed)
    return dict(
        people=len(count),
        contact_changes=len(contacts),
        contact_target_mismatch=len(missed),
        mismatch_people=len(set(row[1] for row in missed)),
        missing_goals=sum(not actual.get((row[0], row[1])) for row in missed),
        switch_reasons=Counter(i["reason"] for i in changes),
        states=codes,
        segments_ever_green=len(green),
        unique_signal_times=len(frames),
    )


def doors():
    def compare(events):
        state = defaultdict(bool)
        invalid = []
        time = iter(events)
        e = next(time, None)
        for p in read(out / "door_passages.json"):
            while e and e["time_s"] < p["time_s"] - 1e-7:
                state[e["door"]] = e["open"]
                e = next(time, None)
            if not state[p["door"]]:
                invalid.append(p)
        return invalid

    mismatch = compare(read(DATA / "fds_door_events.json"))
    save(out / "original_field_door_mismatch.json", mismatch)
    return dict(
        passage_records=len(read(out / "door_passages.json")),
        model_closed_at_crossing=len(compare(read(out / "door_events.json"))),
        FDS_original_closed_at_crossing=len(mismatch),
        affected=len(set(i["person_id"] for i in mismatch)),
        by_door=Counter(i["door"] for i in mismatch),
    )


def main():
    a, ap = get_data(DATA)
    d, dp = get_data(out)
    co = [p["co_ppm_s"] for p in dp]
    pairs = {}
    for name, mask in [
        ("all", np.ones(1000, bool)),
        ("former102", np.array([p["min_dist_m"] < 4 for p in ap])),
        ("other898", np.array([p["min_dist_m"] >= 4 for p in ap])),
    ]:
        pairs[name] = {}
        for field in ["co_ppm_s", "heat_C_s"]:
            aa, dd = [np.array([p[field] for p in x])[mask] for x in (ap, dp)]
            pairs[name][field] = dict(
                A=aa.sum(),
                D=dd.sum(),
                pct=100 * (dd.sum() / aa.sum() - 1),
                lower=int((dd < aa - 1e-4).sum()),
                higher=int((dd > aa + 1e-4).sum()),
            )
    with (out / "occupant_comparison_A_D4.csv").open("w", encoding="utf-8-sig", newline="") as file:
        w = csv.writer(file)
        w.writerow(
            ["person_id", "origin", "A_entered_4m_zone"]
            + [
                g + k
                for g in ["A_", "D4_"]
                for k in ["stair", "arrival_s", "CO_ppm_s", "heat_C_s", "min_distance_m", "turns"]
            ]
        )
        for p, q in zip(ap, dp):
            w.writerow(
                [
                    p["id"],
                    p["origin"],
                    int(p["min_dist_m"] < 4),
                    *list(p.values())[2:],
                    *list(q.values())[2:],
                ]
            )
    stats = dict(A=a, D=d, paired=pairs, lights=validate_led(), doors=doors())
    save(out / "verification.json", stats)
    print(json.dumps(stats, default=lambda x: x.item()))


if __name__ == "__main__":
    main()
