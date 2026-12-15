"""Result plots of one solved case (brief 03: plausibility first, then choices).

Reads the ehubx results of a run, cases/<case>/results/<scenario>_<stamp>/opt_vars.csv
(long format: var_name, var_value and one column per index set, e.g. S_Stage,
S_Hub, S_Tech, S_Ec, S_Time; zeros are not written), plus the case inputs it
needs (demands.csv, hp_air_cop.csv, chiller_eer.csv, import price, hubs.yaml).

Run from the repository root:

    python src/plot_results.py 01_noDC_test                 # newest run of the case
    python src/plot_results.py 01_noDC_test --run base_2026-12-15_14-00-00

Figures go to figures/02_results/<case>/<scenario>/ (cleared first). One set
per hub. Plots (switches below):

  1 balance     hourly balance residual + unmet demand per carrier (must be 0)
  2 sankey      annual energy flows: sources -> El -> techs -> carriers -> demands
  3 efficiency  output/input of each conversion tech vs the input COP/EER profile
  4 sizes       installed capacity vs cap_max and the carrier's peak demand
  5 costs       annualised capex, opex, grid energy cost, export, demand charge
  6 weeks       winter / transition / summer week: supply and use per carrier
  7 carpets     day x hour: grid import, PV, and state of charge of each TES
  8 duration    load duration curve of grid import and export

Carrier names and tech-id prefixes follow cases/01_noDC_test (MT, HT, LT, El;
HP_AIR_, HP_BOOST_, CH_, PV_, TES_). A new tech type needs a line in TECH_LABEL.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import PathPatch, Rectangle
from matplotlib.path import Path as MplPath

import empa_colors as ec
import kpis
import prep
from plotting import OUTPUT_FOLDER, _finish, _fmt_ax, figure_dir

# =====================================================================
# SETTINGS
# =====================================================================
PLOT_BALANCE = True
PLOT_SANKEY = True
PLOT_EFFICIENCY = True
PLOT_SIZES = True
PLOT_COSTS = True
PLOT_WEEKS = True
PLOT_CARPETS = True
PLOT_DURATION = True

# Typical weeks (local time, start Monday on or after these dates)
WEEKS = {"winter": (1, 11), "transition": (4, 12), "summer": (7, 12)}
TOL_KWH = 1e-3  # balance residual above this [kWh/h] counts as an error

CASES_DIR = prep.REPO_ROOT / "cases"
N = prep.N_HOURS
T = pd.RangeIndex(1, N + 1, name="t")

CARRIERS = ["El", "MT", "HT", "LT"]
CARRIER_LABEL = {"El": "Electricity", "MT": "Space heating (MT)", "HT": "DHW (HT)", "LT": "Cooling (LT)"}
CARRIER_COLOR = {"El": ec.CARRIER["electricity"], "MT": ec.CARRIER["heat"],
                 "HT": ec.CARRIER["dhw"], "LT": ec.CARRIER["cooling"]}
# tech-id prefix -> (label, colour)
TECH_LABEL = {
    "PV_": ("PV", ec.CARRIER["pv"]),
    "HP_AIR_": ("HP air", ec.CARRIER["heat"]),
    "HP_BOOST_": ("Booster HP", ec.CARRIER["dhw"]),
    "CH_": ("Chiller", ec.CARRIER["cooling"]),
    "TES_MT_": ("TES MT", ec.with_lightness(ec.CARRIER["heat"], 0.75, 0.6)),
    "TES_HT_": ("TES HT", ec.with_lightness(ec.CARRIER["dhw"], 0.80, 0.6)),
    "TES_LT_": ("TES LT", ec.with_lightness(ec.CARRIER["cooling"], 0.70, 0.6)),
}
IMPORT_COLOR = ec.CARRIER["grid_import"]
EXPORT_COLOR = ec.with_lightness(ec.CARRIER["grid_import"], 0.80, 1.0)


def tech_label(x: str) -> tuple[str, str]:
    for prefix, lc in TECH_LABEL.items():
        if x.startswith(prefix):
            return lc
    return x, ec.TEXT_LIGHT


# =====================================================================
# DATA
# =====================================================================
def newest_run(case: str) -> Path:
    runs = sorted((CASES_DIR / case / "results").glob("*_????-??-??_??-??-??"))
    if not runs:
        raise FileNotFoundError(f"No results in cases/{case}/results/: solve the case first")
    return runs[-1]


class Run:
    """opt_vars.csv of one run, with helpers that return hourly series t = 1..8760."""

    def __init__(self, case: str, run_dir: Path):
        self.case, self.dir = case, run_dir
        self.scenario = re.sub(r"_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$", "", run_dir.name)
        self.v = pd.read_csv(run_dir / "opt_vars.csv", low_memory=False)
        self.inputs = CASES_DIR / case / "inputs"
        self.hubs = sorted(self.v["S_Hub"].dropna().astype(str).unique()) if "S_Hub" in self.v else []

    def rows(self, var: str, **eq) -> pd.DataFrame:
        d = self.v[self.v["var_name"] == var]
        for col, val in eq.items():
            d = d[d[col].astype(str) == str(val)]
        return d

    def ts(self, var: str, time: str = "S_Time", **eq) -> pd.Series:
        """Hourly series [kWh/h = kW], summed over everything not filtered; zeros filled."""
        d = self.rows(var, **eq)
        if d.empty:
            return pd.Series(0.0, index=T)
        s = d.groupby(d[time].astype(int))["var_value"].sum()
        return s.reindex(T, fill_value=0.0).astype(float)

    def scalar(self, var: str, **eq) -> float:
        return float(self.rows(var, **eq)["var_value"].sum())

    def techs(self, hub: str) -> list[str]:
        d = self.rows("V_TechCap", S_Hub=hub)
        return sorted(d["S_Tech"].astype(str).unique())

    def tech_ecs(self, var: str, hub: str, x: str) -> list[str]:
        return sorted(self.rows(var, S_Hub=hub, S_Tech=x)["S_Ec"].astype(str).unique())

    def stor_ec(self, x: str) -> str:
        """Carrier of a storage tech, from its id (TES_<ec>_<site>)."""
        return x.split("_")[1]

    # ---- inputs -------------------------------------------------------
    def input_profile(self, rel: str, **header) -> pd.Series:
        """Column of an ehubx profile CSV (header rows, then t) chosen by header values."""
        path = self.inputs / rel
        raw = pd.read_csv(path, header=None, dtype=str)
        n_head = int((~raw[0].str.fullmatch(r"\d+")).sum())
        head = raw.iloc[:n_head].set_index(0)
        cols = [c for c in head.columns if all(head.at[k, c] == v for k, v in header.items())]
        if len(cols) != 1:
            raise ValueError(f"{rel}: {len(cols)} columns match {header}")
        vals = raw.iloc[n_head:].set_index(0)[cols[0]].astype(float)
        vals.index = vals.index.astype(int)
        return vals.reindex(T)

    def demand(self, hub: str, e: str) -> pd.Series:
        try:
            return self.input_profile("basic/profiles/demands.csv", ec_id=e, hub_id=hub)
        except ValueError:
            return pd.Series(0.0, index=T)

    def cap_max(self, hub: str) -> dict[str, tuple[float, str]]:
        """cap_max per tech from hubs.yaml: {tech: (value, unit)} (only this hub's block)."""
        caps, in_hub, tech = {}, False, None
        for line in (self.inputs / "basic" / "hubs.yaml").read_text().splitlines():
            if m := re.match(r"- hub_id:\s*(\S+)", line):
                in_hub = m.group(1) == hub
            elif in_hub and (m := re.match(r"\s*- tech_id:\s*(\S+)", line)):
                tech = m.group(1)
            elif in_hub and tech and (m := re.match(r"\s*cap_max:\s*([\d.]+)\s*(\S+)", line)):
                caps[tech] = (float(m.group(1)), m.group(2))
        return caps

    # ---- flows per carrier ---------------------------------------------
    def flows(self, hub: str, e: str) -> dict[str, pd.Series]:
        """Signed hourly flows into (+) and out of (-) carrier e at hub [kW], by name."""
        f = {}
        f["grid import"] = self.ts("V_Imp", S_Hub=hub, S_Ec=e)
        f["export"] = -self.ts("V_Exp", S_Hub=hub, S_Ec=e)
        for x in self.techs(hub):
            lab = tech_label(x)[0]
            out = self.ts("V_ConvTechOut", S_Hub=hub, S_Tech=x, S_Ec=e)
            inn = self.ts("V_ConvTechIn", S_Hub=hub, S_Tech=x, S_Ec=e)
            if out.any():
                f[lab] = out
            if inn.any():
                f[f"{lab} (in)"] = -inn
            if x.startswith("TES_") and self.stor_ec(x) == e:
                f[f"{lab} discharge"] = self.ts("V_StorTechOutflow", S_Hub=hub, S_Tech=x)
                f[f"{lab} charge"] = -self.ts("V_StorTechInflow", S_Hub=hub, S_Tech=x)
        f["demand"] = -self.ts("V_DemandSupply", S_Hub=hub, S_Ec=e)
        return {k: v for k, v in f.items() if v.abs().sum() > 0 or k == "demand"}

    def unmet(self, hub: str, e: str) -> pd.Series:
        return self.ts("V_DemandUnmet", S_Hub=hub, S_Ec=e)

    def soc(self, hub: str, x: str) -> pd.Series:
        """State of charge [-] of a storage tech, first 8760 horizon steps."""
        d = self.rows("V_StorTechEnergy", S_Hub=hub, S_Tech=x)
        cap = self.scalar("V_TechCap", S_Hub=hub, S_Tech=x)
        if d.empty or cap <= 0:
            return pd.Series(0.0, index=T)
        # zeros are not written: reindex on the full horizon 1..N, never from the first non-zero step
        s = d.groupby(d["S_TimeHorizon"].astype(int))["var_value"].sum()
        return pd.Series(s.reindex(T, fill_value=0.0).to_numpy() / cap, index=T)

    def tariff(self, hub: str) -> tuple[str, str]:
        """(operator, tariff) as in src/build_cases.py (spec 03)."""
        import build_cases as bc
        site = {v: k for k, v in bc.SITE_CODE.items()}[hub]
        scenario = bc.CASES[self.case]["scenario"]
        operator = prep.OPERATOR_OF[(scenario, site)]
        return operator, prep.assign_tariff(operator, *prep.estimated_import(scenario, site))


def local_index() -> pd.DatetimeIndex:
    return prep.model_time_index().tz_convert(prep.LOCAL_TZ)


def _foot(run: Run, hub: str) -> str:
    return (f"Case {run.case}, scenario {run.scenario}, hub {hub}, run {run.dir.name}. "
            "Placeholder costs (brief 03): not a result.")


# =====================================================================
# 1 BALANCE
# =====================================================================
def plot_balance(run: Run, hub: str, out: Path) -> None:
    """Residual of the hourly balance per carrier (supply - use - demand) and unmet demand."""
    fig, axes = plt.subplots(len(CARRIERS), 1, figsize=(11, 8), sharex=True)
    x = local_index()
    for ax, e in zip(axes, CARRIERS):
        res = sum(run.flows(hub, e).values())
        um = run.unmet(hub, e)
        ax.plot(x, res, color=CARRIER_COLOR[e], lw=0.8, label="balance residual")
        ax.plot(x, um, color=ec.TEXT, lw=0.8, ls="--", label="unmet demand")
        worst = max(res.abs().max(), um.max())
        ok = worst <= TOL_KWH
        ax.set_title(f"{CARRIER_LABEL[e]}: max |residual| {res.abs().max():.2e} kW, "
                     f"unmet {um.sum():.1f} kWh/a  ->  {'OK' if ok else 'CHECK'}",
                     loc="left", fontsize=9, color=ec.TEXT if ok else "#C00000")
        ax.set_ylabel("kW")
        _fmt_ax(ax)
    axes[0].legend(loc="upper right", frameon=False, ncol=2)
    _finish(fig, out, f"1_balance_{hub}", _foot(run, hub) + f" OK = all hours within {TOL_KWH} kW.")


# =====================================================================
# 2 SANKEY (simple layered flow diagram, matplotlib only)
# =====================================================================
def _annual_links(run: Run, hub: str) -> list[tuple[str, str, float, str]]:
    """(source, target, MWh/a, colour) for the Sankey."""
    L = []
    MWh = lambda s: float(s.sum()) / 1e3  # noqa: E731
    L.append(("Grid", "El", MWh(run.ts("V_Imp", S_Hub=hub, S_Ec="El")), IMPORT_COLOR))
    for x in run.techs(hub):
        lab = tech_label(x)[0]
        if x.startswith("PV_"):
            L.append(("PV", "El", MWh(run.ts("V_ConvTechOut", S_Hub=hub, S_Tech=x, S_Ec="El")), ec.CARRIER["pv"]))
            continue
        if x.startswith("TES_"):
            e = run.stor_ec(x)
            loss = MWh(run.ts("V_StorTechInflow", S_Hub=hub, S_Tech=x)) - MWh(run.ts("V_StorTechOutflow", S_Hub=hub, S_Tech=x))
            if loss > 0:
                L.append((e, "Storage losses", loss, ec.TEXT_LIGHT))
            continue
        ins = {e: MWh(run.ts("V_ConvTechIn", S_Hub=hub, S_Tech=x, S_Ec=e)) for e in run.tech_ecs("V_ConvTechIn", hub, x)}
        outs = {e: MWh(run.ts("V_ConvTechOut", S_Hub=hub, S_Tech=x, S_Ec=e)) for e in run.tech_ecs("V_ConvTechOut", hub, x)}
        for e, v in ins.items():
            L.append((e, lab, v, CARRIER_COLOR.get(e, ec.TEXT_LIGHT)))
        for e, v in outs.items():
            L.append((lab, e, v, CARRIER_COLOR.get(e, ec.TEXT_LIGHT)))
        gain = sum(outs.values()) - sum(ins.values())
        if gain > 0 and not x.startswith("CH_"):  # heat pumps: ambient heat
            L.append(("Ambient air", lab, gain, ec.with_lightness(ec.CARRIER["heat"], 0.88, 0.4)))
        # chiller: only El in and cooling out are drawn; the heat it rejects to
        # ambient (El + cooling) is left out, else the node looks 2x too big
    for e in CARRIERS:
        d = MWh(run.ts("V_DemandSupply", S_Hub=hub, S_Ec=e))
        L.append((e, f"{CARRIER_LABEL[e].split(' (')[0]} demand", d, CARRIER_COLOR[e]))
    L.append(("El", "Export", MWh(run.ts("V_Exp", S_Hub=hub, S_Ec="El")), EXPORT_COLOR))
    return [l for l in L if l[2] > 1e-6]


def _layers(links) -> dict[str, int]:
    """Column of each node: longest path from a node without inputs."""
    nodes = {n for s, t, *_ in links for n in (s, t)}
    col = {n: 0 for n in nodes}
    for _ in range(len(nodes)):
        for s, t, *_ in links:
            col[t] = max(col[t], col[s] + 1)
    return col


def plot_sankey(run: Run, hub: str, out: Path) -> None:
    links = _annual_links(run, hub)
    col = _layers(links)
    n_col = max(col.values()) + 1
    size = {n: max(sum(v for s, _, v, _ in links if s == n), sum(v for _, t, v, _ in links if t == n))
            for n in col}
    total = max(sum(size[n] for n in col if col[n] == c) for c in range(n_col))
    gap = 0.04 * total
    pos = {}  # node -> (x, y_bottom, height)
    for c in range(n_col):
        y = 0.0
        for n in sorted([n for n in col if col[n] == c], key=lambda n: -size[n]):
            pos[n] = (c, y, size[n])
            y += size[n] + gap
    fig, ax = plt.subplots(figsize=(13, 7))
    w = 0.08
    out_y = {n: pos[n][1] for n in pos}
    in_y = {n: pos[n][1] for n in pos}
    for s, t, v, color in sorted(links, key=lambda l: (pos[l[0]][1], pos[l[1]][1])):
        x0, x1 = pos[s][0] + w / 2, pos[t][0] - w / 2
        y0, y1 = out_y[s], in_y[t]
        out_y[s] += v
        in_y[t] += v
        xm = (x0 + x1) / 2
        verts = [(x0, y0), (xm, y0), (xm, y1), (x1, y1), (x1, y1 + v), (xm, y1 + v), (xm, y0 + v), (x0, y0 + v), (x0, y0)]
        codes = [MplPath.MOVETO, MplPath.CURVE4, MplPath.CURVE4, MplPath.CURVE4, MplPath.LINETO,
                 MplPath.CURVE4, MplPath.CURVE4, MplPath.CURVE4, MplPath.CLOSEPOLY]
        ax.add_patch(PathPatch(MplPath(verts, codes), fc=color, ec="none", alpha=0.45))
    for n, (c, y, h) in pos.items():
        ax.add_patch(Rectangle((c - w / 2, y), w, h, fc=ec.TEXT, ec="none"))
        ax.text(c + w / 2 + 0.02, y + h / 2, f"{n}\n{h:.1f} MWh", va="center", fontsize=8)
    ax.set_xlim(-0.3, n_col - 0.3)
    ax.set_ylim(-gap, max(y + h for _, y, h in pos.values()) + gap)
    ax.axis("off")
    ax.set_title("Annual energy flows [MWh/a]", loc="left")
    _finish(fig, out, f"2_sankey_{hub}", _foot(run, hub)
            + " Ambient heat = HP output - inputs. Chiller: El in, cooling out (heat rejected to ambient not drawn).")


# =====================================================================
# 3 EFFICIENCY CHECK
# =====================================================================
def plot_efficiency(run: Run, hub: str, out: Path) -> None:
    """Hourly output/input (main input El) vs the efficiency given to ehubx."""
    conv = [x for x in run.techs(hub) if not x.startswith(("TES_", "PV_"))]
    fig, axes = plt.subplots(1, len(conv), figsize=(4.2 * len(conv), 4), squeeze=False)
    for ax, x in zip(axes[0], conv):
        lab, color = tech_label(x)
        e_out = [e for e in run.tech_ecs("V_ConvTechOut", hub, x)][0]
        el = run.ts("V_ConvTechIn", S_Hub=hub, S_Tech=x, S_Ec="El")
        o = run.ts("V_ConvTechOut", S_Hub=hub, S_Tech=x, S_Ec=e_out)
        on = el > 1e-6
        implied = o[on] / el[on]
        if x.startswith("HP_AIR_"):
            given = run.input_profile("basic/profiles/hp_air_cop.csv", tech_id=x)
        elif x.startswith("CH_"):
            given = run.input_profile("basic/profiles/chiller_eer.csv", tech_id=x)
        else:  # constant out_eff in techs.yaml (e.g. booster 4.5): implied only
            given = pd.Series(np.nan, index=T)
        ax.scatter(given[on] if given.notna().any() else implied.index, implied,
                   s=3, color=color, alpha=0.5)
        if given.notna().any():
            lo, hi = np.nanmin(given), np.nanmax(given)
            ax.plot([lo, hi], [lo, hi], color=ec.TEXT, lw=0.8, ls="--")
            dev = (implied - given[on]).abs().max()
            ax.set_xlabel("given (input CSV) [-]")
            ax.set_title(f"{lab}: max |dev| {dev:.1e}", loc="left", fontsize=9)
        else:
            ax.set_xlabel("hour t")
            ax.set_title(f"{lab}: {implied.min():.3f} to {implied.max():.3f}", loc="left", fontsize=9)
        ax.set_ylabel("output / El input [-]")
        _fmt_ax(ax)
    _finish(fig, out, f"3_efficiency_{hub}", _foot(run, hub) + " Points must lie on the dashed 1:1 line.")


# =====================================================================
# 4 SIZES
# =====================================================================
def plot_sizes(run: Run, hub: str, out: Path) -> None:
    caps = run.cap_max(hub)
    techs = run.techs(hub)
    peak_of = {"HP_AIR_": "MT", "HP_BOOST_": "HT", "CH_": "LT"}
    groups = {"kW": [x for x in techs if not x.startswith(("TES_", "PV_"))],
              "kWh": [x for x in techs if x.startswith("TES_")],
              "m²": [x for x in techs if x.startswith("PV_")]}
    groups = {u: xs for u, xs in groups.items() if xs}
    fig, axes = plt.subplots(1, len(groups), figsize=(4 + 2.2 * len(techs), 4.5),
                             gridspec_kw={"width_ratios": [len(v) for v in groups.values()]}, squeeze=False)
    for ax, (unit, xs) in zip(axes[0], groups.items()):
        pos = np.arange(len(xs))
        size = [run.scalar("V_TechCap", S_Hub=hub, S_Tech=x) for x in xs]
        ax.bar(pos, size, 0.6, color=[tech_label(x)[1] for x in xs], label="installed", zorder=2)
        for i, x in enumerate(xs):
            if x in caps:
                ax.plot([i - 0.4, i + 0.4], [caps[x][0]] * 2, color=ec.TEXT, lw=1.5,
                        label="cap_max" if i == 0 else None, zorder=3)
            for p, e in peak_of.items():
                if x.startswith(p):
                    pk = run.demand(hub, e).max()
                    ax.plot(i, pk, "D", color=ec.TEXT_LIGHT, label="peak demand of carrier" if i == 0 else None, zorder=4)
            binds = x in caps and size[i] >= 0.999 * caps[x][0]
            ax.text(i, size[i], f"{size[i]:.0f}" + (" (cap!)" if binds else ""), ha="center", va="bottom",
                    fontsize=8, color="#C00000" if binds else ec.TEXT)
        ax.set_xticks(pos, [tech_label(x)[0] for x in xs])
        ax.set_ylabel(unit)
        _fmt_ax(ax)
        ax.legend(frameon=False, fontsize=8, loc="upper right")
    _finish(fig, out, f"4_sizes_{hub}", _foot(run, hub)
            + " Line = cap_max (hubs.yaml); diamond = peak demand of the tech's output carrier.")


# =====================================================================
# 5 COSTS
# =====================================================================
def cost_items(run: Run, hub: str) -> tuple[pd.DataFrame, float]:
    """Annual cost items [CHF/a] by tech/carrier, and the demand charge (post-processing)."""
    rows = []
    for x in run.techs(hub):
        lab = tech_label(x)[0]
        rows.append((lab, "capex (annualised)", run.scalar("V_TechCostCapex", S_Hub=hub, S_Tech=x)))
        rows.append((lab, "opex per capacity", run.scalar("V_TechCostOpexCap", S_Hub=hub, S_Tech=x)))
        rows.append((lab, "opex per energy", run.scalar("V_ConvTechCostOpexOut", S_Hub=hub, S_Tech=x)))
    rows.append(("Grid", "energy (import)", run.scalar("V_ImpCost", S_Hub=hub)))
    rows.append(("Grid", "export revenue", -run.scalar("V_ExpProfit", S_Hub=hub)))
    operator, tariff = run.tariff(hub)
    dem = kpis.demand_charge(run.ts("V_Imp", S_Hub=hub, S_Ec="El"), operator, tariff)
    rows.append(("Grid", "demand charge (post-proc.)", dem))
    df = pd.DataFrame(rows, columns=["item", "kind", "CHF"])
    return df[df["CHF"].abs() > 1e-6], dem


def plot_costs(run: Run, hub: str, out: Path) -> None:
    df, dem = cost_items(run, hub)
    piv = df.pivot_table(index="item", columns="kind", values="CHF", aggfunc="sum", fill_value=0)
    piv = piv.loc[piv.sum(axis=1).sort_values(ascending=False).index]
    kinds = list(piv.columns)
    colors = dict(zip(kinds, ec.QUAL))
    fig, ax = plt.subplots(figsize=(10, 4.8))
    bottom_pos = np.zeros(len(piv))
    bottom_neg = np.zeros(len(piv))
    for k in kinds:
        v = piv[k].to_numpy()
        b = np.where(v >= 0, bottom_pos, bottom_neg)
        ax.bar(piv.index, v, bottom=b, color=colors[k], label=k, zorder=2)
        bottom_pos += np.clip(v, 0, None)
        bottom_neg += np.clip(v, None, 0)
    sys_cost = run.scalar("V_SystemCost")
    ax.axhline(0, color=ec.TEXT, lw=0.8)
    ax.set_ylabel("CHF/a")
    ax.set_title(f"Total {df['CHF'].sum():,.0f} CHF/a incl. demand charge {dem:,.0f}; "
                 f"ehubx V_SystemCost {sys_cost:,.0f} (excl. demand charge)", loc="left", fontsize=9)
    _fmt_ax(ax)
    ax.legend(frameon=False, fontsize=8)
    _finish(fig, out, f"5_costs_{hub}", _foot(run, hub)
            + " Demand charge: spec 03 Eq. dem on the modelled hourly import (kpis.demand_charge).")


# =====================================================================
# 6 TYPICAL WEEKS
# =====================================================================
def _flow_color(key: str, i: int) -> str:
    """Colour of a flow in the weeks plot: the tech's colour (charge = paler), else QUAL."""
    for prefix, (lab, color) in TECH_LABEL.items():
        if key.startswith(lab):
            if key.endswith(" charge") or key.endswith(" (in)"):
                return ec.with_lightness(color, 0.85, 0.5)
            return color
    return ec.QUAL[i % len(ec.QUAL)]


def plot_weeks(run: Run, hub: str, out: Path) -> None:
    loc = local_index()
    price = run.input_profile("basic/profiles/import_co2_price.csv", hub_id=hub, profile_key="price")
    fig, axes = plt.subplots(len(WEEKS), len(CARRIERS), figsize=(16, 9), sharex="row")
    for r, (name, (m, d)) in enumerate(WEEKS.items()):
        start = pd.Timestamp(prep.MODEL_YEAR, m, d, tz=prep.LOCAL_TZ)
        start += pd.Timedelta(days=(7 - start.weekday()) % 7)
        sel = (loc >= start) & (loc < start + pd.Timedelta(days=7))
        x = loc[sel]
        for c, e in enumerate(CARRIERS):
            ax = axes[r, c]
            f = run.flows(hub, e)
            dem = -f.pop("demand")
            pos_b = np.zeros(sel.sum())
            neg_b = np.zeros(sel.sum())
            for i, (k, s) in enumerate(f.items()):
                v = s[sel].to_numpy()
                color = (IMPORT_COLOR if k == "grid import" else EXPORT_COLOR if k == "export"
                         else _flow_color(k, i))
                if (v >= 0).all():
                    ax.fill_between(x, pos_b, pos_b + v, step="post", color=color, lw=0, label=k)
                    pos_b += v
                else:
                    ax.fill_between(x, neg_b, neg_b + v, step="post", color=color, lw=0, label=k, alpha=0.6)
                    neg_b += v
            ax.step(x, dem[sel], where="post", color=ec.TEXT, lw=1.0, label="demand")
            if e == "El":
                a2 = ax.twinx()
                a2.step(x, price[sel], where="post", color=ec.TEXT_LIGHT, lw=0.8, ls=":")
                a2.set_ylabel("CHF/kWh", color=ec.TEXT_LIGHT, fontsize=8)
            if r == 0:
                ax.set_title(CARRIER_LABEL[e], loc="left", fontsize=9)
            if c == 0:
                ax.set_ylabel(f"{name}\nkW")
            ax.tick_params(axis="x", labelsize=7, rotation=0)
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%a", tz=prep.LOCAL_TZ))
            _fmt_ax(ax)
            if r == len(WEEKS) - 1:
                ax.legend(frameon=False, fontsize=6, loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=2)
    _finish(fig, out, f"6_weeks_{hub}", _foot(run, hub)
            + " Above 0 = supply to the carrier, below 0 = use (tech input, charging, export). "
              "Dotted = import price. Local time.")


# =====================================================================
# 7 CARPETS
# =====================================================================
def _carpet(ax, fig, s: pd.Series, color: str, label: str, unit: str) -> None:
    loc = local_index()
    grid = (pd.DataFrame({"day": loc.dayofyear, "hour": loc.hour, "v": s.to_numpy()})
            .pivot_table(index="hour", columns="day", values="v"))
    cmap = LinearSegmentedColormap.from_list(
        label, [ec.with_lightness(color, 0.92, 0.35), color, ec.with_lightness(color, 0.28, 0.9)]
    ).with_extremes(bad=ec.CARPET_EMPTY)
    vmax = np.nanpercentile(grid.to_numpy(), 99.5) or 1
    im = ax.pcolormesh(grid.columns, grid.index, np.ma.masked_less_equal(grid.to_numpy(), 1e-9),
                       cmap=cmap, vmin=0, vmax=vmax, shading="nearest")
    fig.colorbar(im, ax=ax, pad=0.01, label=unit)
    ax.set_ylabel(f"{label}\nhour")
    ax.set_yticks([0, 6, 12, 18, 23])
    ax.tick_params(length=0)


def plot_carpets(run: Run, hub: str, out: Path) -> None:
    panels = [(run.ts("V_Imp", S_Hub=hub, S_Ec="El"), IMPORT_COLOR, "Grid import", "kW")]
    for x in run.techs(hub):
        if x.startswith("PV_"):
            panels.append((run.ts("V_ConvTechOut", S_Hub=hub, S_Tech=x, S_Ec="El"), ec.CARRIER["pv"], "PV", "kW"))
    for x in run.techs(hub):
        if x.startswith("TES_"):
            lab, color = tech_label(x)
            panels.append((run.soc(hub, x), color, f"{lab} SOC", "-"))
    fig, axes = plt.subplots(len(panels), 1, figsize=(11, 2.1 * len(panels)), sharex=True)
    for ax, (s, color, label, unit) in zip(np.atleast_1d(axes), panels):
        _carpet(ax, fig, s, color, label, unit)
    starts = pd.date_range(f"{prep.MODEL_YEAR}-01-01", periods=12, freq="MS")
    np.atleast_1d(axes)[-1].set_xticks(starts.dayofyear, [d.strftime("%b") for d in starts])
    _finish(fig, out, f"7_carpets_{hub}", _foot(run, hub) + " Local time. White = zero.")


# =====================================================================
# 8 DURATION CURVE
# =====================================================================
def plot_duration(run: Run, hub: str, out: Path) -> None:
    imp = run.ts("V_Imp", S_Hub=hub, S_Ec="El")
    exp = run.ts("V_Exp", S_Hub=hub, S_Ec="El")
    operator, tariff = run.tariff(hub)
    dem = kpis.demand_charge(imp, operator, tariff)
    fig, ax = plt.subplots(figsize=(9, 4.5))
    h = np.arange(1, N + 1)
    ax.plot(h, np.sort(imp.to_numpy())[::-1], color=IMPORT_COLOR, label=f"import, {imp.sum()/1e3:.1f} MWh/a")
    ax.plot(h, -np.sort(exp.to_numpy())[::-1], color=EXPORT_COLOR, label=f"export, {exp.sum()/1e3:.1f} MWh/a")
    ax.axhline(0, color=ec.TEXT, lw=0.8)
    ax.set_xlabel("hours of the year, sorted")
    ax.set_ylabel("kW")
    ax.set_title(f"Peak import {imp.max():.0f} kW; demand charge {dem:,.0f} CHF/a ({operator} '{tariff}', "
                 "not optimised)", loc="left", fontsize=9)
    ax.set_xlim(0, N)
    _fmt_ax(ax)
    ax.legend(frameon=False)
    _finish(fig, out, f"8_duration_{hub}", _foot(run, hub))


# =====================================================================
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("case")
    p.add_argument("--run", help="results folder name; default = newest")
    a = p.parse_args(argv)
    run_dir = CASES_DIR / a.case / "results" / a.run if a.run else newest_run(a.case)
    run = Run(a.case, run_dir)
    out = figure_dir(OUTPUT_FOLDER, "02_results", a.case, run.scenario, clear=True)
    print(f"[{a.case}] plotting {run_dir.name}, hubs {run.hubs} -> {out}")
    plots = [(PLOT_BALANCE, plot_balance), (PLOT_SANKEY, plot_sankey), (PLOT_EFFICIENCY, plot_efficiency),
             (PLOT_SIZES, plot_sizes), (PLOT_COSTS, plot_costs), (PLOT_WEEKS, plot_weeks),
             (PLOT_CARPETS, plot_carpets), (PLOT_DURATION, plot_duration)]
    with plt.rc_context(ec.STYLE):
        for hub in run.hubs:
            for on, fn in plots:
                if on:
                    try:
                        fn(run, hub, out)
                    except Exception as err:  # report and go on: first run, layout unverified
                        print(f"  {fn.__name__} failed for {hub}: {type(err).__name__}: {err}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
