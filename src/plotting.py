"""Figures of model inputs and results.

Usage (from the repository root):

    python src/plotting.py weather                          # base-case climate
    python src/plotting.py weather --variant 2035_RCP85_1in10-warmsummer
    python src/plotting.py weather --out <folder>

Rules:
- input figures go to ``figures/`` by default (git-ignored); results figures
  go to ``<results folder>/plots/``. Generated figures are never committed:
  copy the final ones into the report;
- every figure carries its data source and variant in a footnote;
- model data are on a UTC axis (see src/prep.py); figures show local time.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # write files only, no window
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

import prep  # noqa: E402

FIGURES_DIR = prep.REPO_ROOT / "figures"

# --------------------------------------------------------------------------- #
# Style: one colour per site, fixed order, same in every figure                #
# --------------------------------------------------------------------------- #
SITE_COLORS = {"Zurich": "#257de0", "Lugano": "#f47230", "Lausanne": "#00b894"}
TXT, TXT2, GRID = "#191919", "#666666", "#e6e6e6"
STYLE = {
    "font.size": 9, "axes.edgecolor": TXT2, "axes.labelcolor": TXT,
    "xtick.color": TXT2, "ytick.color": TXT2, "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.6, "lines.linewidth": 1.6,
    "xtick.major.size": 0, "ytick.major.size": 0,
}
ROLL_DAYS = 7  # centred rolling mean for the annual weather plots


def _site_label(site: str) -> str:
    return f"{site} ({prep.SITE_STATIONS[site]})"


def _finish(fig, path: Path, legend_ax, footnote: str) -> None:
    """Shared legend on top, source footnote at the bottom, save as PNG."""
    handles, labels = legend_ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=len(labels),
               frameon=False, bbox_to_anchor=(0.5, 0.995))
    fig.text(0.01, 0.005, footnote, fontsize=7, color=TXT2)
    fig.tight_layout(rect=(0, 0.05, 1, 0.93))
    fig.savefig(path, dpi=200)
    plt.close(fig)
    print("wrote", path)


# --------------------------------------------------------------------------- #
# Weather inputs (data/raw/meteoswiss)                                         #
# --------------------------------------------------------------------------- #
def _weather_footnote(variant: str) -> str:
    return (
        "Source: MeteoSwiss (2021), climate scenarios for future indoor climate, "
        f"SIA 2028 supplement, CC BY 4.0. Variant {variant}.\n"
        "Raw data in UTC, shown in local time (Europe/Zurich)."
    )


def _load_weather_local(variant: str) -> dict[str, pd.DataFrame]:
    """Weather per site (prep.load_meteoswiss), indexed by local time."""
    data = {}
    for site, station in prep.SITE_STATIONS.items():
        w = prep.load_meteoswiss(station, variant)
        data[site] = w.set_index(w["time_utc"].dt.tz_convert(prep.LOCAL_TZ))
    return data


def _daily_rolling(series: pd.Series, how: str) -> pd.Series:
    """Daily mean or sum on local calendar days of MODEL_YEAR, then rolling mean.

    Local days of MODEL_YEAR: the first local hour (00:00 on 1 Jan) is not in
    the UTC data, the last UTC hour falls on 1 Jan of the next year and is
    dropped. Both are negligible for a daily plot.
    """
    d = getattr(series.resample("D"), how)()
    d = d[d.index.year == prep.MODEL_YEAR].tz_localize(None)
    return d.rolling(ROLL_DAYS, center=True, min_periods=1).mean()


def _annual_axis(ax) -> None:
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.set_xlim(pd.Timestamp(f"{prep.MODEL_YEAR}-01-01"),
                pd.Timestamp(f"{prep.MODEL_YEAR}-12-31"))


def plot_weather_air_temperature(data, variant: str, out: Path) -> None:
    """Daily mean air temperature [degC] over the year, one line per site."""
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for site, d in data.items():
        ax.plot(_daily_rolling(d["T_amb_degC"], "mean"),
                color=SITE_COLORS[site], label=_site_label(site))
    ax.set_title(f"Air temperature, daily mean ({ROLL_DAYS}-day rolling)",
                 loc="left", color=TXT)
    ax.set_ylabel("°C")
    _annual_axis(ax)
    _finish(fig, out / f"weather_air_temperature_{variant}.png", ax,
            _weather_footnote(variant))


def plot_weather_ghi(data, variant: str, out: Path) -> None:
    """Daily global horizontal irradiation [kWh/m^2/day] over the year."""
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for site, d in data.items():
        kwh_per_h = d["GHI_W_m2"] / 1000  # hourly mean W/m^2 = Wh/m^2 in that hour
        ax.plot(_daily_rolling(kwh_per_h, "sum"),
                color=SITE_COLORS[site], label=_site_label(site))
    ax.set_title(
        f"Global horizontal irradiation, daily sum ({ROLL_DAYS}-day rolling)",
        loc="left", color=TXT,
    )
    ax.set_ylabel("kWh/m² per day")
    ax.set_ylim(bottom=0)
    _annual_axis(ax)
    _finish(fig, out / f"weather_ghi_{variant}.png", ax, _weather_footnote(variant))


def plot_weather_mean_days(data, variant: str, out: Path) -> None:
    """Mean January and July day, local time: temperature (top), GHI (bottom)."""
    fig, ax = plt.subplots(2, 2, figsize=(10, 7))
    for site, d in data.items():
        for j, month in enumerate([1, 7]):
            sub = d[d.index.month == month]
            for i, col in enumerate(["T_amb_degC", "GHI_W_m2"]):
                profile = sub[col].groupby(sub.index.hour).mean()
                ax[i, j].plot(profile.index, profile.values, color=SITE_COLORS[site],
                              marker="o", ms=3, label=_site_label(site))
    for j, name in enumerate(["January", "July"]):
        ax[0, j].set_title(f"Air temperature, mean day in {name}", loc="left", color=TXT)
        ax[1, j].set_title(f"GHI, mean day in {name}", loc="left", color=TXT)
        ax[0, j].set_ylabel("°C")
        ax[1, j].set_ylabel("W/m²")
        ax[1, j].set_xlabel("hour of day, local time (Europe/Zurich)")
        for a in ax[:, j]:
            a.set_xticks(range(0, 24, 3))
            a.set_xlim(0, 23)
    # same GHI scale in January and July so they compare directly
    ymax = max(a.get_ylim()[1] for a in ax[1])
    for a in ax[1]:
        a.set_ylim(0, ymax)
    _finish(fig, out / f"weather_mean_days_{variant}.png", ax[0, 0],
            _weather_footnote(variant))


def plot_weather(variant: str = prep.BASE_VARIANT, out: Path = FIGURES_DIR) -> None:
    """All three weather-input figures for one climate variant."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    data = _load_weather_local(variant)
    with plt.rc_context(STYLE):
        plot_weather_air_temperature(data, variant, out)
        plot_weather_ghi(data, variant, out)
        plot_weather_mean_days(data, variant, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="figure", required=True)
    p_weather = sub.add_parser("weather", help="climate inputs of the three sites")
    p_weather.add_argument("--variant", default=prep.BASE_VARIANT,
                           help=f"MeteoSwiss variant (default {prep.BASE_VARIANT})")
    p_weather.add_argument("--out", type=Path, default=FIGURES_DIR,
                           help="output folder (default figures/, git-ignored)")
    args = parser.parse_args()
    if args.figure == "weather":
        plot_weather(args.variant, args.out)
