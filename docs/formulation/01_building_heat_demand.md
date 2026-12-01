# 01 · Building heat demand profiles (pre-processing)

**Status:** draft, not yet approved. Full formulation: [`01_building_heat_demand.tex`](01_building_heat_demand.tex)
(compile with `pdflatex`; the PDF is not committed).

**Scope:** pre-processing only. Hourly space-heating, space-cooling and DHW demand
for each building (3 scenarios x 3 sites), 8760 h, UTC, in kW. ehubx reads the
result as exogenous demand; no set, variable or constraint of the ehubx model changes.

**Method:** single-node (1R1C) building model, simulated forward in time with an
ideal setpoint controller:

- Sets: hours, buildings, facade orientations, construction classes.
- Parameters: MeteoSwiss SIA 2028 weather; geometry from the federal building
  register (GWR); U-values from Swiss archetypes; heat capacity per construction
  class; gains, setpoints and DHW from SIA 2024 room data (schedules shifted to UTC).
- Equations: derived quantities (Eq. 1-13; facade irradiance by isotropic-sky
  transposition in Eq. 9-10), hourly balance and controller (Eq. 14-19),
  DHW (Eq. 20-22), calibration of UA to an annual reference value (Eq. 23).

**Cases:** none yet. Inputs for the S1-S3 cases will be generated from it once approved.
