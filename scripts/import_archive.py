"""Extract only browser assets and F01 summaries from the original local package."""
import csv
import json
import math
import shutil
import sys
from pathlib import Path

project = Path(sys.argv[1]).resolve() / "project"
data = Path(__file__).resolve().parents[1] / "data"
data.mkdir(exist_ok=True)
viewer = project / "LSK_F01_Twin"
for name in ("payload.dat", "soot.dat", "tower.dat", "fire_monitor.json",
             "shell3d.json", "tower_edges.json", "sensors.json", "policy_map.json"):
    shutil.copyfile(viewer / name, data / name)

def read(path):
    return json.loads(path.read_bytes())

def extract(folder):
    events = read(folder / "evacuations.json")
    times = sorted(e["time_s"] for e in events)
    if len(times) != 1000 or len({e["person_id"] for e in events}) != 1000:
        raise ValueError(f"Unexpected arrival records in {folder}")
    with (folder / "lsk250_hrr.csv").open() as f:
        rows = csv.reader(f)
        next(rows)
        assert next(rows)[:2] == ["Time", "HRR"]
        hrr = [[float(t), float(power)] for t, power, *_ in rows]
    return {"hrr": hrr, "arrivals": times, "fdsEnd": read(folder / "summary.json")["fds_end_s"]}

case = read(project / "F01_D4_coupled/F01/case.json")
library = {
    "runs": {
        "A": extract(project / "LSK_F01_移火完整交付/results/complete"),
        "D3": extract(project / "F01_D3_coupled/result"),
        "D4": extract(project / "F01_D4_coupled/result")
    },
    "meshCount": len(case["meshes"]),
    "cells": sum(math.prod(m["ijk"]) for m in case["meshes"]),
    "triangles": read(viewer / "tower.json")["triangles"]
}
(data / "library.json").write_text(json.dumps(library, indent=1, allow_nan=False), encoding="utf8")
print(library["meshCount"], library["cells"], "cells")
for key, run in library["runs"].items():
    print(key, run["arrivals"][-1], len(run["hrr"]), max(v for _, v in run["hrr"]))
