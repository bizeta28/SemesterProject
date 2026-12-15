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
    assert w["time_utc"].iloc[0] == pd.Timestamp(f"{prep.MODEL_YEAR}-01-01 00:00", tz="UTC")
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


# --------------------------------------------------------------------------- #
# Building heat demand (spec 01)                                               #
# --------------------------------------------------------------------------- #
def test_gwr_geometry_s1():
    g = prep.gwr_geometry("S1")
    assert g["A_fp_m2"] == 469.0 and g["n_fl"] == 5
    assert g["h_m"] == pytest.approx(3.0, abs=0.05)


def test_gwr_geometry_s3_rounds_storeys_half_up():
    assert prep.gwr_geometry("S3")["n_fl"] == 7  # median 6.5


def test_cesarp_setback():
    assert prep.cesarp_setback("office") == 3.0
    assert prep.cesarp_setback("hospital") == 2.7
    assert prep.cesarp_setback("lab") == 3.0  # lab uses the office profile


def test_cea_envelope_matches_window_to_pongelli_U():
    e = prep.cea_envelope("1971-1980")  # Pongelli U_win 1.8
    assert e["window_type"] == "WINDOW_AS3" and e["g"] == 0.75
    assert e["f_win"] == 0.25 and e["n50"] == 3.0


def test_cea_schedule_utc_shift():
    s = prep.cea_schedule_utc("office")
    t = prep.model_time_index()
    # Mon 4 Jan 2027, 07:00 CET = 06:00 UTC: first occupied hour (0.2 x monthly multiplier 0.8)
    i = t.get_loc(pd.Timestamp("2027-01-04 06:00", tz="UTC"))
    assert s["occ"].iloc[i - 1] == 0.0 and s["occ"].iloc[i] == pytest.approx(0.2 * 0.8)
    assert s["chi_H"].iloc[i] == 1.0
    # Mon 5 Jul 2027, 07:00 CEST = 05:00 UTC
    j = t.get_loc(pd.Timestamp("2027-07-05 05:00", tz="UTC"))
    assert s["occ"].iloc[j] == pytest.approx(0.2 * 0.8) and s["occ"].iloc[j - 1] == 0.0
    # Sat 2 Jan 2027: office unoccupied, heating OFF -> setback (chi = 0)
    k = t.get_loc(pd.Timestamp("2027-01-02 10:00", tz="UTC"))
    assert s["occ"].iloc[k] == 0.0 and s["chi_H"].iloc[k] == 0.0


@pytest.fixture(scope="module")
def s1_zurich():
    return prep.simulate_heat_demand("S1", "SMA")


def test_simulation_limits_respected(s1_zurich):
    prof, s = s1_zurich
    assert len(prof) == 8760 and (prof[["Q_H_kW", "Q_C_kW", "Q_DHW_kW"]] >= 0).all().all()
    assert prof["Q_H_kW"].max() <= s["Q_H_max_kW"] + 1e-9
    assert prof["Q_C_kW"].max() <= s["Q_C_max_kW"] + 1e-9
    # heating and cooling never in the same hour
    assert ((prof["Q_H_kW"] > 0) & (prof["Q_C_kW"] > 0)).sum() == 0


def test_ideal_controller_keeps_band():
    prof, _ = prep.simulate_heat_demand("S1", "SMA", power_limits=False)
    T_end = prof["T_in_degC"].shift(-1).iloc[:-1]
    assert (T_end >= prof["theta_H_degC"].iloc[:-1] - 1e-6).all()
    assert (T_end <= prof["theta_C_degC"].iloc[:-1] + 1e-6).all()


def test_dhw_annual_volume(s1_zurich):
    prof, s = s1_zurich
    use = s["use"]["office"]
    persons = s["A_E_m2"] / use["a_p"]
    # 2027 has 261 weekdays. The hours cut off by the UTC shift (local 00:00 on
    # 1 Jan 2027 and 1 Jan 2028) have no hot-water draw in the office schedule.
    # x 0.8: CEA monthly multiplier (Eq. mu_occ)
    expected = prep.RHO_C_WATER * use["v_dhw"] * persons * 50.0 * 261 * 0.8  # Eqs. VDHW, QDHW
    assert prof["Q_DHW_kW"].sum() == pytest.approx(expected, rel=1e-9)


# 5R1C (spec 01, Section 5) ----------------------------------------------------
@pytest.fixture(scope="module")
def s1_zurich_5r1c():
    return prep.simulate_heat_demand("S1", "SMA", model="5R1C")


def test_default_model_is_1r1c(s1_zurich):
    assert prep.HEAT_MODEL == "1R1C" and s1_zurich[1]["model"] == "1R1C"


def test_rc5_opaque_series_gives_H_op(s1_zurich_5r1c):
    """Eq. Hem: H_em in series with H_mc equals the opaque transmission H_op."""
    r = s1_zurich_5r1c[1]
    assert 1.0 / (1.0 / r["H_em_kW_K"] + 1.0 / r["H_mc_kW_K"]) == pytest.approx(r["H_op_kW_K"])
    assert r["H_w_kW_K"] + r["H_op_kW_K"] == pytest.approx(r["H_T_kW_K"])


