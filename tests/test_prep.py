"""Checks of src/prep.py. Run from the repository root:  pytest tests/"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pvlib
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import prep  # noqa: E402

VARIANTS = [prep.BASE_VARIANT, "2035_RCP85_1in10-warmsummer"]


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("station", prep.SITE_STATIONS.values())
def test_load_meteoswiss(station, variant):
    w = prep.load_meteoswiss(station, variant)
    assert list(w.index) == list(range(1, 8761))
    assert w["time_utc"].iloc[0] == pd.Timestamp("2035-01-01 00:00", tz="UTC")
    assert w["GHI_W_m2"].min() >= 0
    assert w["DHI_W_m2"].min() >= 0 and w["DNI_W_m2"].min() >= 0
    assert (w["DHI_W_m2"] <= w["GHI_W_m2"] + 1).all()  # diffuse is part of global
    assert -30 < w["T_amb_degC"].min() and w["T_amb_degC"].max() < 45
    # irradiance peaks around solar noon, ~11 UTC in Switzerland
    peak_hour = w.groupby(w["time_utc"].dt.hour)["GHI_W_m2"].mean().idxmax()
    assert peak_hour in (11, 12)


def test_write_solar_irradiation(tmp_path):
    path = tmp_path / "solar_irradiation.csv"
    ecs = {"SOL_ZH": "SMA", "SOL_LU": "LUG", "SOL_LA": "PUY"}
    prep.write_solar_irradiation(path, ecs, ["S1"])
    lines = path.read_text().splitlines()
    assert lines[0] == "stage_id,S1,S1,S1"
    assert lines[1] == "ec_id,SOL_ZH,SOL_LU,SOL_LA"
    assert lines[2] == "unit,kW/m^2,kW/m^2,kW/m^2"
    assert len(lines) == 3 + 8760
    assert lines[3].startswith("1,") and lines[-1].startswith("8760,")
    # kW/m^2 = W/m^2 / 1000
    values = pd.read_csv(path, skiprows=3, header=None, index_col=0)
    ghi = prep.load_meteoswiss("SMA")["GHI_W_m2"]
    assert values[1].sum() == pytest.approx(ghi.sum() / 1000, rel=1e-4)


def test_write_hp_source_temperature(tmp_path):
    path = tmp_path / "hp.csv"
    prep.write_hp_source_temperature(path, [("S1", "H_ZH", "X_ASHP", "SMA")])
    lines = path.read_text().splitlines()
    assert lines[:5] == [
        "stage_id,S1",
        "hub_id,H_ZH",
        "tech_id,X_ASHP",
        "profile_key,temp_heat_in",
        "unit,K",
    ]
    first = float(lines[5].split(",")[1])
    t0 = prep.load_meteoswiss("SMA")["T_amb_degC"].iloc[0]
    assert first == pytest.approx(t0 + 273.15)


def test_station_location():
    lat, lon, alt = prep.station_location("SMA")
    assert (lat, lon, alt) == pytest.approx((47.378, 8.566, 556), abs=1e-3)


@pytest.mark.parametrize("station", prep.SITE_STATIONS.values())
def test_dni_is_direct_normal(station):
    """GHI = DHI + DNI cos(Z) must close with the mid-hour sun position."""
    w = prep.load_meteoswiss(station)
    sun = prep.solar_position(station)
    day = w["GHI_W_m2"] > 200
    closure = (
        w["DHI_W_m2"] + w["DNI_W_m2"] * np.cos(np.radians(sun["zenith_deg"]))
    )[day] / w["GHI_W_m2"][day]
    assert closure.median() == pytest.approx(1.0, abs=0.02)


@pytest.mark.parametrize("station", prep.SITE_STATIONS.values())
def test_facade_irradiance(station):
    w = prep.load_meteoswiss(station)
    sun = prep.solar_position(station)
    f = prep.facade_irradiance(station)
    assert list(f.columns) == ["I_N_W_m2", "I_E_W_m2", "I_S_W_m2", "I_W_W_m2"]
    assert list(f.index) == list(range(1, 8761))
    assert (f >= 0).all().all()
    # no sun, no light
    dark = w["GHI_W_m2"] == 0
    assert (f[dark] == 0).all().all()
    # eq:costheta and eq:Ivert equal pvlib's isotropic model while the sun is up
    up = sun["zenith_deg"] < 90
    for k, gamma_k in prep.FACADE_AZIMUTH_DEG.items():
        ref = pvlib.irradiance.get_total_irradiance(
            90, gamma_k, sun["zenith_deg"], sun["azimuth_deg"],
            w["DNI_W_m2"], w["GHI_W_m2"], w["DHI_W_m2"],
            albedo=prep.GROUND_ALBEDO, model="isotropic",
        )["poa_global"]
        np.testing.assert_allclose(f.loc[up, f"I_{k}_W_m2"], ref[up], atol=1e-9)
    # annual totals: south > east/west > north, all below the horizontal GHI
    year = f.sum() / 1000
    assert year["I_S_W_m2"] > max(year["I_E_W_m2"], year["I_W_W_m2"]) > year["I_N_W_m2"]
    assert year.max() < w["GHI_W_m2"].sum() / 1000


def test_facade_irradiance_zurich_values():
    """Annual totals [kWh/m^2] for SMA, base variant (1 Dec 2026 run)."""
    year = prep.facade_irradiance("SMA").sum() / 1000
    assert year["I_S_W_m2"] == pytest.approx(763, abs=1)
    assert year["I_N_W_m2"] == pytest.approx(432, abs=1)
