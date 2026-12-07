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


def _hour(ts: str) -> int:
    """Fake value of a data hour = 0-based hour of its own year."""
    t = pd.Timestamp(ts, tz="UTC")
    return int((t - pd.Timestamp(f"{t.year}-01-01", tz="UTC")) / pd.Timedelta(hours=1))


@pytest.mark.parametrize("source", ["last12", "2025", "2024"])
def test_mapping_same_weekday_and_month_source(source):
    """Eq. sigma: same weekday and hour, at most 3 days away, source year by month."""
    model = prep.model_time_index()
    data = prep.grid_co2_source_times(source)
    assert (model.dayofweek == data.dayofweek).all()
    assert (model.hour == data.hour).all()
    want = np.array([prep.GRID_CO2_SOURCES[source][m] for m in model.month])
    same = pd.to_datetime({"year": want, "month": model.month, "day": model.day,
                           "hour": model.hour}, utc=True)
    shift_d = (pd.Series(data) - same).dt.days
    assert shift_d.abs().max() <= 6  # <= 3 except at the year edges
    assert (shift_d.abs() <= 3).mean() > 0.98  # 2024: first 6 days +4
    assert (data.year == want).all()


def test_last12_examples():
    data = prep.grid_co2_source_times("last12")
    assert data[0] == pd.Timestamp("2026-01-02 00:00", tz="UTC")  # Fri 1 Jan 2027 <- Fri 2 Jan 2026
    dec = prep.model_time_index().get_loc(pd.Timestamp("2027-12-01", tz="UTC"))
    assert data[dec] == pd.Timestamp("2025-12-03 00:00", tz="UTC")  # Wed <- Wed
    assert data[-1] == pd.Timestamp("2025-12-26 23:00", tz="UTC")  # Fri 31 Dec <- Fri 26 Dec


def _fake_all(raw):
    for y, until in ((2024, None), (2025, None), (2026, "2026-12-07")):
        _fake(raw, year=y, until=until)


def test_import_co2_units_and_mapping(raw):
    _fake_all(raw)
    e = prep.import_co2()
    assert list(e.index) == list(range(1, 8761))
    assert e[1] == pytest.approx(1e-3 * _hour("2026-01-02"))  # g -> kg
    e25 = prep.import_co2("2025")
    assert e25[1] == pytest.approx(1e-3 * _hour("2025-01-03"))
    flat = prep.import_co2(structure="flat")
    assert flat.nunique() == 1 and flat[1] == pytest.approx(e.mean(), rel=1e-6)


def test_missing_year_named(raw):
    _fake(raw, year=2025)  # 2026 missing
    with pytest.raises(FileNotFoundError, match="--years 2026"):
        prep.import_co2()


def test_short_gap_interpolated_long_gap_fails(raw):
    _fake(raw, drop=(100, 101, 102))
    g = prep.load_grid_co2(2025)
    assert g.g_co2_kWh.iloc[101] == pytest.approx(101.0)
    assert g.is_estimated.iloc[101]  # filled hours count as estimated
    _fake(raw, drop=(100, 101, 102, 103))
    with pytest.raises(ValueError, match="gap of 4 h"):
        prep.load_grid_co2(2025)


def test_incomplete_year(raw):
    _fake(raw, year=2026, until="2026-12-07")
    assert len(prep.load_grid_co2(2026, complete=False)) == 8760 - 25 * 24
    with pytest.raises(ValueError):
        prep.load_grid_co2(2026)  # 600 h at the end missing


def test_missing_file_message(raw):
    with pytest.raises(FileNotFoundError, match="fetch_grid_co2.py --years 2024"):
        prep.load_grid_co2(2024)


def test_write_import_co2(raw, tmp_path):
    _fake_all(raw)
    path = tmp_path / "out" / "import_co2.csv"
    prep.write_import_co2(path, [("S1", "H1", "E_EL"), ("S1", "H2", "E_EL")])
    lines = path.read_text().splitlines()
    assert lines[0] == "stage_id,S1,S1"
    assert lines[3] == "profile_key,co2,co2"
    assert lines[4] == "unit,kg/kWh,kg/kWh"
    v = f"{1e-3 * _hour('2026-01-02'):g}"
    assert lines[5] == f"1,{v},{v}"
    assert len(lines) == 5 + 8760


def test_kpis(raw):
    _fake_all(raw)
    e = prep.import_co2("2025")
    P = pd.Series(np.zeros(8760), index=e.index)
    P.iloc[0] = 10.0  # 10 kWh in hour 1
    k = kpis.import_emissions(P, e)
    assert k["M_imp_kg"] == pytest.approx(0.48)
    assert k["e_bar_kg_kWh"] == pytest.approx(0.048)
    assert kpis.avoided_emissions(P, e) == pytest.approx(0.48)
