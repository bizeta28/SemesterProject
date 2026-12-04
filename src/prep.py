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
# Building heat demand: 1R1C simulation (spec 01)                              #
# docs/formulation/01_building_heat_demand.tex; equation labels in comments.   #
# --------------------------------------------------------------------------- #
RAW = REPO_ROOT / "data" / "raw"
RAW_CEA = RAW / "cea"
RAW_PONGELLI = RAW / "pongelli"
RAW_GWR = RAW / "gwr"
RAW_CESARP = RAW / "cesarp"

# Constants (spec 01, "Constants and validation benchmark") ------------------
DT_H = 1.0  # time step [h]
RHO_C_AIR = 0.34  # volumetric heat capacity of air [Wh/(m^3 K)]
RHO_C_WATER = 1.16e-3  # volumetric heat capacity of water [kWh/(L K)]
T_HOT_WATER_C = 60.0  # hot water temperature [degC] (REHO Eq. 20)
T_COLD_WATER_C = 10.0  # cold water temperature [degC], same at all sites (simplification)
N_INF_DIVISOR = 20.0  # n_inf = n50 / N [-] (AIVC VIP 46, Sec. 2.2); sensitivity 10 to 30
B_F = 0.7  # ground reduction factor [-] (CEA B_F, citing SIA 380/1); no sensitivity
ERA_FACTOR = 0.85  # A_E = 0.85 * A_fp * n_fl [-] (Schneeberger et al. 2024, Sec. 2.2)
FACADE_SHARE = 0.25  # phi_k for N, E, S, W [-]: square footprint
TAU_MIN_H = 10.0  # stability check of the explicit Euler step: tau_b > 10 * dt

# Specific heat capacity per m^2 of A_E [J/(m^2 K)] (Zapparoli et al. 2025, Eq. 4).
C_MASS_J_M2K = {"light": 0.1e6, "medium": 0.3e6, "heavy": 0.5e6}

# Construction period (Pongelli MFH sheet name). Base 1971-1980; sensitivity "2011-2019".
BASE_PERIOD = "1971-1980"
# Construction period -> CEA construction type, which gives n50 and the window type (g, F_F).
# STANDARD5 and STANDARD6 both cover 2000-2040; STANDARD6 is Minergie, so it is not used.
CEA_CONSTRUCTION = {"1971-1980": "STANDARD3", "2011-2019": "STANDARD5"}

# Use types of the spec -> CEA use type (USE_TYPES.csv row, schedule file name).
CEA_USE = {"office": "OFFICE", "hospital": "HOSPITAL", "lab": "LAB"}

# Ventilation heat recovery efficiency eta_HR [-]. Base 0 for all use types
#: CEA gives 1971-1980 buildings window ventilation without heat recovery and 
# CESAR-P never enables it. 
# 
# Sensitivity "retrofitted ventilation unit": hospital 0.73, lab 0.68
# (EU 1253/2014, Annex III pt 2: minimum for non-residential units from 2018;
# 0.68 = run-around coil, lab exhaust must not mix with supply air).
ETA_HR = {"office": 0.0, "hospital": 0.0, "lab": 0.0}
ETA_HR_RETROFIT = {"office": 0.0, "hospital": 0.73, "lab": 0.68}  # sensitivity

# CESAR-P SIA 2024 nominal profile used for the setback depth of each use type.
# CESAR-P has no lab profile: lab uses the office depth (assumption); 
# Sensitivity 0 K (no setback)
CESARP_PROFILE = {
    "office": "SIA2024_OFFICE_nominal.csvy",
    "hospital": "SIA2024_HOSPITAL_nominal.csvy",
    "lab": "SIA2024_OFFICE_nominal.csvy",
}

