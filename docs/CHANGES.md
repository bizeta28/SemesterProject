# Changes

One entry per model change or analysis session, newest first:
date · spec implemented (`docs/formulation/inputs|model/<file>.tex`, or "no spec") · what changed · what was tested · open issues.

## 2026-12-10 · no spec · figure palette and style: aquarel "boxy_light" (option C1)
- **Changed:** `src/empa_colors.py`: scenarios from aquarel `boxy_light.json` (S1 teal #3C9797,
  S2 green #50C950, S3 red darkened to #C73139 for deuteranopes; raw #FC6464 gives S2/S3 dE 3.6),
  inputs back to Empa violet #525686 (Bea preferred it to boxy orange and Okabe-Ito purple); new `BOXY`. `STYLE`: full box, black spines and ticks,
  grid #AAAAAA. Carpet: no-heating cells white (`CARPET_EMPTY`), ramp starts at L 0.90.
  Carriers, QUAL, colormaps unchanged (Okabe-Ito, 9 Dec).
- **Tested:** `pytest tests/test_empa_colors.py tests/test_plotting.py` (20 passed); rendered
  monthly demand, carpet, price components, palette, typical weeks, air temperature.
- **Open:** font (Calibri vs theme Arial).

## 2026-12-09 · no spec · figure palette and style from aquarel "scientific"
- **Changed:** `src/empa_colors.py`: scenario hues now Okabe-Ito as in aquarel `scientific.json`
  (S1 #56B4DF, S2 #009E73, S3 #D55E00; was #0688CD / #029677 / #BE0000), inputs ramp on #CC79A7
  (was Empa violet), new `INPUT`, `OKABE_ITO`, `SCENARIO_TEXT` (same hue at OKLab L 0.48 for
  coloured titles/labels). `STYLE`: axes/tick/grid grey #555, inward ticks 4 pt, no minor ticks,
  margins 0.02. `plotting._fmt_ax` keeps tick marks and takes the grid from `STYLE`. No aquarel
  dependency. Carriers, QUAL and colormaps unchanged.
- **Tested:** `pytest tests/test_empa_colors.py tests/test_plotting.py` (20 passed); rendered
  monthly demand, Zurich heating carpet, price components, palette, air temperature.
- **Also (same day, Bea: "yes"):** carriers, QUAL and colormaps moved to Okabe-Ito via new
  `ec.HUE` role map (ANCHOR kept for reference only; cmap names keep `empa_`). Carriers: heat
  vermilion, waste heat pale vermilion, DHW sky blue (new `CARRIER["dhw"]`), cooling navy,
  electricity orange, PV yellow, grid import #666, IT load reddish purple, storage bluish green.
  CVD worst pair (Machado 2009): carriers 7.5 (was 2.3), QUAL first five 8.4.
- **Open:** font (Calibri vs theme Arial) undecided; S3 Zurich shade reads brown; DHW carrier has
  S1's hue (only matters where carriers and scenario-coloured labels share a figure, e.g. typical weeks).

## 2026-12-07 · no spec · docs/formulation split into inputs/ and model/
- **Changed:** specs 01-04 moved to `docs/formulation/inputs/` (input pre-processing); new empty
  `docs/formulation/model/` for the hub formulation (next spec = 05). One `.tex` + `.pdf` per spec,
  all PDFs tracked (02 PDF added). `.md` summaries of 01 and 02 removed (content is in the `.tex`).
  LaTeX build files git-ignored. Path references in `src/` comments, READMEs updated. Entries below
  keep their old paths as history.
- **Tested:** `py_compile` of the edited `src/` files (comment/docstring changes only).
- **Open:** none.

## 2026-12-07 · docs/formulation/01_building_heat_demand.tex (time zone paragraph) · calendar year 2027
- **Changed:** `prep.MODEL_YEAR` 2035 -> 2027 (decided by Bea, 7 Dec 2026). The system represents
  ~2027 (tariffs 2027); the weather stays the 2020-2049 DRY (nominal 2035) and is only relabelled.
  The year sets weekdays and DST dates, so occupancy schedules and (later) tariff windows follow
  the 2027 calendar. Spec 01 time-zone paragraph updated. Tests now use 2027 dates.
- **Tested:** `pytest tests/test_prep.py` (35 passed; test_main needs ehubx). Effect, Zurich, 1R1C,
  2035 -> 2027: heating S1 40.48 -> 40.98, S2 61.66 -> 61.65, S3 37.86 -> 38.32 kWh/m2a; cooling
  S1 23.31 -> 23.25, S3 11.93 -> 11.56; non-IT electricity unchanged (261 weekdays in both years).
- **Open issues:** none.

## 2026-12-03 · docs/formulation/01_building_heat_demand.tex, Section 5 · 5R1C behind a switch
- **Added:** `prep.HEAT_MODEL` ("1R1C" default, "5R1C") and `model=` argument of
  `simulate_heat_demand`. `rc5_parameters` (Eqs. Hwop, At, Hac, Hmc, Hem, fdist), `rc5_hour`
  (Eqs. H123 to thetaa), controller and warm-up of Section 5. Open choices run with the
  recommended options: design-load limits kept, A_E throughout. 5R1C profiles add theta_m,
  theta_c and Q_gain_net; summary adds the network parameters and hours at the power limits.
- **Plots:** model in the footnote; 5R1C heat figures go to `heat_demand/<variant>_5R1C/`;
  energy balance handles 5R1C; new `model_comparison_zurich` (1R1C vs 5R1C, winter week).
- **Tested:** 1R1C output bit-identical to before for all 9 buildings. New tests: H_em series,
  steady state vs analytic, hourly energy balance (closes to 1e-8 kW), limits, ideal band.
  Node equations match RC_BuildingSimulator (commit 97c1cdd72) to 4e-14 K on 1252 random hours
  (one-off check, not in the test suite). `pytest tests --ignore tests/test_main.py`: all pass.
- **Results (Zurich, heat kWh/m2a, 1R1C -> 5R1C):** S1 40.5 -> 37.0, S2 61.7 -> 61.5,
  S3 37.9 -> 37.8; hours at the heating limit S1 482 -> 0, S3 139 -> 0.
- **Open issues:** Section 5 approval (base model), keep power limits, A_E vs A_f, c_m 0.5 vs 0.26.

## 2026-12-03 · no spec (maintenance) · pandas deprecation
- **Changed:** `DatetimeIndex.dayofweek` -> `day_of_week` in src/prep.py (CEA schedule day type)
  and src/plotting.py (`_week_start`); removes the Pandas4Warning on every run. No behaviour change.
- **Tested:** `pytest tests --ignore tests/test_main.py` (44 passed; test_main needs ehubx, not in the cloud env).

## 2026-12-03 · notebooks/01_gwr_reference_buildings.ipynb · GWR exploration (no spec)
- **Added:** exploration notebook for the reference-building geometry of spec 01 (Eq. gwr):
  extract contents by class/period, S1 office distributions and medians by period, S2/S3
  named buildings within their class, check of A_E = 0.85 GAREA GASTW against GEBF, heating
  systems (GWAERZH1/GENH1) if the full canton files are on disk. Committed without outputs.
  Nothing in src/ or the results depends on it.
- **Tested:** executed end to end with `jupyter nbconvert --execute` (heating section skipped:
  canton files are local only).
- **Open issues:** GEBF/(GAREA GASTW) median 0.68-0.73 by class vs 0.85 in the spec; GEBF quality
  unknown (11-25 % of values exactly 1.0).

## 2026-12-03 · docs/formulation/01_building_heat_demand.tex · 5R1C proposal: sources corrected
- **Changed:** proposed Section 5 (still not implemented): heating/cooling on the air
  node is now sourced (CEA STANDARD3 -> HVAC_HEATING_AS1, radiators, convection_hs
  1.0; RC_BuildingSimulator) and removed from the open choices; mass step uses the
  end-of-hour theta_m as in CEA after PR #4102; RC_BuildingSimulator (commit
  97c1cdd72) added as independent check; CEA heating limit 500/150 W/m^2 cited;
  A_E vs conditioned floor area marked as not quantified.
- **Tested:** `pdflatex` compiles, no undefined references. No code changed.
- **Layout:** file paths in `\path{}` and DOIs in `\nolinkurl{}` so they break at `/`,
  `_`, `-`, `.`; Sources section `\sloppy`. No overfull lines left (two `pdflatex` runs).
- **Open issues:** keep the design-load limits with 5R1C; A_E vs A_f.
## 2026-12-02 · docs/formulation/02_building_electricity_demand.tex · non-IT electricity demand
- **Changed:** new spec 02 (`.tex` + `.md` summary): hourly appliance + lighting
  electricity per building, same CEA peak powers and UTC schedules as the internal
  gains of spec 01, so the electricity equals the appliance and lighting gains hour by
  hour. No daylight dependence, no fans, no pumps, lab process electricity parked
  (Bea, 2 Dec). `src/prep.py`: `electricity_demand()`. No benchmark comparison in code
  (Bea, 3 Dec).
- **Tested:** `pytest tests/ --ignore=tests/test_main.py` (48 passed after merging main; `test_main.py`
  needs ehubx, not installed in this environment). New tests: electricity equals
  Q_int minus people gains for S1-S3; S1 peak and base load. Spec `.tex` not compiled
  here (no pdflatex).
- **Results (with the CEA monthly multiplier, spec 01):** S1 48, S2 57, S3 64 kWh/m²a
  (96 / 688 / 1,760 MWh/a, peaks 37 / 158 / 611 kW). Same at all sites.
- **Open issues:** writer to `demands.csv` waits for
  hub / carrier ids. Optional: compute Q_int as people + P_el in the heat model.

## 2026-12-02 · docs/formulation/01_building_heat_demand.tex · CEA monthly multiplier
- **Changed:** spec 01 gets Eqs. mu_occ and mu_el: as in CEA `cea/demand/occupancy.py`
  (`calc_schedules`, `get_yearly_vectors`), the schedules are scaled by the monthly
  multiplier of the local month (0.8 every month for office, hospital and lab):
  occupancy and hot water whole, appliances and lighting only above their base load
  (minimum of the 72-hour profile); heating/cooling modes not scaled. Ventilation and
  DHW follow occupancy and hot water, so both are 20 % below SIA 2024 nominal.
  Implemented once in `prep.cea_schedule_utc()` (new `prep.cea_monthly_multiplier()`),
  so electricity (spec 02, in preparation) reads the same profiles. New raw file
  `data/raw/cea/ARCHETYPES/USE/SCHEDULES/MONTHLY_MULTIPLIERS.csv` (CEA commit
  6689057, unmodified, SHA-256 in the README).
- **Tested:** `pytest tests --ignore=tests/test_main.py` (44 passed; schedule and
  DHW tests updated for the factor 0.8, new test of the multiplier); `python
  src/prep.py`. Zurich heat / cool / DHW [kWh/(m² a)]: S1 39.2/25.7/3.2 ->
  40.5/23.3/2.6; S2 68.7/14.6/58.9 -> 61.7/13.1/47.1; S3 42.5/13.0/3.2 ->
  37.9/11.9/2.5.
- **Open issues:** source of the value 0.8 not checked. The 5R1C proposal for
  spec 01 is separate and not part of this change.
## 2026-12-02 · docs/formulation/01_building_heat_demand.tex · proposed 5R1C extension (blue)
- **Changed:** new Section 5 in blue, "Proposed extension: 5R1C network (not
  implemented)": new parameters (Lambda_t, Lambda_m, h_is, h_ms, h_ic, f_sa,
  radiative shares, test power), split of H^T into windows and opaque part,
  five conductances, gain split to air/surface/mass, Crank-Nicolson mass step,
  SIA 2044 Eq. 64 controller, warm-up, open choices, and a source for every new
  value. Reconstructed from the 5R1C proposal PDF of 1 Dec (its .tex was never
  committed) and checked against CEA commit 6689057 (`constants.py`,
  `rc_model_SIA.py`, `building_rc_model.py`,
  `hourly_procedure_heating_cooling_system_load.py`). Figure 2 moved into it.
  The 1R1C model (Section 4) is still the spec; no code changed.
