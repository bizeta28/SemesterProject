###########################################################
# plotting.py
# Figures of model inputs (and later results).
# Reads the prepared inputs via src/prep.py — no model run needed.
# Colours, colormaps and style come from src/empa_colors.py.
#
# Run from the repository root:   python src/plotting.py
# Choose what to plot in the SETTINGS block below.
###########################################################

from __future__ import annotations

import copy
import textwrap
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

import matplotlib
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D

import empa_colors as ec
import prep

# =====================================================================
# ▶  SETTINGS  ◀
#    Climate variant: a MeteoSwiss file suffix in data/raw/meteoswiss/
#      "2035_RCP85_DRY"               base case (2020–2049, typical year)
#      "2035_RCP85_1in10-warmsummer"  warm-summer sensitivity
#    Figures go to OUTPUT_FOLDER (git-ignored), one tree ordered by stage:
#      00_style/                          palette overview
#      01_inputs/<topic>/<variant>/       inputs, e.g. weather/2035_RCP85_DRY/
#      02_results/<case>/<scenario>/      results (cleared before each rerun)
#      03_report/                         hand-picked final figures, never
#                                         written or cleared by this script
#    Generated figures are never committed.
# =====================================================================

VARIANT = prep.BASE_VARIANT
OUTPUT_FOLDER = prep.REPO_ROOT / "figures"

# Which plots to generate (set to False to skip)
PLOT_PALETTE = True  # colour scheme overview (colormaps, scenario x site)
PLOT_AIR_TEMPERATURE = True
PLOT_GHI = True
PLOT_MEAN_DAYS = True
# Building heat demand, spec 01 (src/prep.simulate_heat_demand)
PLOT_HEAT_BALANCE = True  # annual energy balance, all 9 buildings
PLOT_HEAT_MONTHLY = True  # monthly heating / cooling / DHW per scenario and site
PLOT_HEAT_ANNUAL = True  # hourly heating / cooling / DHW over the year, one figure per scenario
PLOT_HEAT_WEEKS = True  # winter, transition and summer week, Zurich
PLOT_HEAT_SENSITIVITY = True  # one-at-a-time tornado of annual heating, Zurich
PLOT_HEAT_MODEL_COMPARISON = True  # 1R1C vs 5R1C, winter week, Zurich (both models, whatever the switch)
# Plausibility checks of the heat-demand profiles (Zurich):
PLOT_HEAT_SIGNATURE = True  # energy signature: daily heating vs daily mean outdoor temperature
PLOT_HEAT_DURATION = True  # load duration curve of hourly space heating
PLOT_HEAT_CARPET = True  # carpet plot: day of year x hour of day, space heating
# The building model of all other heat figures is the switch prep.HEAT_MODEL ("1R1C" or "5R1C").
PLOT_ELEC_WEEK = True  # non-IT electricity, one winter week, appliances + lighting stacked
PLOT_PRICE_COMPONENTS = True  # spec 03: per-kWh import price split into components, HT vs NT
PLOT_PRICE_WEEK = True  # spec 03: hourly import price over one week, local time
PLOT_DEMAND_CHARGE = True  # spec 03: demand charge on the monthly peak, S1 Zurich estimate
PLOT_GRID_CO2_YEARS = True  # spec 04: grid CO2 intensity, monthly mean and spread per year (needs EM files)
PLOT_GRID_CO2_INPUT = True  # spec 04: model input only (base profile on the 2027 axis): year + mean days
PLOT_GRID_CO2_CARPET = True  # spec 04: model input only, carpet plot day x hour
GRID_CO2_COMPARE_YEARS = (2024, 2025, 2026)  # years in the comparison; missing files are skipped
PLOT_COP_HOURLY = True  # spec 05: hourly COP of HP_air over the year, one panel per site
PLOT_COP_CARPET = True  # spec 05: COP carpet (day of year x hour of day), Zurich
PLOT_COP_SENSITIVITY = True  # spec 05: seasonal COP, base vs sensitivities, per site
PLOT_EER_HOURLY = True  # spec 06: hourly chiller EER over the year, one panel per site
PLOT_EER_SHAPE = True  # spec 06: EER shape s(T): median, P25-P75 band, Fiorentini Eq. 13
PLOT_EER_SENSITIVITY = True  # spec 06: seasonal EER, base vs sensitivities, per site

# How sites are told apart in line plots, besides lightness:
#   "extremes"  marker at each line's max and min (filled / ring / half), legend
#   "labels"    no markers, site name at the end of each line, no legend
SITE_ENCODING = "extremes"

SAVE_FIGURES = True  # save PNGs to OUTPUT_FOLDER
SHOW_FIGURES = False  # open a window per figure (blocks until closed)
DPI = 300  # resolution for saved figures
ROLL_DAYS = 7  # centred rolling mean for the annual plots [days]
MARKER_SIZE = 7

ec.register()  # colormaps usable by name, e.g. cmap="empa_heat"

# =====================================================================
# GENERAL HELPERS
# =====================================================================


def _footnote(variant: str) -> str:
    """Data source and variant, printed under every weather figure."""
    return (
        "Source: MeteoSwiss (2021), climate scenarios for future indoor climate, "
        f"SIA 2028 supplement, CC BY 4.0. Variant {variant}.\n"
        "Raw data in UTC, shown in local time (Europe/Zurich)."
    )


def _site_label(site: str) -> str:
    """Legend label, e.g. 'Zurich (SMA)'."""
    return f"{site} ({prep.SITE_STATIONS[site]})"


def _fmt_ax(ax) -> None:
    """Common look for line and bar plots: horizontal grid only (style from
    ec.STYLE, aquarel "scientific"). Not for carpets/images: no grid there."""
    ax.grid(axis="y", zorder=0)


def _fmt_annual_ax(ax) -> None:
    """x axis = one model year, month ticks."""
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.set_xlim(pd.Timestamp(f"{prep.MODEL_YEAR}-01-01"),
                pd.Timestamp(f"{prep.MODEL_YEAR}-12-31"))
    _fmt_ax(ax)


def _plot_site_line(ax, x, y, site: str, color: str, ls: str = "-") -> None:
    """One line per site, identified according to SITE_ENCODING.

    "extremes": marker at the max and the min of the line (Zurich filled,
                Lausanne ring, Lugano half-filled). An extreme reached at
                several points (GHI = 0 at night) gets no marker.
    "labels":   site name at the right end of the line.
    """
    x, y = np.asarray(x), np.asarray(y)
    ax.plot(x, y, color=color, ls=ls, zorder=2)
    if SITE_ENCODING == "extremes":
        for i in (int(np.nanargmax(y)), int(np.nanargmin(y))):
            # skip an extreme the line reaches more than once (e.g. GHI = 0 all night)
            if np.sum(np.isclose(y, y[i])) > 1:
                continue
            ax.plot(x[i], y[i], marker="o", ms=MARKER_SIZE, color=color, mec=color,
                    mew=1.3, zorder=3, clip_on=False, **ec.SITE_MARKER[site])
    elif SITE_ENCODING == "labels":
        # placed in _place_labels() once all lines are drawn (avoids overlaps)
        ax._site_labels = getattr(ax, "_site_labels", []) + [(site, x[-1], y[-1], color)]
    else:
        raise ValueError(f"SITE_ENCODING must be 'extremes' or 'labels', not {SITE_ENCODING!r}")


def _place_labels(ax, min_gap: float = 0.07) -> None:
    """Write the "labels"-mode site names at the line ends, pushed apart so
    they are at least min_gap (fraction of the y range) from each other."""
    labels = sorted(getattr(ax, "_site_labels", []), key=lambda t: t[2])
    if not labels:
        return
    lo, hi = ax.get_ylim()
    gap = min_gap * (hi - lo)
    ys = [y for _, _, y, _ in labels]
    for i in range(1, len(ys)):  # push upwards where too close
        ys[i] = max(ys[i], ys[i - 1] + gap)
    for (site, x, _, color), y in zip(labels, ys):
        ax.annotate(site, (x, y), xytext=(4, 0), textcoords="offset points",
                    color=color, va="center", fontweight="bold", annotation_clip=False)
    ax._site_labels = []


def _site_legend(fig, colors: dict) -> None:
    """Legend for site lines in "extremes" mode (nothing in "labels" mode)."""
    if SITE_ENCODING != "extremes":
        return
    handles = [
        Line2D([], [], color=c, marker="o", ms=MARKER_SIZE, mec=c, mew=1.3,
               label=_site_label(site), **ec.SITE_MARKER[site])
        for site, c in colors.items()
    ]
    fig.legend(handles=handles, loc="upper center", ncol=len(handles), frameon=False,
               bbox_to_anchor=(0.5, 0.995))


def figure_dir(out: Path, *parts: str, clear: bool = False) -> Path:
    """Folder OUTPUT_FOLDER/<parts...>, created if missing.

    clear=True deletes the PNGs already in it (not in subfolders), so a rerun
    leaves no figure from an older run. Meant for 02_results/<case>/<scenario>;
    never used on 03_report.
    """
    d = Path(out).joinpath(*parts)
    d.mkdir(parents=True, exist_ok=True)
    if clear:
        for f in d.glob("*.png"):
            f.unlink()
    return d


def _finish(fig, out: Path, name: str, footnote: str | None = None,
            top: float = 0.93) -> None:
    """Footnote at the bottom, then save / show / close.

    top: upper edge of the axes area (room for the figure legend).
    """
    for ax in fig.axes:
        _place_labels(ax)
    if footnote:
        fig.text(0.01, 0.005, footnote, fontsize=7, color=ec.TEXT_LIGHT)
    fig.tight_layout(rect=(0, 0.05 if footnote else 0, 1, top))
    if SAVE_FIGURES:
        path = Path(out) / f"{name}.png"
        fig.savefig(path, dpi=DPI)
        print(f"  Saved → {path}")
    if SHOW_FIGURES:
        plt.show()
    plt.close(fig)


# =====================================================================
# DATA
# =====================================================================


def load_weather_local(variant: str) -> dict[str, pd.DataFrame]:
    """Weather per site (prep.load_meteoswiss), indexed by local time."""
    data = {}
    for site, station in prep.SITE_STATIONS.items():
        w = prep.load_meteoswiss(station, variant)
        data[site] = w.set_index(w["time_utc"].dt.tz_convert(prep.LOCAL_TZ))
    return data


def _daily_rolling(series: pd.Series, how: str) -> pd.Series:
    """Daily mean or sum on local calendar days of MODEL_YEAR, then rolling mean.

    In local time the first hour of 1 Jan is missing (it is 31 Dec in UTC) and
    the last UTC hour falls on 1 Jan of the next year and is dropped. Both are
    negligible for a daily plot.
    """
    d = getattr(series.resample("D"), how)()
    d = d[d.index.year == prep.MODEL_YEAR].tz_localize(None)
    return d.rolling(ROLL_DAYS, center=True, min_periods=1).mean()