# Reference buildings (spec 01, Eq. gwr). One synthetic building per scenario,
# identical at all three sites. "use_shares" = w_{b,u}.
#TODO: Extend to include different buildings per location in S2 and S3
# (S1 identical is ok but we could think of doing a reference set of GWR 
# data per canton so that is also differing)
GWR_CANTONS = ("ZH", "TI", "VD")
BUILDINGS = {
    "S1": {
        "label": "SME office",
        "use_shares": {"office": 1.0},
        # all existing offices built 1971-1980 in ZH, TI, VD
        "gwr_set": {"GKLAS": "1220", "GBAUP": "8015"},
    },
    "S2": {
        "label": "clinic",
        "use_shares": {"hospital": 1.0},
        # main buildings of Bethanien (ZH), Sant'Anna (Sorengo), Montchoisi (Lausanne)
        "gwr_egid": [3169928, 752203, 2119864],
        # none of the three has a plausible volume: storey height from all
        # existing hospitals (1264) built 1971-1980 in ZH, TI, VD
        "gwr_set_h": {"GKLAS": "1264", "GBAUP": "8015"},
    },
    "S3": {
        "label": "research building",
        # lab share 0.30 (assumed, area-weighted like CEA HOSPITAL); sensitivity 0 to 0.50
        "use_shares": {"office": 0.7, "lab": 0.3},
        # six ETH Hoenggerberg research buildings (1263) built 1971-1980
        "gwr_egid": [9011598, 302014316, 302014245, 302014310, 302014313, 302014323],
    },
}
STOREY_HEIGHT_RANGE_M = (2.0, 6.0)  # plausible GVOL/(GAREA*GASTW) [m]; others dropped


# Loaders ---------------------------------------------------------------------
def gwr_geometry(scenario: str) -> dict:
    """A_fp [m^2], n_fl [-], h [m] of the reference building (spec Eq. gwr).

    Medians over the GWR reference set; each median uses only buildings whose
    needed fields are filled and positive. n_fl is rounded half up. Returns
    also the number of buildings behind each median (n_A, n_fl_count, n_h).
    """
    spec = BUILDINGS[scenario]
    g = pd.read_csv(RAW_GWR / "gwr_extract.csv", dtype=str, keep_default_na=False)
    for col in ["EGID", "GAREA", "GVOL", "GASTW"]:
        g[col] = pd.to_numeric(g[col], errors="coerce")
    g = g[g["GSTAT"] == "1004"]  # existing buildings

    def select(by: dict) -> pd.DataFrame:
        m = g["GDEKT"].isin(GWR_CANTONS)
        for col, val in by.items():
            m &= g[col] == val
        return g[m]

    ref = select(spec["gwr_set"]) if "gwr_set" in spec else g[g["EGID"].isin(spec["gwr_egid"])]
    if "gwr_egid" in spec and len(ref) != len(spec["gwr_egid"]):
        raise ValueError(f"{scenario}: EGID(s) missing in gwr_extract.csv")
    ref_h = select(spec["gwr_set_h"]) if "gwr_set_h" in spec else ref

    area = ref["GAREA"][ref["GAREA"] > 0]
    storeys = ref["GASTW"][ref["GASTW"] > 0]
    ok = (ref_h["GAREA"] > 0) & (ref_h["GASTW"] > 0) & (ref_h["GVOL"] > 0)
    h = (ref_h["GVOL"] / (ref_h["GAREA"] * ref_h["GASTW"]))[ok]
    lo, hi = STOREY_HEIGHT_RANGE_M
    h = h[(h >= lo) & (h <= hi)]
    if min(len(area), len(storeys), len(h)) == 0:
        raise ValueError(f"{scenario}: no usable GWR building for a median")
    return {
        "A_fp_m2": float(area.median()),
        "n_fl": int(np.floor(storeys.median() + 0.5)),  # round half up
        "h_m": float(h.median()),
        "n_A": len(area),
        "n_fl_count": len(storeys),
        "n_h": len(h),
    }


def pongelli_envelope(period: str = BASE_PERIOD) -> dict:
    """U-values [W/(m^2 K)] and mass class of the
    Pongelli et al. (2023) multi-family archetype of ``period`` (medians).

    MFH archetype used as proxy for office, hospital and lab (no open
    non-residential archetype; assumption).
    """
    sheet = pd.read_excel(
        RAW_PONGELLI / "Multi Family House.xlsx", sheet_name=period, header=None
    )
    labels = sheet[0].astype(str).str.strip()
    median = dict(zip(labels, sheet[3]))  # column 3 = "fifty" (median)

    # Construction type: the row after "Heavy, Medium, Light, Very light" holds counts.
    i = labels[labels == "Heavy"].index[0]
    counts = dict(zip(sheet.loc[i, 0:3], sheet.loc[i + 1, 0:3].astype(float)))
    most_common = max(counts, key=counts.get)
    mass_class = {"Heavy": "heavy", "Medium": "medium", "Light": "light"}.get(most_common)
    if mass_class is None:
        raise ValueError(f"Pongelli {period}: most common type {most_common!r} has no c_m")

    return {
        "U_wall": float(median["Walls: U-value"]),
        "U_win": float(median["Windows: U-value"]),
        "U_roof": float(median["Roof: U-value"]),
        "U_floor": float(median["Floors: U-value"]),
        "mass_class": mass_class,
    }