- **Tested:** `pdflatex` compiles, no undefined references.
- **Open issues:** ISO 13790 and SIA 2044 not checked directly (paywalled);
  Lambda_m = 3.2 is CEA's value (ISO Annex G likely 3.0 heavy).

## 2026-12-02 · docs/formulation/01_building_heat_demand.tex · equivalent circuit figure
- **Changed:** spec 01 gets Figure 1, the equivalent circuit of the 1R1C model
  (Eq. ode): outdoor temperature as voltage source, transmission H^T and
  ventilation H^V_t as parallel conductances, one capacitance C_b, gains,
  heating and cooling as current sources. Drawn with `circuitikz` (new package
  in the preamble). No equation or code changed.
  Also Figure 2 in blue, marked as proposed and not implemented: the 5R1C
  network (ISO 13790 Annex C / SIA 2044) in the notation of the 5R1C proposal.
- **Tested:** `pdflatex` compiles without errors; figure checked visually.
- **Open issues:** if the 5R1C proposal is approved, Figure 2 replaces Figure 1
  and turns black; if not, remove Figure 2.

## 2026-12-01 · docs/formulation/01_building_heat_demand.tex · annual demand figure
- **Changed:** `src/plotting.py`: `annual_demand_<S1|S2|S3>`, hourly space
  heating, space cooling and DHW over the year per building in kW (the values
  ehubx will get), one figure per scenario, sites as columns, annual total and
  peak printed per panel. Profiles are still computed on the fly; nothing is
  written to disk yet (demands.csv writer waits for hub/ec ids and the choice
  of heat carriers).
