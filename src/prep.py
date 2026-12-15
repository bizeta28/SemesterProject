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

# Calendar year of the time axis (decided 7 Dec 2026): the system represents
# ~2027 (tariffs 2027), so weekdays, DST dates and tariff windows follow the 2027
# calendar. The weather is a synthetic design reference year for 2020-2049
# (nominal 2035); it has no weekdays, so it is simply relabelled to this year.
# Not a leap year.
MODEL_YEAR = 2027
LOCAL_TZ = "Europe/Zurich"  # plots, reports, tariff windows (spec 03)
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
# docs/formulation/inputs/01_building_heat_demand.tex; equation labels in      #
# comments.                                                                    #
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

# Building model switch (spec 01). "1R1C" = Section 4 (the approved spec, default);
# "5R1C" = Section 5, the proposed ISO 13790 / SIA 2044 network (not yet approved).
HEAT_MODEL = "1R1C"

# 5R1C constants (spec 01, Section 5, "New parameters"); values from ISO 13790 Annex C /
# SIA 2044 as implemented in CEA (commit 6689057), cea/demand/constants.py and rc_model_SIA.py.
LAMBDA_T = 4.5  # A_t / A_E [-], internal surface area per m^2 floor
LAMBDA_M_LIGHT_MAX_J_M2K = 165e3  # c_m up to this value -> light, Lambda_m 2.5; above -> 3.2
LAMBDA_M = {"light": 2.5, "heavy": 3.2}  # A_m / A_E [-] (CEA lookup_effective_mass_area_factor)
H_IS_W_M2K = 3.45  # air node - surface node [W/(m^2 K)]
H_MS_W_M2K = 9.1  # mass node - surface node [W/(m^2 K)]
H_IC_W_M2K = 9.1  # total internal heat transfer coefficient [W/(m^2 K)]
F_SA = 0.1  # share of the solar gains that goes to the air node [-]
F_RAD = {"p": 0.5, "app": 0.2, "li": 0.7}  # radiative share of people, appliances, lighting [-]
Q_TEST_W_M2 = 10.0  # test power of the controller per m^2 A_E [W/m^2] (SIA 2044 Eq. 64)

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

# Setback (D-022, D-023, Bea 15 Dec 2026): NO setback in the base, all scenarios.
# Reason: brief 05 shape comparison with measured NEST SolAce heating (no
# setback, ~22 degC 24/7): the model with setback gave PAR 7.1 and weekend/weekday
# 0.28 vs measured 3.6-5.7 and 1.02; without setback 3.9 and 1.03.
# SENSITIVITY: SETBACK = True -> CESAR-P depths below (office/lab 3 K); also 9 K
# (CEA) in the plotting tornado. To be discussed with the supervisors.
SETBACK = False

# CESAR-P SIA 2024 nominal profile used for the setback depth of each use type
# (only used when SETBACK = True). CESAR-P has no lab profile: lab uses the
# office depth (assumption).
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
        [local.day_of_week == 5, local.day_of_week == 6], ["Saturday", "Sunday"], "Weekday"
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
        "setback_K": {u: cesarp_setback(u) if SETBACK else 0.0 for u in shares},  # D-022
        "eta_HR": {u: ETA_HR[u] for u in shares},
    }


def rc5_parameters(p: dict) -> dict:
    """Areas, conductances [kW/K] and gain distribution factors of the 5R1C
    network (spec 01, Section 5, Eqs. Hwop, At, Hac, Hmc, Hem, fdist).

    ``p`` is the output of building_parameters(). H_ea = H_V varies by hour
    and is computed in the simulation (Eq. Hea).
    """
    A_E, A_wd = p["A_E_m2"], p["A_wd_m2"]
    H_w = 1e-3 * p["U_win"] * A_wd  # Eq. Hwop: windows, no thermal mass
    H_op = p["H_T_kW_K"] - H_w  # Eq. Hwop: walls, roof, floor (opaque)
    c_m = C_MASS_J_M2K[p["mass_class"]]
    lam_m = LAMBDA_M["light"] if c_m <= LAMBDA_M_LIGHT_MAX_J_M2K else LAMBDA_M["heavy"]
    A_t = LAMBDA_T * A_E  # Eq. At
    A_m = lam_m * A_E  # Eq. At
    H_ac = 1e-3 * H_IS_W_M2K * A_t  # Eq. Hac
    H_mc = 1e-3 * H_MS_W_M2K * A_m  # Eq. Hmc
    if not H_op < H_mc:
        raise ValueError(f"{p['scenario']}: H_op {H_op:.2f} >= H_mc {H_mc:.2f} kW/K, H_em undefined")
    H_em = 1.0 / (1.0 / H_op - 1.0 / H_mc)  # Eq. Hem: H_em in series with H_mc = H_op

    # Eq. fdist: distribution factors; the H_w terms are the part lost through the windows
    A_w_eq = 1e3 * H_w / H_IC_W_M2K  # [m^2]
    f = {
        "f_ic": (A_t - A_m - A_w_eq) / A_t,
        "f_im": A_m / A_t,
        "f_sc": (A_t - A_m - A_wd - A_w_eq) / (A_t - A_wd),
        "f_sm": A_m / (A_t - A_wd),
    }
    if not all(0.0 <= v <= 1.0 for v in f.values()):
        raise ValueError(f"{p['scenario']}: gain distribution factor outside [0, 1]: {f}")
    return {"H_w_kW_K": H_w, "H_op_kW_K": H_op, "Lambda_m": lam_m, "A_t_m2": A_t,
            "A_m_m2": A_m, "H_ac_kW_K": H_ac, "H_mc_kW_K": H_mc, "H_em_kW_K": H_em, **f}