def test_rc5_steady_state(s1_zurich_5r1c):
    """Constant weather and air-node power P: the network settles at
    theta_a - T_e = P / (H_ea + series(H_ac, H_w + H_op)), the textbook steady state."""
    r = s1_zurich_5r1c[1]
    H_ea, P, T_e = 0.5, 20.0, -5.0  # [kW/K], [kW], [degC]
    th_m = T_e
    for _ in range(20000):
        th_m, th_c, th_a = prep.rc5_hour(th_m, P, T_e, H_ea, 0.0, 0.0, 0.0, r, r["C_kWh_K"])
    K = H_ea + 1.0 / (1.0 / r["H_ac_kW_K"] + 1.0 / (r["H_w_kW_K"] + r["H_op_kW_K"]))
    assert th_a - T_e == pytest.approx(P / K, rel=1e-9)


def test_rc5_energy_balance_every_hour(s1_zurich_5r1c):
    """Heat into the nodes minus losses = heat stored in the mass, hour by hour."""
    prof, s = s1_zurich_5r1c
    T_e = prep.load_meteoswiss("SMA")["T_amb_degC"].to_numpy()
    H_V = prof["UA_kW_K"].to_numpy() - s["H_T_kW_K"]
    th_m = prof["theta_m_degC"].to_numpy()
    th_m_prev = np.r_[s["warmup_T_start_degC"], th_m[:-1]]
    loss = (H_V * (prof["T_in_degC"].to_numpy() - T_e)
            + s["H_w_kW_K"] * (prof["theta_c_degC"].to_numpy() - T_e)
            + s["H_em_kW_K"] * (0.5 * (th_m + th_m_prev) - T_e))
    inflow = prof["Q_H_kW"] - prof["Q_C_kW"] + prof["Q_gain_net_kW"]
    np.testing.assert_allclose(inflow - loss, s["C_kWh_K"] * (th_m - th_m_prev) / prep.DT_H, atol=1e-8)


def test_rc5_limits_and_ideal_band(s1_zurich_5r1c):
    prof, s = s1_zurich_5r1c
    assert prof["Q_H_kW"].max() <= s["Q_H_max_kW"] + 1e-9
    assert prof["Q_C_kW"].max() <= s["Q_C_max_kW"] + 1e-9
    assert ((prof["Q_H_kW"] > 0) & (prof["Q_C_kW"] > 0)).sum() == 0
    ideal, _ = prep.simulate_heat_demand("S1", "SMA", power_limits=False, model="5R1C")
    assert (ideal["T_in_degC"] >= ideal["theta_H_degC"] - 1e-6).all()
    assert (ideal["T_in_degC"] <= ideal["theta_C_degC"] + 1e-6).all()


def test_unknown_model():
    with pytest.raises(ValueError):
        prep.simulate_heat_demand("S1", "SMA", model="2R2C")


# Non-IT electricity (spec 02) ------------------------------------------------
@pytest.mark.parametrize("scenario", ["S1", "S2", "S3"])
def test_electricity_equals_appliance_and_lighting_gains(scenario):
    """Spec 02, Eq. consistency: P_el equals the appliance + lighting part of
    Q_int in the heat model, hour by hour (no people, no solar)."""
    el, s = prep.electricity_demand(scenario)
    heat, h = prep.simulate_heat_demand(scenario, "SMA")
    people = 1e-3 * h["A_E_m2"] * sum(
        w * h["use"][u]["q_p"] * prep.cea_schedule_utc(u)["occ"].to_numpy()
        for u, w in h["use_shares"].items()
    )
    np.testing.assert_allclose(heat["Q_int_kW"].to_numpy() - people, el["P_el_kW"].to_numpy(), rtol=1e-12)
    assert (el["P_el_kW"] > 0).all() and len(el) == 8760


def test_electricity_office_peak_and_base():
    """S1 office: peak = A_E (q_app + q_li) x the scaled schedule peak, base = 0.1 x peak power."""
    el, s = prep.electricity_demand("S1")
    use = prep.cea_use("office")
    sched = prep.cea_schedule_utc("office")
    A_E = s["A_E_m2"]
    peak = 1e-3 * A_E * (use["q_app"] * sched["app"].max() + use["q_li"] * sched["li"].max())
    assert el["P_el_kW"].max() == pytest.approx(peak, rel=1e-12)
    # night and weekend base load of the CEA office schedule: 0.1 (not scaled by the multiplier)
    assert el["P_el_kW"].min() == pytest.approx(1e-3 * A_E * (use["q_app"] + use["q_li"]) * 0.1, rel=1e-12)
def test_monthly_multiplier_as_cea():
    """Spec Eqs. mu_occ, mu_el: occ and hw scaled whole, app/li above base load."""
    mu = prep.cea_monthly_multiplier("office")
    assert mu.shape == (12,) and np.allclose(mu, 0.8)
    s = prep.cea_schedule_utc("office")
    assert s["occ"].max() == pytest.approx(0.8 * 1.0)  # CEA office occupancy peak = 1
    assert s["app"].min() == pytest.approx(0.1)  # night base load unchanged
    assert s[["chi_H", "chi_C"]].isin([0.0, 1.0]).all().all()  # modes not scaled


