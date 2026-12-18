"""Constants and small helpers shared by the tests."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = (ROOT / "samples" / "golden_sample.py").read_text(encoding="utf-8")
GOLDEN_BROKEN = (ROOT / "samples" / "golden_sample_broken.py").read_text(encoding="utf-8")


def needs(module):
    return pytest.mark.skipif(importlib.util.find_spec(module) is None, reason=f"{module} not installed")
