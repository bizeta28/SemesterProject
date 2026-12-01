# CESAR-P: SIA 2024 nominal profiles (office, hospital)

Source: [CESAR-P](https://github.com/hues-platform/cesar-p-core) (Empa, Urban Energy Systems Lab),
folder `src/cesarp/SIA2024/generated_params/nominal/`, pinned to commit
[`24a7b90ff7ce863ac6316f3be1445db96b31826a`](https://github.com/hues-platform/cesar-p-core/tree/24a7b90ff7ce863ac6316f3be1445db96b31826a)
(repository HEAD on 1 Dec 2026). Downloaded 1 Dec 2026 from
`raw.githubusercontent.com/hues-platform/cesar-p-core/<commit>/<path>`, **unmodified**.

The files are hourly (8760 h) nominal profiles that CESAR-P derived from SIA 2024 (2016)
(file header: `SOURCE: Norm SIA2024-2016`), one per building type.

## Licence

GNU AGPL-3.0, full text in `LICENSE` (repository root, same commit). The two data files are
redistributed unmodified with the licence. This project only reads numbers from them; no
CESAR-P code is copied into `src/`.

## Files

| File | What we take from it | Feeds (spec 01) |
|---|---|---|
| `SIA2024_OFFICE_nominal.csvy` | `heating_setpoint_schedule` and `cooling_setpoint_schedule` (°C): occupied 20.3 / 26.0, unoccupied 17.3 / 29.0 | setback depth Δθ^sb = 3.0 K (office; also used for lab) |
| `SIA2024_HOSPITAL_nominal.csvy` | same columns: occupied 20.8 / 26.0, unoccupied 18.1 / 28.7 | Δθ^sb = 2.7 K (hospital) |
| `LICENSE` | AGPL-3.0 text | – |

Format: YAML header between `---` lines, then `;`-separated hourly data with column
`hour_of_year` and one column per schedule. `src/prep.py` reads the two setpoint columns and
takes Δθ^sb = max − min of the heating setpoint (and min − max of the cooling setpoint).

## Caveats

- The setpoints themselves come from CEA (21/26 °C office); only the depth of the setback is
  taken from CESAR-P, because CEA documents its setback values as carried over from an old
  database without source.
- CESAR-P setpoints are area-weighted over the room mix of each building type, hence values
  like 20.3 °C rather than SIA 2024's room setpoints.
- CESAR-P has no laboratory profile: the lab uses the office depth (assumption; sensitivity
  with no lab setback).
- Profiles start on 1 Jan 2019 local time (`START_DATE` in the header); only the two values
  per column are used, not the timing.

## SHA-256 (as downloaded)

```
0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0  LICENSE
0f946b88bb824cce2c5f38ac708da7a5522fcd316c399afcdd5e8c02ad76438b  SIA2024_OFFICE_nominal.csvy
2745a92a307ec26fadfbe9169b720b23b0d855366a4ca1e1a0f8e7715cbd109f  SIA2024_HOSPITAL_nominal.csvy
```