def rc5_hour(theta_m_prev: float, Phi: float, T_e: float, H_ea: float, Phi_a: float,
             Phi_c: float, Phi_m: float, r: dict, C: float) -> tuple[float, float, float]:
    """One hour of the 5R1C network (spec 01, Eqs. H123 to thetaa).

    Phi [kW] is the net heating power on the air node (> 0 heating, < 0 cooling).
    Returns (theta_m at the end of the hour, theta_c and theta_a as hourly means) [degC].
    """
    H_ac, H_w, H_mc, H_em = r["H_ac_kW_K"], r["H_w_kW_K"], r["H_mc_kW_K"], r["H_em_kW_K"]
    H_1 = 1.0 / (1.0 / H_ea + 1.0 / H_ac)  # Eq. H123
    H_2 = H_1 + H_w
    H_3 = 1.0 / (1.0 / H_2 + 1.0 / H_mc)
    air = H_1 * ((Phi_a + Phi) / H_ea + T_e)  # recurring term of Eqs. Phimtot, thetac
    Phi_m_tot = Phi_m + H_em * T_e + H_3 / H_2 * (Phi_c + H_w * T_e + air)  # Eq. Phimtot
    k = C / DT_H  # [kW/K]
    theta_m = (theta_m_prev * (k - 0.5 * (H_3 + H_em)) + Phi_m_tot) / (k + 0.5 * (H_3 + H_em))  # Eq. thetam
    theta_m_mean = 0.5 * (theta_m + theta_m_prev)
    theta_c = (H_mc * theta_m_mean + Phi_c + H_w * T_e + air) / (H_mc + H_w + H_1)  # Eq. thetac
    theta_a = (H_ac * theta_c + H_ea * T_e + Phi_a + Phi) / (H_ac + H_ea)  # Eq. thetaa
    return theta_m, theta_c, theta_a