# =====================================================================
# FIGURE 0 — Colour scheme overview
# =====================================================================


def plot_palette(out: Path) -> None:
    print("Plotting: Colour scheme …")
    # (a) colormaps with their lightness profile
    rows = [n for n in ec.CMAPS if not n.endswith("_r")]
    fig, axes = plt.subplots(len(rows), 2, figsize=(11, 1.0 * len(rows)),
                             gridspec_kw={"width_ratios": [1.6, 1]})
    for name, (a, b) in zip(rows, axes):
        cmap = ec.CMAPS[name]
        discrete = hasattr(cmap, "colors")
        n = cmap.N if discrete else 256
        a.imshow(np.arange(n)[None, :] if discrete else np.linspace(0, 1, n)[None, :],
                 aspect="auto", cmap=cmap, interpolation="nearest")
        a.set_axis_off()
        a.text(-0.01, 0.5, name, transform=a.transAxes, ha="right", va="center")
        cols = cmap.colors if discrete else [matplotlib.colors.to_hex(cmap(t))
                                             for t in np.linspace(0, 1, 96)]
        L = [ec.cielab_L(c) for c in cols]
        b.scatter(np.arange(len(L)), L, c=cols, s=12 if not discrete else 40)
        b.set_ylim(0, 100)
        b.set_xticks([])
        b.set_ylabel("L*")
        _fmt_ax(b)
    fig.suptitle("Colormaps and their lightness (L*)", fontweight="bold")
    _finish(fig, out, "palette_colormaps", top=0.97)

    # (b) scenario x site grid, sites-only colours, energy carriers
    fig, ax = plt.subplots(figsize=(11, 5))
    ax.set_axis_off()

    def swatch(x, y, c, text):
        ax.add_patch(plt.Rectangle((x, y), 1.0, 0.8, color=c))
        ax.text(x + 0.5, y + 0.4, text, ha="center", va="center", fontsize=7.5,
                color="white" if ec.cielab_L(c) < 55 else "black")

    for j, sc in enumerate(ec.SCENARIO):
        ax.text(j * 1.1 + 0.5, 3.35, "\n".join(textwrap.wrap(ec.SCENARIO_LABEL[sc], 12)),
                ha="center", va="bottom", fontsize=7.5)
        for i, site in enumerate(ec.SITES):
            c = ec.scenario_site_color(sc, site)
            swatch(j * 1.1, 2.4 - i * 0.9, c, c.upper())
        swatch(j * 1.1, -0.5, ec.SCENARIO[sc], f"{sc} {ec.SCENARIO[sc]}")
    for i, site in enumerate(ec.SITES):
        ax.text(-0.1, 2.8 - i * 0.9, site, ha="right", va="center")
        swatch(4.0, 2.4 - i * 0.9, ec.SITE[site], f"{site}\n{ec.SITE[site].upper()}")
    ax.text(-0.1, -0.1, "scenario", ha="right", va="center")
    ax.text(4.5, 3.35, "sites only", ha="center", va="bottom", fontsize=8)
    for k, (name, c) in enumerate(ec.CARRIER.items()):
        swatch(5.6 + (k % 2) * 1.1, 2.4 - (k // 2) * 0.9, c, name.replace("_", " "))
    ax.text(6.65, 3.35, "energy carriers", ha="center", va="bottom", fontsize=8)
    ax.set_xlim(-1.3, 7.8)
    ax.set_ylim(-1.7, 3.9)
    ax.set_aspect("equal")
    _finish(fig, out, "palette_semantic")


# =====================================================================
# FIGURE 1 — Air temperature over the year
# =====================================================================


def plot_air_temperature(data: dict, variant: str, out: Path) -> None:
    print("Plotting: Air temperature …")
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for site, d in data.items():
        s = _daily_rolling(d["T_amb_degC"], "mean")
        _plot_site_line(ax, s.index, s.values, site, ec.SITE[site])
    ax.axhline(0, color=ec.TEXT_LIGHT, linestyle="--", linewidth=0.7)
    ax.set_title(f"Air temperature, daily mean ({ROLL_DAYS}-day rolling)",
                 loc="left", fontweight="bold")
    ax.set_ylabel("Air temperature [°C]")
    _fmt_annual_ax(ax)
    _site_legend(fig, ec.SITE)
    _finish(fig, out, "air_temperature", _footnote(variant))


# =====================================================================
# FIGURE 2 — Global horizontal irradiation over the year
# =====================================================================


def plot_ghi(data: dict, variant: str, out: Path) -> None:
    print("Plotting: Global horizontal irradiation …")
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for site, d in data.items():
        kwh_per_h = d["GHI_W_m2"] / 1000  # hourly mean W/m² = Wh/m² in that hour
        s = _daily_rolling(kwh_per_h, "sum")
        _plot_site_line(ax, s.index, s.values, site, ec.SITE[site])
    ax.set_title(
        f"Global horizontal irradiation, daily sum ({ROLL_DAYS}-day rolling)",
        loc="left", fontweight="bold",
    )
    ax.set_ylabel("GHI [kWh/m² per day]")
    ax.set_ylim(bottom=0)
    _fmt_annual_ax(ax)
    _site_legend(fig, ec.SITE)
    _finish(fig, out, "ghi", _footnote(variant))


# =====================================================================
# FIGURE 3 — Mean January and July day (temperature top, GHI bottom)
# =====================================================================


def plot_mean_days(data: dict, variant: str, out: Path) -> None:
    print("Plotting: Mean January and July day …")
    fig, axes = plt.subplots(2, 2, figsize=(10, 7))
    for site, d in data.items():
        for j, month in enumerate([1, 7]):
            sub = d[d.index.month == month]
            for i, col in enumerate(["T_amb_degC", "GHI_W_m2"]):
                profile = sub[col].groupby(sub.index.hour).mean()
                _plot_site_line(axes[i, j], profile.index, profile.values, site,
                                ec.SITE[site])
    for j, name in enumerate(["January", "July"]):
        axes[0, j].set_title(f"Air temperature, mean day in {name}",
                             loc="left", fontweight="bold")
        axes[1, j].set_title(f"GHI, mean day in {name}", loc="left", fontweight="bold")
        axes[0, j].set_ylabel("Air temperature [°C]")
        axes[1, j].set_ylabel("GHI [W/m²]")
        axes[1, j].set_xlabel("Hour of day, local time (Europe/Zurich)")
        for ax in axes[:, j]:
            ax.set_xticks(range(0, 24, 3))
            ax.set_xlim(0, 23)
            _fmt_ax(ax)
    # same GHI scale in January and July so the two compare directly
    ymax = max(ax.get_ylim()[1] for ax in axes[1])
    for ax in axes[1]:
        ax.set_ylim(0, ymax)
    _site_legend(fig, ec.SITE)
    _finish(fig, out, "mean_days", _footnote(variant))



# =====================================================================
# BUILDING HEAT DEMAND (spec 01)
# =====================================================================

SCENARIOS = list(ec.SCENARIO)  # S1, S2, S3
MONTHS = "JFMAMJJASOND"
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _heat_footnote(variant: str, per_m2: bool = True) -> str:
    """Model and base case, printed under every heat-demand figure."""
    return (
        f"{prep.HEAT_MODEL} model, spec docs/formulation/inputs/01_building_heat_demand (src/prep.py). Base case: "
        f"weather {variant}, envelope {prep.BASE_PERIOD}, design-load power limits, "
        "heat recovery 0.\n"
        + ("Per m² energy reference area (ERA). " if per_m2 else "Per building [kW]. ")
        + "Shown in local time (Europe/Zurich)."
    )


def load_heat_demand(variant: str) -> dict[tuple[str, str], tuple[pd.DataFrame, dict]]:
    """Base-case profiles and summary for all 9 buildings, keyed (scenario, site).

    Profiles get a local-time index (prep returns t = 1..8760, UTC).
    """
    local = prep.model_time_index().tz_convert(prep.LOCAL_TZ)
    runs = {}
    for scenario in SCENARIOS:
        for site, station in prep.SITE_STATIONS.items():
            prof, summary = prep.simulate_heat_demand(scenario, station, variant)
            runs[(scenario, site)] = (prof.set_index(local), summary)
    return runs


def _energy_balance(prof: pd.DataFrame, p: dict, T_amb: np.ndarray) -> dict[str, float]:
    """Annual heat flows of one building [kWh/m²a], split by path.

    Losses use the same terms as the simulation. A loss is net: in summer,
    when T_amb is above the inside temperature, it counts negative.
    1R1C: U*A*(T_in - T_amb) per element (Eq. HT, floor with b_f) and
    H_V = UA - H_T for air (Eq. HV), with the start-of-hour T_in.
    5R1C: windows H_w*(theta_c - T_amb), opaque elements H_em*(mean theta_m - T_amb)
    split over walls, roof and floor by their share of H_op, air H_V*(theta_a - T_amb).
    Gains are those that reach the nodes (Eqs. Phia to Phim): the part that
    the 5R1C split sends straight out through the windows is not counted.
    """
    per_m2 = prep.DT_H / p["A_E_m2"]  # kW per hour -> kWh/m²
    H = {  # [kW/K]
        "walls": 1e-3 * p["U_wall"] * p["A_wl_m2"],
        "windows": 1e-3 * p["U_win"] * p["A_wd_m2"],
        "roof": 1e-3 * p["U_roof"] * p["A_r_m2"],
        "floor": 1e-3 * prep.B_F * p["U_floor"] * p["A_f_m2"],
    }
    H_V = prof["UA_kW_K"].to_numpy() - p["H_T_kW_K"]
    Q_int, Q_sol = prof["Q_int_kW"].to_numpy(), prof["Q_sol_kW"].to_numpy()
    if p.get("model", "1R1C") == "1R1C":
        dT = prof["T_in_degC"].to_numpy() - T_amb  # [K], start-of-hour T_in, as in the Euler step
        flows = {k: (h * dT).sum() * per_m2 for k, h in H.items()}
        flows["air"] = (H_V * dT).sum() * per_m2
        internal, solar = Q_int, Q_sol
    else:
        th_m = prof["theta_m_degC"].to_numpy()
        th_m_mean = 0.5 * (th_m + np.r_[p["warmup_T_start_degC"], th_m[:-1]])
        opaque = (p["H_em_kW_K"] * (th_m_mean - T_amb)).sum() * per_m2
        flows = {k: opaque * H[k] / p["H_op_kW_K"] for k in ("walls", "roof", "floor")}
        flows["windows"] = (p["H_w_kW_K"] * (prof["theta_c_degC"].to_numpy() - T_amb)).sum() * per_m2
        flows["air"] = (H_V * (prof["T_in_degC"].to_numpy() - T_amb)).sum() * per_m2
        # gains that reach the nodes: solar from Eqs. Phia-Phim, internal = the rest
        solar = Q_sol * (prep.F_SA + (1 - prep.F_SA) * (p["f_sc"] + p["f_sm"]))
        internal = prof["Q_gain_net_kW"].to_numpy() - solar
    flows["cooling"] = prof["Q_C_kW"].sum() * per_m2
    flows["internal"] = internal.sum() * per_m2
    flows["solar"] = solar.sum() * per_m2
    flows["heating"] = prof["Q_H_kW"].sum() * per_m2
    return flows


def plot_heat_balance(runs: dict, variant: str, out: Path) -> None:
    """Annual energy balance: left bar heat leaving, right bar heat entering."""
    grey = ec.HUE["grey"]
    out_colors = {  # heat leaving the building
        "walls": ec.with_lightness(grey, 0.45, 0),
        "windows": ec.with_lightness(grey, 0.60, 0),
        "roof": ec.with_lightness(grey, 0.75, 0),
        "floor": ec.with_lightness(grey, 0.87, 0),
        "air": ec.HUE["green"],
        "cooling": ec.CARRIER["cooling"],
    }
    in_colors = {  # heat entering the building
        "internal": ec.HUE["orange"],
        "solar": ec.with_lightness(ec.HUE["orange"], 0.90, 0.6),
        "heating": ec.CARRIER["heat"],
    }
    labels = {"air": "ventilation + infiltration", "internal": "internal gains",
              "solar": "solar gains", "heating": "space heating", "cooling": "space cooling",
              "walls": "walls", "windows": "windows", "roof": "roof", "floor": "floor"}
    keys = list(runs)
    weather = {site: prep.load_meteoswiss(st, variant)["T_amb_degC"].to_numpy()
               for site, st in prep.SITE_STATIONS.items()}
    eb = pd.DataFrame([_energy_balance(*runs[k], weather[k[1]]) for k in keys])

    fig, ax = plt.subplots(figsize=(11, 5.5))
    x, w = np.arange(len(keys)), 0.38
    for colors, offset in ((out_colors, -w / 2), (in_colors, w / 2)):
        bottom = np.zeros(len(keys))
        for k, c in colors.items():
            ax.bar(x + offset, eb[k], w, bottom=bottom, color=c, edgecolor="white",
                   linewidth=0.4, label=labels[k], zorder=2)
            bottom += eb[k].to_numpy()
    ax.set_xticks(x, [f"{s}\n{site}" for s, site in keys])
    for tick, (s, _) in zip(ax.get_xticklabels(), keys):
        tick.set_color(ec.SCENARIO_TEXT[s])
    ax.set_ylabel("Annual heat flow [kWh/m²a]")
    ax.set_title("Annual energy balance per building: left bar = heat leaving, right bar = heat entering",
                 fontsize=10)
    _fmt_ax(ax)
    fig.legend(*ax.get_legend_handles_labels(), loc="upper center", ncol=5, frameon=False,
               bbox_to_anchor=(0.5, 0.995), fontsize=8)
    gap = (eb[list(in_colors)].sum(axis=1) - eb[list(out_colors)].sum(axis=1)).abs().max()
    note = f"\nIn = out to within {gap:.2f} kWh/m²a (heat stored in the building mass over the year)."
    _finish(fig, out, "energy_balance", _heat_footnote(variant) + note, top=0.88)


def plot_heat_monthly(runs: dict, variant: str, out: Path) -> None:
    """Monthly space heating, space cooling and DHW, one row each.

    Heating and cooling rows share their y axis across scenarios. The DHW row
    does not: S2 (hospital) uses ~18x more DHW per m² than S1/S3 (office, lab),
    which would flatten their lines to zero on a common axis.
    """
    fig, axes = plt.subplots(3, 3, figsize=(12, 8.5), sharex=True)
    for row in (0, 1):
        for ax in axes[row, 1:]:
            ax.sharey(axes[row, 0])
    m = np.arange(1, 13)
    for j, scenario in enumerate(SCENARIOS):
        for site in prep.SITE_STATIONS:
            prof, p = runs[(scenario, site)]
            monthly = prof.groupby(prof.index.month)[["Q_H_kW", "Q_C_kW", "Q_DHW_kW"]].sum()
            monthly *= prep.DT_H / p["A_E_m2"]  # [kWh/m² per month]
            c = ec.scenario_site_color(scenario, site)
            _plot_site_line(axes[0, j], m, monthly["Q_H_kW"], site, c)
            _plot_site_line(axes[1, j], m, monthly["Q_C_kW"], site, c)
            # DHW follows the occupancy schedule only, not the weather, so the
            # three site lines lie on top of each other
            _plot_site_line(axes[2, j], m, monthly["Q_DHW_kW"], site, c)
        axes[0, j].set_title(ec.SCENARIO_LABEL[scenario], color=ec.SCENARIO_TEXT[scenario])
        axes[2, j].set_xticks(m, list(MONTHS))
    axes[0, 0].set_ylabel("Space heating\n[kWh/m² per month]")
    axes[1, 0].set_ylabel("Space cooling\n[kWh/m² per month]")
    axes[2, 0].set_ylabel("DHW\n[kWh/m² per month]")
    for ax in axes.flat:
        _fmt_ax(ax)
        ax.set_ylim(bottom=0)
    for ax in axes[2]:
        # DHW barely varies, so its line would hug the top of an axis from 0;
        # axis 0 to 2x the maximum puts it mid-height and keeps zero visible
        ax.set_ylim(0, 2 * max(line.get_ydata().max() for line in ax.get_lines()))
    neutral = {site: ec.oklch(L, 0.0, ec.HUE["grey"]) for site, L in ec.SITE_LIGHTNESS.items()}
    _site_legend(fig, neutral)
    _finish(fig, out, "monthly_demand", _heat_footnote(variant)
            + " DHW row: own y axis per scenario; the three sites coincide.")


def plot_heat_annual(runs: dict, variant: str, out: Path) -> None:
    """Hourly demand over the whole year [kW], one figure per scenario.

    Rows = heating, cooling, DHW; columns = sites. In kW per building, i.e.
    the values ehubx will get as demand. Same y axis per row across sites.
    """
    rows = {"Space heating": "Q_H_kW", "Space cooling": "Q_C_kW", "DHW": "Q_DHW_kW"}
    sites = list(prep.SITE_STATIONS)
    for scenario in SCENARIOS:
        fig, axes = plt.subplots(3, 3, figsize=(13, 8), sharex=True, sharey="row")
        for j, site in enumerate(sites):
            prof, p = runs[(scenario, site)]
            x = prof.index.tz_localize(None)  # local wall-clock time for the date axis
            c = ec.scenario_site_color(scenario, site)
            for i, (label, col) in enumerate(rows.items()):
                ax = axes[i, j]
                ax.plot(x, prof[col], color=c, lw=0.3, zorder=2)
                total = prof[col].sum() * prep.DT_H / 1e3  # [MWh/a]
                ax.text(0.98, 0.95, f"{total:,.0f} MWh/a, peak {prof[col].max():,.0f} kW",
                        transform=ax.transAxes, ha="right", va="top", fontsize=8, zorder=5,
                        bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.85, "pad": 1.5})
                _fmt_annual_ax(ax)
                ax.set_ylim(bottom=0)
                if j == 0:
                    ax.set_ylabel(f"{label}\n[kW]")
            axes[0, j].set_title(f"{site}, ERA {p['A_E_m2']:,.0f} m²", color=c)
        for ax in axes[-1]:
            ax.tick_params(axis="x", labelsize=7)
        fig.suptitle(ec.SCENARIO_LABEL[scenario], color=ec.SCENARIO_TEXT[scenario])
        _finish(fig, out, f"annual_demand_{scenario}", _heat_footnote(variant, per_m2=False),
                top=0.96)


def _week_start(index: pd.DatetimeIndex, month: int, day: int) -> int:
    """Position of the first Monday 00:00 (local) on or after month/day."""
    t = pd.Timestamp(year=prep.MODEL_YEAR, month=month, day=day, tz=prep.LOCAL_TZ)
    t += pd.Timedelta(days=(7 - t.day_of_week) % 7)
    return int(index.get_indexer([t])[0])


def plot_heat_weeks(runs: dict, variant: str, out: Path, site: str = "Zurich") -> None:
    """One winter, transition and summer week per scenario, hourly [W/m²]."""
    weeks = {"Winter": (1, 15), "Transition": (4, 15), "Summer": (7, 15)}
    series = {"space heating": ("Q_H_kW", ec.CARRIER["heat"]),
              "space cooling": ("Q_C_kW", ec.CARRIER["cooling"]),
              # DHW = blue ("water"; Bea 4 Dec), now the Okabe-Ito sky blue carrier.
              # Same hue as S1: never shown together with scenario colours.
              "DHW": ("Q_DHW_kW", ec.CARRIER["dhw"])}
    fig, axes = plt.subplots(3, 3, figsize=(13, 8), sharex=True, sharey="row")
    hours = np.arange(168) / 24  # [days since Monday 00:00]
    for i, scenario in enumerate(SCENARIOS):
        prof, p = runs[(scenario, site)]
        for j, (name, (month, day)) in enumerate(weeks.items()):
            k = _week_start(prof.index, month, day)
            week = prof.iloc[k:k + 168]
            ax = axes[i, j]
            for label, (col, c) in series.items():
                ax.plot(hours, week[col].to_numpy() * 1e3 / p["A_E_m2"], color=c,
                        lw=1.3, label=label, zorder=2)
            if i == 0:
                ax.set_title(f"{name}, week from {week.index[0]:%d %b}")
            if j == 0:
                ax.set_ylabel(f"{ec.SCENARIO_LABEL[scenario]}\n[W/m²]",
                              color=ec.SCENARIO_TEXT[scenario])
            _fmt_ax(ax)
    for ax in axes[-1]:
        ax.set_xticks(np.arange(7) + 0.5, WEEKDAYS)
        ax.set_xlim(0, 7)
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="upper center", ncol=3,
               frameon=False, bbox_to_anchor=(0.5, 0.995))
    _finish(fig, out, f"typical_weeks_{site.lower()}", _heat_footnote(variant)
            + f" Site: {site}.", top=0.95)


