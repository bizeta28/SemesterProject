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

import numpy as np
import pandas as pd
import pvlib

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_METEOSWISS = REPO_ROOT / "data" / "raw" / "meteoswiss"
METEOSWISS_METADATA = RAW_METEOSWISS / "Klimaszenarien-Raumklima_Metadata.csv"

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
        DHI_W_m2     diffuse horizontal irradiance [W/m^2]     (raw: str.diffus)
        DNI_W_m2     direct normal irradiance [W/m^2]          (raw: str.direkt)

    All raw values are hourly means. str.direkt is direct NORMAL irradiance:
    GHI = DHI + DNI * cos(zenith) closes with the sun position at mid-hour
    (checked 1 Dec 2026, see tests/test_prep.py).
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
    raw_cols = ["tre200h0", "gls", "str.diffus", "str.direkt"]
    if raw[raw_cols].isna().any().any():
        raise ValueError(f"{path.name}: missing temperature or irradiance values")

    df = pd.DataFrame(
        {
            "time_utc": expected,  # same hours, relabelled to MODEL_YEAR
            "T_amb_degC": raw["tre200h0"].to_numpy(),
            "GHI_W_m2": raw["gls"].to_numpy(),
            "DHI_W_m2": raw["str.diffus"].to_numpy(),
            "DNI_W_m2": raw["str.direkt"].to_numpy(),
        },
        index=pd.RangeIndex(1, N_HOURS + 1, name="t"),
    )
    return df


def station_location(station: str) -> tuple[float, float, float]:
    """(latitude [deg N], longitude [deg E], altitude [m a.s.l.]) of a station.

    Read from the MeteoSwiss metadata file shipped with the dataset
    (columns Breitengrad, Laengengrad, Stationshoehe; file is latin-1, ';').
    """
    meta = pd.read_csv(METEOSWISS_METADATA, sep=";", encoding="latin-1")
    row = meta.loc[meta["Abk."] == station]
    if len(row) != 1:
        raise ValueError(f"station {station!r} not found in {METEOSWISS_METADATA.name}")
    # columns 14, 17, 18 = altitude, latitude, longitude (names contain umlauts)
    alt, lat, lon = row.iloc[0, [14, 17, 18]].astype(float)
    return lat, lon, alt


# --------------------------------------------------------------------------- #
# Facade irradiance (spec 01, labels eq:costheta, eq:Ivert)                    #
# --------------------------------------------------------------------------- #
# Facade azimuth gamma_k, clockwise from north [deg] (spec: set K, gamma_k).
FACADE_AZIMUTH_DEG = {"N": 0.0, "E": 90.0, "S": 180.0, "W": 270.0}
GROUND_ALBEDO = 0.2  # rho^g [-], assumption (spec, "Weather" parameters)


def solar_position(station: str, variant: str = BASE_VARIANT) -> pd.DataFrame:
    """Sun position at mid-hour (t + 30 min, UTC), indexed by t = 1..8760.

    Returns zenith_deg (Z) and azimuth_deg (gamma_sun, clockwise from north).
    Mid-hour because the irradiance values are hourly means. Algorithm: NREL
    SPA (Reda & Andreas 2004) via pvlib. ``zenith`` is the geometric zenith;
    refraction is ignored (it only matters within ~1 deg of the horizon,
    where the irradiance is negligible).
    """
    lat, lon, alt = station_location(station)
    w = load_meteoswiss(station, variant)
    mid_hour = pd.DatetimeIndex(w["time_utc"]) + pd.Timedelta(minutes=30)
    sp = pvlib.solarposition.get_solarposition(
        mid_hour, lat, lon, altitude=alt, temperature=w["T_amb_degC"].to_numpy()
    )
    return pd.DataFrame(
        {"zenith_deg": sp["zenith"].to_numpy(), "azimuth_deg": sp["azimuth"].to_numpy()},
        index=w.index,
    )


def facade_irradiance(
    station: str, variant: str = BASE_VARIANT, albedo: float = GROUND_ALBEDO
) -> pd.DataFrame:
    """Irradiance on the four vertical facades I^vert_{s,k,t} [W/m^2].

    Isotropic-sky transposition (Liu & Jordan 1963), tilt 90 deg:
        cos(theta_k) = sin(Z) * cos(gamma_sun - gamma_k)                 (spec eq:costheta)
        I_k = DNI * max(0, cos(theta_k)) + DHI / 2 + albedo * GHI / 2     (spec eq:Ivert)
    The beam term is zero while the sun is below the horizon (Z >= 90 deg).
    Returns columns I_N_W_m2, I_E_W_m2, I_S_W_m2, I_W_W_m2, index t = 1..8760.
    """
    w = load_meteoswiss(station, variant)
    sun = solar_position(station, variant)
    zen = np.radians(sun["zenith_deg"].to_numpy())
    az_sun = np.radians(sun["azimuth_deg"].to_numpy())
    sun_up = sun["zenith_deg"].to_numpy() < 90.0

    sky_diffuse = 0.5 * w["DHI_W_m2"].to_numpy()  # half the sky dome
    ground = 0.5 * albedo * w["GHI_W_m2"].to_numpy()  # half the ground
    out = {}
    for k, gamma_k in FACADE_AZIMUTH_DEG.items():
        cos_theta = np.sin(zen) * np.cos(az_sun - np.radians(gamma_k))  # eq:costheta
        beam = w["DNI_W_m2"].to_numpy() * np.clip(cos_theta, 0.0, None) * sun_up
        out[f"I_{k}_W_m2"] = beam + sky_diffuse + ground  # eq:Ivert
    return pd.DataFrame(out, index=w.index)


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
        facades = facade_irradiance(station).sum() / 1000
        print(
            "          facades [kWh/m^2/a]: "
            + ", ".join(f"{c[2]} {v:4.0f}" for c, v in facades.items())
        )
