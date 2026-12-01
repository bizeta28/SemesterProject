# GWR: Federal Register of Buildings and Dwellings (public data)

Source: Bundesamt für Statistik (BFS), Eidg. Gebäude- und Wohnungsregister (GWR), public data
(level A, VGWR Art. 16), download per canton from <https://www.housing-stat.ch/de/data/supply/public.html>.
Cantons ZH, TI, VD downloaded 1 Dec 2026 (export date `GEXPDAT` 2026-12-01).

**Raw data:** the BFS states that GWR data are not corrected, imputed or statistically enhanced.
Fields can be empty or wrong; `src/prep.py` filters them (spec 01, Eq. gwr) and reports counts.

## Licence

Free use, including commercial. **Attribution required:** "Bundesamt für Statistik;
Eidg. Gebäude- und Wohnungsregister". Full text in `license.pdf`.

## Files

| File | Content | Committed |
|---|---|---|
| `gwr_extract.csv` | Subset written by `src/gwr_extract.py`: cantons ZH, TI, VD; existing buildings (`GSTAT` 1004); classes `GKLAS` 1220 office, 1263 school/university/research, 1264 hospital; all construction periods; 16 columns (see below); values unmodified. 14 903 buildings | Yes |
| `kodes_codes_codici.csv` | Code list (meaning of every code, DE/FR/IT) | Yes |
| `gebaeude-batiment-edificio_specifications.pdf` | Field list of the building table | Yes |
| `license.pdf`, `readme.pdf` | Licence and download description from the BFS | Yes |
| `<canton>/gebaeude_batiment_edificio.csv` | Full building table per canton, tab-separated | **No** (35-80 MB, git-ignored) |

The download also contains entrances, dwellings, GeoJSON and SQLite files. They are not needed
and were deleted.

Columns in the extract: `EGID` building id; `GDEKT` canton; `GGDENR`, `GGDENAME` municipality;
`GSTAT` status; `GKAT` category; `GKLAS` class; `GBAUJ` construction year; `GBAUP` construction
period (8015 = 1971-1980); `GAREA` footprint area [m²]; `GVOL` volume [m³]; `GVOLNORM` volume norm
(961 SIA 116, 962 SIA 416, 969 unknown); `GVOLSCE` volume source; `GASTW` number of storeys;
`GEBF` energy reference area [m²]; `GEXPDAT` export date.

## Reproduce

1. Download cantons ZH, TI, VD from the page above, unzip into `data/raw/gwr/ZH/`, `TI/`, `VD/`.
2. `python src/gwr_extract.py`. With a download of the same date the hash below must match;
   a later download will differ, because the register is updated continuously.

## Caveats

- Coverage is incomplete for non-residential buildings: in 1971-1980 offices, `GASTW` is filled
  for about 74 % and `GVOL` for about 39 %; Ticino has no `GVOL` at all for these classes.
- `GVOL` may include basements (SIA 416), so volume / (footprint × storeys) can overestimate
  storey height.
- Class 1263 mixes schools with university and research buildings.

## SHA-256

```
24f36671dff148e12db0f830df892777cf54431d9b4225cc1325bbfd7c0caf99  gwr_extract.csv
095206a352cd2be5d6cc759cc331679b92e69815e992553160001cbd3c9fb52d  kodes_codes_codici.csv
dc14d7c0ce480bfa9344559a02470f1136e87ce611d00bd791fe246e025f00e2  gebaeude-batiment-edificio_specifications.pdf
f2ab9273d325a0ec3d6c94398a61cc17cf3f119ef44265543f856027b0334bc8  license.pdf
e1c3b210d6081fa0cc2bece5cd2d13ce19bbac8036a8577a7f42912d48b479e9  readme.pdf
```

Full canton files as downloaded (not committed):

```
3d83dece490c0b7bc597f75307fa9b6dd69ff5a5184e01583b4cce60df63a34f  ZH/gebaeude_batiment_edificio.csv
26f7b2c88808a682a6c042d73f2bf56a898628c0e7af253d94ddde5ef64b5f12  TI/gebaeude_batiment_edificio.csv
223d5073564b9d9e90a86c40397b427c30f31fc6f316d4fe00456bf075786f31  VD/gebaeude_batiment_edificio.csv
```
