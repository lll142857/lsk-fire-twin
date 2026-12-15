from pathlib import Path
import sys, os, time, math, json, csv
from collections import Counter, defaultdict

SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parent / "inputs" / "D4"
sys.path.insert(0, str(SOURCE.parent / "A"))
if not (ROOT / "settings.json").is_file():
    raise SystemExit("Run simulation/prepare.py with the F01 report archive first.")
import run_pilot as sim
import numpy as np
import shapely as sh
from scipy.spatial import cKDTree
from shapely.geometry import shape
from scipy.ndimage import maximum_filter


def read(p):
    return json.loads(p.read_text("utf8"))


def save(p, data):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=1, default=lambda x: x.item()), "utf8"
    )
    tmp.replace(p)


cfg = read(ROOT / "settings.json")
case = read(ROOT / "F01/case.json")
layout = read(ROOT / "F01/layout.json")
case["fire_buffer"]["minimum_clearance_m"] = cfg["fire_buffer_m"] + cfg["body_radius_m"]
case["horizon_s"] = cfg["horizon_s"]
stairs = ["E1", "E2", "E3", "E4"]
goals = np.array([case["goals"][n] for n in stairs])
xyz = np.array([a["position"][:2] for a in layout["people"]])
walk = shape(layout["walking"])
geom = max(sh.get_parts(walk.buffer(-0.04, join_style=2)), key=lambda g: g.area)
prior = np.load(ROOT / "prior.npz")
D1 = ROOT.parent / "A"
DATA = D1 / "result"