# --- spec 05: hourly COP of the air-source heat pump --------------------------
def test_en14825_average_bins():
    assert prep.EN14825_AVERAGE_BINS.sum() == 4910
    assert prep.EN14825_AVERAGE_BINS.index[0] == -10 and prep.EN14825_AVERAGE_BINS.index[-1] == 15


def test_heating_curve_end_points():
    T = prep.heating_curve([-20.0, -8.8, 6.0, 20.0, 30.0], T_design_C=-8.8)
    assert np.allclose(T, [55.0, 55.0, 20.0 + 35.0 * 14.0 / 28.8, 20.0, 20.0])


def test_lift_clamped_to_fitted_range():
    dT = prep.hp_lift([-8.8, 16.0, 25.0], T_design_C=-8.8)
    assert dT[0] == pytest.approx(63.8)
    assert dT[1] == prep.DT_MIN_K and dT[2] == prep.DT_MIN_K


def test_scop_shape_matches_authors():
    # Colder bins reproduce scop_climate_gap_summary.json of the deposit (3.1637 / 4.2494);
    # here the Average-zone values of spec 05.
    assert prep.scop_shape(55.0) == pytest.approx(3.4124, abs=1e-4)
    assert prep.scop_shape(35.0) == pytest.approx(4.7389, abs=1e-4)


def test_alpha_reproduces_target_scop():
    # alpha * COP_pop over the bins gives f_field * SCOP_target (floor inactive)
    for T_sup in (55.0, 35.0):
        a = prep.cop_alpha(T_sup, "median", f_field=1.0)
        assert a * prep.scop_shape(T_sup) == pytest.approx(prep.SCOP_TARGET[T_sup]["median"])
    assert prep.cop_alpha() == pytest.approx(0.8 * 3.41 / 3.4124, abs=1e-4)


def test_hp_air_cop_zurich():
    cop = prep.hp_air_cop("SMA")
    assert list(cop.index) == list(range(1, 8761))
    assert cop.min() == pytest.approx(1.45, abs=0.01)  # at T_design = -8.8 degC
    assert cop.max() == pytest.approx(6.64, abs=0.01)  # at the lift clamp
    assert cop.min() > 1.0  # floor never active in the base case


def test_write_hp_cop(tmp_path):
    path = tmp_path / "hp_cop.csv"
    hps = [("S1", "HP_AIR_ZH", "MT", "SMA"), ("S1", "HP_AIR_LU", "MT", "LUG")]
    prep.write_hp_cop(path, hps)
    lines = path.read_text().splitlines()
    assert lines[1] == "tech_id,HP_AIR_ZH,HP_AIR_LU"
    assert lines[2] == "ec_id,MT,MT"
    assert lines[3] == "unit,kW/kW,kW/kW"
    assert len(lines) == 4 + 8760


# --- chiller EER (spec 06) ---------------------------------------------------
def test_chiller_shape_table():
    assert prep.chiller_shape(35.0) == pytest.approx(1.0)
    # spec Table shape
    for T, s in [(10, 1.884), (20, 1.528), (30, 1.158), (46.1, 0.726)]:
        assert prep.chiller_shape(T) == pytest.approx(s, abs=1e-3)
    # held constant outside [10, 46.1] degC
    assert prep.chiller_shape(-5.0) == prep.chiller_shape(10.0)
    assert prep.chiller_shape(50.0) == prep.chiller_shape(46.1)
    # spread brackets the median
    for T in prep.CHILLER_SHAPE_T_C:
        assert prep.chiller_shape(T, "P25") <= prep.chiller_shape(T) <= prep.chiller_shape(T, "P75")


def test_chiller_shape_fiorentini():
    # Eq. 13 normalised at 35 degC: (35 + 10 - 7) / (T + 10 - 7)
    assert prep.chiller_shape(35.0, "fiorentini") == pytest.approx(1.0)
    assert prep.chiller_shape(20.0, "fiorentini") == pytest.approx(38 / 23)


def test_chiller_eer_zurich():
    eer = prep.chiller_eer("SMA")
    assert list(eer.index) == list(range(1, 8761))
    assert eer.max() == pytest.approx(0.8 * 3.04 * 1.8839, abs=1e-3)  # T_amb <= 10 degC
    assert eer.min() > 0.8 * 3.04  # max T_amb 34.1 degC < 35 degC


def test_write_chiller_eer(tmp_path):
    path = tmp_path / "chiller_eer.csv"
    chs = [("S1", "CH_ZH", "COOL_LT", "SMA"), ("S1", "CH_LU", "COOL_LT", "LUG")]
    prep.write_chiller_eer(path, chs)
    lines = path.read_text().splitlines()
    assert lines[0] == "stage_id,S1,S1"
    assert lines[1] == "tech_id,CH_ZH,CH_LU"
    assert lines[3] == "unit,kW/kW,kW/kW"
    assert len(lines) == 4 + 8760