def plot_heat_model_comparison(variant: str, out: Path, site: str = "Zurich",
                               month: int = 1, day: int = 15) -> None:
    """1R1C vs 5R1C in one winter week, per scenario: heating [W/m²] (left) and
    indoor temperatures (right). Runs both models, independent of prep.HEAT_MODEL."""
    station = prep.SITE_STATIONS[site]
    local = prep.model_time_index().tz_convert(prep.LOCAL_TZ)
    styles = {"1R1C": dict(color=ec.HUE["grey"], lw=1.2), "5R1C": dict(color=ec.CARRIER["heat"], lw=1.4)}
    fig, axes = plt.subplots(3, 2, figsize=(13, 8), sharex=True)
    hours = np.arange(168) / 24  # [days since Monday 00:00]
    for i, scenario in enumerate(SCENARIOS):
        res = {m: prep.simulate_heat_demand(scenario, station, variant, model=m) for m in styles}
        res = {m: (prof.set_index(local), summ) for m, (prof, summ) in res.items()}
        k = _week_start(res["5R1C"][0].index, month, day)
        ax_q, ax_t = axes[i]
        for m, (prof, summ) in res.items():
            week = prof.iloc[k:k + 168]
            ax_q.plot(hours, week["Q_H_kW"].to_numpy() * 1e3 / summ["A_E_m2"], **styles[m],
                      label=f"{m}: {summ['q_sim_H_kWh_m2a']:.1f} kWh/m²a, "
                            f"{summ['hours_at_Q_H_max']} h at the power limit", zorder=2)
            ax_t.plot(hours, week["T_in_degC"].to_numpy(), **styles[m], zorder=2,
                      label="1R1C: building node (start of hour)" if m == "1R1C" else "5R1C: air node")
        week5 = res["5R1C"][0].iloc[k:k + 168]
        ax_t.plot(hours, week5["theta_m_degC"].to_numpy(), color=styles["5R1C"]["color"], lw=1.0,
                  ls="--", label="5R1C: mass node", zorder=2)
        ax_t.plot(hours, week5["theta_H_degC"].to_numpy(), color=ec.TEXT, lw=0.8, ls=":",
                  label="heating setpoint", zorder=2)
        limit = res["5R1C"][1]["Q_H_max_kW"] * 1e3 / res["5R1C"][1]["A_E_m2"]
        ax_q.axhline(limit, color=ec.TEXT_LIGHT, lw=0.8, ls="--")
        ax_q.text(7, limit, "power limit ", ha="right", va="bottom", fontsize=7, color=ec.TEXT_LIGHT)
        ax_q.set_ylabel(f"{ec.SCENARIO_LABEL[scenario]}\nheating [W/m²]", color=ec.SCENARIO_TEXT[scenario])
        ax_t.set_ylabel("[°C]")
        ax_q.legend(fontsize=7, loc="upper left", frameon=False)
        if i == 0:
            ax_t.legend(fontsize=7, loc="lower right", frameon=False, ncol=2)
            ax_q.set_title(f"Space heating, week from {week.index[0]:%d %b}")
            ax_t.set_title("Indoor temperatures")
        for ax in (ax_q, ax_t):
            _fmt_ax(ax)
    for ax in axes[-1]:
        ax.set_xticks(np.arange(7) + 0.5, WEEKDAYS)
        ax.set_xlim(0, 7)
    note = (f"1R1C (Section 4) vs 5R1C (Section 5, proposed). Weather {variant}, envelope "
            f"{prep.BASE_PERIOD}, design-load power limits, heat recovery 0. Site: {site}. "
            "Per m² ERA. Local time.")
    _finish(fig, out, f"model_comparison_{site.lower()}", note, top=0.97)


