"""Compare the regenerated reports with the f01-data-v1 reference outputs."""

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent / "inputs"


def load(path):
    if not path.is_file():
        raise SystemExit(f"Missing {path}. Run prepare.py, D4/verify.py and D4/evaluate.py first.")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix == ".csv":
            return list(csv.reader(stream))
        return json.load(stream)


def main():
    for name in ("coupling_audit.json", "verification.json", "occupant_comparison_A_D4.csv"):
        expected = load(ROOT / "expected" / name)
        actual = load(ROOT / "D4" / "result" / name)
        if actual != expected:
            raise SystemExit(
                f"{name} differs from the archived results. Compare the two files in inputs/."
            )
        print(f"Matched {name}")


if __name__ == "__main__":
    main()
