"""Optionally load a local dependency directory specified by the operator."""

import os
import sys
from pathlib import Path

candidate = os.environ.get("EVAC_SIM_DEPS")
if candidate and Path(candidate).is_dir():
    sys.path.insert(0, candidate)
