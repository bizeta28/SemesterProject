"""Checks of src/plotting.py. Run from the repository root:  pytest tests/"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import plotting  # noqa: E402
import prep  # noqa: E402


def test_plot_weather(tmp_path):
    plotting.plot_weather(out=tmp_path)
    names = sorted(p.name for p in tmp_path.glob("*.png"))
    v = prep.BASE_VARIANT
    assert names == sorted(
        f"weather_{k}_{v}.png" for k in ("air_temperature", "ghi", "mean_days")
    )
