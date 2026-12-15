"""Incremental, causal reader for the five cell-centred horizontal FDS slice files.

It reads complete Fortran records only, discards cell-centre ghost rows like fdsreader,
and never exposes a frame later than the requested simulation clock.
"""

import bootstrap
from collections import deque
from pathlib import Path
import struct
import numpy as np
from scipy.ndimage import maximum_filter, minimum_filter


def record(handle):
    start = handle.tell()
    head = handle.read(4)
    if len(head) != 4:
        handle.seek(start)
        return None
    size = struct.unpack("<i", head)[0]
    if size < 0 or size > 100_000_000:
        raise ValueError("Invalid FDS Fortran record size.")
    payload = handle.read(size)
    tail = handle.read(4)
    if len(payload) != size or len(tail) != 4:
        handle.seek(start)
        return None
    if struct.unpack("<i", tail)[0] != size:
        raise ValueError("FDS record trailer mismatch.")
    return payload


class LiveSlice:
    def __init__(self, path):
        self.path = Path(path)
        self.offset = 0
        self.indices = None
        self.frames = deque(maxlen=5)
        self.quantity = ""
        self.units = ""

    def refresh(self):
        if not self.path.exists():
            return
        with self.path.open("rb") as f:
            if self.indices is None:
                header = [record(f) for _ in range(4)]
                if any(item is None for item in header):
                    return
                self.quantity = header[0].decode("ascii", errors="replace").strip()
                self.units = header[2].decode("ascii", errors="replace").strip()
                self.indices = struct.unpack("<6i", header[3])
                self.offset = f.tell()
                i0, i1, j0, j1, k0, k1 = self.indices
                if k0 != k1:
                    raise ValueError("Only horizontal 2D slices are supported.")
                self.shape = (i1 - i0 + 1, j1 - j0 + 1)
            f.seek(self.offset)
            while True:
                beginning = f.tell()
                time_record = record(f)
                if time_record is None:
                    break
                data_record = record(f)
                if data_record is None:
                    f.seek(beginning)
                    break
                timestamp = struct.unpack("<f", time_record)[0]
                values = np.frombuffer(data_record, dtype="<f4")
                if values.size != self.shape[0] * self.shape[1]:
                    raise ValueError("Slice array size mismatch.")
                values = values.reshape(self.shape, order="F")[1:, 1:].copy()
                self.frames.append((float(timestamp), values))
                self.offset = f.tell()

    def latest(self, time_s):
        return next(((t, a) for t, a in reversed(self.frames) if t <= time_s + 1e-7), None)


class LiveHazards:
    names = ["temperature_C", "visibility_m", "co_fraction", "co2_fraction", "o2_fraction"]

    def __init__(self, folder, chid, model):
        self.files = {
            name: LiveSlice(Path(folder) / f"{chid}_1_{i + 1}.sf")
            for i, name in enumerate(self.names)
        }
        self.bounds = model["mesh_bounds"]
        self.nx, self.ny = model["mesh_cells"][:2]
        self.dx = (self.bounds[1] - self.bounds[0]) / self.nx
        self.dy = (self.bounds[3] - self.bounds[2]) / self.ny
        self.time_s = None
        self.raw = None
        self.prepared = None
        self.valid = None
        xx, yy = np.meshgrid(
            self.bounds[0] + (np.arange(self.nx) + 0.5) * self.dx,
            self.bounds[2] + (np.arange(self.ny) + 0.5) * self.dy,
            indexing="ij",
        )
        self.xx, self.yy = xx, yy
        self.static_solid = np.zeros(xx.shape, dtype=bool)
        for obstacle in model["obstacles"]:
            b = obstacle["xb"]
            if b[4] <= 6.7 <= b[5]:
                self.static_solid |= (xx >= b[0]) & (xx <= b[1]) & (yy >= b[2]) & (yy <= b[3])
        self.panels = {d["id"]: d["panel_xb"] for d in model["opening_reports"]}
        self.door_states = None

    def read_available(self):
        for file in self.files.values():
            file.refresh()

    def refresh(self, clock_s, read_files=True):
        if read_files:
            self.read_available()
        latest = {name: file.latest(clock_s) for name, file in self.files.items()}
        if any(frame is None for frame in latest.values()):
            return False
        common = min(frame[0] for frame in latest.values())
        frames = {name: file.latest(common) for name, file in self.files.items()}
        if any(frame is None for frame in frames.values()):
            return False
        if self.time_s is not None and common <= self.time_s + 1e-7:
            return True
        self.raw = {name: frame[1] for name, frame in frames.items()}
        if any(a.shape != (self.nx, self.ny) for a in self.raw.values()):
            raise ValueError("Slice shape differs from mesh.")
        self.time_s = common
        t = self.raw["temperature_C"]
        v = self.raw["visibility_m"]
        o2 = self.raw["o2_fraction"]
        valid = np.isfinite(t) & np.isfinite(v) & np.isfinite(o2) & (t > 0) & (v > 0) & (o2 > 0.001)
        valid &= ~self.static_solid
        states = self.door_states(common) if self.door_states else {}
        for id_, b in self.panels.items():
            if not states.get(id_, (False, None))[0]:
                valid &= ~(
                    (self.xx >= b[0]) & (self.xx <= b[1]) & (self.yy >= b[2]) & (self.yy <= b[3])
                )
        self.valid = valid
        # Solid-cell samples are undefined. For one-cell boundary/door bands only, estimate
        # from the worst valid neighbour; farther missing data stays NaN, never zero hazard.
        prepared = {}
        neighbour_count = (
            maximum_filter(valid.astype(np.uint8), size=3, mode="constant", cval=0) > 0
        )
        for name, array in self.raw.items():
            minimum = name in ["visibility_m", "o2_fraction"]
            masked = np.where(valid, array, np.inf if minimum else -np.inf)
            filtered = (
                minimum_filter(masked, size=3, mode="constant", cval=np.inf)
                if minimum
                else maximum_filter(masked, size=3, mode="constant", cval=-np.inf)
            )
            prepared[name] = np.where(valid, array, np.where(neighbour_count, filtered, np.nan))
        self.prepared = prepared
        return True

    def sample(self, points):
        points = np.asarray(points, dtype=float).reshape(-1, 2)
        if self.prepared is None:
            raise RuntimeError("No complete physical hazard frame is available.")
        ix = np.clip(((points[:, 0] - self.bounds[0]) / self.dx).astype(int), 0, self.nx - 1)
        iy = np.clip(((points[:, 1] - self.bounds[2]) / self.dy).astype(int), 0, self.ny - 1)
        result = {name: a[ix, iy] for name, a in self.prepared.items()}
        result["estimated"] = ~self.valid[ix, iy]
        result["field_time_s"] = self.time_s
        return result
