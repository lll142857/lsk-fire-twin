"""Restore the study inputs from the two published F01 archives."""

import argparse
import hashlib
from pathlib import Path
import shutil
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent / "inputs"
REPORT = "56cb6e771c317e120e8006bf3b41247d6830bad1df8aafe7dd24a806028559f8"
FIELDS = "7151e853d73a906047c88827cf9ba58cbb8187029147ea95b5aa977ae05dbd87"


def unpack(path, checksum, entries):
    with path.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != checksum:
            raise SystemExit(f"Expected the public f01-data-v1 archive. Check {path.name}.")
    with ZipFile(path) as archive:
        for source, target in entries:
            dest = ROOT / target
            dest.parent.mkdir(exist_ok=True, parents=True)
            with archive.open(source) as src, dest.open("wb") as dst:
                shutil.copyfileobj(src, dst)
    print(f"Prepared {path.name} in {ROOT}")


def report_files():
    for run, folder in (("A", "02_A_Baseline"), ("D4", "03_D4_Guided")):
        for name in ("case.json", "layout.json"):
            yield f"07_Geometry/{run}/{name}", f"{run}/F01/{name}"
        yield f"{folder}/lsk250.fds", f"{run}/F01/lsk250.fds"
        for name in (
            "evacuations.json",
            "exit_switch_events.json",
            "fds_door_events.json",
            "motion_0p02s.npz",
            "summary.json",
            "trajectories.csv",
        ):
            yield f"{folder}/{name}", f"{run}/result/{name}"
    for name in ("settings.json", "lights.json", "network.npz", "prior.npz", "splits.json"):
        yield f"03_D4_Guided/{name}", f"D4/{name}"
    for name in (
        "door_events.json",
        "door_passages.json",
        "exchanges.json",
        "led_contacts.json",
        "lsk250.smv",
        "tail_forecast.json",
    ):
        yield f"03_D4_Guided/{name}", f"D4/result/{name}"
    yield "05_LED/led_frames.json", "D4/result/led_frames.json"
    for name in ("verification.json", "occupant_comparison_A_D4.csv"):
        yield f"01_Comparison/{name}", f"expected/{name}"
    yield "03_D4_Guided/coupling_audit.json", "expected/coupling_audit.json"


def field_files():
    for name in ("forecast.npz", "samples.npy"):
        yield f"A_forecast_cache/{name}", f"A/cache/{name}"
    yield "D3/lsk250.smv", "D3/result/lsk250.smv"
    for run in ("D3", "D4"):
        for mesh in range(1, 31):
            for field in range(1, 6):
                name = f"lsk250_{mesh}_{field}.sf"
                yield f"{run}/{name}", f"{run}/result/{name}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="DISC_5103_F01_Report_Data.zip")
    parser.add_argument("--fields", type=Path, help="DISC_5103_F01_FDS_Fields.zip")
    args = parser.parse_args()
    unpack(args.report, REPORT, report_files())
    if args.fields:
        unpack(args.fields, FIELDS, field_files())
