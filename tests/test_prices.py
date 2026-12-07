"""Checks of the electricity import prices, spec 03. Run: pytest tests/"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import kpis  # noqa: E402
import prep  # noqa: E402

BASELINE = [("ewz", "NNB"), ("AIL", "Std grid7"), ("SiL", "PRO 30"), ("SIE", "Top")]


def _t(local: str) -> int:
    """Model hour t (1-based) that starts at the given local time."""
    ts = pd.Timestamp(local, tz=prep.LOCAL_TZ).tz_convert("UTC")
    return int(prep.model_time_index().get_loc(ts)) + 1


@pytest.mark.parametrize("operator, name", BASELINE)
def test_price_length_and_axis(operator, name):
    c = prep.electricity_price(operator, name)
    assert list(c.index) == list(range(1, 8761))
    assert c.notna().all() and (c > 0).all()


def test_ewz_values_in_local_time():
    c = prep.electricity_price("ewz", "NNB")
    # HT: 9.30 + 6.62 + 0.55 + 1.30 + 2.30 = 20.07 Rp/kWh; NT: 12.37 Rp/kWh
    assert c[_t("2027-01-04 10:00")] == pytest.approx(0.2007)  # Monday
    assert c[_t("2027-01-09 10:00")] == pytest.approx(0.2007)  # Saturday is HT at ewz
    assert c[_t("2027-01-10 10:00")] == pytest.approx(0.1237)  # Sunday
    assert c[_t("2027-01-04 05:00")] == pytest.approx(0.1237)  # before 06:00
    assert c[_t("2027-01-04 21:00")] == pytest.approx(0.2007)  # last HT hour
    assert c[_t("2027-01-04 22:00")] == pytest.approx(0.1237)


@pytest.mark.parametrize("day", ["2027-01-13", "2027-07-14"])  # winter, summer (DST)
def test_ht_window_follows_local_time(day):
    d = prep.ht_indicator("ewz", "NNB")
    assert d[_t(f"{day} 06:00") - 1] == 1 and d[_t(f"{day} 05:00") - 1] == 0
    # 06:00 local = 05:00 UTC in winter, 04:00 UTC in summer
    utc_hour = prep.model_time_index()[_t(f"{day} 06:00") - 1].hour
    assert utc_hour == (5 if day.endswith("01-13") else 4)


def test_ht_hours_per_year():
    # 2027: 313 Mon-Sat, 261 Mon-Fri, 365 days. DST days have 16 HT hours as well.
    assert prep.ht_indicator("ewz", "NNB").sum() == 313 * 16
    assert prep.ht_indicator("AIL", "Std grid7").sum() == 365 * 16
    assert prep.ht_indicator("SiL", "PRO 30").sum() == 261 * 14
    assert prep.ht_indicator("SIE", "Top").sum() == 261 * 5
    assert prep.ht_indicator("AIL", "PMI Plus").sum() == 0


@pytest.mark.parametrize(
    "operator, E, P, expected",
    [("ewz", 59, 20, "NNA"), ("ewz", 123, 75, "NNB"),
     ("AIL", 80, 30, "PMI Plus"), ("AIL", 111, 66, "Std grid7"),
     ("SiL", 900, 399, "PRO 30"), ("SiL", 900, 400, "PRO 400"),
     ("SIE", 2029, 1383, "Top")],  # Direct is opt-in, never assigned
)
def test_assign_tariff(operator, E, P, expected):
    assert prep.assign_tariff(operator, E, P) == expected


def test_assign_tariff_outside_table():
    with pytest.raises(ValueError):
        prep.assign_tariff("AIL", 40, 20)


ELCOM = pd.read_csv(prep.RAW_TARIFFS / "elcom_2027_c4.csv").set_index("operator")


@pytest.mark.parametrize("operator, name", BASELINE)
def test_check_against_elcom(operator, name):
    """Spec 03 Eqs. alpha and check, C4: 500 MWh/a, 150 kW, tolerance 0.3 Rp/kWh."""
    k = prep.tariff(operator, name)
    e = ELCOM.loc[operator]
    E_C, P_C = 500.0, 150.0
    d = 12 * 1e2 * P_C / (1e3 * E_C)
    alpha = (e["energy_Rp_kWh"] - d * k["p_dem_en_CHF_kW_month"] - k["c_en_NT_Rp_kWh"]) / (
        k["c_en_HT_Rp_kWh"] - k["c_en_NT_Rp_kWh"])
    base = 12 * k["F_CHF_month"] * 1e2 / (E_C * 1e3)
    grid = (alpha * k["c_gr_HT_Rp_kWh"] + (1 - alpha) * k["c_gr_NT_Rp_kWh"]
            + k["c_sys_Rp_kWh"] + d * k["p_dem_gr_CHF_kW_month"] + base)
    assert grid == pytest.approx(e["gridusage_Rp_kWh"], abs=0.3)
    assert k["c_lev_Rp_kWh"] == pytest.approx(e["charge_Rp_kWh"])


def test_write_import_prices(tmp_path):
    path = tmp_path / "import_prices.csv"
    prep.write_import_prices(path, [("S1", "H1", "E_EL", "ewz", "NNB"),
                                    ("S1", "H2", "E_EL", "SIE", "Top")])
    head = pd.read_csv(path, header=None, nrows=5, index_col=0)
    assert list(head.index) == ["stage_id", "hub_id", "ec_id", "profile_key", "unit"]
    assert list(head.loc["profile_key"]) == ["price", "price"]
    assert list(head.loc["unit"]) == ["CHF/kWh", "CHF/kWh"]
    body = pd.read_csv(path, header=None, skiprows=5, index_col=0)
    assert list(body.index) == list(range(1, 8761))


def test_flat_price():
    c = prep.electricity_price("SiL", "PRO 30", structure="flat")
    assert np.allclose(c, 0.2783)


def test_demand_charge_ht_peak_only_at_ewz():
    P = pd.Series(10.0, index=range(1, 8761))
    P[_t("2027-03-07 12:00")] = 100.0  # Sunday: NT at ewz, counts at SiL
    assert kpis.demand_charge(P, "ewz", "NNB") == pytest.approx(12 * 13 * 10)
    assert kpis.demand_charge(P, "SiL", "PRO 30") == pytest.approx(
        (11 * 10 + 100) * (15.31 + 2.99))


def test_demand_charge_month_in_local_time():
    P = pd.Series(0.0, index=range(1, 8761))
    P[_t("2027-02-01 00:00")] = 50.0  # = 31 Jan 23:00 UTC, billed in February
    assert kpis.demand_charge(P, "SIE", "Top") == pytest.approx(50 * 11.78)


def test_electricity_cost_constant_load():
    P = pd.Series(100.0, index=range(1, 8761))
    cost = kpis.electricity_cost(P, "ewz", "NNB")
    c = prep.electricity_price("ewz", "NNB")
    assert cost["energy_CHF"] == pytest.approx(100 * c.sum())
    assert cost["demand_CHF"] == pytest.approx(12 * 13 * 100)
    assert cost["fixed_CHF"] == pytest.approx(12 * 7.60)
    assert cost["total_CHF"] == pytest.approx(sum(v for key, v in cost.items() if key != "total_CHF"))
