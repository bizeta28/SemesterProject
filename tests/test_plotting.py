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
    names = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.png"))
    v = prep.BASE_VARIANT
    expected = [f"01_inputs/weather/{v}/{k}.png" for k in ("air_temperature", "ghi", "mean_days")]
    expected += ["00_style/palette_colormaps.png", "00_style/palette_semantic.png"]
    assert names == sorted(expected)
    assert (tmp_path / "03_report").is_dir()


def test_figure_dir_clear(tmp_path):
    d = plotting.figure_dir(tmp_path, "02_results", "case", "S1")
    (d / "old.png").write_bytes(b"")
    (d / "notes.txt").write_text("keep")
    plotting.figure_dir(tmp_path, "02_results", "case", "S1", clear=True)
    assert not (d / "old.png").exists() and (d / "notes.txt").exists()


def test_unknown_encoding(monkeypatch):
    import matplotlib.pyplot as plt

    monkeypatch.setattr(plotting, "SITE_ENCODING", "markers")
    fig, ax = plt.subplots()
    with pytest.raises(ValueError):
        plotting._plot_site_line(ax, [0, 1], [0, 1], "Zurich", "#000000")
    plt.close(fig)
