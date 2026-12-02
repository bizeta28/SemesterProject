# 02 · Non-IT building electricity demand (pre-processing)

**Status:** draft, 2 Dec 2026, decisions by Bea of 2 Dec included, not yet approved.
Full formulation: [`02_building_electricity_demand.tex`](02_building_electricity_demand.tex)
(compile with `pdflatex`; the PDF is not committed).

**Scope:** pre-processing only. Hourly electricity demand of appliances and lighting per
building (3 scenarios), 8760 h, UTC, in kW. ehubx reads it as exogenous electricity demand.
Not included: data-centre IT load (separate input), heat pumps (optimised).

**Method:** P_el = A_E · Σ_u w_u (q_app σ_app + q_li σ_li) / 1000, with the same CEA
(SIA 2024) peak powers and UTC schedules, including CEA's monthly multiplier, that spec 01
uses for the internal gains. So the electricity equals the appliance and lighting gains of
the heat model, hour by hour.

- No daylight dependence of lighting (CEA and CESAR-P have none).
- No fans (window ventilation in the base case), no auxiliary pumps.
- Lab process electricity (CEA Epro 16.5 W/m², 24/7) parked, like the process heat.
- Plausibility: annual kWh/m² per end use vs CESAR-P SIA 2024 nominal profiles; deviation
  reported, not corrected.
- Same profile at all three sites (no weather input).

**Open:** writer to the case `demands.csv` waits for the hub / energy-carrier ids.
