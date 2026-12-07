"""KPIs computed from a results folder cases/<case>/results/<timestamp>/.

One function per KPI, each citing its definition (docs/formulation/model/kpis.md or
the spec named in the docstring). Functions never re-run or modify the model.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prep  # noqa: E402


def demand_charge(P_imp_kW: pd.Series, operator: str, tariff: str) -> float:
    """Annual demand charge C^dem_h [CHF/a], spec 03 Eq. dem.

    ``P_imp_kW``: hourly grid import of one hub, index t = 1..8760 (UTC).
    Months and the HT window in local time. p^dem = grid + energy part.
    Not modelled (spec 03): minimum billed power (SiL PRO n, SIE Top 30 kW);
    hourly means understate the 15-min peak that is billed.
    """
    k = prep.tariff(operator, tariff)
    p_dem = k["p_dem_gr_CHF_kW_month"] + k["p_dem_en_CHF_kW_month"]
    if p_dem == 0:
        return 0.0
    P = pd.Series(np.asarray(P_imp_kW, dtype=float), index=prep.model_time_index())
    if k["dem_hours"] == "HT":
        P = P[prep.ht_indicator(operator, tariff) == 1]
    month = P.index.tz_convert(prep.LOCAL_TZ).month
    return float(p_dem * P.groupby(month).max().sum())


def electricity_cost(
    P_imp_kW: pd.Series, operator: str, tariff: str, structure: str = "tou"
) -> dict:
    """Annual electricity cost C^el_h [CHF/a], spec 03 Eq. Cel.

    Energy term with the hourly price of Eq. price, plus demand charge and
    12 months of fixed fees F_k.
    """
    c = prep.electricity_price(operator, tariff, structure).to_numpy()
    energy = float((c * np.asarray(P_imp_kW, dtype=float) * prep.DT_H).sum())
    demand = demand_charge(P_imp_kW, operator, tariff)
    fixed = 12 * float(prep.tariff(operator, tariff)["F_CHF_month"])
    return {"energy_CHF": energy, "demand_CHF": demand, "fixed_CHF": fixed,
            "total_CHF": energy + demand + fixed}


def import_emissions(P_imp_kW: pd.Series, e_imp: pd.Series | None = None) -> dict:
    """Import CO2 M^imp_h [kg/a], Eq. Mimp, and import-weighted mean factor
    e_bar_h [kg/kWh], Eq. ebar, spec 04.

    ``P_imp_kW``: hourly grid import of one hub, index t = 1..8760.
    ``e_imp``: import emission factor [kg/kWh] (default: prep.import_co2()).
    Also returns the unweighted annual mean of e_imp: e_bar below it means
    imports sit in lower-carbon hours than average.
    """
    e = (prep.import_co2() if e_imp is None else e_imp).to_numpy()
    P = np.asarray(P_imp_kW, dtype=float)
    M = float((e * P).sum() * prep.DT_H)
    E = float(P.sum() * prep.DT_H)
    return {"M_imp_kg": M, "e_bar_kg_kWh": M / E if E > 0 else np.nan,
            "e_mean_kg_kWh": float(e.mean())}


def avoided_emissions(P_exp_kW: pd.Series, e_imp: pd.Series | None = None) -> float:
    """Avoided CO2 of exports M^avoid_h [kg/a], Eq. avoid, spec 04.

    Reported separately, never subtracted from the hub's emissions (no export
    credit, Scope 2). Exports valued at the hourly grid factor.
    """
    e = (prep.import_co2() if e_imp is None else e_imp).to_numpy()
    return float((e * np.asarray(P_exp_kW, dtype=float)).sum() * prep.DT_H)
