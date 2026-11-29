# MeteoSwiss climate scenarios for future indoor climate (SIA 2028 supplement)

Source: `klimaszenarien-raumklima_2056.csv.zip` from
[opendata.swiss](https://opendata.swiss/en/dataset/klimaszenarien-furs-zukunftige-innenraumklima-sia-2028)
(dataset last updated 15 Dec 2021; zip sha256 `020974b30d967fca4a3ac324fe13d9e6b37b53a6bb8f6b2b41e56e3c48dd28b9`).

Only the files the model uses are committed, unmodified (the full zip is
33 MB). Do not edit them; derived model inputs are produced by `src/prep.py`.

| File | Site | Use |
|---|---|---|
| `SMA_2035_RCP85_DRY.csv` | Zurich / Fluntern | base case |
| `LUG_2035_RCP85_DRY.csv` | Lugano | base case |
| `PUY_2035_RCP85_DRY.csv` | Pully (Lausanne) | base case |
| `*_2035_RCP85_1in10-warmsummer.csv` | same three | warm-summer sensitivity |
| `Klimaszenarien-Raumklima_Metadata.csv` | all 45 stations | station list, parameter units, licence (`;`-separated, Latin-1, CRLF) |

To add another station or variant, download the zip again and copy the file
here unchanged.

## Licence and required citation

CC BY 4.0. Citation required (wording from the metadata file in the zip):

> Source: MeteoSwiss (Hrsg.) 2021: Climate scenarios for future indoor climate:
> hourly climate datasets for the future as a supplement to SIA 2028, Federal
> Office of Meteorology and Climatology MeteoSwiss, Building Department of the
> Canton of Zurich, Federal Office for the Environment (FOEN), Swiss Society of
> Engineers and Architects (SIA) and Lucerne University of Applied Sciences and
> Arts (HSLU), Zurich.

## Structure of the full dataset (checked 29 Nov 2026)

- 271 files: `Klimaszenarien-Raumklima_Metadata.csv` (`;`-separated, Latin-1)
  plus 270 hourly CSVs named `<STATION>_<YEAR>_<RCP>_<VARIANT>.csv`.
- 45 stations x 6 variants:
  `2035_RCP85` (period 2020–2049), `2060_RCP26` and `2060_RCP85` (2045–2074),
  each as `DRY` (design reference year, typical) and `1in10-warmsummer`.
  There is no 2035 RCP2.6 file.
- Each CSV: 8760 rows, 365 days, no 29 February, one nominal year (2035 or 2060).
- Columns: `time.yy, time.mm, time.dd, time.hh` (hh = 0–23),
  `tre200h0` air temperature 2 m [°C], `ure200h0` relative humidity [%],
  `fkl010h0` mean wind speed [m/s], `fkl010h1` peak gust [m/s],
  `dkl010h0` wind direction [°], `skycover` cloud cover [%],
  `gls` global horizontal irradiance [W/m²], `str.diffus` diffuse horizontal
  irradiance [W/m²], `str.direkt` direct normal irradiance [W/m²]. All hourly means.
- `skycover` is empty for 20 stations (incl. PUY, NABLAU, REH). No other gaps.
- Time reference is not documented in the dataset. A check of
  `gls ≈ diffus + direkt·cos(zenith)` fits best with UTC and the hour label at
  (roughly) the start of the hour, not CET. Treat timestamps as UTC.