# ---------------------------------------------------------------------
# Plausibility checks of the heat-demand profiles
# ---------------------------------------------------------------------
def plot_heat_signature(runs: dict, data: dict, variant: str, out: Path,
                        site: str = "Zurich") -> None:
    """Energy signature: daily space heating vs daily mean outdoor temperature.

    Check: a real building gives a roughly straight line below a balance
    temperature. Solid line = least-squares fit on heating days (daily heating
    above 2 % of the maximum). Dotted line = slope expected from the mean
    heat-loss coefficient UA (transmission + ventilation, Eq. UA), drawn from the
    same balance temperature. Weekend days of S1/S3 sit near 0: unoccupied, no
    ventilation, setback holds without heating.
    """
    T_day = data[site]["T_amb_degC"].resample("D").mean()  # [degC], local days
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.6), sharey=True)
    for ax, scenario in zip(axes, SCENARIOS):
        prof, p = runs[(scenario, site)]
        c = ec.SCENARIO[scenario]
        q_day = prof["Q_H_kW"].resample("D").sum() * 1e3 / p["A_E_m2"]  # [Wh/(m2 d)]
        T = T_day.reindex(q_day.index)
        ax.scatter(T, q_day, s=8, color=c, alpha=0.6, lw=0, zorder=2)
        heating = q_day > 0.02 * q_day.max()
        slope, icpt = np.polyfit(T[heating], q_day[heating], 1)  # [Wh/(m2 K d)], [Wh/(m2 d)]
        T_bal = -icpt / slope  # [degC] balance temperature of the fit
        ua = prof["UA_kW_K"].mean() * 24e3 / p["A_E_m2"]  # [Wh/(m2 K d)]
        x = np.linspace(T.min(), T_bal, 10)
        ax.plot(x, slope * x + icpt, color=c, lw=1.4, zorder=3,
                label=f"fit: {-slope:.0f} Wh/m²K·d, T_bal {T_bal:.1f} °C")
        ax.plot(x, ua * (T_bal - x), color=ec.TEXT_LIGHT, ls=":", lw=1.2, zorder=3,
                label=f"mean UA: {ua:.0f} Wh/m²K·d")
        ax.set_title(ec.SCENARIO_LABEL[scenario], color=c)
        ax.set_xlabel("daily mean outdoor temperature [°C]")
        ax.legend(frameon=False, fontsize=8, loc="upper right")
        _fmt_ax(ax)
    axes[0].set_ylabel("daily space heating [Wh/m²]")
    _finish(fig, out, f"energy_signature_{site.lower()}", _heat_footnote(variant)
            + f" Site: {site}. Fit on days with heating > 2 % of the maximum.")


def plot_heat_duration(runs: dict, variant: str, out: Path, site: str = "Zurich") -> None:
    """Load duration curve: hourly space heating sorted from highest to lowest.

    Check: a flat top = hours at the design-load limit (Eq. QHmax); a thin
    spike = few reheat hours set the peak. Full-load hours FLH = annual
    heating / peak heating [h]. Log x axis so the peak hours are visible.
    """
    fig, ax = plt.subplots(figsize=(10.5, 5))
    for scenario in SCENARIOS:
        prof, p = runs[(scenario, site)]
        q = np.sort(prof["Q_H_kW"].to_numpy())[::-1] * 1e3 / p["A_E_m2"]  # [W/m2]
        x = np.arange(1, len(q) + 1)  # [h], rank of the hour
        flh = q.sum() / q[0] if q[0] > 0 else 0.0  # [h]
        ax.plot(x, q, color=ec.SCENARIO[scenario], lw=1.5,
                label=f"{ec.SCENARIO_LABEL[scenario]}: FLH {flh:,.0f} h, "
                      f"{int((q > 0).sum()):,} h with heating")
        ax.axhline(p["Q_H_max_kW"] * 1e3 / p["A_E_m2"], color=ec.SCENARIO[scenario],
                   ls="--", lw=0.8, alpha=0.6)
    ax.set_xscale("log")
    ax.set_xlim(1, len(q))
    ax.set_xlabel("hours per year, sorted [h] (log scale)")
    ax.set_ylabel("space heating [W/m²]")
    ax.legend(frameon=False, fontsize=8, loc="lower left")
    _fmt_ax(ax)
    _finish(fig, out, f"load_duration_{site.lower()}", _heat_footnote(variant)
            + f" Site: {site}.\nDashed = design-load limit. FLH = full-load hours = annual / peak.",
            top=0.97)


def plot_heat_carpet(runs: dict, variant: str, out: Path, site: str = "Zurich") -> None:
    """Carpet plot of hourly space heating: day of year (x) x hour of day (y).

    Check: schedules (office hours, weekends), heating season, and the
    UTC -> local shift (band edges must not jump at the clock changes; the
    blank hour in late March is the skipped hour at the spring change).
    Colour = scenario hue (pale -> scenario colour -> dark, chosen by Bea 4 Dec),
    own scale per panel, capped at the 99.5th percentile; zero heating = white (Bea 10 Dec); lowest value starts tinted.
    """
    fig, axes = plt.subplots(3, 1, figsize=(11, 9), sharex=True)
    for ax, scenario in zip(axes, SCENARIOS):
        prof, p = runs[(scenario, site)]
        q = prof["Q_H_kW"] * 1e3 / p["A_E_m2"]  # [W/m2]
        grid = (pd.DataFrame({"day": q.index.dayofyear, "hour": q.index.hour, "q": q.to_numpy()})
                .pivot_table(index="hour", columns="day", values="q"))
        c = ec.SCENARIO[scenario]
        cmap = LinearSegmentedColormap.from_list(
            # lowest value starts tinted (L 0.90) so it differs from the white "no heating"
            scenario, [ec.with_lightness(c, 0.90, 0.35), c, ec.with_lightness(c, 0.28, 0.9)]
        ).with_extremes(bad=ec.CARPET_EMPTY)  # bad = masked = hours without heating
        vmax = np.nanpercentile(grid.to_numpy(), 99.5)
        im = ax.pcolormesh(grid.columns, grid.index, np.ma.masked_less_equal(grid.to_numpy(), 0),
                           cmap=cmap, vmin=0, vmax=vmax, shading="nearest")
        fig.colorbar(im, ax=ax, pad=0.01, label="W/m²")
        ax.set_ylabel(f"{ec.SCENARIO_LABEL[scenario]}\nhour of day", color=ec.SCENARIO_TEXT[scenario])
        ax.set_yticks([0, 6, 12, 18, 23])
        ax.tick_params(length=0)
    starts = pd.date_range(f"{prep.MODEL_YEAR}-01-01", periods=12, freq="MS")
    axes[-1].set_xticks(starts.dayofyear, [d.strftime("%b") for d in starts])
    _finish(fig, out, f"carpet_heating_{site.lower()}", _heat_footnote(variant)
            + f" Site: {site}. White = no heating.")


def _heating_with(scenario: str, station: str, variant: str, period: str = prep.BASE_PERIOD,
                  power_limits: bool = True, **overrides) -> float:
    """Annual space heating [kWh/m²a] with some prep module values replaced.

    overrides: prep attribute name -> value, e.g. N_INF_DIVISOR=30.0. They are
    restored afterwards, so the base case is never changed.
    """
    with ExitStack() as stack:
        for name, value in overrides.items():
            stack.enter_context(mock.patch.object(prep, name, value))
        _, summary = prep.simulate_heat_demand(scenario, station, variant, period, power_limits)
    return summary["q_sim_H_kWh_m2a"]


def _s3_lab_share(lab: float) -> dict:
    """prep.BUILDINGS with S3 at the given lab share (rest office)."""
    b = copy.deepcopy(prep.BUILDINGS)
    b["S3"]["use_shares"] = {"office": 1.0 - lab, "lab": lab} if lab > 0 else {"office": 1.0}
    return b