# CEA window types that describe Swiss glazing. AS8-AS10 are Singapore buildings
# (HDB, NTU, SinBERBest) and NoRet is a placeholder; they are never matched.
CEA_SWISS_WINDOWS = [f"WINDOW_AS{i}" for i in range(1, 8)]


def cea_envelope(period: str = BASE_PERIOD, U_win: float | None = None) -> dict:
    """Window-to-wall ratio f_win [-], g [-], F_F [-] and n50 [1/h] from CEA.

    f_win and n50 come from the CEA construction type of ``period``. The
    window type (g, F_F) is the CEA Swiss type whose U_win is closest to the
    Pongelli U_win of the period (decided 1 Dec 2026): CEA's own window type
    for 1971-1980 is single glazing (U 4.8, g 0.85), which contradicts the
    Pongelli U_win = 1.8 (double glazing). Matching rule is ours.
    f_win and n50 have no source in CEA.
    """
    env = RAW_CEA / "ASSEMBLIES" / "ENVELOPE"
    const = pd.read_csv(RAW_CEA / "ARCHETYPES" / "CONSTRUCTION" / "CONSTRUCTION_TYPES.csv")
    row = const.set_index("const_type").loc[CEA_CONSTRUCTION[period]]
    wwr = row[["wwr_north", "wwr_east", "wwr_south", "wwr_west"]].astype(float)
    if wwr.nunique() != 1:
        raise ValueError(f"{period}: CEA wwr differs by orientation; spec assumes one value")
    windows = pd.read_csv(env / "ENVELOPE_WINDOW.csv").set_index("code").loc[CEA_SWISS_WINDOWS]
    if U_win is None:
        U_win = pongelli_envelope(period)["U_win"]
    win_code = (windows["U_win"] - U_win).abs().idxmin()
    win = windows.loc[win_code]
    leak = pd.read_csv(env / "ENVELOPE_TIGHTNESS.csv").set_index("code").loc[row["type_leak"]]
    return {
        # window-to-wall ratio, CEA by period (1971-1980: 0.25), no source in CEA
        "f_win": float(wwr.iloc[0]),
        "window_type": win_code,
        "U_win_cea": float(win["U_win"]),  # for the record only; U_win comes from Pongelli
        "g": float(win["G_win"]),
        "F_F": float(win["F_F"]),
        "n50": float(leak["n50"]),
    }


def cea_use(use: str) -> dict:
    """Use parameters of one spec use type from CEA USE_TYPES.csv (SIA 2024)."""
    row = pd.read_csv(RAW_CEA / "ARCHETYPES" / "USE" / "USE_TYPES.csv").set_index(
        "use_type"
    ).loc[CEA_USE[use]]
    return {
        "a_p": float(row["Occ_m2p"]),  # floor area per person [m^2/person]
        "q_p": float(row["Qs_Wp"]) / float(row["Occ_m2p"]),  # people, sensible [W/m^2]
        "q_app": float(row["Ea_Wm2"]),  # appliances [W/m^2]
        "q_li": float(row["El_Wm2"]),  # lighting [W/m^2]
        "theta_H_set": float(row["Ths_set_C"]),  # heating setpoint [degC]
        "theta_C_set": float(row["Tcs_set_C"]),  # cooling setpoint [degC]
        "V_e": float(row["Ve_lsp"]),  # outdoor air [L/(s person)]
        "v_dhw": float(row["Vww_ldp"]),  # hot water [L/(person d)]
    }


def cesarp_setback(use: str) -> float:
    """Setback depth Delta theta_sb [K] from the CESAR-P SIA 2024 nominal profile:
    occupied minus unoccupied heating setpoint (= max - min of the column),
    rounded to 0.1 K. The cooling setback must have the same depth (checked)."""
    path = RAW_CESARP / CESARP_PROFILE[use]
    lines = path.read_text().splitlines()
    data_start = [i for i, line in enumerate(lines) if line.strip() == "---"][1] + 1
    df = pd.read_csv(path, sep=";", skiprows=data_start)
    heat = df["heating_setpoint_schedule"]
    cool = df["cooling_setpoint_schedule"]
    depth_h = round(float(heat.max() - heat.min()), 1)
    depth_c = round(float(cool.max() - cool.min()), 1)
    if abs(depth_h - depth_c) > 0.1:
        raise ValueError(f"{path.name}: heating ({depth_h} K) and cooling ({depth_c} K) setbacks differ")
    return depth_h


