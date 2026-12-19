"""Test package. Puts ./src on sys.path so python -m unittest works without installing."""

import logging
import sys
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "src"),
)

logging.disable(logging.CRITICAL)