def plot_heat_sensitivity(variant: str, out: Path, site: str = "Zurich") -> None:
    """One-at-a-time sensitivity of annual space heating, one panel per scenario.

    Each row changes one input to two values (light bar = first, dark bar =
    second) and keeps everything else at the base case. Rows are sorted by
    the larger of the two changes.
    """
    st = prep.SITE_STATIONS[site]
    fig, axes = plt.subplots(3, 1, figsize=(10, 10), sharex=True,
                             gridspec_kw={"height_ratios": [6, 6, 7]})
    for ax, scenario in zip(axes, SCENARIOS):
        h = lambda **kw: _heating_with(scenario, st, variant, **kw)  # noqa: E731
        base = h()
        cases = {
            # n_inf = n50 / N, sensitivity range of N (prep.N_INF_DIVISOR)
            "infiltration divisor 30 / 10": (h(N_INF_DIVISOR=30.0), h(N_INF_DIVISOR=10.0)),
            # A_E = f * A_fp * n_fl (prep.ERA_FACTOR)
            "ERA factor 0.95 / 0.75": (h(ERA_FACTOR=0.95), h(ERA_FACTOR=0.75)),
            # setback depth: base = none (D-022); 3 K = CESAR-P (office/lab), 9 K = CEA
            # Ths_setb 12 degC (office, lab); the hospital schedule has no setback hours
            "setback 3 K / 9 K (base 0 K)": (
                h(SETBACK=True),
                h(SETBACK=True,
                  cesarp_setback=lambda use, f=prep.cesarp_setback: f(use) if use == "hospital" else 9.0)),
            # prep.ETA_HR_RETROFIT: 0.73 hospital, 0.68 lab, office stays 0
            "heat recovery retrofit / 0 (base)": (h(ETA_HR=dict(prep.ETA_HR_RETROFIT)), base),
            "envelope 2011-2019 / 1971-1980 (base)": (h(period="2011-2019"), base),
        }
        if prep.HEAT_MODEL == "1R1C":
            # in 5R1C the design-load limit (almost) never binds, so the row says nothing there
            cases["no power limit / design load (base)"] = (h(power_limits=False), base)
        if scenario == "S3":
            cases["lab share 0 / 0.5 (base 0.3)"] = (h(BUILDINGS=_s3_lab_share(0.0)),
                                                     h(BUILDINGS=_s3_lab_share(0.5)))
        rows = sorted(cases.items(), key=lambda kv: max(abs(v - base) for v in kv[1]))
        c = ec.SCENARIO[scenario]
        for k, (_, (first, second)) in enumerate(rows):
            ax.barh(k, first - base, left=base, color=ec.with_lightness(c, 0.80, 0.6), zorder=2)
            ax.barh(k, second - base, left=base, height=0.45, color=c, zorder=3)
            ax.annotate(f"{first:.1f} / {second:.1f}", (max(first, second, base), k),
                        xytext=(4, 0), textcoords="offset points", va="center", fontsize=7)
        ax.set_yticks(range(len(rows)), [name for name, _ in rows], fontsize=8)
        ax.axvline(base, color=ec.TEXT, lw=1, zorder=4)
        ax.set_title(f"{ec.SCENARIO_LABEL[scenario]}, base {base:.1f} kWh/m²a", color=ec.SCENARIO_TEXT[scenario],
                     fontsize=10, loc="left")
        ax.grid(axis="x", zorder=0)
        ax.tick_params(length=0)
    axes[-1].set_xlabel("Annual space heating [kWh/m²a]")
    axes[-1].set_xlim(0, axes[-1].get_xlim()[1] * 1.08)  # room for the value labels
    _finish(fig, out, f"sensitivity_heating_{site.lower()}", _heat_footnote(variant)
            + f" Site: {site}. Light bar = first value of the row label, dark bar = second.", top=0.98)


# =====================================================================
# NON-IT ELECTRICITY (spec 02)
# =====================================================================


def _elec_footnote() -> str:
    """Model and base case, printed under every electricity figure."""
    return (
        "Appliances + lighting, spec docs/formulation/inputs/02_building_electricity_demand (src/prep.py). "
        "CEA (SIA 2024) peak powers and schedules incl. monthly multiplier;\n"
        "no daylight dependence, no fans, no process loads. Same at all three sites. "
        "Shown in local time (Europe/Zurich)."
    )


def load_electricity_demand() -> dict[str, tuple[pd.DataFrame, dict]]:
    """Profiles and summary per scenario (no weather input, so one per scenario),
    with a local-time index (prep returns t = 1..8760, UTC)."""
    local = prep.model_time_index().tz_convert(prep.LOCAL_TZ)
    runs = {}
    for scenario in SCENARIOS:
        prof, summary = prep.electricity_demand(scenario)
        runs[scenario] = (prof.set_index(local), summary)
    return runs


def plot_electricity_week(runs: dict, out: Path, month: int = 1, day: int = 15) -> None:
    """One winter week per scenario, appliances and lighting stacked [kW per building]."""
    fig, axes = plt.subplots(3, 1, figsize=(10, 8), sharex=True)
    hours = np.arange(168) / 24  # [days since Monday 00:00]
    for ax, scenario in zip(axes, SCENARIOS):
        prof, p = runs[scenario]
        k = _week_start(prof.index, month, day)
        week = prof.iloc[k:k + 168]
        c = ec.SCENARIO[scenario]
        ax.stackplot(hours, week["P_app_kW"], week["P_li_kW"],
                     colors=[c, ec._light_partner(c)], labels=["appliances", "lighting"],
                     zorder=2)
        ax.set_ylabel(f"{ec.SCENARIO_LABEL[scenario]}\n[kW]", color=ec.SCENARIO_TEXT[scenario])
        ax.set_ylim(bottom=0)
        ax.set_title(f"peak {week['P_el_kW'].max():,.0f} kW, ERA {p['A_E_m2']:,.0f} m²",
                     loc="right", fontsize=8)
        _fmt_ax(ax)
    axes[-1].set_xticks(np.arange(7) + 0.5, WEEKDAYS)
    axes[-1].set_xlim(0, 7)
    axes[0].set_title(f"Winter week from {week.index[0]:%d %b}", loc="left")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncol=2,
               frameon=False, bbox_to_anchor=(0.5, 0.995))
    _finish(fig, out, "electricity_week", _elec_footnote(), top=0.95)



# =====================================================================
# FIGURES — Electricity import prices (spec 03)
# =====================================================================
# Baseline tariffs (Eq. assign). Tariffs are scenario-independent inputs, so
# they use the inputs (SITE) ramp; SIE Top (Ecublens, S3) is dashed Lausanne.
PRICE_TARIFFS = [
    ("ewz", "NNB", "Zurich", "-"),
    ("AIL", "Std grid7", "Lugano", "-"),
    ("SiL", "PRO 30", "Lausanne", "-"),
    ("SIE", "Top", "Lausanne", "--"),
]
PRICE_PLACE = {"ewz": "Zurich", "AIL": "Lugano", "SiL": "Lausanne", "SIE": "Ecublens"}


def _price_footnote() -> str:
    return (
        "Source: operators' 2027 tariffs (data/raw/tariffs/), excl. VAT; spec 03. "
        "AIL Swissgrid item incl. 0.95 Rp/kWh calibration to ElCom.\n"
        "Shown in local time (Europe/Zurich)."
    )


def _tariff_label(operator: str, name: str) -> str:
    return f"{operator} {name} ({PRICE_PLACE[operator]})"


def plot_price_components(out: Path) -> None:
    """Per-kWh import price of each baseline tariff, HT and NT, split into the
    terms of Eq. price [Rp/kWh]."""
    parts = [  # (label, HT column, NT column)
        ("energy", "c_en_HT_Rp_kWh", "c_en_NT_Rp_kWh"),
        ("grid usage", "c_gr_HT_Rp_kWh", "c_gr_NT_Rp_kWh"),
        ("Swissgrid items", "c_sys_Rp_kWh", "c_sys_Rp_kWh"),
        ("levies (canton, commune)", "c_lev_Rp_kWh", "c_lev_Rp_kWh"),
        ("federal surcharge", None, None),
    ]
    hue = ec.INPUT  # inputs hue (Okabe-Ito reddish purple)
    colors = [ec.with_lightness(hue, L) for L in (0.30, 0.45, 0.60, 0.75, 0.90)]
    fig, ax = plt.subplots(figsize=(10, 4.8))
    x, ticks, labels = 0.0, [], []
    for operator, name, _, _ in PRICE_TARIFFS:
        k = prep.tariff(operator, name)
        for i, rate in enumerate(("HT", "NT")):
            bottom = 0.0
            for (lab, col_ht, col_nt), c in zip(parts, colors):
                v = prep.C_NZ_RP_KWH if col_ht is None else k[(col_ht, col_nt)[i]]
                ax.bar(x, v, bottom=bottom, color=c, width=0.8, edgecolor="white",
                       linewidth=0.5, zorder=2, label=lab if x == 0 else None)
                bottom += v
            ax.text(x, bottom + 0.3, f"{bottom:.1f}", ha="center", fontsize=8)
            ticks.append(x)
            labels.append(rate)
            x += 1
        ax.text(x - 1.5, -0.12, _tariff_label(operator, name), ha="center", va="top",
                fontsize=8, transform=ax.get_xaxis_transform())
        x += 0.8
    ax.set_xticks(ticks, labels)
    ax.set_ylabel("Import price [Rp/kWh]")
    ax.set_ylim(0, 40)
    ax.set_title("Per-kWh import price by component (Eq. price); demand charge and "
                 "fixed fees billed separately", loc="left")
    fig.legend(*ax.get_legend_handles_labels(), loc="upper center", ncol=5, frameon=False,
               bbox_to_anchor=(0.5, 0.995))
    _fmt_ax(ax)
    _finish(fig, out, "price_components", _price_footnote(), top=0.93)


def plot_price_week(out: Path, month: int = 1, day: int = 11) -> None:
    """Hourly import price c_t of each baseline tariff over one week [CHF/kWh]."""
    local = prep.model_time_index().tz_convert(prep.LOCAL_TZ)
    k0 = _week_start(local, month, day)
    hours = np.arange(169) / 24  # [days since Monday 00:00], one extra point for the last step
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for operator, name, site, ls in PRICE_TARIFFS:
        c = prep.electricity_price(operator, name).to_numpy()[k0:k0 + 168]
        ax.step(hours, np.append(c, c[-1]), where="post", color=ec.SITE[site], ls=ls,
                lw=1.8, zorder=2, label=_tariff_label(operator, name))
    for d in range(1, 7):
        ax.axvline(d, color=ec.GRID, lw=0.8, zorder=1)
    ax.set_xticks(np.arange(7) + 0.5, WEEKDAYS)
    ax.set_xlim(0, 7)
    ax.set_ylim(0.10, 0.40)
    ax.set_ylabel("Import price c$_t$ [CHF/kWh]")
    ax.set_title(f"Week from {local[k0]:%d %b %Y}: steps = HT windows (Eq. delta)",
                 loc="left")
    fig.legend(*ax.get_legend_handles_labels(), loc="upper center", ncol=4, frameon=False,
               bbox_to_anchor=(0.5, 0.995), fontsize=8)
    _fmt_ax(ax)
    _finish(fig, out, "price_week", _price_footnote(), top=0.93)