def cea_monthly_multiplier(use: str) -> np.ndarray:
    """mu_{u,mo}: CEA monthly multiplier of one use type, Jan..Dec [-].

    0.8 in every month for office, hospital and lab (CEA gives no source).
    """
    row = pd.read_csv(
        RAW_CEA / "ARCHETYPES" / "USE" / "SCHEDULES" / "MONTHLY_MULTIPLIERS.csv"
    ).set_index("use_type").loc[CEA_USE[use]]
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return row[months].to_numpy(float)


def cea_schedule_utc(use: str) -> pd.DataFrame:
    """CEA schedules of one use type on the model time axis t = 1..8760 (UTC).

    CEA gives one Weekday, Saturday and Sunday profile in local clock time.
    For each UTC hour t we take the local clock hour (CET/CEST) and its day
    type, which is spec Eq. utc: sigma_t = sigma^loc_{t + delta_t}. No public
    holidays (CEA has none).

    The CEA monthly multiplier mu (spec Eqs. mu_occ, mu_el) is applied as in
    CEA's occupancy.py: occ and hw scaled whole, app and li only above their
    base load (minimum of the 72-hour profile). chi_H, chi_C are not scaled.
    Month = local calendar month.

    Returns columns occ, app, li, hw (fraction of peak) and chi_H, chi_C
    (1 if SETPOINT, 0 if SETBACK or OFF; OFF is treated as setback).
    """
    raw = pd.read_csv(
        RAW_CEA / "ARCHETYPES" / "USE" / "SCHEDULES" / "SCHEDULES_LIBRARY" / f"{CEA_USE[use]}.csv"
    ).set_index("hour")
    modes = set(raw["heating"]) | set(raw["cooling"])
    if not modes <= {"SETPOINT", "SETBACK", "OFF"}:
        raise ValueError(f"{use}: unknown schedule mode(s) {modes}")

    local = model_time_index().tz_convert(LOCAL_TZ)
    day_type = np.select(
        [local.dayofweek == 5, local.dayofweek == 6], ["Saturday", "Sunday"], "Weekday"
    )
    keys = [f"{d}_{h:02d}" for d, h in zip(day_type, local.hour)]
    s = raw.loc[keys]
    mu = cea_monthly_multiplier(use)[local.month - 1]  # [-] per hour
    base_app = float(raw["appliances"].min())  # night base load, not scaled
    base_li = float(raw["lighting"].min())
    return pd.DataFrame(
        {
            "occ": mu * s["occupancy"].to_numpy(float),  # Eq. mu_occ
            "app": base_app + mu * (s["appliances"].to_numpy(float) - base_app),  # Eq. mu_el
            "li": base_li + mu * (s["lighting"].to_numpy(float) - base_li),  # Eq. mu_el
            "hw": mu * s["hot_water"].to_numpy(float),  # Eq. mu_occ
            "chi_H": (s["heating"] == "SETPOINT").to_numpy(float),
            "chi_C": (s["cooling"] == "SETPOINT").to_numpy(float),
        },
        index=pd.RangeIndex(1, N_HOURS + 1, name="t"),
    )


def cea_hot_water_weekday_sum(use: str) -> float:
    """S^hw_u: sum of the hot-water schedule over one weekday [h] (spec Eq. Shw)."""
    raw = pd.read_csv(
        RAW_CEA / "ARCHETYPES" / "USE" / "SCHEDULES" / "SCHEDULES_LIBRARY" / f"{CEA_USE[use]}.csv"
    )
    return float(raw.loc[raw["hour"].str.startswith("Weekday_"), "hot_water"].sum())


