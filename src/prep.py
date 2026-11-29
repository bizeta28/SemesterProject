"""Turn files in data/raw/ into ehubx-format CSVs for the case folders.

Rules for every function in this module:

- read only from data/raw/, write only into cases/<case>/inputs/...;
- write the ehubx CSV layout (header rows, optional unit row, then values),
  see ehubx docs, "Input structure" > "csv files";
- temperatures in K (ehubx does not accept degC), units in the unit row.

Time convention (decided 29 Nov 2026)
-------------------------------------
ehubx has no timestamps, only a time index t = 1 ... 8760. In this project

    t = 1  <->  1 Jan 00:00-01:00 UTC of MODEL_YEAR,   t = 8760  <->  31 Dec 23:00 UTC.

Everything that enters the model is on this UTC axis. Profiles given in local
clock time (occupancy, opening hours, tariffs) must be shifted to UTC before
they are written; local time is used only in plots and reports
(``model_time_index().tz_convert(LOCAL_TZ)``).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_METEOSWISS = REPO_ROOT / "data" / "raw" / "meteoswiss"

MODEL_YEAR = 2035  # nominal year of the 2020-2049 DRY files; not a leap year
LOCAL_TZ = "Europe/Zurich"  # for plots and reports only
N_HOURS = 8760

# Base case (decided 29 Nov 2026): 2020-2049 climate, RCP8.5, design reference
# year. Sensitivity: "2035_RCP85_1in10-warmsummer".
BASE_VARIANT = "2035_RCP85_DRY"

# Model sites -> MeteoSwiss station (decided 29 Nov 2026).
SITE_STATIONS = {
    "Zurich": "SMA",  # Zurich / Fluntern, 556 m
    "Lugano": "LUG",  # Lugano, 273 m
    "Lausanne": "PUY",  # Pully, 456 m
}


# --------------------------------------------------------------------------- #
# Time axis                                                                    #
# --------------------------------------------------------------------------- #
def model_time_index() -> pd.DatetimeIndex:
    """Start of each model hour t = 1..8760, in UTC."""
    return pd.date_range(
        f"{MODEL_YEAR}-01-01 00:00", periods=N_HOURS, freq="h", tz="UTC"
    )


# --------------------------------------------------------------------------- #
# MeteoSwiss climate scenarios (data/raw/meteoswiss/README.md)                 #
# --------------------------------------------------------------------------- #
def load_meteoswiss(station: str, variant: str = BASE_VARIANT) -> pd.DataFrame:
    """Hourly weather of one station, indexed by model time t = 1..8760.

    Returns columns
        time_utc     start of the hour, UTC (raw timestamps are UTC)
        T_amb_degC   air temperature 2 m above ground [degC]   (raw: tre200h0)
        GHI_W_m2     global horizontal irradiance [W/m^2]      (raw: gls)

    Both raw values are hourly means.
    """
    path = RAW_METEOSWISS / f"{station}_{variant}.csv"
    raw = pd.read_csv(path)

    # The raw file must be one full non-leap year with no gaps.
    if len(raw) != N_HOURS:
        raise ValueError(f"{path.name}: {len(raw)} rows, expected {N_HOURS}")
    time_utc = pd.to_datetime(
        dict(
            year=raw["time.yy"],
            month=raw["time.mm"],
            day=raw["time.dd"],
            hour=raw["time.hh"],
        )
    ).dt.tz_localize("UTC")
    expected = model_time_index()
    fmt = "%m-%d %H"  # compare without the year: raw files carry 2035 or 2060
    if not (time_utc.dt.strftime(fmt).to_numpy() == expected.strftime(fmt)).all():
        raise ValueError(f"{path.name}: rows are not hourly from 1 Jan 00:00")
    if raw[["tre200h0", "gls"]].isna().any().any():
        raise ValueError(f"{path.name}: missing temperature or irradiance values")

    df = pd.DataFrame(
        {
            "time_utc": expected,  # same hours, relabelled to MODEL_YEAR
            "T_amb_degC": raw["tre200h0"].to_numpy(),
            "GHI_W_m2": raw["gls"].to_numpy(),
        },
        index=pd.RangeIndex(1, N_HOURS + 1, name="t"),
    )
    return df


# --------------------------------------------------------------------------- #
# ehubx writers                                                                #
# --------------------------------------------------------------------------- #
def _write_ehubx_csv(
    path: Path, headers: dict[str, list[str]], values: pd.DataFrame
) -> None:
    """Write the ehubx CSV layout: one header row per key, then t = 1..8760.

    ``headers`` maps header name (stage_id, ec_id, ..., unit) to one entry per
    value column; ``values`` has index t and one column per profile.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        for key, entries in headers.items():
            f.write(",".join([key, *entries]) + "\n")
        values.to_csv(f, header=False, lineterminator="\n")