def plot_demand_charge(out: Path, scenario: str = "S1", site: str = "Zurich",
                       month: int = 1) -> None:
    """Demand charge (Eq. dem) on the estimated import of one hub.

    Load = building non-IT + Q_H / COP_ref (Eq. Eest without data centre).
    Left: one month, the billed peak marked (ewz: HT hours only).
    Right: annual cost split (Eq. Cel) for this load.
    """
    import kpis

    operator = prep.OPERATOR_OF[(scenario, site)]
    P_el = prep.electricity_demand(scenario)[0]["P_el_kW"].to_numpy()
    Q_H = prep.simulate_heat_demand(scenario, prep.SITE_STATIONS[site])[0]["Q_H_kW"].to_numpy()
    P = P_el + Q_H / prep.COP_REF
    E_hat, P_hat = P.sum() * prep.DT_H / 1e3, P.max()
    name = prep.assign_tariff(operator, E_hat, P_hat)
    k = prep.tariff(operator, name)
    p_dem = k["p_dem_gr_CHF_kW_month"] + k["p_dem_en_CHF_kW_month"]

    local = prep.model_time_index().tz_convert(prep.LOCAL_TZ)
    counts = np.ones(prep.N_HOURS, bool) if k["dem_hours"] == "all" else \
        prep.ht_indicator(operator, name) == 1
    m = (local.month == month) & (local.year == prep.MODEL_YEAR)  # last UTC hour = 1 Jan next year local
    color = ec.SITE[site]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.5),
                                 gridspec_kw=dict(width_ratios=[2.4, 1]))
    a1.plot(local[m], P[m], color=color, lw=0.8, zorder=2)
    i = np.flatnonzero(m & counts)[np.argmax(P[m & counts])]
    a1.plot(local[i], P[i], "o", color=ec.HUE["red"], zorder=3)
    a1.annotate(f"billed peak {P[i]:.0f} kW × {p_dem:g} CHF/kW = {p_dem * P[i]:,.0f} CHF",
                (local[i], P[i]), xytext=(10, 6), textcoords="offset points",
                fontsize=8, color=ec.HUE["red"])
    a1.set_ylim(0, P[m].max() * 1.2)
    a1.set_ylabel("Estimated grid import [kW]")
    a1.xaxis.set_major_locator(mdates.DayLocator(bymonthday=[1, 8, 15, 22, 29]))
    a1.xaxis.set_major_formatter(mdates.DateFormatter("%d %b", tz=local.tz))
    a1.set_title(f"{scenario} {site}, {_tariff_label(operator, name)}: "
                 f"peak counted in {k['dem_hours']} hours", loc="left", fontsize=9)
    _fmt_ax(a1)

    cost = kpis.electricity_cost(pd.Series(P), operator, name)
    bottom = 0.0
    for key, lab, L in (("energy_CHF", "per kWh (Eq. price)", 0.40),
                        ("demand_CHF", "demand charge (Eq. dem)", 0.60),
                        ("fixed_CHF", "fixed fees", 0.85)):
        v = cost[key] / 1e3
        a2.bar(0, v, bottom=bottom, width=0.5, color=ec.with_lightness(ec.INPUT, L),
               zorder=2)
        a2.text(0.32, bottom + v / 2, f"{lab}: {v:.1f}", va="center", fontsize=8)
        bottom += v
    a2.set_xlim(-0.4, 1.8)
    a2.set_xticks([])
    a2.set_ylabel("Annual cost C$^{el}$ [kCHF/a]")
    a2.set_title(f"Total {bottom:.1f} kCHF/a", loc="left", fontsize=9)
    _fmt_ax(a2)
    _finish(fig, out, f"demand_charge_{scenario}_{site.lower()}",
            _price_footnote() + " Load = building non-IT + space heating / COP_ref 3, "
            "no data centre; hourly peak (billed: 15 min).", top=0.97)

# =====================================================================
# GRID CARBON INTENSITY (spec 04)
# =====================================================================


def plot_grid_co2_years(out: Path, years=GRID_CO2_COMPARE_YEARS) -> None:
    """Year check of spec 04: EM carbon intensity of CH, per year.

    Left: monthly mean and 10-90 % band of the hourly values (months in local
    time), complete months only (2026: December missing at the fetch date).
    Right: mean day (local time) in winter (Dec-Feb) and summer (Jun-Aug).
    Raw data, before the weekday shift. Years without a file are skipped.
    """
    data = {}
    for y in years:
        try:
            data[y] = prep.load_grid_co2(y, complete=y != max(years))
        except FileNotFoundError as e:
            print(f"  skipped {y}: {e}")
    if not data:
        print("  no grid CO2 files: run src/fetch_grid_co2.py first")
        return
    lightness = np.linspace(0.30, 0.75, len(data))
    colors = {y: ec.with_lightness(ec.INPUT, L) for y, L in zip(data, lightness)}
    months = list(range(1, 13))
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.5), gridspec_kw=dict(width_ratios=[1.6, 1]))
    for y, d in data.items():
        loc = d.index.tz_convert(prep.LOCAL_TZ)
        # complete local months of year y only (2026: December is cut at the fetch date)
        n_hours = pd.Series(loc.month[loc.year == y]).value_counts()
        full = [m for m in n_hours.index
                if n_hours[m] >= 24 * pd.Period(f"{y}-{m:02d}").days_in_month - 1]  # -1: DST
        sel = (loc.year == y) & loc.month.isin(full)
        g = d["g_co2_kWh"][sel].groupby(loc.month[sel])
        m = g.mean().reindex(months)
        lo, hi = g.quantile(0.10).reindex(months), g.quantile(0.90).reindex(months)
        lab = f"{y} (mean {d.g_co2_kWh.mean():.0f} g/kWh, {d.is_estimated.mean():.0%} estimated)"
        a1.plot(months, m, "o-", color=colors[y], lw=1.8, ms=4, zorder=3, label=lab)
        a1.fill_between(months, lo, hi, color=colors[y], alpha=0.15, lw=0, zorder=2)
        for season, mm, ls in (("winter", (12, 1, 2), "-"), ("summer", (6, 7, 8), "--")):
            sel = loc.month.isin(mm)
            day = d["g_co2_kWh"][sel].groupby(loc.hour[sel]).mean()
            a2.plot(day.index, day.values, ls=ls, color=colors[y], lw=1.6, zorder=2,
                    label=f"{y} {season}")
    try:  # model input of the base case (spec 04, Eq. eimp), on the 2027 axis
        e = prep.import_co2() * 1e3
        loc = prep.model_time_index().tz_convert(prep.LOCAL_TZ)
        base = pd.Series(e.to_numpy(), index=loc).groupby(loc.month).mean().reindex(months)
        a1.plot(months, base, "--", color=ec.TEXT, lw=1.4, zorder=4,
                label=f"model input '{prep.GRID_CO2_BASE}' (mean {e.mean():.0f} g/kWh)")
    except (FileNotFoundError, ValueError) as err:
        print(f"  base profile not shown: {err}")
    a1.set_xticks(months, [pd.Timestamp(2000, m, 1).strftime("%b") for m in months])
    a1.set_ylabel("Carbon intensity [g CO$_2$/kWh]")
    a1.set_ylim(bottom=0)
    a1.set_title("Monthly mean, band = 10–90 % of hours", loc="left", fontsize=9)
    a1.legend(frameon=False, fontsize=8)
    a2.set_xticks(range(0, 24, 6))
    a2.set_xlabel("Hour of day (local time)")
    a2.set_ylim(bottom=0)
    a2.set_title("Mean day, winter (Dec–Feb) vs summer (Jun–Aug)", loc="left", fontsize=9)
    a2.legend(frameon=False, fontsize=7, ncol=2)
    for a in (a1, a2):
        _fmt_ax(a)
    _finish(fig, out, "grid_co2_years",
            f"Source: Electricity Maps, zone {prep.GRID_CO2_ZONE}, {prep.GRID_CO2_FACTOR} "
            f"emission factors, {'flow-traced (consumption)' if prep.GRID_CO2_FLOW_TRACED else 'production'} "
            "mix; spec 04. Raw years before the weekday shift; dashed = model input.", top=0.93)

# =====================================================================
# AIR-SOURCE HEAT PUMP COP (spec 05)
# =====================================================================


def _cop_footnote(variant: str) -> str:
    return (
        "Spec 05: Võsa et al. (2026) population COP, anchored to the Keymark median SCOP "
        f"{prep.SCOP_TARGET[prep.T_SUP_DESIGN_C][prep.SCOP_STATISTIC]} (EN 14825 Average), "
        f"f_field {prep.F_FIELD}, {prep.T_SUP_DESIGN_C:.0f} °C heating curve, T_design = coldest hour.\n"
        f"Weather: MeteoSwiss {variant}. Shown in local time."
    )


def _cop_local(site: str, variant: str, **kw) -> pd.Series:
    """Hourly COP of HP_air (prep.hp_air_cop) on local time, MODEL_YEAR only, tz-naive."""
    station = prep.SITE_STATIONS[site]
    c = prep.hp_air_cop(station, variant, **kw)
    t = prep.load_meteoswiss(station, variant)["time_utc"].dt.tz_convert(prep.LOCAL_TZ)
    c.index = pd.DatetimeIndex(t)
    return c[c.index.year == prep.MODEL_YEAR].tz_localize(None)


def plot_cop_hourly(variant: str, out: Path) -> None:
    """Hourly COP over the year, one panel per site (same y axis).

    Check: lowest COP in the coldest hours (= T_design), flat top in summer =
    lift clamp (Eq. dT), day/night swings in spring and autumn.
    """
    print("Plotting: HP_air COP, hourly …")
    sites = ["Zurich", "Lausanne", "Lugano"]  # dark -> light
    fig, axes = plt.subplots(len(sites), 1, figsize=(11, 9), sharex=True, sharey=True)
    for ax, site in zip(axes, sites):
        c = _cop_local(site, variant)
        ax.plot(c.index, c.values, color=ec.SITE[site], lw=0.4)
        ax.set_ylabel(f"{_site_label(site)}\nCOP [–]")
        ax.text(0.005, 0.95, f"min {c.min():.2f}, mean {c.mean():.2f}", transform=ax.transAxes,
                va="top", fontsize=8, color=ec.TEXT_LIGHT)
        _fmt_annual_ax(ax)
        ax.set_ylim(0, 8)
    axes[0].set_title("COP of HP_air, hourly", loc="left", fontweight="bold")
    _finish(fig, out, "cop_hourly", _cop_footnote(variant)
            + f" Flat top = lift clamp ({prep.DT_MIN_K} K).", top=0.97)