- **Tested:** `pytest tests/test_plotting.py` (expected PNG list extended).
- **Open issues:** none new.

## 2026-12-01 · docs/formulation/01_building_heat_demand.tex · heat-demand figures in plotting.py
- **Changed:** `src/plotting.py` gets four input figures of the spec 01 base case,
  written to `figures/01_inputs/heat_demand/<variant>/` (not committed):
  `energy_balance` (annual heat flows per building, losses split into walls,
  windows, roof, floor (with b_f) and air, as in Eqs. HT, HV), `monthly_demand`
  (heating, cooling, DHW in separate rows; 3 scenarios x 3 sites; DHW row
  has its own y axis per scenario), `typical_weeks_zurich`
  (winter, transition, summer week, hourly) and `sensitivity_heating_zurich`
  (one-at-a-time tornado of annual heating: infiltration divisor, ERA factor,
  setback, heat recovery `ETA_HR_RETROFIT`, envelope 2011-2019, power limit,
  S3 lab share). Sensitivities replace a `prep` value only for that run
  (`unittest.mock.patch.object`); `prep.py` is unchanged. `_plot_site_line`
  takes an optional line style.
- **Tested:** `pytest tests --ignore=tests/test_main.py` (43 passed; new: the
  energy balance closes, overrides do not leak into the base case). Balance
  closes to < 0.01 kWh/(m² a) for all 9 buildings.
- **Open issues:** S3 with lab share 0 heats 18.9 kWh/(m² a), S1 office 39.2:
  same use, different geometry (S3 is larger and more compact), so geometry
  drives S1 vs S3 as much as use type does.

## 2026-12-01 · docs/formulation/01_building_heat_demand.tex · heat recovery 0 in base case
- **Changed:** eta_HR = 0 for all use types in the base case; hospital 0.73 and
  lab 0.68 move to a sensitivity (`ETA_HR_RETROFIT` in `src/prep.py`). Reason:
  CEA gives the 1971-1980 construction type window ventilation without heat
  recovery (`HVAC_VENTILATION_AS0`, for every use type; CEA's own `ETA_REC` 0.75
  applies only to Minergie and is unsourced), CESAR-P never enables heat
  recovery, and the GWR has no ventilation field.
- **Tested:** `pytest tests --ignore=tests/test_main.py` (41 passed);
  `python src/prep.py`. Zurich heat / cool [kWh/(m² a)]: S2 16.1 -> 68.7 /
  29.6 -> 14.6; S3 18.2 -> 42.5 / 19.3 -> 13.0; S1 unchanged.
