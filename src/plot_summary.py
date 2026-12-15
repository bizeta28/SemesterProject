"""Summary figures for supervisors: 3 figures per case + 1 comparison of cases.

Reads the newest run of each case (same reader as src/plot_results.py) and
writes to figures/02_results/summary/ (cleared first). Run from the repository
root, after solving the cases locally:

    python src/plot_summary.py 01_noDC_test 02_noDC_test_S2 03_noDC_test_S3

Per case and hub (file names end in _<case>_<hub>):
  A sankey     annual energy flows (same as plot_results 2)
  B weeks      one winter + one summer week: electricity and the main thermal
               carrier (MT in winter, LT in summer), high-tariff hours shaded,
               annual import peak as a line (it sets the demand charge)
  C cost_caps  left: annual cost by kind, demand charge hatched (post-processing,
               not optimised); right: installed size as % of cap_max
               (100 % = the cap binds, the size is not an economic result)
Across cases:
  D compare    per m^2 of energy reference area A_E (spec 01): demand, grid
               import, PV, cost incl. demand charge, peak import. Bars coloured
               by building scenario (S1/S2/S3).

Placeholder costs (brief 03): every figure says so in its footnote.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import build_cases as bc
import empa_colors as ec
import plot_results as pr
import prep
from plotting import OUTPUT_FOLDER, _finish, _fmt_ax, figure_dir

# =====================================================================
# SETTINGS
# =====================================================================
WEEKS = {"Winter week": ((1, 11), "MT"), "Summer week": ((7, 12), "LT")}  # (month, day) -> Monday after
COST_KIND = {  # cost_items kind -> summary group
    "capex (annualised)": "Capex",
    "opex per capacity": "Opex",
    "opex per energy": "Opex",
    "energy (import)": "Grid energy",
    "export revenue": "Export revenue",
    "demand charge (post-proc.)": "Demand charge",
}


def scenario_of(case: str) -> str:
    return bc.CASES[case]["scenario"]


def floor_area_m2(case: str) -> float:
    """Energy reference area A_E = ERA_FACTOR * A_fp * n_fl (spec 01, Eq. AE) [m^2]."""
    g = prep.gwr_geometry(scenario_of(case))
    return prep.ERA_FACTOR * g["A_fp_m2"] * g["n_fl"]


def _foot(run: pr.Run, hub: str) -> str:
    return (f"Case {run.case} ({scenario_of(run.case)}), hub {hub}, run {run.dir.name}. "
            "Placeholder costs and caps (brief 03): plumbing test, not a result.")


# =====================================================================
# B WEEKS
# =====================================================================
def plot_weeks(run: pr.Run, hub: str, out: Path) -> None:
    loc = pr.local_index()
    price = run.input_profile("basic/profiles/import_co2_price.csv", hub_id=hub, profile_key="price")
    high = price > price.min() + 1e-9  # high-tariff hours
    imp = run.ts("V_Imp", S_Hub=hub, S_Ec="El")
    fig, axes = plt.subplots(len(WEEKS), 2, figsize=(14, 7), sharex="row")
    for r, (name, ((m, d), e_th)) in enumerate(WEEKS.items()):
        start = pd.Timestamp(prep.MODEL_YEAR, m, d, tz=prep.LOCAL_TZ)
        start += pd.Timedelta(days=(7 - start.weekday()) % 7)
        sel = (loc >= start) & (loc < start + pd.Timedelta(days=7))
        x = loc[sel]
        for c, e in enumerate(["El", e_th]):
            ax = axes[r, c]
            f = run.flows(hub, e)
            dem = -f.pop("demand")
            pos_b = np.zeros(sel.sum())
            neg_b = np.zeros(sel.sum())
            for i, (k, s) in enumerate(f.items()):
                v = s[sel].to_numpy()
                color = (pr.IMPORT_COLOR if k == "grid import" else pr.EXPORT_COLOR if k == "export"
                         else pr._flow_color(k, i))
                if (v >= 0).all():
                    ax.fill_between(x, pos_b, pos_b + v, step="post", color=color, lw=0, label=k)
                    pos_b += v
                else:
                    ax.fill_between(x, neg_b, neg_b + v, step="post", color=color, lw=0, label=k, alpha=0.6)
                    neg_b += v
            ax.step(x, dem[sel], where="post", color=ec.TEXT, lw=1.0, label="demand")
            if e == "El":
                ax.axhline(imp.max(), color="#C00000", lw=1.0, ls="--",
                           label=f"annual import peak {imp.max():.0f} kW")
            # shade high-tariff hours
            hs = high[sel].to_numpy()
            for j in np.flatnonzero(hs & ~np.r_[False, hs[:-1]]):
                k = j
                while k < len(hs) and hs[k]:
                    k += 1
                ax.axvspan(x[j], x[k - 1] + pd.Timedelta(hours=1), color=ec.TEXT_LIGHT, alpha=0.08, lw=0, zorder=0)
            ax.set_title(f"{name}: {pr.CARRIER_LABEL[e]}", loc="left", fontsize=9)
            ax.set_ylabel("kW")
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%a", tz=prep.LOCAL_TZ))
            _fmt_ax(ax)
            ax.legend(frameon=False, fontsize=7, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    _finish(fig, out, f"B_weeks_{run.case}_{hub}", _foot(run, hub)
            + " Above 0 = supply, below 0 = use (tech input, charging, export). Grey = high-tariff hours. Local time.")


# =====================================================================
# C COSTS + CAPS
# =====================================================================
def plot_cost_caps(run: pr.Run, hub: str, out: Path) -> None:
    df, dem = pr.cost_items(run, hub)
    df["group"] = df["kind"].map(COST_KIND)
    g = df.groupby("group")["CHF"].sum().reindex(list(dict.fromkeys(COST_KIND.values()))).dropna()
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 4.8), gridspec_kw={"width_ratios": [1, 1.4]})
    colors = dict(zip(g.index, ec.QUAL))
    for i, (k, v) in enumerate(g.items()):
        hatch = "///" if k == "Demand charge" else None
        a1.barh(i, v / 1e3, color=colors[k], hatch=hatch, edgecolor=ec.TEXT if hatch else "none", zorder=2)
        a1.text(v / 1e3, i, f" {v / 1e3:,.1f}", va="center", fontsize=8)
    a1.set_yticks(range(len(g)), [k + (" (not optimised)" if k == "Demand charge" else "") for k in g.index])
    a1.invert_yaxis()
    a1.axvline(0, color=ec.TEXT, lw=0.8)
    a1.set_xlabel("kCHF/a")
    a1.set_title(f"Annual cost {g.sum() / 1e3:,.1f} kCHF/a, of which demand charge {dem / g.sum():.0%}",
                 loc="left", fontsize=9)
    a1.grid(axis="x", zorder=0)

    caps = run.cap_max(hub)
    xs = [x for x in run.techs(hub) if x in caps]
    pct = [100 * run.scalar("V_TechCap", S_Hub=hub, S_Tech=x) / caps[x][0] for x in xs]
    binds = [p >= 99.9 for p in pct]
    a2.bar(range(len(xs)), pct, color=[pr.tech_label(x)[1] for x in xs], zorder=2,
           edgecolor=["#C00000" if b else "none" for b in binds], linewidth=2)
    for i, (x, p, b) in enumerate(zip(xs, pct, binds)):
        size = run.scalar("V_TechCap", S_Hub=hub, S_Tech=x)
        a2.text(i, p, f"{size:.0f} {caps[x][1]}" + ("\nBINDS" if b else ""), ha="center", va="bottom",
                fontsize=8, color="#C00000" if b else ec.TEXT)
    a2.axhline(100, color=ec.TEXT, lw=1.0, ls="--")
    a2.set_xticks(range(len(xs)), [pr.tech_label(x)[0] for x in xs], fontsize=8)
    a2.set_ylabel("installed / cap_max [%]")
    a2.set_ylim(0, 125)
    a2.set_title("Sizes: at 100 % the cap, not the cost, sets the size", loc="left", fontsize=9)
    _fmt_ax(a2)
    _finish(fig, out, f"C_cost_caps_{run.case}_{hub}", _foot(run, hub)
            + " Demand charge: spec 03 on the modelled import, computed after solving.")


# =====================================================================
# D COMPARISON OF CASES
# =====================================================================
def case_metrics(run: pr.Run) -> dict[str, float]:
    """Per-m^2 metrics of a case, summed over its hubs."""
    A = floor_area_m2(run.case) * len(run.hubs)
    m = {k: 0.0 for k in ("Heating + DHW", "Cooling", "Electricity (non-IT)", "Grid import",
                          "PV generation", "Cost incl. demand charge", "Peak import")}
    for hub in run.hubs:
        m["Heating + DHW"] += (run.demand(hub, "MT").sum() + run.demand(hub, "HT").sum())
        m["Cooling"] += run.demand(hub, "LT").sum()
        m["Electricity (non-IT)"] += run.demand(hub, "El").sum()
        m["Grid import"] += run.ts("V_Imp", S_Hub=hub, S_Ec="El").sum()
        m["PV generation"] += sum(run.ts("V_ConvTechOut", S_Hub=hub, S_Tech=x, S_Ec="El").sum()
                                  for x in run.techs(hub) if x.startswith("PV_"))
        m["Cost incl. demand charge"] += pr.cost_items(run, hub)[0]["CHF"].sum()
        m["Peak import"] += run.ts("V_Imp", S_Hub=hub, S_Ec="El").max() * 1e3  # W
    return {k: v / A for k, v in m.items()}


def plot_compare(runs: list[pr.Run], out: Path) -> None:
    data = pd.DataFrame({r.case: case_metrics(r) for r in runs})
    panels = [("Energy [kWh/m²a]", ["Heating + DHW", "Cooling", "Electricity (non-IT)", "Grid import", "PV generation"]),
              ("Cost [CHF/m²a]", ["Cost incl. demand charge"]),
              ("Peak import [W/m²]", ["Peak import"])]
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.8), gridspec_kw={"width_ratios": [5, 1.3, 1.3]})
    w = 0.8 / len(runs)
    for ax, (ylabel, rows) in zip(axes, panels):
        for j, r in enumerate(runs):
            sc = scenario_of(r.case)
            v = data.loc[rows, r.case].to_numpy()
            pos = np.arange(len(rows)) + (j - (len(runs) - 1) / 2) * w
            ax.bar(pos, v, w, color=ec.SCENARIO[sc], label=f"{sc} ({r.case})", zorder=2)
            for p, val in zip(pos, v):
                ax.text(p, val, f"{val:.0f}" if val >= 10 else f"{val:.1f}", ha="center", va="bottom", fontsize=7)
        ax.set_xticks(range(len(rows)), [t.replace(" (", "\n(").replace(" incl.", "\nincl.") for t in rows], fontsize=8)
        ax.set_ylabel(ylabel)
        _fmt_ax(ax)
    axes[0].legend(frameon=False, fontsize=8)
    areas = ", ".join(f"{scenario_of(r.case)} {floor_area_m2(r.case):,.0f} m²" for r in runs)
    _finish(fig, out, "D_compare", f"Per m² of energy reference area A_E (spec 01): {areas}. "
            "Placeholder costs and caps (brief 03): plumbing test, not a result.")


# =====================================================================
def main(argv: list[str]) -> int:
    if not argv:
        raise SystemExit(__doc__)
    runs = [pr.Run(c, pr.newest_run(c)) for c in argv]
    out = figure_dir(OUTPUT_FOLDER, "02_results", "summary", clear=True)
    print(f"Summary of {', '.join(f'{r.case} ({r.dir.name})' for r in runs)} -> {out}")
    with plt.rc_context(ec.STYLE):
        for r in runs:
            for hub in r.hubs:
                for fn in (pr.plot_sankey, plot_weeks, plot_cost_caps):
                    try:
                        if fn is pr.plot_sankey:
                            fn(r, hub, out)
                            src = out / f"2_sankey_{hub}.png"
                            if src.exists():
                                src.replace(out / f"A_sankey_{r.case}_{hub}.png")
                        else:
                            fn(r, hub, out)
                    except Exception as err:  # report and go on
                        print(f"  {fn.__name__} failed for {r.case}/{hub}: {type(err).__name__}: {err}")
        if len(runs) > 1:
            try:
                plot_compare(runs, out)
            except Exception as err:
                print(f"  plot_compare failed: {type(err).__name__}: {err}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
