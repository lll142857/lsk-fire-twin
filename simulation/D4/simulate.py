from motion import *
from release import Yield
from bridge import Live
from fair import Fair
from merge import Merge


def queue_control(c, t, ids, pos, n, gates, ev):
    # For each bottleneck update from unique completions. Forecast the last person by a FIFO service recursion.
    if not hasattr(c, "service"):
        c.fair = Fair()
        c.service = [[] for _ in stairs]
        c.cursor = 0
        c.outcursor = 0
        c.service_end = []
        c.hold = np.zeros(1000, bool)
        c.stage = np.zeros(1000, bool)
    for e in gates.complete[c.cursor :]:
        if e["door"] == "D432233":
            c.service[3].append(e["time_s"])
    for e in ev[c.outcursor :]:
        if e["exit"] != "E4":
            c.service[stairs.index(e["exit"])].append(e["time_s"])
    c.cursor = len(gates.complete)
    c.outcursor = len(ev)
    c.hold[:] = False
    c.fair.sample(c, t, ids, pos)
    for g in range(4):
        use = c.alloc[ids] == g
        idx = ids[use]
        lengths = c.m[g, n[use]]
        if not np.isfinite(lengths).all():
            raise RuntimeError(("disconnected", t, idx[~np.isfinite(lengths)]))
        downstream = 8.1 if g == 3 else 0.0
        gap = np.maximum(0, lengths - downstream)
        queue = (gap < 6) & (lengths > downstream - 0.7)
        demand = queue.sum()
        service = np.array(c.service[g])
        measured = int((service > t - 20).sum())
        idle = t - service[-1] if service.size else t - 25
        if demand >= 4 and t >= 50:
            c.actual[g] = max(0.08, min(c.cap[g] * 1.35, (measured + 4 * c.cap[g]) / 24))
        elif demand < 3:
            c.actual[g] = 0.96 * c.actual[g] + 0.04 * c.cap[g]
        times = np.sort(gap) / 1.05 + t
        ranks = np.arange(len(times)) / c.actual[g]
        end = (
            (np.max(times - ranks) + len(times) / c.actual[g] + downstream / 1.05)
            if len(times)
            else t
        )
        c.tail[g] = end
        blocked = demand >= 5 and (idle > 9 or (demand / c.actual[g] > 45 and demand >= 16))
        c.blocked[g] = blocked
        # Stop admitting new traffic to a jam, allow within-queue progress and room egress.
        if c.meter:
            hold = (gap >= 9) & (gap <= 9.7)
            if g == 3:
                hold &= (pos[use, 0] > 186) & (pos[use, 1] > 41.35) & (pos[use, 1] < 43.5)
            else:
                hold &= c.committed[idx]
            c.fair.update(c, g, t, idx, hold, blocked)
        c.log.append(
            [
                t,
                stairs[g],
                len(idx),
                int(demand),
                int(measured),
                round(float(c.actual[g]), 3),
                round(float(end), 2),
                bool(blocked),
                int(c.hold[idx].sum()),
            ]
        )
    # Change the split only for uncommitted approach cohorts. No reversal after the first visible instruction.
    if t >= 50 and round(t * 10) % 100 == 0:
        for a in [0, 2]:
            source = a + int(c.tail[a + 1] > c.tail[a])
            dest = source ^ 1
            if c.tail[source] - c.tail[dest] < 30 or c.blocked[dest]:
                continue
            old = c.cuts[a // 2]
            for rate in [1.5, 3, 5]:
                new = old + (rate if source % 2 else -rate)
                if a == 2 and (not c.valid_boundary(new) or source == 2):
                    break
                crossed = (c.group[n] == a) & ((c.delta[n] > old) != (c.delta[n] > new))
                change = crossed & (c.alloc[ids] == source)
                if not change.any():
                    continue
                if np.any(c.committed[ids[crossed]]) or change.sum() > 18:
                    break
                uu = ids[change]
                if a == 2 and np.any(
                    (pos[change, 0] > 175.60) & (pos[change, 1] > 41.1) & (pos[change, 1] < 44.45)
                ):
                    break
                if any(int(u) in c.revised or np.isfinite(c.fair.since[u]) for u in uu):
                    break
                if c.tail[dest] + len(uu) / c.actual[dest] + 5 > min(c.tail[source], c.f.times[-1]):
                    break

                # Reject a change that increases predicted waiting dose at the alternative queue.
                def loss(k):
                    tt = c.f.times
                    return (
                        np.interp(
                            c.tail[k] + (len(uu) / c.actual[k] if k == dest else 0), tt, c.qdose[k]
                        )
                        - np.interp(t, tt, c.qdose[k])
                        + np.mean(c.costInt[k, uu])
                    )

                if loss(dest) > loss(source) + 0.1:
                    break
                c.cuts[a // 2] = new
                c.alloc[uu] = dest
                c.revised.update(map(int, uu))
                for u in uu:
                    c.shifts.append(
                        dict(
                            time_s=t,
                            person_id=int(u + 1),
                            old=stairs[source],
                            new=stairs[dest],
                            reason="upstream_tail",
                        )
                    )
                c.lampGoal = c.assigned(c.anchor)
                for i in np.flatnonzero(
                    (c.group[c.anchor] == a)
                    & ((c.delta[c.anchor] > old) != (c.delta[c.anchor] > new))
                ):
                    # Suppress a conflicting lamp in the transition rather than reversing in occupied space.
                    c.dir[i] = 0
                c.tail[dest] += len(uu) / c.actual[dest]
                break


def run():
    begin = time.time()
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=False)
    gates = Gates()
    f = Live(out, gates)
    c = Control(f)
    drv = Drive(c)
    c.doors = sh.STRtree(gates.d.shape)
    sh.prepare(walk)
    c.revised = set()
    f.refresh(0.0)
    merge = Merge()
    release = Yield()
    s = create(xyz)
    ids = np.arange(1000)
    pos = xyz.copy()
    steps = np.full((22226, 1000, 2), np.nan, "f4")
    steps[:1251] = xyz
    replaced = False
    history = []
    ev = []
    speed = np.zeros(len(ids))
    c.meter = True
    c.origin = c.alloc.copy()
    assert c.dir[c.west] == -1 and c.lampGoal[c.west] == 2
    assert (c.dir[c.east] == 1).all() and (c.lampGoal[c.east] == 3).all()
    save(out / "candidate_splits.json", c.trials)
    save(out / "initial.json", dict(meter=c.meter, cuts=c.cuts.copy(), allocation=c.alloc.tolist()))

    def record(t):
        f.refresh(t)
        v = f.sample(pos)
        k = f.time_s
        for j, u in enumerate(ids):
            w.writerow(
                [
                    t,
                    u + 1,
                    layout["people"][u]["room"],
                    round(pos[j, 0], 4),
                    round(pos[j, 1], 4),
                    round(speed[j], 4),
                    stairs[c.alloc[u]] if t >= 25 else "",
                    k,
                    *[f"{v[field][j]:.7g}" for field in sim.NAMES],
                    int(v["estimated"][j]),
                ]
            )

    n = c.start
    with (out / "trajectories.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "time_s",
                "person_id",
                "room",
                "x_m",
                "y_m",
                "speed_limit_m_s",
                "chosen_exit",
                "field_time_s",
                *sim.NAMES,
                "estimated",
            ]
        )
        for k in range(50):
            record(k * 0.5)
            if k == 44:
                queue_control(c, 22.0, ids, pos, n, gates, ev)
                c.display(22.0)
        f.tick = 24.5
        for tick in range(1250, round(f.limit * 50), 5):
            t = round(tick * 0.02, 2)
            if len(ids) == 0:
                break
            f.before(t)
            n = c.tree.query(pos)[1]
            if tick % 25 == 0:
                queue_control(c, t, ids, pos, n, gates, ev)
                sig = c.display(t)
                c.receive(ids, pos, t, sig)
                if tick % 500 == 0 or tick == 1250:
                    item = [t, len(ev), len(c.ever), len(c.shifts), round(time.time() - begin, 2)]
                    print(
                        item,
                        dict(Counter(r["exit"] for r in ev)),
                        np.round(c.actual, 2),
                        flush=True,
                    )
                    save(out / "pedestrian_progress.json", item)
                    save(out / "evacuations.json", ev)
                    fh.flush()
            g = c.alloc[ids]
            stalled = (np.linalg.norm(pos - steps[tick - 100, ids], axis=1) < 0.085) & (t >= 27)
            aim, gate, edge = drv.target(ids, pos, n, g, stalled)
            if c.service[3] and t - c.service[3][-1] > 9 and c.blocked[3]:
                drv.relief = True
            waiting = drv.zipper(pos, ids, gate, aim, getattr(drv, "relief", False))
            pause, direct = merge.guide(t, ids, pos, aim, drv)
            waiting |= pause
            moving = release.handle(
                t,
                ids,
                pos,
                aim,
                stalled,
                drv,
                g,
                n,
                c.hold[ids] | waiting | direct | (gate & getattr(drv, "relief", False)),
            )
            speed = gates.approach(pos, aim, t, ids)
            wait = waiting
            speed[wait | c.hold[ids]] = 0.0
            f.refresh(t)
            temp, vis, co, _, _ = f.values[:, *f.guard.cells_at(pos).T]
            speed = np.minimum(speed, 1.2 * np.clip(vis / 10, 0.2, 1.0))
            speed = np.minimum(speed, np.linalg.norm(aim - pos, axis=1) / 0.11)
            speed = np.minimum(speed, f.guard.fire_speed_cap(pos, 0.10))
            speed = f.guard.limit_speed(pos, speed, temp, vis, np.zeros(len(ids), bool), 0.10)
            if tick % 25 == 0:
                record(t)
            speed[moving] = np.minimum(speed[moving], 0.5)
            directed = moving | edge | gate | direct
            aa = [s._obj.agent(int(i) + 1) for i in ids]
            for j, a in enumerate(aa):
                a.target = tuple(aim[j])
                m = a.model
                m.desired_speed = float(speed[j])
                m.strength_geometry_repulsion = 0.0 if directed[j] else 5.0
                m.strength_neighbor_repulsion = 0.0 if directed[j] else 8.0
            for h in range(1, 6):
                s.iterate()
                if h == 1 and replaced:
                    aa = [s._obj.agent(int(i) + 1) for i in ids]
                p = np.array([a.position for a in aa])
                steps[tick + h, ids] = p
            t = round(t + 0.1, 2)
            gates.cross(p, ids, t)
            f.tick = t
            done = gates.arrived(g, p)
            for j in np.flatnonzero(done):
                u = int(ids[j])
                ev.append(
                    dict(
                        time_s=t,
                        person_id=u + 1,
                        room=layout["people"][u]["room"],
                        exit=stairs[g[j]],
                        position=p[j].tolist(),
                    )
                )
                s.mark_agent_for_removal(u + 1)
            replaced = done.any()
            f.count = len(ev)
            ids = ids[~done]
            pos = p[~done]
            speed = speed[~done]
        if len(ids):
            record(t)
    f.finish(t, len(ev))
    print("end", t, len(ids), flush=True)
    np.savez_compressed(
        out / "motion_0p02s.npz",
        xy_m=steps[: round(t * 50) + 1],
        step_s=0.02,
        person_id=np.arange(1, 1001),
    )
    for name, data in dict(
        merge_events=merge.events,
        fair_events=c.fair.events,
        yield_events=release.events,
        led_frames=c.commands,
        led_contacts=c.contacts,
        evacuations=ev,
        exit_switch_events=c.shifts,
        door_events=gates.changes,
        door_passages=gates.passes,
        completed_passages=gates.complete,
        tail_forecast=c.log,
    ).items():
        save(out / (name + ".json"), data)
    save(
        out / "summary.json",
        dict(
            status="complete",
            fds_end_s=f.elapsed,
            exchange_count=len(f.events),
            end_s=t,
            arrivals=len(ev),
            led_people=len(c.ever),
            remaining=(ids + 1).tolist(),
            exits=Counter(e["exit"] for e in ev),
            wall_s=time.time() - begin,
        ),
    )


if __name__ == "__main__":
    if len(sys.argv) != 3 or not Path(sys.argv[2]).is_file():
        raise SystemExit("Usage: python simulate.py NEW_OUTPUT_DIRECTORY PATH_TO_FDS")
    run()