- **Open issues:** CEA window ventilation delivers the same required airflow as
  mechanical ventilation (`m_ve_window = max(m_ve_required - m_ve_inf, 0)`,
  `cea/demand/ventilation_air_flows_simple.py`), so with eta_HR = 0 the base case
  matches CEA thermally, except that spec 01 adds infiltration on top of the
  occupancy airflow while CEA tops up. CEA assigns ventilation by period, not use
  type; whether 1970s Swiss clinics and labs have heat recovery today is
  unverified (question for supervisors).

## 2026-12-01 · docs/formulation/01_building_heat_demand.tex · 1R1C heat demand simulation, power limits, window inputs
- **Changed:** spec: (1) heating and cooling power limited to the design load
  (new Eqs. QHmax, QCmax; cooling limit added to Eq. QC). Without it the single
  node, which holds the whole building mass, is moved by the full setback depth
  in one hour (S1 Zurich: ~830 kW, 76 % of annual heating in the 07:00 hours).
  (2) Window area = window-to-wall ratio x facade (CEA by period, 0.25 for
  1971-1980) instead of Pongelli window/ERA x A_E, which gave 60-71 % glazing on
  the deep S2/S3 buildings. (3) g from the CEA Swiss window type closest in U to
  Pongelli's U_win (AS3, g 0.75); CEA's own 1971-1980 type is single glazing.
  Code (`src/prep.py`): loaders `gwr_geometry`, `pongelli_envelope`,
  `cea_envelope`, `cea_use`, `cesarp_setback`, `cea_schedule_utc`; parameters
  `building_parameters`; simulation `simulate_heat_demand` (Eqs. AE to QDHW,
  warm-up pass); `python src/prep.py` prints all nine buildings.
- **Tested:** `pytest tests --ignore=tests/test_main.py` (41 passed; test_main
  needs ehubx, not installed in the test container). New tests: GWR medians of
  S1 (469 m², 5 storeys, 3.0 m), half-up rounding (S3), setback depths, window
  matching, UTC shift of schedules (CET and CEST), power limits respected,
  ideal controller keeps the setpoint band, annual DHW = 261 weekdays.
  Results, Zurich [kWh/(m² a)] heat / cool / DHW: S1 39.2 / 25.7 / 3.2,
  S2 16.1 / 29.6 / 58.9, S3 18.2 / 19.3 / 3.2. Peaks S1 126 / 150 kW.
- **Open issues:** design-load definition has no source yet (SIA 384/2 or
  EN 12831 to check). With the limits T_in stays >0.5 K below the heating
  setpoint for 240-290 h/a in S1 (morning recovery). Heating looks low
  (S2 Lugano 6 kWh/m²a) and there is still no validation benchmark. Cooling is
  an upper bound (no blinds, G4 kept). CEA window-to-wall ratio and n50 have no
  source. No writer to a case `demands.csv` yet: hub and carrier ids are not
  defined.

## 2026-12-01 · docs/formulation/01_building_heat_demand.md · facade irradiance (eq:costheta, eq:Ivert)
- **Changed:** spec: sun position at mid-hour (NREL SPA via pvlib) and
  isotropic-sky transposition to vertical N/E/S/W facades, new parameters
  (station coordinates, facade azimuths, ground albedo 0.2), sources (merged
  with the same-day spec revisions; code refers to the equation labels, which
  do not shift when equations are added). Code: `load_meteoswiss` also returns
  `DHI_W_m2` and `DNI_W_m2`; new `station_location`, `solar_position` and
  `facade_irradiance` in `src/prep.py`; `pvlib` added to `environment.yml`.
- **Tested:** `pytest tests/test_prep.py` (16 passed): DNI closure
  GHI = DHI + DNI cos Z (median 1.00 at all three stations), the two equations equal
  pvlib's isotropic model whenever the sun is up, annual totals ordered
  S > E/W > N. Annual facade totals [kWh/m²], base variant:
  SMA N 432 / E 595 / S 763 / W 657; LUG 452 / 627 / 880 / 706;
  PUY 444 / 676 / 899 / 724.
- **Open issues:** isotropic vs Perez (pvlib) annual totals: south about 7%
  lower, north about 17% higher (SMA S 763 vs 819, N 432 vs 362); Perez is the
  planned sensitivity. 8 hours a year with the sun just below the horizon at
  mid-hour but DNI > 0 get no beam term (spec choice). Albedo 0.2 is an assumption.

## 2026-12-01 · spec 01 (revision + data) · setback depth and ground factor
- **Changed:** setback = setpoint minus (heating) / plus (cooling) a depth Δθ^sb per use
  type: office 3.0 K, hospital 2.7 K from CESAR-P SIA 2024 nominal profiles; lab uses the
  office value (sensitivity 0). CEA setback values not used (unsourced). Ground factor
  b_f = 0.7 from CEA (`B_F`, citing SIA 380/1), no sensitivity. Both removed from "Open values". CESAR-P
  files (commit 24a7b90, AGPL-3.0) committed unmodified to `data/raw/cesarp/` with README.
- **Tested:** setpoint values read from the files by script; hashes match an independent
  download. Spec not compiled here.
- **Open issues:** validation benchmark; process loads; loaders in `src/prep.py`.

