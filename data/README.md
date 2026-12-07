# Data

`data/raw/` holds every input profile **once**, as received. Files derived
from it (ehubx-format CSVs) are produced by `src/prep.py`.

This repository is **public**. Only add data that has been cleared for
publication. Anything else stays local and is listed below as "local only".

| File | Content | Unit / resolution | Source | Cleared for public repo |
|---|---|---|---|---|
| `raw/meteoswiss/*.csv` | MeteoSwiss hourly future reference years (SIA 2028 supplement), stations SMA, LUG, PUY, 2020–2049 RCP8.5, DRY + warm summer; see `raw/meteoswiss/README.md` | °C, %, m/s, W/m²; hourly, 8760 h, UTC | [opendata.swiss](https://opendata.swiss/en/dataset/klimaszenarien-furs-zukunftige-innenraumklima-sia-2028), CC BY 4.0 | Yes (open data) |
| `raw/cea/**` | City Energy Analyst Swiss database: use-type parameters (SIA 2024), weekly schedules, window g/frame fraction, n50 by construction period; see `raw/cea/README.md` | W/m², m²/person, L/(s·person), °C, 1/h; hourly schedules in local time | [CEA](https://github.com/architecture-building-systems/CityEnergyAnalyst) @ `6689057`, MIT | Yes (open source, MIT) |
| `raw/pongelli/*` | Pongelli et al. (2023) supplementary material: Swiss building archetypes per construction period (U-values, window/ERA ratio, construction type, geometry, final energy) from energy performance certificates; see `raw/pongelli/README.md` | W/(m²·K), m², kWh/m²; one value set per period (25th/50th/75th percentile) | [Buildings 13:40](https://doi.org/10.3390/buildings13010040), CC BY | Yes (open access, CC BY) |
| `raw/gwr/gwr_extract.csv` | GWR building register subset: existing office, hospital and school/university/research buildings in ZH, TI, VD (footprint, volume, storeys, period); see `raw/gwr/README.md` | m², m³, –; one row per building | [BFS, GWR public data](https://www.housing-stat.ch/de/data/supply/public.html), free use with attribution | Yes (public data, level A); full canton files local only |
| `raw/cesarp/*` | CESAR-P hourly nominal profiles derived from SIA 2024 (2016) for office and hospital; only the setpoint columns are used (setback depth); see `raw/cesarp/README.md` | °C; hourly, 8760 h | [CESAR-P](https://github.com/hues-platform/cesar-p-core) @ `24a7b90`, AGPL-3.0 | Yes (open source, AGPL-3.0, unmodified) |
| `raw/tariffs/*.csv` | Electricity tariffs 2027 of ewz, AIL, SiL, SIE (energy, grid, levies, HT/NT windows, demand charges, fixed fees) and ElCom C4 annual means, hand-typed; see `raw/tariffs/README.md` | Rp/kWh, CHF/(kW·month), CHF/month; HT windows in local time | Operators' published 2027 tariffs; [ElCom](https://www.strompreis.elcom.admin.ch) | Yes (published tariffs, StromVV Art. 7b) |