def plot_cop_carpet(variant: str, out: Path, site: str = "Zurich") -> None:
    """COP carpet: day of year (x) x hour of day (y).

    Check: dark = cold hours (low COP); the brighter afternoons show the
    day/night contrast that load shifting can use.
    """
    print("Plotting: HP_air COP, carpet …")
    c = _cop_local(site, variant)
    grid = (pd.DataFrame({"day": c.index.dayofyear, "hour": c.index.hour, "v": c.to_numpy()})
            .pivot_table(index="hour", columns="day", values="v"))
    cmap = LinearSegmentedColormap.from_list(
        "cop", [ec.with_lightness(ec.SITE[site], 0.25, 0.9), ec.SITE[site],
                ec.SITE["Lugano"], ec.with_lightness(ec.SITE["Lugano"], 0.97, 0.10)])
    fig, ax = plt.subplots(figsize=(11, 3.8))
    im = ax.pcolormesh(grid.columns, grid.index, grid.to_numpy(), cmap=cmap, shading="nearest")
    fig.colorbar(im, ax=ax, pad=0.01, label="COP [–]")
    starts = pd.date_range(f"{prep.MODEL_YEAR}-01-01", periods=12, freq="MS")
    ax.set_xticks(starts.dayofyear, [d.strftime("%b") for d in starts])
    ax.set_yticks([0, 6, 12, 18, 23])
    ax.set_ylabel("hour of day")
    ax.tick_params(length=0)
    ax.set_title(f"COP of HP_air, {_site_label(site)}", loc="left", fontweight="bold")
    _finish(fig, out, f"cop_carpet_{site.lower()}", _cop_footnote(variant), top=0.97)


COP_SENSITIVITIES = [  # (label, keyword arguments of prep.hp_air_cop), spec 05 "Sensitivities"
    ("Base", {}),
    ("P25", {"statistic": "P25"}),
    ("P10 (stress)", {"statistic": "P10"}),
    ("f_field 1.0", {"f_field": 1.0}),
    ("35 °C supply", {"T_sup_design_C": 35.0}),
]


def plot_cop_sensitivity(variant: str, out: Path) -> None:
    """Seasonal COP of HP_air per site, base vs the spec 05 sensitivities.

    Seasonal COP = sum(w) / sum(w / COP_t) over hours below 16 °C, weights
    w = degree-hours (16 °C - T_amb): a proxy for heat demand, independent of
    the scenario. One sensitivity at a time.
    """
    print("Plotting: HP_air COP, sensitivities …")
    sites = ["Zurich", "Lausanne", "Lugano"]
    fig, ax = plt.subplots(figsize=(10, 4.5))
    width = 0.8 / len(sites)
    for i, site in enumerate(sites):
        station = prep.SITE_STATIONS[site]
        T = prep.load_meteoswiss(station, variant)["T_amb_degC"]
        heat = T < prep.T_BAL_C
        w = prep.T_BAL_C - T[heat]
        vals = [w.sum() / (w / prep.hp_air_cop(station, variant, **kw)[heat]).sum()
                for _, kw in COP_SENSITIVITIES]
        x = np.arange(len(COP_SENSITIVITIES)) + (i - (len(sites) - 1) / 2) * width
        ax.bar(x, vals, width, color=ec.SITE[site], label=_site_label(site), zorder=2)
        for xi, v in zip(x, vals):
            ax.text(xi, v + 0.03, f"{v:.2f}", ha="center", fontsize=7)
    ax.set_xticks(np.arange(len(COP_SENSITIVITIES)), [n for n, _ in COP_SENSITIVITIES])
    ax.set_ylabel("seasonal COP [–]")
    ax.set_title("Seasonal COP of HP_air: base vs sensitivities", loc="left", fontweight="bold")
    ax.legend(frameon=False, fontsize=8)
    _fmt_ax(ax)
    _finish(fig, out, "cop_sensitivities", _cop_footnote(variant)
            + " Weights: degree-hours below 16 °C (proxy for heat demand).", top=0.97)


# =====================================================================
# CHILLER EER (spec 06)
# =====================================================================


def _eer_footnote(variant: str) -> str:
    return (
        f"Spec 06: Copper chiller library (PNNL, 16 air-cooled units), median shape s(T), "
        f"EER_rated {prep.EER_RATED[prep.EER_STATISTIC]} (median), f_field {prep.F_FIELD_CHILLER}, "
        f"T_chw {prep.T_CHW_C:.0f} °C.\nWeather: MeteoSwiss {variant}. Shown in local time."
    )


# Free-cooling heat exchanger availability: linear ramp, 0 at 10 degC -> 1 at 3 degC
# (LT supply 7 degC - ~4 K approach; decided 7 Dec 2026, approach 3-6 K = sensitivity).
# Used here only for shading; the availability profile itself is not yet in prep.
T_FC_START_C, T_FC_FULL_C = 10.0, 3.0


def _t_amb_local(site: str, variant: str) -> pd.Series:
    """Outdoor air temperature [degC] on local time, MODEL_YEAR only, tz-naive."""
    w = prep.load_meteoswiss(prep.SITE_STATIONS[site], variant)
    T = pd.Series(w["T_amb_degC"].to_numpy(),
                  index=pd.DatetimeIndex(w["time_utc"].dt.tz_convert(prep.LOCAL_TZ)))
    return T[T.index.year == prep.MODEL_YEAR].tz_localize(None)


def _eer_local(site: str, variant: str, **kw) -> pd.Series:
    """Hourly chiller EER (prep.chiller_eer) on local time, MODEL_YEAR only, tz-naive."""
    station = prep.SITE_STATIONS[site]
    e = prep.chiller_eer(station, variant, **kw)
    t = prep.load_meteoswiss(station, variant)["time_utc"].dt.tz_convert(prep.LOCAL_TZ)
    e.index = pd.DatetimeIndex(t)
    return e[e.index.year == prep.MODEL_YEAR].tz_localize(None)


def plot_eer_hourly(variant: str, out: Path) -> None:
    """Hourly chiller EER over the year, one panel per site (same y axis).

    Check: flat top = shape held below 10 °C (free cooling available there),
    lowest EER on the hottest summer afternoons.
    """
    print("Plotting: chiller EER, hourly …")
    sites = ["Zurich", "Lausanne", "Lugano"]  # dark -> light
    fig, axes = plt.subplots(len(sites), 1, figsize=(11, 9), sharex=True, sharey=True)
    for ax, site in zip(axes, sites):
        e = _eer_local(site, variant)
        T = _t_amb_local(site, variant)
        # free-cooling availability ramp (decided 7 Dec 2026; not yet in a spec / prep)
        partial = (T <= T_FC_START_C) & (T > T_FC_FULL_C)
        full = T <= T_FC_FULL_C
        ax.fill_between(T.index, 0, 1, where=partial.to_numpy(), step="mid", lw=0,
                        color=ec.SITE["Lugano"], alpha=0.35, transform=ax.get_xaxis_transform(),
                        label=f"free cooling partial ({T_FC_FULL_C:.0f}–{T_FC_START_C:.0f} °C)")
        ax.fill_between(T.index, 0, 1, where=full.to_numpy(), step="mid", lw=0,
                        color=ec.SITE["Lausanne"], alpha=0.35, transform=ax.get_xaxis_transform(),
                        label=f"free cooling full (≤ {T_FC_FULL_C:.0f} °C)")
        ax.plot(e.index, e.values, color=ec.SITE[site], lw=0.4)
        ax.set_ylabel(f"{_site_label(site)}\nEER [–]")
        ax.text(0.005, 0.05, f"min {e.min():.2f}, mean {e.mean():.2f}", transform=ax.transAxes,
                va="bottom", fontsize=8, color=ec.TEXT_LIGHT)
        _fmt_annual_ax(ax)
        ax.set_ylim(0, 5)
    axes[0].set_title("EER of the air-cooled chiller, hourly", loc="left", fontweight="bold")
    axes[0].legend(frameon=False, fontsize=8, loc="lower right")
    _finish(fig, out, "eer_hourly", _eer_footnote(variant)
            + f" Flat top = shape held below {prep.T_CHILLER_LO_C:.0f} °C. Shaded: free-cooling "
            f"availability ramp, 0 at {T_FC_START_C:.0f} °C to 1 at {T_FC_FULL_C:.0f} °C.", top=0.97)


def plot_eer_shape(variant: str, out: Path) -> None:
    """EER shape s(T) = EER(T) / EER(35 °C): median (base), P25–P75 band, Fiorentini Eq. 13.

    Check: s = 1 at 35 °C; the band is narrow above 20 °C, where most chiller
    hours are; Fiorentini is steeper in mild hours (shape sensitivity).
    """
    print("Plotting: chiller EER, shape …")
    T = np.linspace(prep.T_CHILLER_LO_C, prep.T_CHILLER_HI_C, 200)
    fig, ax = plt.subplots(figsize=(8, 4.8))
    ax.fill_between(T, prep.chiller_shape(T, "P25"), prep.chiller_shape(T, "P75"),
                    color=ec.SITE["Lugano"], alpha=0.6, lw=0, label="P25–P75 of the 16 units")
    ax.plot(T, prep.chiller_shape(T), color=ec.SITE["Zurich"], lw=2.2, label="median (base)")
    ax.plot(T, prep.chiller_shape(T, "fiorentini"), color=ec.TEXT_LIGHT, lw=1.6, ls="--",
            label="Fiorentini et al. 2023, Eq. 13 (sensitivity)")
    ax.axvline(35, color=ec.TEXT_LIGHT, lw=0.8, ls=":")
    ax.set_xlabel("outdoor air temperature [°C]")
    ax.set_ylabel("s(T) = EER(T) / EER(35 °C) [–]")
    ax.set_title("Chiller EER shape", loc="left", fontweight="bold")
    ax.legend(frameon=False, fontsize=8)
    _fmt_ax(ax)
    _finish(fig, out, "eer_shape", _eer_footnote(variant)
            + f" Below {prep.T_CHILLER_LO_C:.0f} °C the shape is held constant.", top=0.95)


EER_SENSITIVITIES = [  # (label, keyword arguments of prep.chiller_eer), spec 06 "Sensitivities"
    ("Base", {}),
    ("EER_rated P25", {"statistic": "P25"}),
    ("f_field 1.0", {"f_field": 1.0}),
    ("Fiorentini shape", {"shape": "fiorentini"}),
    ("shape P25", {"shape": "P25"}),
    ("shape P75", {"shape": "P75"}),
]
T_COOL_BASE_C = 18.0  # base of the cooling degree-hours used as weights in the seasonal EER plot