## 2026-12-01 · spec 01 (data) · GWR building register extract
- **Changed:** `src/gwr_extract.py` cuts the public GWR canton files (ZH, TI, VD, not
  committed, git-ignored) to `data/raw/gwr/gwr_extract.csv`: existing buildings of
  classes 1220/1263/1264, all periods, 16 columns, values unmodified (14 903 rows).
  Code list, field specification, licence and BFS readme committed; README with
  hashes; row in `data/README.md`.
- **Tested:** script run on the local download; extract hash recorded; pooled
  1971–1980 medians computed from it (office 469 m², 5 storeys, 3.0 m).
- **Open issues:** median computation not yet in `src/prep.py`; low GVOL coverage
  (TI none); class 1263 dominated by schools.

## 2026-12-01 · spec 01 (revision) · geometry from the building register
- **Changed:** footprint, storeys and storey height are no longer free choices: they
  are medians over existing GWR buildings of the matching class (office 1220, hospital
  1264, school/university/research 1263), built 1971–1980, cantons ZH, TI, VD; storey
  height = GVOL / (GAREA · GASTW). New Eq. (gwr), source added. After comparing with
  real buildings: S2 uses the group's three clinics (EGID listed), S3 the six 1971–1980
  ETH Hönggerberg research buildings; S2 storey height from all 1971–1980 hospitals.
- **Tested:** documentation only; not compiled here. First ZH numbers computed on the
  raw GWR file (office n = 547: 478 m², 5 storeys, 3.0 m).
- **Open issues:** TI and VD downloads pending; GVOL may include basements; class 1263
  mixes schools and research buildings. Setback temperatures and b_f still to confirm.

## 2026-12-01 · spec 01 (data) · Pongelli building archetypes
- **Changed:** README for `data/raw/pongelli/` (supplementary material of Pongelli
  et al. 2023, CC BY, committed unmodified): file contents, values spec 01 takes
  (MFH 1971–1980 medians, sensitivity 2011–2019), caveats, SHA-256 hashes. Row added
  to `data/README.md`.
- **Tested:** values in the README read from the xlsx by script.
- **Open issues:** loaders in `src/prep.py` not written yet; window/ERA ratio is
  likely a certificate default; validation benchmark still open.

## 2026-12-01 · spec 01 (data) · CEA Swiss database files
- **Changed:** added 8 unmodified files from the CEA Swiss database (commit
  6689057, MIT) plus its LICENSE to `data/raw/cea/`, with a README listing what
  each file feeds in spec 01, what is deliberately not used, and SHA-256 hashes.
  Row added to `data/README.md`.
- **Tested:** hashes of the committed files match an independent download from
  the same commit and the copy on the local machine.
- **Open issues:** loaders in `src/prep.py` not written yet; n50 unsourced in CEA.

## 2026-12-01 · spec 01 (revision) · building heat demand formulation
- **Changed:** `docs/formulation/01_building_heat_demand.{tex,md}` revised after
  reading the CEA Swiss database (commit 6689057). Window area from window/ERA
  ratio (f_win dropped); ventilation follows occupancy plus infiltration n50/20,
  with heat recovery by use type; use types as a set with floor-area shares (S3 =
  70 % office + 30 % lab); schedule OFF hours run at setback; DHW normalised per
  reference weekday; UA calibration replaced by validation against a benchmark;
  synthetic geometry (square footprint).
- **Tested:** documentation only; LaTeX not compiled here (no TeX installation),
  braces and equation references checked by script.
- **Open issues:** setback temperatures, ground reduction factor and validation
  benchmark need sources; process loads excluded pending review.

## 2026-11-30 · docs/formulation/01_building_heat_demand.md · heat demand spec (draft)
- **Changed:** added the draft formulation for hourly building heat demand
  (1R1C simulation in pre-processing, output as exogenous demand) as LaTeX plus
  a Markdown summary. No code or case inputs changed.
- **Tested:** the `.tex` compiles with `pdflatex` (4 pages).
- **Open issues:** not yet approved. Reference annual demand per building,
  SIA 2024 values (paywalled) and coverage of hospital/lab use types in the
  open CEA schedules are still to be confirmed.

## 2026-11-30 · no spec · ordered figure folders
- **Changed:** `src/plotting.py` writes into one tree under `figures/`
  ordered by stage: `00_style/` (palette), `01_inputs/<topic>/<variant>/`
  (weather now `01_inputs/weather/<variant>/{air_temperature,ghi,mean_days}.png`),
  `02_results/<case>/<scenario>/` (for result figures, cleared before each
  rerun via `figure_dir(..., clear=True)`), `03_report/` (hand-picked, never
  touched by the script). Variant/scenario are folder names, not file suffixes.
- **Tested:** `pytest tests/test_prep.py tests/test_plotting.py
  tests/test_empa_colors.py`; ran `python src/plotting.py`.
- **Open issues:** old flat `figures/*.png` files are not deleted; remove them by hand.

## 2026-11-30 · no spec · Empa colour scheme for all figures
- **Changed:** new `src/empa_colors.py`: anchors from the Empa PowerPoint
  themes, derived colours in OKLab. Scenario = hue (S1 blue #0688CD, S2 teal
  #029677, S3 Empa red #BE0000), site = lightness (Zurich dark, Lausanne
  medium, Lugano light) via `scenario_site_color()`; `SITE` (Empa violet,
  same lightness steps) for inputs that are identical in all scenarios, so
  they do not borrow a scenario hue; `CARRIER` for energy carriers; `QUAL`/`QUAL_PAIRED` for other
  categories; colormaps `empa_<hue>`, `empa_heat`, `empa_cool`, `empa_div`,
  `empa_div_cvd` (+ `_r`), registered with `register()`; matplotlib `STYLE`.
  `src/plotting.py` uses it. New setting `SITE_ENCODING`: `"extremes"`
  (default; marker at each line's max/min, Zurich filled, Lausanne ring, Lugano
  half-filled, legend) or `"labels"` (site name at the line end, no legend).
  New figures `palette_colormaps.png`, `palette_semantic.png` document the scheme.
