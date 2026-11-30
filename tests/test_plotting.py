"""Checks of src/plotting.py. Run from the repository root:  pytest tests/"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import plotting  # noqa: E402
import prep  # noqa: E402


@pytest.mark.parametrize("encoding", ["extremes", "labels"])
def test_plot_all(tmp_path, monkeypatch, encoding):
    monkeypatch.setattr(plotting, "SITE_ENCODING", encoding)
    plotting.main(out=tmp_path)
    names = sorted(p.name for p in tmp_path.glob("*.png"))
    v = prep.BASE_VARIANT
    expected = [f"weather_{k}_{v}.png" for k in ("air_temperature", "ghi", "mean_days")]
    expected += ["palette_colormaps.png", "palette_semantic.png"]
    assert names == sorted(expected)


def test_unknown_encoding(monkeypatch):
    import matplotlib.pyplot as plt

    monkeypatch.setattr(plotting, "SITE_ENCODING", "markers")
    fig, ax = plt.subplots()
    with pytest.raises(ValueError):
        plotting._plot_site_line(ax, [0, 1], [0, 1], "Zurich", "#000000")
    plt.close(fig)
