###########################################################
# plotting.py
# Figures of model inputs (and later results).
# Reads the prepared inputs via src/prep.py — no model run needed.
#
# Run from the repository root:   python src/plotting.py
# Choose what to plot in the SETTINGS block below.
###########################################################

from __future__ import annotations

from pathlib import Path

import matplotlib
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib import font_manager

import prep

# =====================================================================
# ▶  SETTINGS  ◀
#    Climate variant: a MeteoSwiss file suffix in data/raw/meteoswiss/
#      "2035_RCP85_DRY"               base case (2020–2049, typical year)
#      "2035_RCP85_1in10-warmsummer"  warm-summer sensitivity
#    Figures go to OUTPUT_FOLDER (git-ignored). Copy final ones into the
#    report; generated figures are never committed.
# =====================================================================

VARIANT = prep.BASE_VARIANT
OUTPUT_FOLDER = prep.REPO_ROOT / "figures"

# Which plots to generate (set to False to skip)
PLOT_AIR_TEMPERATURE = True
PLOT_GHI = True
PLOT_MEAN_DAYS = True

SAVE_FIGURES = True  # save PNGs to OUTPUT_FOLDER
SHOW_FIGURES = False  # open a window per figure (blocks until closed)
DPI = 300  # resolution for saved figures
ROLL_DAYS = 7  # centred rolling mean for the annual plots [days]

# =====================================================================
# Colour palette: Empa theme (ThemeEmpa2.thmx, colour scheme "Empa")
# =====================================================================
EMPA = {
    "red": "#BE0000",  # accent 1
    "navy": "#03324C",  # accent 2
    "green": "#47645A",  # accent 3
    "violet": "#525686",  # accent 4
    "blue": "#5088B2",  # accent 5
    "grey": "#959595",  # accent 6
    "text": "#000000",  # dark 1
    "light_grey": "#E7E6E6",  # light 2
}

# One colour per site, the same in every figure. Navy/red/blue: of the Empa
# accents, the three that stay furthest apart, also for colour-blind readers
# (CVD simulation: worst pair dE 14.7; normal vision worst pair dE 30).
C = {
    "Zurich": EMPA["navy"],
    "Lugano": EMPA["red"],
    "Lausanne": EMPA["blue"],
    "grid": EMPA["light_grey"],
    "axis": EMPA["grey"],
}

# Empa theme font is Calibri; fall back to matplotlib's default where it is
# not installed (e.g. Linux), without a warning per text element.
_FONTS = {f.name for f in font_manager.fontManager.ttflist}
FONT = "Calibri" if "Calibri" in _FONTS else "DejaVu Sans"

STYLE = {
    "font.family": FONT,
    "font.size": 10,
    "axes.edgecolor": C["axis"],
    "axes.labelcolor": EMPA["text"],
    "xtick.color": EMPA["text"],
    "ytick.color": EMPA["text"],
    "axes.spines.top": False,
    "axes.spines.right": False,
    "lines.linewidth": 1.6,
}

# =====================================================================
# GENERAL HELPERS
# =====================================================================


def _site_label(site: str) -> str:
    """Legend label, e.g. 'Zurich (SMA)'."""
    return f"{site} ({prep.SITE_STATIONS[site]})"


def _footnote(variant: str) -> str:
    """Data source and variant, printed under every weather figure."""
    return (
        "Source: MeteoSwiss (2021), climate scenarios for future indoor climate, "
        f"SIA 2028 supplement, CC BY 4.0. Variant {variant}.\n"
        "Raw data in UTC, shown in local time (Europe/Zurich)."
    )


def _fmt_ax(ax) -> None:
    """Common look: horizontal grid only, no top/right spines."""
    ax.grid(axis="y", color=C["grid"], linewidth=0.6, zorder=0)
    ax.tick_params(length=0)


def _fmt_annual_ax(ax) -> None:
    """x axis = one model year, month ticks."""
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.set_xlim(pd.Timestamp(f"{prep.MODEL_YEAR}-01-01"),
                pd.Timestamp(f"{prep.MODEL_YEAR}-12-31"))
    _fmt_ax(ax)


def _finish(fig, legend_ax, variant: str, out: Path, name: str) -> None:
    """Shared legend on top, footnote at the bottom, then save / show / close."""
    handles, labels = legend_ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=len(labels),
               frameon=False, bbox_to_anchor=(0.5, 0.995))
    fig.text(0.01, 0.005, _footnote(variant), fontsize=7, color=C["axis"])
    fig.tight_layout(rect=(0, 0.05, 1, 0.93))
    if SAVE_FIGURES:
        path = Path(out) / f"{name}_{variant}.png"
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
# FIGURE 1 — Air temperature over the year
# =====================================================================


def plot_air_temperature(data: dict, variant: str, out: Path) -> None:
    print("Plotting: Air temperature …")
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for site, d in data.items():
        ax.plot(_daily_rolling(d["T_amb_degC"], "mean"),
                color=C[site], label=_site_label(site))
    ax.axhline(0, color=C["axis"], linestyle="--", linewidth=0.7)
    ax.set_title(f"Air temperature, daily mean ({ROLL_DAYS}-day rolling)",
                 loc="left", fontweight="bold")
    ax.set_ylabel("Air temperature [°C]")
    _fmt_annual_ax(ax)
    _finish(fig, ax, variant, out, "weather_air_temperature")


# =====================================================================
# FIGURE 2 — Global horizontal irradiation over the year
# =====================================================================


def plot_ghi(data: dict, variant: str, out: Path) -> None:
    print("Plotting: Global horizontal irradiation …")
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for site, d in data.items():
        kwh_per_h = d["GHI_W_m2"] / 1000  # hourly mean W/m² = Wh/m² in that hour
        ax.plot(_daily_rolling(kwh_per_h, "sum"),
                color=C[site], label=_site_label(site))
    ax.set_title(
        f"Global horizontal irradiation, daily sum ({ROLL_DAYS}-day rolling)",
        loc="left", fontweight="bold",
    )
    ax.set_ylabel("GHI [kWh/m² per day]")
    ax.set_ylim(bottom=0)
    _fmt_annual_ax(ax)
    _finish(fig, ax, variant, out, "weather_ghi")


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
                axes[i, j].plot(profile.index, profile.values, color=C[site],
                                marker="o", ms=3, label=_site_label(site))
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
    _finish(fig, axes[0, 0], variant, out, "weather_mean_days")


# =====================================================================
# MAIN
# =====================================================================


def main(variant: str = VARIANT, out: Path = OUTPUT_FOLDER) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    print(f"\n{'=' * 60}")
    print("  plotting.py")
    print(f"  Variant : {variant}")
    print(f"  Sites   : {prep.SITE_STATIONS}")
    print(f"  Output  : {out}")
    print(f"{'=' * 60}\n")

    data = load_weather_local(variant)

    with plt.rc_context(STYLE):
        if PLOT_AIR_TEMPERATURE:
            plot_air_temperature(data, variant, out)
        if PLOT_GHI:
            plot_ghi(data, variant, out)
        if PLOT_MEAN_DAYS:
            plot_mean_days(data, variant, out)

    print("\nAll done.")


if __name__ == "__main__":
    if not SHOW_FIGURES:
        matplotlib.use("Agg")  # files only, no window
    main()