- **Tested:** `pytest tests/test_prep.py tests/test_plotting.py
  tests/test_empa_colors.py` (24 passed: ramp lightness monotonic, diverging
  arms symmetric, scenario x site lightness order, both site encodings);
  colour-blind simulation of the scenario trio (worst pair dE 12.5, OKLab);
  inspected all figures in both modes.
- **Open issues:** the light (Lugano) shades of the three scenarios are close
  to each other; sites and carriers share hues, so never mix site/scenario
  colours with carrier colours in one figure (violet is also the IT-load
  carrier colour). In "labels" mode, labels of lines
  that end at the same value (GHI at night) are stacked but not clearly
  attributable; use "extremes" there. `tests/test_main.py` needs ehubx
  installed (not run in the cloud).

## 2026-11-29 · no spec · weather input figures
- **Changed:** `src/plotting.py` now covers input figures too, structured like
  the ABB case study script: SETTINGS block (variant, output folder, one
  `PLOT_*` switch per figure, save/show/DPI), Empa theme colours, one function
  per figure, `main()`. `python src/plotting.py` writes three PNGs (daily air
  temperature, daily GHI, mean January/July day in local time) for SMA, LUG,
  PUY to `figures/` (git-ignored).
- **Tested:** `pytest tests/test_prep.py tests/test_plotting.py` (9 passed);
  ran the script for the DRY and warm-summer variants and checked the figures.
- **Open issues:** none.

## 2026-11-29 · no spec (data prep) · MeteoSwiss climate data and weather prep
- **Changed:** added unmodified MeteoSwiss SIA 2028 future-climate files for
  SMA (Zurich), LUG (Lugano), PUY (Lausanne), 2020–2049 RCP8.5, DRY + 1-in-10
  warm summer, to `data/raw/meteoswiss/` (CC BY 4.0, README with structure).
  `src/prep.py`: `load_meteoswiss()`, `write_solar_irradiation()` (horizontal
  GHI in kW/m², one solar energy carrier per site because ehubx keys
  irradiation by stage and carrier, not hub), `write_hp_source_temperature()`
  (ambient air as heat-pump `temp_heat_in`, K). Model time t = 1..8760 is UTC
  from 1 Jan 00:00; local time only in plots/reports.
- **Tested:** `pytest tests/test_prep.py` (8 passed); generated files read back
  with ehubx's own `csv_parser.parse`.
- **Open issues:** raw time reference is undocumented (UTC inferred from a
  radiation-geometry check). Every other profile (occupancy, demand, workload,
  tariffs) must be converted to UTC before it enters a case. No case uses the
  files yet.

## 2026-11-27 · no spec · run settings in main.py, scenarios
- **Changed:** removed `case.yaml`; objective, solver and LP writing are now set
  in `src/main.py` as in the ehubX docs (LP writing on). Added `src/scenarios.py`
  (named changes applied after `parse()`), `--scenario` option, results folders
  named `<scenario>_<timestamp>`.
- **Tested:** `pytest tests/` (4 passed); `_smoke` base scenario solved end to end
  with GLPK.
- **Open issues:** the docs' `deactivate_*()` methods do not exist in ehubX @ d436c9b.

## 2026-11-26 · no spec · repository skeleton
- **Changed:** case-centric layout, `src/main.py` entry point, smoke case.
- **Tested:** `pytest tests/` (4 passed); `_smoke` solved end to end with GLPK.
- **Open issues:** no project cases migrated yet.

## 2026-12-04 · spec 01 sensitivity plot · setback 9 K row
- `plot_heat_sensitivity`: setback row now "0 K / 9 K (base 3 K)"; 9 K = CEA office/lab Ths_setb 12 °C, hospital unchanged (no setback hours).
- "no power limit" row only shown for 1R1C (in 5R1C the design-load limit almost never binds).
- Tested: `pytest tests/test_plotting.py` (7 passed); plot regenerated for 1R1C and 5R1C.
- Open: S3 5R1C 9 K setback saves only 0.1 kWh/m²a (37.8 → 37.7); not investigated.
- Typical-weeks plot: DHW line now Empa blue (was grey); heating red and cooling navy unchanged.
- New plausibility plots (switches PLOT_HEAT_SIGNATURE / _DURATION / _CARPET, Zurich, model = prep.HEAT_MODEL): energy signature (daily heating vs daily mean T_amb, linear fit and mean-UA slope), load duration curve (FLH, design-load limit dashed), carpet plot (day x hour, scenario-hue colour ramp, zero = grey). Tested: `pytest tests/test_plotting.py` (7 passed). Open: no full-load-hour benchmark yet (SIA 384/2 paywalled).

