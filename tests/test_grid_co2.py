"""Checks of the grid carbon intensity of imports, spec 04. Run: pytest tests/

Uses synthetic files in place of the Electricity Maps data (git-ignored).
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import kpis  # noqa: E402
import prep  # noqa: E402


def _fake(dir_: Path, year: int = 2025, drop=(), until=None) -> pd.DataFrame:
    """Synthetic EM file: value = 0-based hour of the year [g/kWh]."""
    t = pd.date_range(f"{year}-01-01", f"{year + 1}-01-01", freq="h", tz="UTC", inclusive="left")
    if until is not None:
        t = t[t < pd.Timestamp(until, tz="UTC")]
    df = pd.DataFrame({"datetime_utc": t, "g_co2_kWh": np.arange(len(t), dtype=float),
                       "is_estimated": np.arange(len(t)) % 10 == 0, "estimation_method": ""})
    df = df.drop(index=list(drop))
    dir_.mkdir(parents=True, exist_ok=True)
    df.to_csv(dir_ / f"em_CH_{year}_direct_flowtraced.csv", index=False,
              date_format="%Y-%m-%dT%H:%MZ")
    return df


@pytest.fixture
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(prep, "RAW_GRID_CO2", tmp_path)
    return tmp_path


def test_shift_aligns_weekdays():
    """Eq. sigma: model hour t and data hour sigma(t) fall on the same weekday."""
    sigma = prep.grid_co2_shift(2025)
    model = prep.model_time_index()
    data = pd.date_range("2025-01-01", periods=8760, freq="h", tz="UTC")[sigma]
    assert sigma[0] == 48  # 1 Jan 2027 (Fri) <- 3 Jan 2025 (Fri)
    same = (model.dayofweek == data.dayofweek) & (model.hour == data.hour)
    assert same[:-48].all()  # only the last 48 h (wrap) differ
    assert sorted(sigma) == list(range(8760))  # every data hour used once


def test_leap_year_shift():
    """2024 (leap, starts Monday): shift 96 h, wraps at 8784."""
    sigma = prep.grid_co2_shift(2024)
    assert sigma[0] == 96 and sigma.max() == 8783 and sigma[-1] == 71
    model = prep.model_time_index()
    data = pd.date_range("2024-01-01", periods=8784, freq="h", tz="UTC")[sigma]
    assert (model.dayofweek == data.dayofweek)[: 8784 - 96].all()


def test_import_co2_units_and_mapping(raw):
    _fake(raw)
    e = prep.import_co2()
    assert list(e.index) == list(range(1, 8761))
    assert e[1] == pytest.approx(48e-3)  # g -> kg, shifted 48 h
    assert e[8760] == pytest.approx(47e-3)  # wrapped
    flat = prep.import_co2(structure="flat")
    assert flat.nunique() == 1 and flat[1] == pytest.approx(e.mean(), rel=1e-6)


def test_short_gap_interpolated_long_gap_fails(raw):
    _fake(raw, drop=(100, 101, 102))
    g = prep.load_grid_co2()
    assert g.g_co2_kWh.iloc[101] == pytest.approx(101.0)
    assert g.is_estimated.iloc[101]  # filled hours count as estimated
    _fake(raw, drop=(100, 101, 102, 103))
    with pytest.raises(ValueError, match="gap of 4 h"):
        prep.load_grid_co2()


def test_incomplete_year(raw):
    _fake(raw, year=2026, until="2026-12-07")
    assert len(prep.load_grid_co2(2026, complete=False)) == 8760 - 25 * 24
    with pytest.raises(ValueError):
        prep.load_grid_co2(2026)  # 600 h at the end missing


def test_missing_file_message(raw):
    with pytest.raises(FileNotFoundError, match="fetch_grid_co2.py --years 2024"):
        prep.load_grid_co2(2024)


def test_write_import_co2(raw, tmp_path):
    _fake(raw)
    path = tmp_path / "out" / "import_co2.csv"
    prep.write_import_co2(path, [("S1", "H1", "E_EL"), ("S1", "H2", "E_EL")])
    lines = path.read_text().splitlines()
    assert lines[0] == "stage_id,S1,S1"
    assert lines[3] == "profile_key,co2,co2"
    assert lines[4] == "unit,kg/kWh,kg/kWh"
    assert lines[5] == "1,0.048,0.048"
    assert len(lines) == 5 + 8760


def test_kpis(raw):
    _fake(raw)
    e = prep.import_co2()
    P = pd.Series(np.zeros(8760), index=e.index)
    P.iloc[0] = 10.0  # 10 kWh in hour 1
    k = kpis.import_emissions(P, e)
    assert k["M_imp_kg"] == pytest.approx(0.48)
    assert k["e_bar_kg_kWh"] == pytest.approx(0.048)
    assert kpis.avoided_emissions(P, e) == pytest.approx(0.48)
