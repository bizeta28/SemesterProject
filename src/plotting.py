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

import textwrap
from pathlib import Path

import matplotlib
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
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
    """Common look: horizontal grid only, no tick marks."""
    ax.grid(axis="y", color=ec.GRID, linewidth=0.6, zorder=0)
    ax.tick_params(length=0)


def _fmt_annual_ax(ax) -> None:
    """x axis = one model year, month ticks."""
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.set_xlim(pd.Timestamp(f"{prep.MODEL_YEAR}-01-01"),
                pd.Timestamp(f"{prep.MODEL_YEAR}-12-31"))
    _fmt_ax(ax)


def _plot_site_line(ax, x, y, site: str, color: str) -> None:
    """One line per site, identified according to SITE_ENCODING.

    "extremes": marker at the max and the min of the line (Zurich filled,
                Lausanne ring, Lugano half-filled). An extreme reached at
                several points (GHI = 0 at night) gets no marker.
    "labels":   site name at the right end of the line.
    """
    x, y = np.asarray(x), np.asarray(y)
    ax.plot(x, y, color=color, zorder=2)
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
    fig.suptitle("Empa colormaps and their lightness (L*)", fontweight="bold")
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
# MAIN
# =====================================================================


def main(variant: str = VARIANT, out: Path = OUTPUT_FOLDER) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    print(f"\n{'=' * 60}")
    print("  plotting.py")
    print(f"  Variant       : {variant}")
    print(f"  Sites         : {prep.SITE_STATIONS}")
    print(f"  Site encoding : {SITE_ENCODING}")
    print(f"  Output        : {out}")
    print(f"{'=' * 60}\n")

    data = load_weather_local(variant)
    style_dir = figure_dir(out, "00_style")
    weather_dir = figure_dir(out, "01_inputs", "weather", variant)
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

    print("\nAll done.")


if __name__ == "__main__":
    if not SHOW_FIGURES:
        matplotlib.use("Agg")  # files only, no window
    main()