## 2026-12-07 · spec 03 · electricity import prices
- **Changed:** `data/raw/tariffs/` (Table 2 as `tariffs_2027.csv`, ElCom C4 means). `prep.py`: `OPERATOR_OF`, `load_tariffs`, `assign_tariff` (Eq. assign), `estimated_import` (Eq. Eest, COP_ref 3), `ht_indicator` (Eq. delta, local time on the UTC axis), `electricity_price` (Eq. price; `structure="flat"` = ElCom C4 total), `write_import_prices` (ehubx profile, `profile_key` price, CHF/kWh). `kpis.py`: `demand_charge` (Eq. dem, months in local time), `electricity_cost` (Eq. Cel). Spec 03 `.tex`/`.pdf` added. TODO in `scenarios.py` for the S3 medium-voltage sensitivity.
- **Assignment (building only, no DC yet):** S1 123/111/117 MWh, S2 935/844/883, S3 2110/1954/2029 → ewz NNB, AIL Std grid7, SiL PRO 30 (S1, S2), SIE Top (S3 Ecublens). Adding the DC only raises E_hat, so the classes hold; S2 Lausanne peak 287 kW stays < 400 kW for DC ≤ 100 kW.
- **Tested:** `pytest tests/ --ignore=tests/test_main.py` (80 passed; `test_main.py` needs ehubx, not installed here). New `tests/test_prices.py`: local-time HT windows incl. DST, HT hours/year, assignment, ElCom check (4 operators within 0.3 Rp/kWh), file layout, demand charge.
- **Open issues:** no case uses the prices yet; the KPI functions take the hourly import series, the results reader comes with the first case. Spot-energy sensitivity needs day-ahead data. Minimum billed power (SiL PRO n, SIE 30 kW) not applied. Feed-in price: separate spec.
- **Plots (same PR):** `plotting.py` switches `PLOT_PRICE_COMPONENTS`, `PLOT_PRICE_WEEK`, `PLOT_DEMAND_CHARGE` → `figures/01_inputs/electricity_prices/`: per-kWh components HT/NT, one week of c_t in local time, demand charge on the S1 Zurich estimated load (January, ewz HT peak). Tested: `pytest tests/test_plotting.py tests/test_prices.py` (32 passed). Finding: the billed peak (75 kW) is the morning reheat spike of space heating at the design-load limit; the demand charge is ~29 % of the estimated annual bill (9.5 of 32.8 kCHF).