def write_solar_irradiation(
    path: Path,
    ec_stations: dict[str, str],
    stage_ids: list[str],
    variant: str = BASE_VARIANT,
) -> pd.DataFrame:
    """Write ``renewables/solar_irradiation.csv`` [kW/m^2].

    ehubx keys irradiation by (stage, energy carrier), not by hub, so each site
    needs its own solar energy carrier: ``ec_stations`` maps that carrier id to
    the station, e.g. {"SOL_ZH": "SMA", "SOL_LU": "LUG", "SOL_LA": "PUY"}.
    The same weather year is used for every stage in ``stage_ids``.

    Irradiation is horizontal GHI (decided 29 Nov 2026): solar areas in
    solar_areas.csv are flat roof areas, so GHI x area is consistent.
    Unit: hourly mean in W/m^2 / 1000 = kWh/m^2 per hour = kW/m^2.
    """
    columns, stages, ecs = {}, [], []
    for s in stage_ids:
        for ec, station in ec_stations.items():
            ghi_kw_m2 = load_meteoswiss(station, variant)["GHI_W_m2"] / 1000.0
            columns[(s, ec)] = ghi_kw_m2.round(4)
            stages.append(s)
            ecs.append(ec)
    values = pd.DataFrame(columns)
    _write_ehubx_csv(
        path,
        {"stage_id": stages, "ec_id": ecs, "unit": ["kW/m^2"] * len(ecs)},
        values,
    )
    return values


def write_hp_source_temperature(
    path: Path,
    heat_pumps: list[tuple[str, str, str, str]],
    variant: str = BASE_VARIANT,
) -> pd.DataFrame:
    """Write a heat-pump profile file with ``temp_heat_in`` = ambient air [K].

    For air-source heat pumps: the heat source temperature is the outdoor air
    temperature of the site. ``heat_pumps`` lists (stage_id, hub_id, tech_id,
    station). The tech in techs.yaml points to this file with
    ``heatpump_params: profile_path``.
    """
    columns = {}
    for s, h, x, station in heat_pumps:
        t_amb_k = load_meteoswiss(station, variant)["T_amb_degC"] + 273.15
        columns[(s, h, x)] = t_amb_k.round(2)
    values = pd.DataFrame(columns)
    n = len(heat_pumps)
    _write_ehubx_csv(
        path,
        {
            "stage_id": [hp[0] for hp in heat_pumps],
            "hub_id": [hp[1] for hp in heat_pumps],
            "tech_id": [hp[2] for hp in heat_pumps],
            "profile_key": ["temp_heat_in"] * n,
            "unit": ["K"] * n,
        },
        values,
    )
    return values


if __name__ == "__main__":
    # Quick look at the base-case weather of the three sites.
    for site, station in SITE_STATIONS.items():
        w = load_meteoswiss(station)
        print(
            f"{site:9} {station}: T mean {w.T_amb_degC.mean():5.1f} degC, "
            f"min {w.T_amb_degC.min():5.1f}, max {w.T_amb_degC.max():5.1f}; "
            f"GHI {w.GHI_W_m2.sum() / 1000:6.0f} kWh/m^2/a"
        )
