"""Checks of src/empa_colors.py. Run from the repository root:  pytest tests/"""

import re
import sys
from pathlib import Path

import matplotlib
import numpy as np
import pytest
from matplotlib.colors import to_hex

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import empa_colors as ec  # noqa: E402

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
ORDERED = [n for n in ec.CMAPS
           if not n.endswith("_r") and n not in ("empa_qual", "empa_paired")
           and not n.startswith("empa_div")]


def _lightness(cmap, n=64):
    return np.array([ec.cielab_L(to_hex(cmap(t))) for t in np.linspace(0, 1, n)])


@pytest.mark.parametrize("name", ORDERED)
def test_sequential_monotonic(name):
    d = np.diff(_lightness(ec.CMAPS[name]))
    assert (d <= 0.5).all() or (d >= -0.5).all()


@pytest.mark.parametrize("name", ["empa_div", "empa_div_cvd"])
def test_diverging_symmetric(name):
    L = _lightness(ec.CMAPS[name], 65)
    assert L[0] == pytest.approx(L[-1], abs=1.5)  # both ends equally dark
    assert L.argmax() in range(28, 37)  # lightest in the middle


def test_scenario_site_colors():
    for sc in ec.SCENARIO:
        Ls = [ec.cielab_L(ec.scenario_site_color(sc, s)) for s in ec.SITES]
        assert all(HEX.match(ec.scenario_site_color(sc, s)) for s in ec.SITES)
        assert Ls == sorted(Ls)  # Zurich darkest, Lugano lightest
    assert set(ec.SITE) == set(ec.SITE_MARKER) == set(ec.SITES)


def test_register():
    ec.register()
    ec.register()  # second call must not fail
    assert "empa_heat" in matplotlib.colormaps
    assert "empa_heat_r" in matplotlib.colormaps