## 2026-12-07 · spec 04 · grid carbon intensity of imports
- **Changed:** spec 04 `.tex`/`.pdf`. `src/fetch_grid_co2.py`: Electricity Maps API (key from `ELECTRICITYMAPS_API_KEY`), zone CH, hourly, `direct`, flow-traced, 10-day chunks → `data/raw/grid_co2/em_CH_<year>_...csv`. `prep.py`: `load_grid_co2` (gaps ≤ 3 h interpolated, longer = error), `grid_co2_shift` (Eq. sigma, weekday alignment, 2025 → 2027 = 48 h; leap 2024 = 96 h, wraps at 8784), `import_co2` (Eq. eimp, kg/kWh; `structure="flat"` sensitivity), `write_import_co2` (ehubx profile, `profile_key` co2, unit kg/kWh). Exports: nothing written (e_exp = 0, no credit). `kpis.py`: `import_emissions` (Eq. Mimp, ebar), `avoided_emissions` (Eq. avoid). `plotting.py`: `PLOT_GRID_CO2_YEARS` → `figures/01_inputs/grid_co2/grid_co2_years.png` (2024/25/26 monthly mean + 10–90 % band, winter/summer mean day). EM CSVs and generated `import_co2*.csv` git-ignored (licence: no redistribution; repo public).
- **Tested:** `pytest tests/ --ignore=tests/test_main.py` (88 passed) incl. new `tests/test_grid_co2.py` on synthetic files (shift/weekdays incl. leap year, units, gaps, incomplete 2026, file layout, KPIs). Plot rendered on synthetic data only. **Not tested against the real API** (no key here).
- **Open issues:** EM past-range path and max range per request unverified (first fetch will show); ehubx profile key `co2` checked in the parser of the old fork only, confirm on d436c9b; no case uses the profile yet.
- **Update (same day, after first fetch):** v5 path `/v5/carbon-intensity/actuals/range` (v4 fallback). Base changed to the last 12 complete months (`GRID_CO2_BASE = "last12"`: Jan–Nov 2026 + Dec 2025; sensitivities "2025", "2024"). Calendar mapping now per month: same calendar hour in the source year, moved ≤ 3 days to the same weekday (stays inside the source year) — `grid_co2_source_times` replaces `grid_co2_shift`. Plot shows the model input (dashed). Real data (Bea's laptop): mean 16/22/29 g/kWh (2024/25/26), 95–100 % of hours estimated by EM. Tested: `pytest tests/test_grid_co2.py` (11 passed).
- **Plots folder (asked by Bea, same PR):** 1R1C heat figures now go to `heat_demand/<variant>_1R1C/` (was `<variant>/`), like `_5R1C`. The 1R1C vs 5R1C comparison stays in `heat_demand/<variant>/`.

## 2026-12-15 · brief 03 (no spec) · case 01_noDC_test, hub test without data centre
- **Changed:** new case `cases/01_noDC_test/` (Zurich, S1, hub `ZH`): carriers El, SOL_ZH, MT, HT, LT; techs PV_ZH, HP_AIR_ZH (conversion El→MT, COP spec 05), HP_BOOST_ZH (El + MT → HT, constant COP 4.5), CH_ZH (El→LT, EER spec 06), TES_MT/HT/LT_ZH. Costs = placeholders from HEATWISE D7.2 Tab. 4–5 (EUR = CHF), fixed install costs left empty, `interest_rate_def` 0.0375 (SFOE WACC 2026, PV), PV export price 0, cap_max from the old fork + HP_air 126 kW. New `src/build_cases.py` writes the CSVs of every case from one `CASES` dict (one entry per case, only what differs; PV area default = GWR footprint, override 400 m² for this case). `prep.write_demands` added. `prep.write_hp_cop` now writes the conversion `out_eff` format (stage, tech, ec; kW/kW) instead of the `heatpump_params` profile (`profile_key` cop); test updated. Spec 05 section "Output to ehubx" is now out of date (to be updated in the spec).
- **Tested:** `python -m py_compile` only. Nothing run in the cloud (Bea runs prep and the solve locally).
- **Open issues:** HP_air cap_max 126 kW = S1 design heating load, so with the booster's MT draw it can bind in the design-limit hours (the build script prints a warning); PV area 400 m² is the old NEST value, not the S1 roof; empty network YAMLs and the combined price + CO2 import profile are untested in ehubx d436c9b.


## 2026-12-15 · spec 04 plots · grid CO2 model input only
- `plotting.py`: `PLOT_GRID_CO2_INPUT` → `grid_co2/grid_co2_input.png` (hourly base profile on the 2027 axis + 7-day mean; mean day winter / transition / summer, local time) and `PLOT_GRID_CO2_CARPET` → `grid_co2/grid_co2_carpet.png` (day × hour, violet ramp, capped at P99.5). Both skip with a message if the EM files are missing.
- Tested: rendered on synthetic EM files only (real data is on Bea's laptop); `pytest tests/test_plotting.py`.

## 2026-12-15 · brief 05 (no spec) · first heat demand validation: S1 vs NEST SolAce (shapes only)
- **Changed:** new `src/validate_heat_demand.py`. Reads the measured NEST SolAce heating power (Heer et al. 2024, figshare 24551971; local time → UTC, 1-min → hourly, hours with < 45 readings dropped, repeated DST hour dropped) and the spec 01 S1 Zurich space heating; divides each by its own Oct–Apr mean and computes D-020 (b) energy signature, (c) PAR + load duration, (d) mean week (weekend/weekday ratio, descriptive). Figure `figures/05_validation/S1_vs_nest_solace.png`. `data/raw/nest/` git-ignored (no licence on the record).
- **Tested:** model side on the real inputs; NEST side on synthetic files only (figshare not reachable from the cloud). `pytest tests/test_prep.py` (46 passed). Model S1 Zurich: PAR 7.1, weekend/weekday 0.28, heat > 0 in 26 % of Oct–Apr hours.
- **Open issues:** heating season Oct–Apr is a proposal (to confirm); no quantitative shape measure (not decided); level (a) not compared with this source (SolAce ~103 m² research unit).
- **Update (same day, real NEST data):** SolAce holds ~22 °C day and night, all week (setp_office Dec–Feb hourly means 21.5–22.4 °C; office presence ≤ 8 %), so the script also runs the model with 0 K setback (`load_model(setback=False)`, second figure). Results Oct–Apr: model base PAR 7.1, weekend/weekday 0.28, heat > 0 in 26 % of hours; model without setback 3.9 / 1.03 / 58 %; SolAce 3.6–5.7 / 1.02 / 60 %. Base fails (d) against this reference; without setback the shapes agree. The setback itself is not tested by this source.
- **Update 2 (same day):** figures for 1R1C and 5R1C, each with and without setback (`load_model(setback, model)`). Oct–Apr PAR / weekend-weekday / hours with heat: 1R1C base 7.1/0.28/26 %, 1R1C no setback 3.9/1.03/58 %, 5R1C base 7.8/0.36/44 %, 5R1C no setback 4.6/0.95/76 %, SolAce 3.6–5.7/1.02/54–75 %. Bea (15 Dec): remove the setback; spec 01 not yet changed (needs a spec update before `prep.py` changes).

## 2026-12-15 · spec 01 (D-022, D-023) · no setback in the base
- **Changed:** `prep.SETBACK = False` (new switch): setback depth 0 K for all use types and scenarios; `SETBACK = True` restores the CESAR-P depths (office/lab 3 K, hospital 2.7 K) as a sensitivity. Spec 01 `.tex`: symbol table, setpoint paragraph (reason + numbers from brief 05), power-limit paragraph. PDF NOT rebuilt (no LaTeX in the cloud). `plotting.py` tornado: "setback 3 K / 9 K (base 0 K)". `validate_heat_demand.py` uses the switch; figures renamed (base = no setback, `_setback` = sensitivity).
- **Results (1R1C, kWh/m²a heating, setback → none):** S1 ZH 41.0 → 45.8, LU 22.6 → 26.6, LA 30.7 → 34.7; S2 unchanged (61.7 / 38.8 / 48.6, schedule has no setback hours); S3 ZH 38.3 → 39.8, LU 21.3 → 22.4, LA 29.5 → 30.8. Cooling rises slightly (S1 ZH 23.3 → 24.9).
- **Tested:** `pytest tests --ignore=tests/test_main.py` (102 passed; test_main needs ehubx, not installed in the cloud). `python src/validate_heat_demand.py` on the real SolAce files.
- **Open issues:** setback depth/timing to be discussed with the supervisors (D-023); case 01_noDC_test demands must be rebuilt (`python src/build_cases.py`).
