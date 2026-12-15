"""Reconstruct coupled horizontal layers using the new slices and actual door timeline."""

from model import *


class Slice:
    def __init__(self, buffer, archive):
        self.buffer = buffer
        self.archive = archive

    def latest(self, t):
        return self.archive.times[self.archive.k], self.buffer[self.archive.k]


class Series:
    def __init__(self, out):
        self.times = None
        self.files = []
        for mesh in case["meshes"]:
            nx, ny, _ = mesh["ijk"]
            streams = []
            for i in range(1, 6):
                file = out / f"lsk250_{mesh['number']}_{i}.sf"
                frame = np.dtype(
                    [
                        ("a", "i4"),
                        ("t", "f4"),
                        ("b", "i4"),
                        ("c", "i4"),
                        ("v", "f4", (ny + 1, nx + 1)),
                        ("d", "i4"),
                    ]
                )
                assert (file.stat().st_size - 146) % frame.itemsize == 0
                s = np.fromfile(file, dtype=frame, offset=146)
                assert (
                    (s["a"] == 4).all()
                    and (s["b"] == 4).all()
                    and (s["c"] == s["d"]).all()
                    and (s["c"] == (ny + 1) * (nx + 1) * 4).all()
                )
                if self.times is None:
                    self.times = s["t"].astype(float)
                assert np.array_equal(self.times, s["t"])
                streams.append(Slice(s["v"][:, 1:, 1:].transpose(0, 2, 1), self))
            self.files.append(streams)
        assert np.all(np.diff(self.times) > 0)


def build(out, compare=True):
    a = Series(out)
    timeline = sim.PanelTimeline(out / "lsk250.smv", case["doors"], case["meshes"])
    timeline.refresh()
    f = sim.Fields(out, case, timeline, layout["fire_xb"])
    f.files = a.files
    layers = np.empty((3, len(a.times), f.nx, f.ny), "u1")
    diff = []
    old = np.load(D1 / "cache/samples.npy", mmap_mode="r")
    z = np.load(D1 / "cache/forecast.npz")
    times = z["clock"]
    valid = z["valid"]
    for k, t in enumerate(a.times):
        a.k = k
        assert f.refresh(t)
        for u, (j, base, scale) in enumerate([(2, 0, 10e6), (0, 20, 4), (1, 0, 8)]):
            row = np.nan_to_num(np.clip((f.values[j] - base) * scale, 0, 254)).astype("u1")
            row[~f.valid] = 255
            layers[u, k] = row
        if not compare or t > times[-1]:
            continue
        h = max(0, np.searchsorted(times, t, side="right") - 1)
        mask = f.valid & valid[h]
        dc = np.abs(f.values[2][mask] - old[h, 2][mask]) * 1e6
        dt = np.abs(f.values[0][mask] - old[h, 0][mask])
        diff.append(
            [
                t,
                times[h],
                int(mask.sum()),
                float(dc.mean()),
                float(dc.max()),
                float(dt.mean()),
                float(dt.max()),
            ]
        )
    if not compare:
        return a.times, layers
    with (out / "field_differences_D4_A.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "time_s",
                "previous_reference_s",
                "common_valid_cells",
                "mean_absolute_CO_ppm",
                "max_absolute_CO_ppm",
                "mean_absolute_temperature_C",
                "max_absolute_temperature_C",
            ]
        )
        w.writerows(diff)
    return a.times, layers
