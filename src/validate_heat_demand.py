"""Brief 05: compare the spec 01 space-heating profile with measured data.

First comparison (Bea, 15 Dec 2026): S1 office, Zurich, against the measured
heating power of the NEST SolAce unit (meeting room / office, Empa Duebendorf).

    Heer et al. (2024), Sci Data 11, doi 10.1038/s41597-024-03292-2
    data: figshare 10.6084/m9.figshare.24551971 (SolAce), 1-min, Jul 2019 - Jul 2023

SolAce is a ~103 m2 research unit on a shared district plant, not a 1971-80
office, so ONLY SHAPES are compared (brief 05, references.md, candidate A):
every profile is divided by its own heating-season mean before comparing.
Annual level (kWh/m2a) and absolute peaks are not compared with this source.

Metrics (D-020, letters as in the brief):
  (b) energy signature: daily mean heating power vs daily mean outdoor
      temperature, both buildings with their own weather;
  (c) peak-to-average ratio (PAR) and normalised load-duration curve;
  (d) normalised mean week: mean of (weekday, local hour) over the heating
      season / heating-season mean.
No numeric pass/fail threshold is applied (not decided, brief 05).

Raw data (Bea downloads, local only, NOT committed: no licence is given on the
figshare record; the paper says the data "can be accessed and used for
research purposes"):

    data/raw/nest/solace/solace_<YYYY>-07-01_<YYYY+1>-07-01_wide_descId.csv

Run from the repository root:   python src/validate_heat_demand.py
Figures go to figures/05_validation/ (git-ignored).
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import empa_colors as ec
import prep

RAW_NEST = prep.REPO_ROOT / "data" / "raw" / "nest" / "solace"
OUT = prep.REPO_ROOT / "figures" / "05_validation"

SCENARIO = "S1"
STATION = "SMA"  # Zurich

# Heating season used for every normalisation (PROPOSAL, to confirm with Bea):
# October to April, the same calendar months for model and measurement.
# Sensitivity idea: days with daily mean outdoor temperature below 12 degC.
HEATING_MONTHS = [10, 11, 12, 1, 2, 3, 4]

# An hourly NEST value is kept only if at least this many of its 60 one-minute
# readings exist (data cleaning choice, ours; the dataset is already gap-checked
# by its authors).
MIN_MINUTES_PER_HOUR = 45

NEST_COLOR = ec.OKABE_ITO["orange"]
MODEL_COLOR = ec.SCENARIO[SCENARIO]


# --------------------------------------------------------------------------- #
# Data                                                                         #
# --------------------------------------------------------------------------- #
def load_solace(raw_dir: Path = RAW_NEST) -> pd.DataFrame:
    """Hourly SolAce heating power [kW] and outdoor temperature [degC], UTC index.

    NEST timestamps are local clock time: "The time is recorded in local time,
    i.e., European Central Time (UTC + 1 in winter and +2 in summer,
    respectively)." (Heer et al. 2024). Converted to UTC like every model input.
    """
    files = sorted(raw_dir.glob("solace_*_wide_descId.csv"))
    if not files:
        raise FileNotFoundError(f"No SolAce files in {raw_dir} (see module docstring)")
    parts = []
    for f in files:
        df = pd.read_csv(f, usecols=["time", "heating_power", "temp_amb"])
        t = pd.to_datetime(df["time"])
        # DST: readings in the repeated October hour (02:00-03:00) cannot be
        # assigned safely, so they are dropped (1 h per year); the skipped
        # March hour has no readings.
        t = t.dt.tz_localize(prep.LOCAL_TZ, ambiguous="NaT", nonexistent="NaT")
        df.index = t.dt.tz_convert("UTC")
        df = df[df.index.notna()]
        parts.append(df[["heating_power", "temp_amb"]])
    minute = pd.concat(parts).sort_index()
    minute = minute[~minute.index.duplicated()]
    hourly = minute.resample("h").mean()
    n = minute["heating_power"].resample("h").count()
    hourly.loc[n < MIN_MINUTES_PER_HOUR, "heating_power"] = np.nan
    hourly = hourly.rename(columns={"heating_power": "Q_H_kW", "temp_amb": "T_amb_degC"})
    hourly["Q_H_kW"] = hourly["Q_H_kW"].clip(lower=0.0)  # heating power is never negative
    # heating season label: Jul-Jun year, named by the autumn it starts in
    local = hourly.index.tz_convert(prep.LOCAL_TZ)
    hourly["season"] = np.where(local.month >= 7, local.year, local.year - 1)
    return hourly


def load_model(setback: bool = True, model: str | None = None) -> pd.DataFrame:
    """Spec 01 hourly space heating of S1 Zurich [kW] with its weather, UTC index.

    setback=False sets the setback depth to 0 K for every use (the spec 01
    "no setback" sensitivity). Used because SolAce runs ~22 degC day and night,
    every day of the week (setp_office, Dec-Feb hourly means 21.5-22.4 degC),
    so the like-for-like control comparison is the model without setback.
    model: "1R1C" or "5R1C"; None = prep.HEAT_MODEL.
    """
    if setback:
        profiles, _ = prep.simulate_heat_demand(SCENARIO, STATION, model=model)
    else:
        original = prep.building_parameters

        def no_setback(*args, **kwargs):
            p = original(*args, **kwargs)
            p["setback_K"] = {u: 0.0 for u in p["setback_K"]}
            return p

        with mock.patch.object(prep, "building_parameters", no_setback):
            profiles, _ = prep.simulate_heat_demand(SCENARIO, STATION, model=model)
    weather = prep.load_meteoswiss(STATION)
    df = pd.DataFrame(
        {
            "Q_H_kW": profiles["Q_H_kW"].to_numpy(),
            "T_amb_degC": weather["T_amb_degC"].to_numpy(),
        },
        index=prep.model_time_index(),
    )
    df["season"] = 0  # one synthetic year
    return df


# --------------------------------------------------------------------------- #
# Metrics                                                                      #
# --------------------------------------------------------------------------- #
def heating_season(df: pd.DataFrame) -> pd.DataFrame:
    local = df.index.tz_convert(prep.LOCAL_TZ)
    return df[np.isin(local.month, HEATING_MONTHS)]


def normalise(df: pd.DataFrame) -> pd.DataFrame:
    """Divide Q_H by its heating-season mean, separately for each season."""
    hs = heating_season(df)
    mean = hs.groupby("season")["Q_H_kW"].mean()
    out = df.copy()
    out["q"] = out["Q_H_kW"] / out["season"].map(mean)
    return out


def daily_signature(df: pd.DataFrame) -> pd.DataFrame:
    """(b) Daily mean normalised power vs daily mean outdoor temperature (local days)."""
    local = df.tz_convert(prep.LOCAL_TZ)
    d = local.resample("D").agg({"q": "mean", "T_amb_degC": "mean", "season": "first"})
    return d.dropna()


def par_and_duration(df: pd.DataFrame) -> tuple[pd.Series, dict[int, np.ndarray]]:
    """(c) PAR = max / mean hourly power in the heating season, and sorted q per season."""
    hs = heating_season(df).dropna(subset=["q"])
    par = hs.groupby("season")["Q_H_kW"].agg(lambda s: s.max() / s.mean())
    dur = {s: np.sort(g["q"].to_numpy())[::-1] for s, g in hs.groupby("season")}
    return par, dur


def mean_week(df: pd.DataFrame) -> pd.Series:
    """(d) Mean of q per (weekday, local hour) over the heating season, all seasons pooled."""
    hs = heating_season(df).dropna(subset=["q"]).tz_convert(prep.LOCAL_TZ)
    key = hs.index.dayofweek * 24 + hs.index.hour  # 0 = Monday 00:00 local
    return hs["q"].groupby(key).mean().reindex(range(168))


def weekend_ratio(week: pd.Series) -> float:
    """Mean q on Sat+Sun / mean q on Mon-Fri (descriptive only, no threshold)."""
    return week.iloc[120:].mean() / week.iloc[:120].mean()


# --------------------------------------------------------------------------- #
# Plot                                                                         #
# --------------------------------------------------------------------------- #
def plot(model: pd.DataFrame, nest: pd.DataFrame, out: Path = OUT,
         name: str = "S1_vs_nest_solace", model_note: str = "") -> Path:
    ec.register()  # colormaps first: ec.STYLE names "empa_blue"
    plt.rcParams.update(ec.STYLE)
    out.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    lab_m = f"Model {SCENARIO} Zurich (2035 DRY){model_note}"
    lab_n = "NEST SolAce measured (2019-2023)"

    # (b) energy signature
    ax = axes[0]
    for df, c, lab in ((nest, NEST_COLOR, lab_n), (model, MODEL_COLOR, lab_m)):
        d = daily_signature(df)
        ax.scatter(d["T_amb_degC"], d["q"], s=6, alpha=0.4, color=c, label=lab)
    ax.set_xlabel("Daily mean outdoor temperature [°C]")
    ax.set_ylabel("Daily mean heating / heating-season mean [-]")
    ax.set_title("(b) Energy signature")
    ax.grid(True)
    ax.legend(fontsize=8, markerscale=2)

    # (c) load duration
    ax = axes[1]
    for df, c, lab in ((nest, NEST_COLOR, lab_n), (model, MODEL_COLOR, lab_m)):
        par, dur = par_and_duration(df)
        for i, (s, q) in enumerate(dur.items()):
            x = np.linspace(0, 100, len(q))
            ax.plot(x, q, color=c, lw=1.2, alpha=0.8,
                    label=f"{lab}, PAR {par.min():.1f}-{par.max():.1f}" if i == 0 else None)
    ax.set_xlabel("Share of heating-season hours [%]")
    ax.set_ylabel("Hourly heating / heating-season mean [-]")
    ax.set_title("(c) Load duration (Oct-Apr)")
    ax.grid(True)
    ax.legend(fontsize=8)

    # (d) normalised mean week
    ax = axes[2]
    for df, c, lab in ((nest, NEST_COLOR, lab_n), (model, MODEL_COLOR, lab_m)):
        w = mean_week(df)
        ax.plot(range(168), w.to_numpy(), color=c, lw=1.4,
                label=f"{lab}, weekend/weekday {weekend_ratio(w):.2f}")
    ax.set_xticks(range(0, 168, 24), ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    ax.set_xlabel("Local time")
    ax.set_ylabel("Hourly heating / heating-season mean [-]")
    ax.set_title("(d) Mean week (Oct-Apr)")
    ax.grid(True)
    ax.legend(fontsize=7, loc="lower left")

    fig.text(0.01, 0.01,
             "Shapes only: each profile divided by its own Oct-Apr mean. "
             "SolAce = ~103 m² NEST research unit (Heer et al. 2024), not a 1971-80 office.",
             fontsize=7, color=ec.TEXT_LIGHT)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    path = out / f"{name}.png"
    fig.savefig(path, dpi=200)
    plt.close(fig)
    return path


def main() -> None:
    nest = normalise(load_solace())
    runs = {}
    for m in ("1R1C", "5R1C"):
        runs[f"{m}_base"] = (normalise(load_model(True, m)), f"S1_{m}_vs_nest_solace", f", {m}")
        runs[f"{m}_no_setback"] = (normalise(load_model(False, m)),
                                   f"S1_{m}_no_setback_vs_nest_solace", f", {m}, no setback")
    for key, (model, fig_name, note) in runs.items():
        print("Saved", plot(model, nest, name=fig_name, model_note=note))
    for name, df in [(k, v[0]) for k, v in runs.items()] + [("nest", nest)]:
        par, _ = par_and_duration(df)
        w = mean_week(df)
        hs = heating_season(df)
        print(f"{name:16s} heating-season hours with data: {hs['Q_H_kW'].notna().sum():6d}  "
              f"PAR per season: {par.round(2).to_dict()}  "
              f"weekend/weekday: {weekend_ratio(w):.2f}  "
              f"share of heating-season hours with Q_H > 0: {(hs['Q_H_kW'] > 0).mean():.2f}")


if __name__ == "__main__":
    main()
