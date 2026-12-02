# 01 · Building heat demand profiles (pre-processing)

**Status:** draft, revised 1 Dec 2026, not yet approved. Full formulation: [`01_building_heat_demand.tex`](01_building_heat_demand.tex)
(compile with `pdflatex`; the PDF is not committed).

**Scope:** pre-processing only. Hourly space-heating, space-cooling and DHW demand
for each building (3 scenarios x 3 sites), 8760 h, UTC, in kW. ehubx reads the
result as exogenous demand; no set, variable or constraint of the ehubx model changes.

**Method:** single-node (1R1C) building model, simulated forward in time with an
setpoint controller limited to the design load:

- Sets: hours, buildings, facade orientations, construction classes, use types.
- Buildings: one synthetic reference building per scenario, identical at the three
  sites. S3 is an area-weighted mix of 70 % office and 30 % lab (lab share 0 to 50 %
  as sensitivity).
- Parameters: MeteoSwiss SIA 2028 weather; square footprint with footprint area, storeys and
  storey height (volume / (footprint x storeys)) as medians of real buildings in the building
  register GWR: S1 all 1971-1980 offices in ZH, TI, VD; S2 the group's three clinics; S3 six
  1971-1980 ETH Hoenggerberg research buildings;
  U-values from Pongelli et al. (2023) archetypes; window-to-wall ratio (0.25) by period
  and g of the CEA double-glazing type matching Pongelli's U_win (0.75), from CEA; heat capacity
  per construction class; gains, setpoints, outdoor air, DHW and schedules from SIA 2024
  via the CEA Swiss database (schedules shifted to UTC); setback depth (setpoint -3.0 K office
  and lab, -2.7 K hospital; cooling + the same) from CESAR-P SIA 2024 profiles; ground factor
  b_f = 0.7 (CEA, citing SIA 380/1).
- Facade irradiance: sun position at mid-hour (NREL SPA via pvlib) and
  isotropic-sky transposition of GHI/DHI/DNI to N/E/S/W facades.
- Ventilation follows occupancy, plus infiltration n50/20; heat recovery
  0 for all use types (CEA: 1971-1980 buildings have window ventilation; CESAR-P: none);
  sensitivity 0.73 (hospital) and 0.68 (lab).
- Hours that CEA marks OFF are run at the setback temperature.
- Heating and cooling power are limited to the steady-state design load, so the
  setpoint is recovered over a few hours after a setback (one node holds the whole
  building mass; without the limit the recovery takes one hour at ~400 W/m²).
- No movable shading: cooling is an upper bound.
- DHW volume per day scales with that day's occupancy.
- CEA monthly multiplier (0.8 for office, hospital, lab) scales occupancy and hot
  water, and appliances and lighting above their night base load; ventilation and DHW
  follow, so both are 20 % below SIA 2024 nominal.
- No calibration: the annual space-heating demand is validated against a benchmark
  and the deviation is reported.

**Open values:** validation benchmark, process loads (excluded for now).

**Cases:** none yet. Inputs for the S1-S3 cases will be generated from it once approved.
