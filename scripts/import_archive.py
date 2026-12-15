"""Extract only browser assets and F01 summaries from the original local package."""
import argparse
import csv
import json
import math
import shutil
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("archive", type=Path)
parser.add_argument("--baseline", type=Path, help="Path to the baseline results/complete folder")
args = parser.parse_args()
project = args.archive.resolve() / "project"
baseline = args.baseline
if baseline is None:
    matches = list(project.glob("*/results/complete/evacuations.json"))
    if len(matches) != 1:
        parser.error("Expected one baseline run. Specify its results/complete folder with --baseline.")
    baseline = matches[0].parent
data = Path(__file__).resolve().parents[1] / "data"
data.mkdir(exist_ok=True)
viewer = project / "LSK_F01_Twin"
# F01 sensor IDs are stable across archive languages. Keep the reviewed English
# labels, but load the measurements and physical coordinates from the archive.
sensor_path = data / "sensors.json"
labels = {n["id"]: n for n in json.loads(sensor_path.read_bytes())["nodes"]}
sensors = json.loads((viewer / "sensors.json").read_bytes())
nodes = sensors["nodes"]
if len(nodes) != len(labels) or {n["id"] for n in nodes} != labels.keys():
    raise ValueError("Sensor IDs differ from the F01 English catalog")
for node in nodes:
    entry = labels[node["id"]]
    if any(node[k] != entry[k] for k in ("type", "x", "y", "z")):
        raise ValueError(f"Location or type changed for {node['id']}. Review its label first.")
    for field in ("name", "kind"):
        node[field] = entry[field]
sensor_path.write_text(json.dumps(sensors, ensure_ascii=False, separators=(",", ":"),
                                  allow_nan=False), encoding="utf8")
for name in ("payload.dat", "soot.dat", "tower.dat", "fire_monitor.json",
             "shell3d.json", "tower_edges.json", "policy_map.json"):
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
        "A": extract(baseline),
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