# Simulation ------------------------------------------------------------------
def simulate_heat_demand(
    scenario: str,
    station: str,
    variant: str = BASE_VARIANT,
    period: str = BASE_PERIOD,
    power_limits: bool = True,  # design-load limits (Eqs. QHmax, QCmax); False = ideal controller
    model: str | None = None,  # "1R1C" or "5R1C"; None = HEAT_MODEL
) -> tuple[pd.DataFrame, dict]:
    """Hourly space heating, space cooling and DHW demand of one building [kW].

    Returns (profiles, summary). ``profiles`` has index t = 1..8760 (UTC) and
    columns Q_H_kW, Q_C_kW, Q_DHW_kW, T_in_degC, theta_H_degC, theta_C_degC,
    UA_kW_K, Q_int_kW, Q_sol_kW. T_in_degC is the indoor temperature at the
    start of the hour for 1R1C and the hourly mean air temperature for 5R1C.
    5R1C adds theta_m_degC (mass, end of hour), theta_c_degC (surfaces, hourly
    mean) and Q_gain_net_kW (gains that reach the three nodes, Eqs. Phia to
    Phim). ``summary`` holds the parameters, annual totals and the validation
    quantity q_sim (Eq. valid).
    """
    model = HEAT_MODEL if model is None else model
    if model not in ("1R1C", "5R1C"):
        raise ValueError(f"model must be '1R1C' or '5R1C', not {model!r}")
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
    if model == "1R1C" and tau <= TAU_MIN_H * DT_H:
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
    # The three terms of Eq. Qint separately (people, appliances, lighting) [kW]; 5R1C only
    Q_part = {
        g: 1e-3 * p["A_E_m2"] * sum(w * use[u][f"q_{g}"] * sched[u][g if g != "p" else "occ"].to_numpy()
                                     for u, w in shares.items())
        for g in ("p", "app", "li")
    }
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

    if model == "1R1C":
        # Eq. warmup: first pass from theta_H at t = 1, keep only the second pass
        T_first, _, _ = run_year(theta_H[0])
        T_in, Q_H, Q_C = run_year(T_first[-1])
        T_report = T_in[:-1]  # start of hour
        T_air_end = T_in[1:]  # end of hour, what the controller targets
        T_start = T_first[-1]
        extra = {}
    else:
        r = rc5_parameters(p)
        # Eqs. Phia, Phic, Phim: gains split to air, surface and mass node [kW]
        Q_rad = sum(F_RAD[g] * Q_part[g] for g in F_RAD)
        Phi_a = F_SA * Q_sol + Q_int - Q_rad
        Phi_c = r["f_ic"] * Q_rad + (1.0 - F_SA) * r["f_sc"] * Q_sol
        Phi_m = r["f_im"] * Q_rad + (1.0 - F_SA) * r["f_sm"] * Q_sol
        Phi_10 = 1e-3 * Q_TEST_W_M2 * p["A_E_m2"]  # controller test power [kW]

        def run_year_5r1c(theta_m0: float):
            """Controller of spec 01, Section 5 (SIA 2044 Eq. 64) for t = 1..8760."""
            th_m = np.empty(N_HOURS + 1)
            th_c = np.empty(N_HOURS)
            th_a = np.empty(N_HOURS)
            Q_H = np.zeros(N_HOURS)
            Q_C = np.zeros(N_HOURS)
            th_m[0] = theta_m0
            for i in range(N_HOURS):
                args = (T_amb[i], H_V[i], Phi_a[i], Phi_c[i], Phi_m[i], r, C)
                _, _, a0 = rc5_hour(th_m[i], 0.0, *args)  # step 1: free-floating
                if a0 < theta_H[i] or a0 > theta_C[i]:
                    target = theta_H[i] if a0 < theta_H[i] else theta_C[i]
                    _, _, a10 = rc5_hour(th_m[i], Phi_10, *args)
                    Phi_un = Phi_10 * (target - a0) / (a10 - a0)  # step 2: Eq. Phiun
                    Q_H[i] = min(Q_H_max, max(0.0, Phi_un))  # step 3: plant limits
                    Q_C[i] = min(Q_C_max, max(0.0, -Phi_un))
                # step 4: state with the power actually delivered
                th_m[i + 1], th_c[i], th_a[i] = rc5_hour(th_m[i], Q_H[i] - Q_C[i], *args)
            return th_m, th_c, th_a, Q_H, Q_C

        # Initial condition (warm-up): first pass from theta_m = theta_H at t = 1
        th_m_first = run_year_5r1c(theta_H[0])[0]
        th_m, th_c, th_a, Q_H, Q_C = run_year_5r1c(th_m_first[-1])
        T_report = T_air_end = th_a  # hourly mean air temperature
        T_start = th_m_first[-1]
        extra = {"theta_m_degC": th_m[1:], "theta_c_degC": th_c,
                 "Q_gain_net_kW": Phi_a + Phi_c + Phi_m}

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
            "T_in_degC": T_report,
            "theta_H_degC": theta_H,
            "theta_C_degC": theta_C,
            "UA_kW_K": UA,
            "Q_int_kW": Q_int,
            "Q_sol_kW": Q_sol,
            **extra,
        },
        index=idx,
    )
    A_E = p["A_E_m2"]
    summary = {
        **p,
        **(r if model == "5R1C" else {}),
        "model": model,
        "station": station,
        "variant": variant,
        "tau_min_h": tau,
        "warmup_T_start_degC": T_start,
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
        # (1R1C: end of hour; 5R1C: hourly mean air) by more than 0.5 K
        "hours_below_theta_H": int((theta_H - T_air_end > 0.5).sum()),
        "hours_above_theta_C": int((T_air_end - theta_C > 0.5).sum()),
        "hours_at_Q_H_max": int(np.isclose(Q_H, Q_H_max).sum()),
        "hours_at_Q_C_max": int(np.isclose(Q_C, Q_C_max).sum()),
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


def write_demands(path: Path, demands: dict[tuple[str, str, str], pd.Series]) -> pd.DataFrame:
    """Write the ehubx demand profile file [kW] (basic/profiles, listed in demands.yaml).

    ``demands`` maps (ec_id, stage_id, hub_id) to an hourly series on the model
    axis t = 1..8760 [kW]. Header rows as in the ehubx demo: ec_id, stage_id,
    hub_id, unit.
    """
    values = pd.DataFrame({k: v.to_numpy() for k, v in demands.items()},
                          index=pd.RangeIndex(1, N_HOURS + 1, name="t")).round(3)
    keys = list(demands)
    _write_ehubx_csv(
        path,
        {
            "ec_id": [k[0] for k in keys],
            "stage_id": [k[1] for k in keys],
            "hub_id": [k[2] for k in keys],
            "unit": ["kW"] * len(keys),
        },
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


# --------------------------------------------------------------------------- #
# Hourly COP of the air-source heat pump HP_air (spec 05,                      #
# docs/formulation/inputs/05_air_source_hp_cop)                                #
# --------------------------------------------------------------------------- #
# Method: Vosa et al. (2026), MethodsX 17:104120, Mode A Steps 1-3. Only the
# numbers below are taken from their Zenodo deposit (doi 10.5281/zenodo.20627396,
# CC BY 4.0); the deposit itself is not in this repository.

# Population COP curve, all-data fit: fixed effects of
# models/model_7_log_invsqrt_mixed_alldata.json (spec Table beta).
COP_BETA2 = 7.260157513699887  # constant [-]
COP_BETA0 = -1.8527861574616453  # coefficient of ln(dT) [-]
COP_BETA1 = 18.046318956580617  # coefficient of 1/sqrt(dT) [-]
# Lift clamped to the fitted range [K] (spec Eq. dT; our addition, decided 8 Dec 2026).
DT_MIN_K, DT_MAX_K = 10.9, 77.0

T_SUP_DESIGN_C = 55.0  # design supply temperature [degC], radiators 1971-80; sensitivity 35 (retrofit)
T_PIN_C = 20.0  # heating-curve end point, T_sup = T_amb [degC] ([1], Step 1)

# EN 14825 Average zone (Reg. (EU) 811/2013, Annex VII, Table 12; spec Table bins).
T_DESIGN_EN_C = -10.0  # design temperature of the Average zone [degC]
T_BAL_C = 16.0  # balance point of the part-load ratio [degC]
EN14825_AVERAGE_BINS = pd.Series(  # bin temperature T_j [degC] -> hours h_j [h], 4910 h
    [1, 25, 23, 24, 27, 68, 91, 89, 165, 173, 240, 280, 320,
     357, 356, 303, 330, 326, 348, 335, 315, 215, 169, 151, 105, 74],
    index=np.arange(-10.0, 16.0),
)

# Target SCOP: declared SCOP of the deduplicated Keymark air-to-water units,
# Average zone (spec Table alpha). Computed once from the deposit
# (scop_validation/scop_batch_airwater_complete.csv joined to the unique
# products of training_data/cop_training_data.csv).
SCOP_TARGET = {
    55.0: {"median": 3.41, "P25": 3.28, "P10": 3.20},  # n = 3244
    35.0: {"median": 4.62, "P25": 4.47, "P10": 4.19},  # n = 3279
}
SCOP_STATISTIC = "median"  # base (Vosa et al. preprint, Table 5); sensitivity "P25", stress test "P10"

# Field-performance factor (spec Section "Field-performance factor", decided 8 Dec 2026):
# 0.8 within 0.76 (O'Hegarty et al. 2022) to 0.93 (Brudermueller et al. 2025);
# sensitivity 1.0 (certified level).
F_FIELD = 0.8


def heating_curve(T_amb_C, T_design_C: float, T_sup_design_C: float = T_SUP_DESIGN_C) -> np.ndarray:
    """Supply temperature T_sup [degC], spec Eq. Tsup.

    Linear from (T_design, T_sup_design) to (T_PIN, T_PIN), clamped to that range.
    """
    T = np.asarray(T_amb_C, dtype=float)
    T_sup = T_PIN_C + (T_sup_design_C - T_PIN_C) * (T_PIN_C - T) / (T_PIN_C - T_design_C)
    return np.clip(T_sup, T_PIN_C, T_sup_design_C)


def hp_lift(T_amb_C, T_design_C: float, T_sup_design_C: float = T_SUP_DESIGN_C) -> np.ndarray:
    """Temperature lift dT = T_sup - T_amb [K], clamped to [DT_MIN_K, DT_MAX_K], spec Eq. dT."""
    T = np.asarray(T_amb_C, dtype=float)
    return np.clip(heating_curve(T, T_design_C, T_sup_design_C) - T, DT_MIN_K, DT_MAX_K)


def cop_population(dT_K) -> np.ndarray:
    """Population COP [-] at lift dT [K], spec Eq. pop: max(1, b2 + b0 ln dT + b1 / sqrt dT)."""
    dT = np.asarray(dT_K, dtype=float)
    return np.maximum(1.0, COP_BETA2 + COP_BETA0 * np.log(dT) + COP_BETA1 / np.sqrt(dT))


def scop_shape(T_sup_design_C: float = T_SUP_DESIGN_C) -> float:
    """SCOP of the unscaled population curve over the EN 14825 Average bins, spec Eq. shape.

    Uses the zone's own design temperature (-10 degC) in both the part-load
    ratio (Eq. pl) and the heating curve, as in the authors' anchoring_bins().
    55 degC -> 3.4124, 35 degC -> 4.7389.
    """
    T_j = EN14825_AVERAGE_BINS.index.to_numpy()
    h_j = EN14825_AVERAGE_BINS.to_numpy(dtype=float)
    pl_j = (T_j - T_BAL_C) / (T_DESIGN_EN_C - T_BAL_C)  # Eq. pl, > 0 for all bins (T_j <= 15)
    cop_j = cop_population(hp_lift(T_j, T_DESIGN_EN_C, T_sup_design_C))
    return float((h_j * pl_j).sum() / (h_j * pl_j / cop_j).sum())


def cop_alpha(
    T_sup_design_C: float = T_SUP_DESIGN_C,
    statistic: str = SCOP_STATISTIC,
    f_field: float = F_FIELD,
) -> float:
    """Anchoring factor alpha = f_field * SCOP_target / SCOP_shape [-], spec Eq. alpha.

    Closed form: valid because alpha * COP_pop > 1 in all bins (spec Step 3).
    Base (55 degC, median, f 0.8): 0.8 * 3.41 / 3.4124 = 0.799.
    """
    return f_field * SCOP_TARGET[T_sup_design_C][statistic] / scop_shape(T_sup_design_C)


def hp_air_cop(
    station: str,
    variant: str = BASE_VARIANT,
    T_sup_design_C: float = T_SUP_DESIGN_C,
    statistic: str = SCOP_STATISTIC,
    f_field: float = F_FIELD,
) -> pd.Series:
    """Hourly COP of HP_air at one site [-], t = 1..8760, spec Eq. cop.

    T_design = coldest hour of the weather file of this variant (spec, decided
    8 Dec 2026), the same definition as the design heating load of spec 01.
    """
    T_amb = load_meteoswiss(station, variant)["T_amb_degC"]
    T_design = float(T_amb.min())
    alpha = cop_alpha(T_sup_design_C, statistic, f_field)
    cop = np.maximum(1.0, alpha * cop_population(hp_lift(T_amb, T_design, T_sup_design_C)))
    return pd.Series(np.round(cop, 4), index=T_amb.index, name="cop")


def write_hp_cop(
    path: Path,
    heat_pumps: list[tuple[str, str, str, str]],
    variant: str = BASE_VARIANT,
    T_sup_design_C: float = T_SUP_DESIGN_C,
    statistic: str = SCOP_STATISTIC,
    f_field: float = F_FIELD,
) -> pd.DataFrame:
    """Write the ehubx conversion-efficiency profile with the HP_air COP [kW/kW].

    ``heat_pumps`` lists (stage_id, tech_id, ec_id, station); ec_id = heat
    output carrier (MT). HP_air is an ehubx ``conversion`` tech (decided
    15 Dec 2026, D-018): input electricity, the heat output's ``out_eff`` points
    to this file, so heat out = COP_t * electricity in; the ambient heat is not
    a carrier. ehubx keys this file by (stage, tech, ec), not by hub, so each
    site needs its own HP tech id. Same layout as write_chiller_eer.
    (Before 15 Dec this wrote the ``heatpump_params: profile_path`` format,
    profile_key ``cop``; the ``heatpump`` type needs cooling carriers too and
    would give the HP a second cooling efficiency next to the chiller.)
    """
    columns = {}
    for s, x, e, station in heat_pumps:
        columns[(s, x, e)] = hp_air_cop(station, variant, T_sup_design_C, statistic, f_field)
    values = pd.DataFrame(columns)
    n = len(heat_pumps)
    _write_ehubx_csv(
        path,
        {
            "stage_id": [hp[0] for hp in heat_pumps],
            "tech_id": [hp[1] for hp in heat_pumps],
            "ec_id": [hp[2] for hp in heat_pumps],
            "unit": ["kW/kW"] * n,
        },
        values,
    )
    return values


# --------------------------------------------------------------------------- #
# Chiller EER (spec 06, docs/formulation/inputs/06_chiller_eer)                #
# --------------------------------------------------------------------------- #
# Source: PNNL Copper 0.3.0 (copper-bem), copper/data/chiller_curves.json.
# Copyright (c) 2022, Pacific Northwest National Laboratory. BSD 2-Clause License.
# Filter (spec Step 1): condenser_type "air", model "ect_lwt", ref_cap < 150 ton,
# EIR-f-T in SI units, x-range contains 7 degC, y_min <= 10.5 degC -> 16 units.
# Values below = s_i(T) = EIR_i(7, 35) / EIR_i(7, T) (spec Eq. si), then median /
# P25 / P75 over the 16 units (spec Eq. s), computed once; library file and
# extraction script are not committed (spec "Data handling").
T_CHW_C = 7.0  # chilled-water supply temperature, LT network 7/14 [degC]
T_CHILLER_LO_C, T_CHILLER_HI_C = 10.0, 46.1  # validity range of the 16 curves [degC]; s held outside
CHILLER_SHAPE_T_C = np.array([*range(10, 47), 46.1], dtype=float)  # grid [degC]
CHILLER_SHAPE = {  # s(T) [-], = 1 at 35 degC
    "median": np.array([  # base (spec Table shape)
        1.8839, 1.8538, 1.8218, 1.7881, 1.7531, 1.7169, 1.6787, 1.6410, 1.6061, 1.5669,
        1.5277, 1.4885, 1.4496, 1.4110, 1.3728, 1.3352, 1.2982, 1.2619, 1.2264, 1.1921,
        1.1583, 1.1251, 1.0926, 1.0608, 1.0299, 1.0000, 0.9711, 0.9430, 0.9159, 0.8896,
        0.8642, 0.8395, 0.8157, 0.7926, 0.7704, 0.7488, 0.7280, 0.7260]),
    "P25": np.array([  # sensitivity "shape spread" (optional)
        1.7065, 1.6992, 1.6935, 1.6756, 1.6502, 1.6238, 1.5974, 1.5697, 1.5406, 1.5104,
        1.4793, 1.4474, 1.4148, 1.3806, 1.3468, 1.3131, 1.2796, 1.2464, 1.2136, 1.1813,
        1.1495, 1.1183, 1.0877, 1.0578, 1.0285, 1.0000, 0.9688, 0.9386, 0.9094, 0.8812,
        0.8539, 0.8276, 0.8022, 0.7777, 0.7540, 0.7312, 0.7093, 0.7071]),
    "P75": np.array([  # sensitivity "shape spread" (optional)
        1.9018, 1.8781, 1.8513, 1.8218, 1.7898, 1.7556, 1.7196, 1.6822, 1.6436, 1.6042,
        1.5628, 1.5237, 1.4830, 1.4424, 1.4020, 1.3618, 1.3222, 1.2831, 1.2447, 1.2071,
        1.1703, 1.1344, 1.0994, 1.0653, 1.0322, 1.0000, 0.9722, 0.9451, 0.9187, 0.8930,
        0.8680, 0.8438, 0.8202, 0.7975, 0.7758, 0.7548, 0.7345, 0.7325]),
}
CHILLER_SHAPE_SOURCE = "median"  # base; sensitivities "P25", "P75" (optional), "fiorentini"
# Rated full-load EER (full_eff, AHRI 550/590: 6.7 degC water, 35 degC air) of the
# same 16 units (spec Step 3): median 3.04 (base), P25 2.96 (sensitivity).
EER_RATED = {"median": 3.04, "P25": 2.96}
EER_STATISTIC = "median"  # base; sensitivity "P25"
F_FIELD_CHILLER = F_FIELD  # 0.8, carried over from spec 05 (no chiller field study); sensitivity 1.0
# Fiorentini et al. 2023, Eq. 13 (shape sensitivity): constant exergy efficiency,
# condensing at T_amb + 10 K, evaporating at T_chw.
DT_CH_AIR_K = 10.0  # air-side temperature difference [K]


def chiller_shape(T_amb_C, source: str = CHILLER_SHAPE_SOURCE) -> np.ndarray:
    """EER shape s(T) [-], = 1 at 35 degC, T clamped to [10, 46.1] degC (spec Step 2).

    ``source``: "median" (base), "P25"/"P75" (shape spread) or "fiorentini"
    (Eq. 13 of Fiorentini et al. 2023, normalised at 35 degC, same clamp).
    """
    T = np.clip(np.asarray(T_amb_C, dtype=float), T_CHILLER_LO_C, T_CHILLER_HI_C)
    if source == "fiorentini":
        # COP = 0.5 T_chw / (T + dT - T_chw) in K; normalising at 35 degC cancels 0.5 T_chw
        return (35.0 + DT_CH_AIR_K - T_CHW_C) / (T + DT_CH_AIR_K - T_CHW_C)
    return np.interp(T, CHILLER_SHAPE_T_C, CHILLER_SHAPE[source])


def chiller_eer(
    station: str,
    variant: str = BASE_VARIANT,
    statistic: str = EER_STATISTIC,
    f_field: float = F_FIELD_CHILLER,
    shape: str = CHILLER_SHAPE_SOURCE,
) -> pd.Series:
    """Hourly EER of the air-cooled chiller at one site [-], t = 1..8760, spec Eq. eer.

    EER_t = f_field * EER_rated * s(T_amb,t). Base: 0.8 * 3.04 * s(T):
    2.43 at 35 degC, 4.58 at or below 10 degC.
    """
    T_amb = load_meteoswiss(station, variant)["T_amb_degC"]
    eer = f_field * EER_RATED[statistic] * chiller_shape(T_amb, shape)
    return pd.Series(np.round(eer, 4), index=T_amb.index, name="eer")


def write_chiller_eer(
    path: Path,
    chillers: list[tuple[str, str, str, str]],
    variant: str = BASE_VARIANT,
    statistic: str = EER_STATISTIC,
    f_field: float = F_FIELD_CHILLER,
    shape: str = CHILLER_SHAPE_SOURCE,
) -> pd.DataFrame:
    """Write the ehubx conversion-efficiency profile with the chiller EER (spec 06, "Output to ehubx").

    ``chillers`` lists (stage_id, tech_id, ec_id, station); ec_id = cooling
    output carrier. ehubx keys this file by (stage, tech, ec), not by hub, so
    each site needs its own chiller tech id. In techs.yaml (type: conversion,
    input electricity), the cooling output's ``out_eff`` points to this file.
    Unit = output unit / input unit (ehubx 2.3.1, conv_tech_parser._parse_out_eff).
    """
    columns = {}
    for s, x, e, station in chillers:
        columns[(s, x, e)] = chiller_eer(station, variant, statistic, f_field, shape)
    values = pd.DataFrame(columns)
    n = len(chillers)
    _write_ehubx_csv(
        path,
        {
            "stage_id": [c[0] for c in chillers],
            "tech_id": [c[1] for c in chillers],
            "ec_id": [c[2] for c in chillers],
            "unit": ["kW/kW"] * n,
        },
        values,
    )
    return values


# --------------------------------------------------------------------------- #
# Electricity import prices (spec 03,                                          #
# docs/formulation/inputs/03_electricity_prices)                               #
# --------------------------------------------------------------------------- #
RAW_TARIFFS = RAW / "tariffs"
C_NZ_RP_KWH = 2.30  # federal grid surcharge c^NZ [Rp/kWh], 2027, all operators
COP_REF = 3.0  # COP^ref for the consumption estimate, Eq. Eest [-], assumption; no sensitivity

# Grid operator o(h) of each hub (spec 03, Sets). S2 Lugano = Sorengo, same
# operator and tariffs as Lugano. S3 Lausanne = EPFL, Ecublens = SIE, not SiL.
OPERATOR_OF = {
    (scenario, site): {"Zurich": "ewz", "Lugano": "AIL", "Lausanne": "SiL"}[site]
    for scenario in ("S1", "S2", "S3")
    for site in ("Zurich", "Lugano", "Lausanne")
}
OPERATOR_OF[("S3", "Lausanne")] = "SIE"

_WEEKDAYS = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}


def load_tariffs() -> pd.DataFrame:
    """Table 2 of spec 03: one row per (operator, tariff), prices excl. VAT."""
    return pd.read_csv(RAW_TARIFFS / "tariffs_2027.csv").set_index(["operator", "tariff"])


def tariff(operator: str, name: str) -> pd.Series:
    """Parameters of tariff k of operator o (one row of Table 2)."""
    return load_tariffs().loc[(operator, name)]


def assign_tariff(operator: str, E_hat_MWh: float, P_hat_kW: float) -> str:
    """Default low-voltage tariff k(h) of a hub, Eq. assign.

    Only rows with ``default = 1`` and voltage 7 qualify (decided 7 Dec 2026:
    opt-in and medium-voltage tariffs are sensitivities). Energy range
    E_min < E_hat <= E_max; peak range P_min <= P_hat < P_max (SiL: PRO n with
    the largest n <= P_hat). Blank bounds are open.
    """
    t = load_tariffs().loc[operator]
    t = t[(t["default"] == 1) & (t["voltage"] == 7)]
    ok = (
        (t["E_min_MWh"].isna() | (E_hat_MWh > t["E_min_MWh"]))
        & (t["E_max_MWh"].isna() | (E_hat_MWh <= t["E_max_MWh"]))
        & (t["P_min_kW"].isna() | (P_hat_kW >= t["P_min_kW"]))
        & (t["P_max_kW"].isna() | (P_hat_kW < t["P_max_kW"]))
    )
    if ok.sum() != 1:
        raise ValueError(
            f"{operator}: {ok.sum()} default LV tariffs for E_hat = {E_hat_MWh:.0f} MWh/a, "
            f"P_hat = {P_hat_kW:.0f} kW (Table 2 covers only the classes of the cases)"
        )
    return t.index[ok][0]


def estimated_import(
    scenario: str, site: str, P_dc_kW: pd.Series | float = 0.0
) -> tuple[float, float]:
    """Estimated annual consumption E_hat [MWh/a] and peak P_hat [kW], Eq. Eest.

    Building non-IT demand (spec 02) + data-centre demand + space heating
    (spec 01) / COP_ref. ``P_dc_kW``: data-centre demand on the model axis
    (spec to follow); 0 gives the building-only lower bound.
    """
    P_el = electricity_demand(scenario)[0]["P_el_kW"].to_numpy()
    Q_H = simulate_heat_demand(scenario, SITE_STATIONS[site])[0]["Q_H_kW"].to_numpy()
    P = P_el + np.asarray(P_dc_kW, dtype=float) + Q_H / COP_REF
    return float(P.sum() * DT_H / 1e3), float(P.max())


def ht_indicator(operator: str, name: str) -> np.ndarray:
    """delta^HT_t, Eq. delta: 1 in the HT window (local time), else 0.

    tau(t) = local time of model hour t (UTC axis converted to Europe/Zurich,
    so the window moves by one UTC hour at the DST changes). Public holidays
    are normal days (spec 03).
    """
    k = tariff(operator, name)
    local = model_time_index().tz_convert(LOCAL_TZ)
    if k["ht_days"] == "none":  # single-rate tariff (AIL PMI Plus)
        return np.zeros(N_HOURS)
    first, last = (_WEEKDAYS[d] for d in k["ht_days"].split("-"))
    in_days = (local.weekday >= first) & (local.weekday <= last)
    in_hours = (local.hour >= k["ht_start_h"]) & (local.hour < k["ht_end_h"])
    return (in_days & in_hours).astype(float)


def electricity_price(operator: str, name: str, structure: str = "tou") -> pd.Series:
    """Hourly import price c_t [CHF/kWh] of tariff k, index t = 1..8760 (UTC).

    structure = "tou": Eq. price (baseline).
    structure = "flat": ElCom 2027 C4 total of the operator for all t
    (spec 03 "Flat price" sensitivity; C4 = the category of the ElCom check).
    """
    if structure == "flat":
        elcom = pd.read_csv(RAW_TARIFFS / "elcom_2027_c4.csv").set_index("operator")
        c = np.full(N_HOURS, elcom.loc[operator, "total_Rp_kWh"])
    elif structure == "tou":
        k = tariff(operator, name)
        d = ht_indicator(operator, name)
        c = (
            d * (k["c_en_HT_Rp_kWh"] + k["c_gr_HT_Rp_kWh"])
            + (1 - d) * (k["c_en_NT_Rp_kWh"] + k["c_gr_NT_Rp_kWh"])
            # AIL: c_sys 1.50 = 0.55 Swissgrid + 0.95 calibration to ElCom
            # (assumption, decided 7 Dec 2026; replace if AIL publishes the breakdown)
            + k["c_sys_Rp_kWh"]
            + k["c_lev_Rp_kWh"]
            + C_NZ_RP_KWH
        )
    else:
        raise ValueError(f"unknown price structure {structure!r}")
    return pd.Series(np.round(c * 1e-2, 6), index=pd.RangeIndex(1, N_HOURS + 1, name="t"))


def write_import_prices(
    path: Path, imports: list[tuple[str, str, str, str, str]], structure: str = "tou"
) -> pd.DataFrame:
    """Write the ehubx import-price profile file (spec 03, "Output to ehubx").

    ``imports`` lists (stage_id, hub_id, ec_id, operator, tariff). The import
    in imports.yaml points to this file with ``profile_path``.
    """
    values = pd.DataFrame(
        {(s, h, e): electricity_price(o, k, structure) for s, h, e, o, k in imports}
    )
    n = len(imports)
    _write_ehubx_csv(
        path,
        {
            "stage_id": [i[0] for i in imports],
            "hub_id": [i[1] for i in imports],
            "ec_id": [i[2] for i in imports],
            "profile_key": ["price"] * n,
            "unit": ["CHF/kWh"] * n,
        },
        values,
    )
    return values



# --------------------------------------------------------------------------- #
# Grid carbon intensity of imports (spec 04,                                   #
# docs/formulation/inputs/04_grid_carbon_intensity)                            #
# --------------------------------------------------------------------------- #
# Raw files come from src/fetch_grid_co2.py (Electricity Maps API, own key).
# They are git-ignored: the EM terms forbid redistribution (public repo).
RAW_GRID_CO2 = RAW / "grid_co2"
GRID_CO2_ZONE = "CH"  # one zone for all hubs
# Source of each model month (spec 04, "Calendar mapping"): month m of 2027
# takes data of year GRID_CO2_SOURCES[source][m].
# Base "last12" = last 12 complete months at the fetch date (7 Dec 2026):
# Jan-Nov 2026 + Dec 2025 (decided 7 Dec 2026: newest data, closest to 2027).
# Caveats: two years mixed; 2026 values may still be revised by EM, so do not
# re-fetch 2026 before the final runs. Sensitivities: "2025", "2024" (full years).
GRID_CO2_SOURCES = {
    "last12": {**{m: 2026 for m in range(1, 12)}, 12: 2025},
    "2025": {m: 2025 for m in range(1, 13)},
    "2024": {m: 2024 for m in range(1, 13)},
}
GRID_CO2_BASE = "last12"
GRID_CO2_MAX_SHIFT_D = 3  # weekday alignment moves a day by at most +-3 days
# Operational emissions (decided 7 Dec 2026); sensitivity "lifecycle".
GRID_CO2_FACTOR = "direct"
# Consumption-based incl. imports (decided 7 Dec 2026); sensitivity False =
# production mix only.
GRID_CO2_FLOW_TRACED = True
GRID_CO2_MAX_GAP_H = 3  # longest gap filled by linear interpolation [h]
# Export (PV feed-in): no CO2 credit, e_exp = 0 (spec 04, Eq. eexp; GHG
# Protocol Scope 2; decided 7 Dec 2026, no sensitivity). Nothing is written
# for exports: ehubx default is 0.


def load_grid_co2(
    year: int,
    factor: str = GRID_CO2_FACTOR,
    flow_traced: bool = GRID_CO2_FLOW_TRACED,
    complete: bool = True,
) -> pd.DataFrame:
    """EM carbon intensity g_t' [g CO2/kWh] and flag eps_t', hourly, UTC.

    Index: every hour of ``year`` (UTC, start of hour). Gaps of up to
    GRID_CO2_MAX_GAP_H hours are linearly interpolated (spec 04, "Model input").
    ``complete=False`` allows a year that is not over yet (comparison plot
    only); then the index ends at the last hour in the file.
    """
    mix = "flowtraced" if flow_traced else "production"
    path = RAW_GRID_CO2 / f"em_{GRID_CO2_ZONE}_{year}_{factor}_{mix}.csv"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} missing: run "
            f"python src/fetch_grid_co2.py --years {year}"
            + ("" if factor == "direct" else f" --factor {factor}")
            + ("" if flow_traced else " --production")
        )
    raw = pd.read_csv(path, parse_dates=["datetime_utc"])
    raw = raw.set_index(pd.DatetimeIndex(raw["datetime_utc"]).tz_convert("UTC"))
    end = pd.Timestamp(f"{year + 1}-01-01", tz="UTC") if complete else raw.index.max() + pd.Timedelta(hours=1)
    hours = pd.date_range(pd.Timestamp(f"{year}-01-01", tz="UTC"), end, freq="h", inclusive="left")
    df = raw[["g_co2_kWh", "is_estimated"]].reindex(hours)
    missing = df["g_co2_kWh"].isna()
    runs = missing.ne(missing.shift()).cumsum()[missing]
    longest = int(runs.value_counts().max()) if missing.any() else 0
    if longest > GRID_CO2_MAX_GAP_H:
        raise ValueError(
            f"{path.name}: gap of {longest} h (> {GRID_CO2_MAX_GAP_H} h); "
            "fetch again or check the data"
        )
    df["g_co2_kWh"] = df["g_co2_kWh"].interpolate(limit_direction="both")
    df["is_estimated"] = df["is_estimated"].fillna(True).astype(bool)  # filled hours count as estimated
    df.index.name = "time_utc"
    return df