def plot_eer_sensitivity(variant: str, out: Path) -> None:
    """Seasonal EER of the chiller per site, base vs the spec 06 sensitivities.

    Seasonal EER = sum(w) / sum(w / EER_t) over hours above 18 °C, weights
    w = degree-hours (T_amb - 18 °C): a proxy for cooling demand, independent
    of the scenario. One sensitivity at a time.
    """
    print("Plotting: chiller EER, sensitivities …")
    sites = ["Zurich", "Lausanne", "Lugano"]
    fig, ax = plt.subplots(figsize=(10, 4.5))
    width = 0.8 / len(sites)
    for i, site in enumerate(sites):
        station = prep.SITE_STATIONS[site]
        T = prep.load_meteoswiss(station, variant)["T_amb_degC"]
        cool = T > T_COOL_BASE_C
        w = T[cool] - T_COOL_BASE_C
        vals = [w.sum() / (w / prep.chiller_eer(station, variant, **kw)[cool]).sum()
                for _, kw in EER_SENSITIVITIES]
        x = np.arange(len(EER_SENSITIVITIES)) + (i - (len(sites) - 1) / 2) * width
        ax.bar(x, vals, width, color=ec.SITE[site], label=_site_label(site), zorder=2)
        for xi, v in zip(x, vals):
            ax.text(xi, v + 0.03, f"{v:.2f}", ha="center", fontsize=7)
    ax.set_xticks(np.arange(len(EER_SENSITIVITIES)), [n for n, _ in EER_SENSITIVITIES])
    ax.set_ylabel("seasonal EER [–]")
    ax.set_title("Seasonal EER of the chiller: base vs sensitivities", loc="left", fontweight="bold")
    ax.legend(frameon=False, fontsize=8)
    _fmt_ax(ax)
    _finish(fig, out, "eer_sensitivities", _eer_footnote(variant)
            + f" Weights: degree-hours above {T_COOL_BASE_C:.0f} °C (proxy for cooling demand).", top=0.97)


def _grid_co2_input_local() -> pd.Series | None:
    """Base model input e_imp_t [g CO2/kWh] (spec 04, Eq. eimp) on the 2027 axis,
    indexed in local time. None if the EM files are missing."""
    try:
        e = prep.import_co2() * 1e3
    except (FileNotFoundError, ValueError) as err:
        print(f"  grid CO2 input not plotted: {err}")
        return None
    return pd.Series(e.to_numpy(), index=prep.model_time_index().tz_convert(prep.LOCAL_TZ))


def _grid_co2_footnote() -> str:
    return (f"Source: Electricity Maps, zone {prep.GRID_CO2_ZONE}, {prep.GRID_CO2_FACTOR} emission "
            f"factors, consumption mix; base '{prep.GRID_CO2_BASE}' mapped to {prep.MODEL_YEAR} "
            "weekdays (spec 04). Local time.")


def plot_grid_co2_input(out: Path) -> None:
    """Model input only. Left: hourly values over the year + 7-day centred
    rolling mean. Right: mean day in winter (Dec-Feb), transition (Mar-May,
    Sep-Nov) and summer (Jun-Aug)."""
    e = _grid_co2_input_local()
    if e is None:
        return
    violet = ec.ANCHOR["violet"]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.5), gridspec_kw=dict(width_ratios=[2.2, 1]))
    a1.plot(e.index, e.values, color=ec.with_lightness(violet, 0.80), lw=0.4, zorder=1,
            label="hourly")
    a1.plot(e.index, e.rolling(7 * 24, center=True, min_periods=24).mean(), color=violet,
            lw=1.8, zorder=2, label="7-day mean")
    a1.set_ylim(bottom=0)
    a1.set_ylabel("Carbon intensity [g CO$_2$/kWh]")
    a1.xaxis.set_major_locator(mdates.MonthLocator())
    a1.xaxis.set_major_formatter(mdates.DateFormatter("%b", tz=e.index.tz))
    a1.set_title(f"Hourly model input, mean {e.mean():.0f} g/kWh", loc="left", fontsize=9)
    a1.legend(frameon=False, fontsize=8, loc="upper center")
    seasons = (("winter (Dec–Feb)", (12, 1, 2), 0.30), ("transition (Mar–May, Sep–Nov)",
               (3, 4, 5, 9, 10, 11), 0.50), ("summer (Jun–Aug)", (6, 7, 8), 0.70))
    for lab, months, L in seasons:
        sel = e.index.month.isin(months)
        day = e[sel].groupby(e.index.hour[sel]).mean()
        a2.plot(day.index, day.values, color=ec.with_lightness(violet, L), lw=1.8, zorder=2,
                label=f"{lab}: {e[sel].mean():.0f}")
    a2.set_xticks(range(0, 24, 6))
    a2.set_xlabel("Hour of day (local time)")
    a2.set_ylim(bottom=0)
    a2.set_title("Mean day per season [g/kWh]", loc="left", fontsize=9)
    a2.legend(frameon=False, fontsize=7)
    for a in (a1, a2):
        _fmt_ax(a)
    _finish(fig, out, "grid_co2_input", _grid_co2_footnote())


def plot_grid_co2_carpet(out: Path) -> None:
    """Model input only, carpet plot: day of year (x) x hour of day (y), local
    time. Violet ramp, capped at the 99.5th percentile."""
    e = _grid_co2_input_local()
    if e is None:
        return
    grid = (pd.DataFrame({"day": e.index.day_of_year, "hour": e.index.hour, "e": e.to_numpy()})
            .pivot_table(index="hour", columns="day", values="e"))
    violet = ec.ANCHOR["violet"]
    cmap = LinearSegmentedColormap.from_list(
        "grid_co2", [ec.with_lightness(violet, 0.95, 0.3), violet, ec.with_lightness(violet, 0.22, 0.9)])
    fig, ax = plt.subplots(figsize=(11, 3.8))
    im = ax.pcolormesh(grid.columns, grid.index, grid.to_numpy(), cmap=cmap, vmin=0,
                       vmax=np.nanpercentile(grid.to_numpy(), 99.5), shading="nearest")
    fig.colorbar(im, ax=ax, pad=0.01, label="g CO$_2$/kWh")
    ax.set_ylabel("hour of day")
    ax.set_yticks([0, 6, 12, 18, 23])
    starts = pd.date_range(f"{prep.MODEL_YEAR}-01-01", periods=12, freq="MS")
    ax.set_xticks(starts.dayofyear, [d.strftime("%b") for d in starts])
    ax.tick_params(length=0)
    ax.set_title("Grid carbon intensity, model input (hourly)", loc="left", fontsize=9)
    _finish(fig, out, "grid_co2_carpet", _grid_co2_footnote()
            + " White cell in late March = hour skipped at the spring clock change.")


# =====================================================================
# MAIN
# =====================================================================


def main(variant: str = VARIANT, out: Path = OUTPUT_FOLDER) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    print(f"\n{'=' * 60}")
    print("  plotting.py")
    print(f"  Variant       : {variant}")
    print(f"  Heat model    : {prep.HEAT_MODEL}")
    print(f"  Sites         : {prep.SITE_STATIONS}")
    print(f"  Site encoding : {SITE_ENCODING}")
    print(f"  Output        : {out}")
    print(f"{'=' * 60}\n")

    data = load_weather_local(variant)
    style_dir = figure_dir(out, "00_style")
    weather_dir = figure_dir(out, "01_inputs", "weather", variant)
    # one folder per building model, e.g. 2035_RCP85_DRY_1R1C / ..._5R1C
    heat_folder = f"{variant}_{prep.HEAT_MODEL}"
    heat_dir = figure_dir(out, "01_inputs", "heat_demand", heat_folder)
    elec_dir = figure_dir(out, "01_inputs", "electricity_demand")
    price_dir = figure_dir(out, "01_inputs", "electricity_prices")
    co2_dir = figure_dir(out, "01_inputs", "grid_co2")
    cop_dir = figure_dir(out, "01_inputs", "hp_cop", variant)
    eer_dir = figure_dir(out, "01_inputs", "chiller_eer", variant)
    figure_dir(out, "03_report")  # for your hand-picked figures

    with plt.rc_context(ec.STYLE):
        if PLOT_PALETTE:
            plot_palette(style_dir)
        if PLOT_AIR_TEMPERATURE:
            plot_air_temperature(data, variant, weather_dir)
        if PLOT_GHI:
            plot_ghi(data, variant, weather_dir)
        if PLOT_MEAN_DAYS:
            plot_mean_days(data, variant, weather_dir)
        if (PLOT_HEAT_BALANCE or PLOT_HEAT_MONTHLY or PLOT_HEAT_ANNUAL or PLOT_HEAT_WEEKS
                or PLOT_HEAT_SIGNATURE or PLOT_HEAT_DURATION or PLOT_HEAT_CARPET):
            runs = load_heat_demand(variant)
        if PLOT_HEAT_BALANCE:
            plot_heat_balance(runs, variant, heat_dir)
        if PLOT_HEAT_MONTHLY:
            plot_heat_monthly(runs, variant, heat_dir)
        if PLOT_HEAT_ANNUAL:
            plot_heat_annual(runs, variant, heat_dir)
        if PLOT_HEAT_WEEKS:
            plot_heat_weeks(runs, variant, heat_dir)
        if PLOT_HEAT_SIGNATURE:
            plot_heat_signature(runs, data, variant, heat_dir)
        if PLOT_HEAT_DURATION:
            plot_heat_duration(runs, variant, heat_dir)
        if PLOT_HEAT_CARPET:
            plot_heat_carpet(runs, variant, heat_dir)
        if PLOT_HEAT_SENSITIVITY:
            plot_heat_sensitivity(variant, heat_dir)
        if PLOT_HEAT_MODEL_COMPARISON:
            plot_heat_model_comparison(variant, figure_dir(out, "01_inputs", "heat_demand", variant))
        if PLOT_ELEC_WEEK:
            plot_electricity_week(load_electricity_demand(), elec_dir)
        if PLOT_PRICE_COMPONENTS:
            plot_price_components(price_dir)
        if PLOT_PRICE_WEEK:
            plot_price_week(price_dir)
        if PLOT_DEMAND_CHARGE:
            plot_demand_charge(price_dir)
        if PLOT_GRID_CO2_YEARS:
            plot_grid_co2_years(co2_dir)
        if PLOT_GRID_CO2_INPUT:
            plot_grid_co2_input(co2_dir)
        if PLOT_GRID_CO2_CARPET:
            plot_grid_co2_carpet(co2_dir)
        if PLOT_COP_HOURLY:
            plot_cop_hourly(variant, cop_dir)
        if PLOT_COP_CARPET:
            plot_cop_carpet(variant, cop_dir)
        if PLOT_COP_SENSITIVITY:
            plot_cop_sensitivity(variant, cop_dir)
        if PLOT_EER_HOURLY:
            plot_eer_hourly(variant, eer_dir)
        if PLOT_EER_SHAPE:
            plot_eer_shape(variant, eer_dir)
        if PLOT_EER_SENSITIVITY:
            plot_eer_sensitivity(variant, eer_dir)

    print("\nAll done.")


if __name__ == "__main__":
    if not SHOW_FIGURES:
        matplotlib.use("Agg")  # files only, no window
    main()
