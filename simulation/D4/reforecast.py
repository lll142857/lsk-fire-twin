from model import *
import graph
from fields_replay import Series
from routing import Control


def build(source, folder, previous):
    a = Series(source)
    timeline = sim.PanelTimeline(source / "lsk250.smv", case["doors"], case["meshes"])
    timeline.refresh()
    f = sim.Fields(source, case, timeline, layout["fire_xb"])
    f.files = a.files
    old = np.load(D1 / "cache/samples.npy", mmap_mode="r")
    times = np.load(D1 / "cache/forecast.npz")["clock"]
    j = times.searchsorted(a.times[-1], side="right")
    f.times = np.r_[a.times, times[j:]]
    v = np.empty((len(f.times), *old.shape[1:]), "f4")
    v[len(a.times) :] = old[j:]
    f.training = True
    f.plan_dir = folder
    f.forbidden = np.zeros((f.nx, f.ny), bool)
    f.risk = np.zeros_like(f.forbidden, float)
    start = max(0, f.times.searchsorted(22.0, side="right") - 1)
    for k, t in enumerate(f.times):
        if k < len(a.times):
            a.k = k
            assert f.refresh(t)
            v[k] = f.values
        temp, vis, co = v[k, :3]
        ppm = co * 1e6
        raw = (
            (temp >= cfg["T_block_C"])
            | (vis < cfg["visibility_block_m"])
            | (ppm >= cfg["co_limit_ppm"])
        )
        f.forbidden |= maximum_filter(raw, size=3) | ~np.isfinite(temp + vis + ppm)
        if k >= start:
            f.risk += np.nan_to_num(
                ppm / cfg["co_limit_ppm"] + np.maximum(temp - 20, 0) / 40, nan=0.0
            )
    f.risk /= len(f.times) - start
    f.values_all = v
    folder.mkdir(exist_ok=True)
    graph.make(f, folder)
    c = Control(f)
    assert c.dir[c.west] == -1 and c.lampGoal[c.west] == 2
    assert (c.dir[c.east] == 1).all() and (c.lampGoal[c.east] == 3).all()
    info = dict(
        source=source.parent.name,
        source_frames=len(a.times),
        source_end_s=a.times[-1],
        reference_tail_frames=len(times) - j,
        horizon_s=f.times[-1],
        cuts=c.cuts,
        allocation=np.bincount(c.alloc, minlength=4).tolist(),
    )
    # The published D3 archive supplies fields but omits its earlier allocation cache.
    if (previous / "prior.npz").is_file():
        with np.load(previous / "prior.npz") as base:
            info.update(
                changed_people=int((base["alloc"] != c.alloc).sum()),
                new_block_cells=int((~base["forbidden"] & f.forbidden).sum()),
                reopened_cells=int((base["forbidden"] & ~f.forbidden).sum()),
            )
    print(info)
    prior.close()
    np.savez_compressed(
        folder / "prior.npz",
        forbidden=f.forbidden,
        times=f.times,
        cuts=c.cuts,
        qdose=c.qdose,
        costInt=c.costInt,
        alloc=c.alloc,
    )
    save(folder / "splits.json", c.trials)
    save(folder / "forecast_build.json", info)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-next"]:
        build(ROOT / "result", ROOT / "check_next", ROOT)
    elif not sys.argv[1:]:
        prev = ROOT.parent / "D3"
        build(prev / "result", ROOT / "rebuilt", prev)
    else:
        raise SystemExit("Usage: python reforecast.py [--check-next]")