def grid_co2_source_times(source: str = GRID_CO2_BASE) -> pd.DatetimeIndex:
    """Data hour (UTC) used for each model hour t = 1..8760, Eq. sigma.

    Same calendar hour in the source year of its month, moved by the smallest
    number of days d in [-3, 3] that gives the same weekday; if that leaves the
    source year, d -+ 7 instead (spec 04, "Calendar mapping"). 29 Feb never
    occurs (2027 is not a leap year).
    """
    model = model_time_index()
    years = np.array([GRID_CO2_SOURCES[source][m] for m in model.month])
    same = pd.to_datetime({"year": years, "month": model.month, "day": model.day,
                           "hour": model.hour}, utc=True)
    d = (model.dayofweek.to_numpy() - same.dt.dayofweek.to_numpy()) % 7
    d = np.where(d > GRID_CO2_MAX_SHIFT_D, d - 7, d)
    data = same + pd.to_timedelta(d, unit="D")
    # stay inside the source year: at the year edges move 7 days the other way
    d = np.where(data.dt.year > years, d - 7, np.where(data.dt.year < years, d + 7, d))
    return pd.DatetimeIndex(same + pd.to_timedelta(d, unit="D"))


def import_co2(
    source: str = GRID_CO2_BASE,
    factor: str = GRID_CO2_FACTOR,
    flow_traced: bool = GRID_CO2_FLOW_TRACED,
    structure: str = "hourly",
) -> pd.Series:
    """Import emission factor e_imp_t [kg CO2/kWh], t = 1..8760, Eq. eimp.

    ``structure="flat"``: annual mean for every hour (sensitivity "Flat").
    Needs the EM files of the source years.
    """
    times = grid_co2_source_times(source)
    g = pd.concat([load_grid_co2(y, factor, flow_traced, complete=False)["g_co2_kWh"]
                   for y in sorted(set(times.year))])
    missing = times.difference(g.index)
    if len(missing):
        raise ValueError(f"{len(missing)} data hours missing, first {missing[0]}: fetch "
                         f"years {sorted(set(missing.year))}")
    e = 1e-3 * g.loc[times].to_numpy()
    if structure == "flat":
        e = np.full(N_HOURS, e.mean())
    elif structure != "hourly":
        raise ValueError(f"unknown structure {structure!r}")
    return pd.Series(np.round(e, 6), index=pd.RangeIndex(1, N_HOURS + 1, name="t"))