# Parameters of one building --------------------------------------------------
def building_parameters(scenario: str, period: str = BASE_PERIOD) -> dict:
    """All time-independent parameters and derived quantities of building
    ``scenario`` (spec 01, Sections 2 and 3, Eqs. AE to Aroof, HT, nair, C)."""
    geo = gwr_geometry(scenario)
    env = pongelli_envelope(period)
    win = cea_envelope(period, env["U_win"])
    shares = BUILDINGS[scenario]["use_shares"]
    if abs(sum(shares.values()) - 1.0) > 1e-9:
        raise ValueError(f"{scenario}: use shares do not sum to 1")

    A_fp, n_fl, h = geo["A_fp_m2"], geo["n_fl"], geo["h_m"]
    P = 4.0 * np.sqrt(A_fp)  # perimeter of a square footprint [m]
    A_E = ERA_FACTOR * A_fp * n_fl  # Eq. AE [m^2]
    A_fac = P * h * n_fl  # Eq. Afac [m^2]
    A_wd = win["f_win"] * A_fac  # Eq. Awin [m^2]
    if A_wd > A_fac:
        raise ValueError(f"{scenario}: window area {A_wd:.0f} > facade area {A_fac:.0f} m^2")
    A_wl = A_fac - A_wd  # Eq. Awin [m^2]
    A_r = A_f = A_fp  # Eq. Aroof [m^2]
    V = A_fp * h * n_fl  # Eq. Aroof [m^3]

    # Eq. HT: transmission [kW/K]
    H_T = 1e-3 * (
        env["U_wall"] * A_wl
        + env["U_win"] * A_wd
        + env["U_roof"] * A_r
        + B_F * env["U_floor"] * A_f
    )
    # Eq. nair: infiltration and occupied-hours ventilation [1/h]
    n_inf = win["n50"] / N_INF_DIVISOR
    use = {u: cea_use(u) for u in shares}
    n_vent = {u: 3.6 * use[u]["V_e"] / (use[u]["a_p"] * h) for u in shares}
    # Eq. C: heat capacity [kWh/K]
    C = C_MASS_J_M2K[env["mass_class"]] * A_E / 3.6e6

    return {
        "scenario": scenario,
        "period": period,
        **geo,
        "P_m": P,
        "A_E_m2": A_E,
        "A_fac_m2": A_fac,
        "A_wd_m2": A_wd,
        "A_wl_m2": A_wl,
        "A_r_m2": A_r,
        "A_f_m2": A_f,
        "V_m3": V,
        **env,
        **win,
        "F_sh": 1.0 - win["F_F"],  # constant, no movable shading: cooling is an upper bound
        "H_T_kW_K": H_T,
        "n_inf_1_h": n_inf,
        "n_vent_1_h": n_vent,
        "C_kWh_K": C,
        "use_shares": shares,
        "use": use,
        "setback_K": {u: cesarp_setback(u) for u in shares},
        "eta_HR": {u: ETA_HR[u] for u in shares},
    }


