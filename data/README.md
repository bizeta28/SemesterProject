# Data

`data/raw/` holds every input profile **once**, as received. Files derived
from it (ehubx-format CSVs) are produced by `src/prep.py`.

This repository is **public**. Only add data that has been cleared for
publication. Anything else stays local and is listed below as "local only".

| File | Content | Unit / resolution | Source | Cleared for public repo |
|---|---|---|---|---|
| `raw/meteoswiss/*.csv` | MeteoSwiss hourly future reference years (SIA 2028 supplement), stations SMA, LUG, PUY, 2020–2049 RCP8.5, DRY + warm summer; see `raw/meteoswiss/README.md` | °C, %, m/s, W/m²; hourly, 8760 h, UTC | [opendata.swiss](https://opendata.swiss/en/dataset/klimaszenarien-furs-zukunftige-innenraumklima-sia-2028), CC BY 4.0 | Yes (open data) |
| `raw/cea/**` | City Energy Analyst Swiss database: use-type parameters (SIA 2024), weekly schedules, window g/frame fraction, n50 by construction period; see `raw/cea/README.md` | W/m², m²/person, L/(s·person), °C, 1/h; hourly schedules in local time | [CEA](https://github.com/architecture-building-systems/CityEnergyAnalyst) @ `6689057`, MIT | Yes (open source, MIT) |