def write_import_co2(
    path: Path,
    imports: list[tuple[str, str, str]],
    source: str = GRID_CO2_BASE,
    factor: str = GRID_CO2_FACTOR,
    flow_traced: bool = GRID_CO2_FLOW_TRACED,
    structure: str = "hourly",
) -> pd.DataFrame:
    """Write the ehubx import CO2 profile file (spec 04, "Output to ehubx").

    ``imports`` lists (stage_id, hub_id, ec_id) of the electricity imports; all
    get the same profile (one zone). The import in imports.yaml points to this
    file with ``profile_path``. The file is git-ignored (EM data).
    """
    e = import_co2(source, factor, flow_traced, structure)
    values = pd.DataFrame({imp: e for imp in imports})
    n = len(imports)
    _write_ehubx_csv(
        path,
        {
            "stage_id": [i[0] for i in imports],
            "hub_id": [i[1] for i in imports],
            "ec_id": [i[2] for i in imports],
            "profile_key": ["co2"] * n,
            "unit": ["kg/kWh"] * n,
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
    print(f"\nHeat demand [kWh/(m^2 a)] and peaks [kW], model {HEAT_MODEL}")
    for scenario in BUILDINGS:
        for site, station in SITE_STATIONS.items():
            _, s = simulate_heat_demand(scenario, station)
            print(
                f"{scenario} {site:9} A_E {s['A_E_m2']:6.0f} m^2: "
                f"heat {s['q_sim_H_kWh_m2a']:5.1f}, cool {s['q_sim_C_kWh_m2a']:5.1f}, "
                f"DHW {s['q_sim_DHW_kWh_m2a']:5.1f}; peaks {s['Q_H_peak_kW']:5.0f} / "
                f"{s['Q_C_peak_kW']:5.0f}; hours >0.5 K below heating setpoint "
                f"{s['hours_below_theta_H']}, at the heating limit {s['hours_at_Q_H_max']}"
            )