# Simulation ------------------------------------------------------------------
def simulate_heat_demand(
    scenario: str,
    station: str,
    variant: str = BASE_VARIANT,
    period: str = BASE_PERIOD,
    power_limits: bool = True,  # design-load limits (Eqs. QHmax, QCmax); False = ideal controller
) -> tuple[pd.DataFrame, dict]:
    """Hourly space heating, space cooling and DHW demand of one building [kW].

    Returns (profiles, summary). ``profiles`` has index t = 1..8760 (UTC) and
    columns Q_H_kW, Q_C_kW, Q_DHW_kW, T_in_degC (start of hour), theta_H_degC,
    theta_C_degC, UA_kW_K, Q_int_kW, Q_sol_kW. ``summary`` holds the
    parameters, annual totals and the validation quantity q_sim (Eq. valid).
    """
    p = building_parameters(scenario, period)
    shares, use = p["use_shares"], p["use"]
    weather = load_meteoswiss(station, variant)
    T_amb = weather["T_amb_degC"].to_numpy()
    I_vert = facade_irradiance(station, variant)
    sched = {u: cea_schedule_utc(u) for u in shares}

    # Eq. HV and UA: heat-loss coefficient [kW/K], ventilation follows occupancy
    n_air = p["n_inf_1_h"] + sum(
        w * (1.0 - p["eta_HR"][u]) * p["n_vent_1_h"][u] * sched[u]["occ"].to_numpy()
        for u, w in shares.items()
    )
    H_V = 1e-3 * RHO_C_AIR * p["V_m3"] * n_air
    UA = p["H_T_kW_K"] + H_V

    # Eq. C: stability check of the explicit Euler step
    C = p["C_kWh_K"]
    tau = C / UA.max()
    if tau <= TAU_MIN_H * DT_H:
        raise ValueError(f"{scenario}: tau = {tau:.1f} h <= {TAU_MIN_H} dt, Euler step unstable")

    # Eq. Qint: internal gains [kW]
    Q_int = 1e-3 * p["A_E_m2"] * sum(
        w
        * (
            use[u]["q_p"] * sched[u]["occ"].to_numpy()
            + use[u]["q_app"] * sched[u]["app"].to_numpy()
            + use[u]["q_li"] * sched[u]["li"].to_numpy()
        )
        for u, w in shares.items()
    )
    # Eq. Qsol: solar gains through the windows [kW]
    I_mean = sum(FACADE_SHARE * I_vert[f"I_{k}_W_m2"].to_numpy() for k in FACADE_AZIMUTH_DEG)
    Q_sol = 1e-3 * p["g"] * p["F_sh"] * p["A_wd_m2"] * I_mean

    # Eq. thetaH, thetaC: setpoints of the use type with the largest share
    u_main = max(shares, key=shares.get)
    um, sb = use[u_main], p["setback_K"][u_main]
    chi_H = sched[u_main]["chi_H"].to_numpy()
    chi_C = sched[u_main]["chi_C"].to_numpy()
    theta_H = chi_H * um["theta_H_set"] + (1 - chi_H) * (um["theta_H_set"] - sb)
    theta_C = chi_C * um["theta_C_set"] + (1 - chi_C) * (um["theta_C_set"] + sb)

    gains = Q_int + Q_sol

    # Eqs. QHmax, QCmax: heating and cooling power limits = design loads [kW].
    # Heating: steady state at the occupied setpoint, coldest hour, no gains
    # (design practice does not credit gains). Cooling: largest steady-state
    # load at the occupied setpoint over the year, with the gains of that hour.
    # Without these limits the single node (which holds the full building mass)
    # is moved by the whole setback depth in one hour: S1 needed ~830 kW.
    if power_limits:
        Q_H_max = UA.max() * (um["theta_H_set"] - T_amb.min())
        Q_C_max = max(0.0, (UA * (T_amb - um["theta_C_set"]) + gains).max())
    else:
        Q_H_max = Q_C_max = np.inf

    def run_year(T_start: float):
        """Eqs. Tfree, QH, QC, Tnext for t = 1..8760; returns T_in (8761 values)."""
        T_in = np.empty(N_HOURS + 1)
        Q_H = np.empty(N_HOURS)
        Q_C = np.empty(N_HOURS)
        T_in[0] = T_start
        k = DT_H / C
        for i in range(N_HOURS):
            T_free = T_in[i] + k * (gains[i] - UA[i] * (T_in[i] - T_amb[i]))  # Eq. Tfree
            Q_H[i] = min(Q_H_max, max(0.0, (theta_H[i] - T_free) / k))  # Eq. QH
            Q_C[i] = min(Q_C_max, max(0.0, (T_free - theta_C[i]) / k))  # Eq. QC
            T_in[i + 1] = T_free + k * (Q_H[i] - Q_C[i])  # Eq. Tnext
        return T_in, Q_H, Q_C

    # Eq. warmup: first pass from theta_H at t = 1, keep only the second pass
    T_first, _, _ = run_year(theta_H[0])
    T_in, Q_H, Q_C = run_year(T_first[-1])

    # Eqs. Shw, VDHW, QDHW: domestic hot water [kW]
    V_dhw = sum(
        use[u]["v_dhw"]
        * (w * p["A_E_m2"] / use[u]["a_p"])  # persons of use type u
        * sched[u]["hw"].to_numpy()
        / cea_hot_water_weekday_sum(u)
        for u, w in shares.items()
    )  # [L/h]
    Q_DHW = RHO_C_WATER * V_dhw * (T_HOT_WATER_C - T_COLD_WATER_C)

    idx = pd.RangeIndex(1, N_HOURS + 1, name="t")
    profiles = pd.DataFrame(
        {
            "Q_H_kW": Q_H,
            "Q_C_kW": Q_C,
            "Q_DHW_kW": Q_DHW,
            "T_in_degC": T_in[:-1],
            "theta_H_degC": theta_H,
            "theta_C_degC": theta_C,
            "UA_kW_K": UA,
            "Q_int_kW": Q_int,
            "Q_sol_kW": Q_sol,
        },
        index=idx,
    )
    A_E = p["A_E_m2"]
    summary = {
        **p,
        "station": station,
        "variant": variant,
        "tau_min_h": tau,
        "warmup_T_start_degC": T_first[-1],
        # Eq. valid: no benchmark yet (q_ref open), so only q_sim is reported
        "q_sim_H_kWh_m2a": Q_H.sum() * DT_H / A_E,
        "q_sim_C_kWh_m2a": Q_C.sum() * DT_H / A_E,
        "q_sim_DHW_kWh_m2a": Q_DHW.sum() * DT_H / A_E,
        "Q_H_peak_kW": Q_H.max(),
        "Q_C_peak_kW": Q_C.max(),
        "Q_DHW_peak_kW": Q_DHW.max(),
        "Q_H_max_kW": Q_H_max,
        "Q_C_max_kW": Q_C_max,
        # hours where the limit stops the controller from reaching the setpoint
        # by the end of the hour (by more than 0.5 K)
        "hours_below_theta_H": int((theta_H - T_in[1:] > 0.5).sum()),
        "hours_above_theta_C": int((T_in[1:] - theta_C > 0.5).sum()),
    }
    return profiles, summary


# Non-IT electricity (spec 02) -------------------------------------------------
def electricity_demand(scenario: str, period: str = BASE_PERIOD) -> tuple[pd.DataFrame, dict]:
    """Hourly non-IT electricity demand of one building [kW] (spec 02).

    Appliances and lighting only, with the same CEA peak powers and UTC
    schedules as the internal gains of spec 01 (Eq. Qint). No weather input, so
    the result is the same at all three sites. Not included (decided 2 Dec 2026):
    daylight dependence of lighting, ventilation fans (window ventilation in the
    base case), auxiliary pumps, lab process electricity (CEA Epro, parked).

    Returns (profiles, summary). ``profiles`` has index t = 1..8760 (UTC) and
    columns P_app_kW, P_li_kW, P_el_kW. ``summary`` holds annual totals and
    the specific values e_app, e_li [kWh/(m^2 a)] of Eq. annual.
    """
    p = building_parameters(scenario, period)
    shares, use, A_E = p["use_shares"], p["use"], p["A_E_m2"]
    sched = {u: cea_schedule_utc(u) for u in shares}

    # Eqs. Papp, Pli, Pel [kW]
    P_app = 1e-3 * A_E * sum(
        w * use[u]["q_app"] * sched[u]["app"].to_numpy() for u, w in shares.items()
    )
    P_li = 1e-3 * A_E * sum(
        w * use[u]["q_li"] * sched[u]["li"].to_numpy() for u, w in shares.items()
    )
    P_el = P_app + P_li

    profiles = pd.DataFrame(
        {"P_app_kW": P_app, "P_li_kW": P_li, "P_el_kW": P_el},
        index=pd.RangeIndex(1, N_HOURS + 1, name="t"),
    )
    summary = {
        "scenario": scenario,
        "A_E_m2": A_E,
        "use_shares": shares,
        # Eq. annual
        "e_app_kWh_m2a": P_app.sum() * DT_H / A_E,
        "e_li_kWh_m2a": P_li.sum() * DT_H / A_E,
        "e_el_kWh_m2a": P_el.sum() * DT_H / A_E,
        "E_el_MWh_a": P_el.sum() * DT_H / 1e3,
        "P_el_peak_kW": P_el.max(),
        "P_el_min_kW": P_el.min(),
    }
    return profiles, summary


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

    # Heat demand of the nine reference buildings (spec 01), base case.
    print("\nHeat demand [kWh/(m^2 a)] and peaks [kW]")
    for scenario in BUILDINGS:
        for site, station in SITE_STATIONS.items():
            _, s = simulate_heat_demand(scenario, station)
            print(
                f"{scenario} {site:9} A_E {s['A_E_m2']:6.0f} m^2: "
                f"heat {s['q_sim_H_kWh_m2a']:5.1f}, cool {s['q_sim_C_kWh_m2a']:5.1f}, "
                f"DHW {s['q_sim_DHW_kWh_m2a']:5.1f}; peaks {s['Q_H_peak_kW']:5.0f} / "
                f"{s['Q_C_peak_kW']:5.0f}; hours >0.5 K below heating setpoint "
                f"{s['hours_below_theta_H']}"
            )
