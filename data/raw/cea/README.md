# City Energy Analyst (CEA), Swiss database: use types, schedules, envelope

Source: [City Energy Analyst](https://github.com/architecture-building-systems/CityEnergyAnalyst),
Architecture and Building Systems, ETH Zurich, folder `cea/databases/CH/`, pinned to commit
[`6689057eb336ccbc7e0cf2e6c404a6a2af2fc01b`](https://github.com/architecture-building-systems/CityEnergyAnalyst/tree/6689057eb336ccbc7e0cf2e6c404a6a2af2fc01b/cea/databases/CH)
(last commit touching `cea/databases/CH`, 13 Sep 2026). Downloaded 1 Dec 2026 from
`raw.githubusercontent.com/architecture-building-systems/CityEnergyAnalyst/<commit>/<path>`.

Only the files the model uses are committed, **unmodified**, with the folder
layout of `cea/databases/CH/`. Do not edit them; derived inputs are produced by
`src/prep.py`. Spec: `docs/formulation/inputs/01_building_heat_demand.tex`.

## Licence

MIT, copyright (c) 2013 Architecture and Building Systems, ETH Zurich. Full text in `LICENSE`
(copied from the repository root at the same commit).

## Files

| File | What we take from it | Feeds (spec 01) |
|---|---|---|
| `ARCHETYPES/USE/USE_TYPES.csv` | Rows OFFICE, HOSPITAL, LAB: `Occ_m2p` (m²/person), `Qs_Wp` (W/person sensible), `Ea_Wm2`, `El_Wm2` (W/m²), `Ths_set_C`, `Tcs_set_C` (°C), `Ve_lsp` (L/(s·person)), `Vww_ldp` (L/(person·d)) | a^p, q^p = Qs/Occ, q^app, q^li, θ^H,set, θ^C,set, V^e, v^DHW |
| `ARCHETYPES/USE/SCHEDULES/SCHEDULES_LIBRARY/OFFICE.csv`, `HOSPITAL.csv`, `LAB.csv` | 72 rows (Weekday, Saturday, Sunday × 24 h, local time): `occupancy`, `appliances`, `lighting`, `hot_water` (fraction of peak), `heating`, `cooling` (SETPOINT / SETBACK / OFF) | σ^occ, σ^app, σ^li, σ^hw, χ^H, χ^C (after mapping to 2035 and shifting to UTC) |
| `ARCHETYPES/USE/SCHEDULES/MONTHLY_MULTIPLIERS.csv` | Rows OFFICE, HOSPITAL, LAB: multiplier per month (0.8 in every month); no source given in the file | μ (spec Eqs. mu_occ, mu_el), applied by CEA in `cea/demand/occupancy.py` |
| `ARCHETYPES/USE/SCHEDULES/SCHEDULES_LIBRARY/schedule_references.txt` | Mapping of CEA use types to SIA 2024 (2015) room types (office 3.1, lab 9.3, hospital 8.1/8.2/8.3 mix) | citation of the use parameters |
| `ASSEMBLIES/ENVELOPE/ENVELOPE_WINDOW.csv` | `G_win` (solar transmittance) and `F_F` (frame fraction) per window type | g, F^sh = 1 − F_F |
| `ASSEMBLIES/ENVELOPE/ENVELOPE_TIGHTNESS.csv` | `n50` (1/h) per tightness class | n^50 |
| `ARCHETYPES/CONSTRUCTION/CONSTRUCTION_TYPES.csv` | Per construction period: tightness class (`type_leak`) and window type (`type_win`) | links period → n^50 and window type |

## What we deliberately do not use

- **Setback temperatures** (`Ths_setb_C`, `Tcs_setb_C`): `schedule_references.txt` says they are
  "kept the same as the old CEA Database", not SIA 2024. Our setbacks are set in the spec.
- **Wall, roof and floor U-values** (`ASSEMBLIES/ENVELOPE/ENVELOPE_WALL.csv` etc., not committed):
  U-values come from Pongelli et al. (2023) instead.
- **Process loads** (`Qhpro_Wm2`, `Epro_Wm2` in `USE_TYPES.csv`): excluded for now, under review.
- **UNIVERSITY** use type: it is a lecture hall (SIA 4.4); S3 uses an office + lab mix instead.

## Caveats

- `n50` values in `ENVELOPE_TIGHTNESS.csv` have no source in CEA.
- The reference column of `ENVELOPE_WINDOW.csv` cites SIA 2032 (grey energy); it is unclear whether
  `G_win` and `F_F` come from that source.
- Schedules are in **local time** (CET/CEST). The model runs in UTC (t = 1 is 1 Jan 00:00 UTC),
  so `src/prep.py` must shift them.

## SHA-256 (as downloaded)

```
55c64b5f0da4687caa631597811fa29f8e8266af76643d704791876a58588041  LICENSE
e70040a1d495da32939ed5a724ef328c7c77273b342102fb5ca0fb785d3aefa1  ARCHETYPES/USE/USE_TYPES.csv
34351a13ce245c29639c8aa2b464061549a39e6c7c45b6df0a2b164105d35d3d  ARCHETYPES/USE/SCHEDULES/SCHEDULES_LIBRARY/OFFICE.csv
420c301f18a6a9a59490d5eccbadec96bd133deeef48e5b3a2f6ba28c054e13e  ARCHETYPES/USE/SCHEDULES/SCHEDULES_LIBRARY/HOSPITAL.csv
e565d71fb3ef64e21e25fb295a310aa4a2035a9931320073aadb65b945266a70  ARCHETYPES/USE/SCHEDULES/SCHEDULES_LIBRARY/LAB.csv
b26971c0d01fc2813e0e4d6c33fb0e68c58e29ffb276d85c0e3d52ac3bc06a14  ARCHETYPES/USE/SCHEDULES/SCHEDULES_LIBRARY/schedule_references.txt
05be6a3dcd3530f7e2734f0f0c5b3e2a7b7c6e42db051a32de7ea17dd2849d51  ARCHETYPES/USE/SCHEDULES/MONTHLY_MULTIPLIERS.csv
50de8576075e7b38cf6c5c136ba366dcfbdfc36dcac6a35f6d52186e6d198eea  ASSEMBLIES/ENVELOPE/ENVELOPE_WINDOW.csv
ff2695ab4cc4dd8b48925ce9d2bdf39caf686d37d5c418de2a32e5a70c0c992b  ASSEMBLIES/ENVELOPE/ENVELOPE_TIGHTNESS.csv
305124be6b301618bd65b5c35fb2607c72ecc626457b5cf265d357d918991b30  ARCHETYPES/CONSTRUCTION/CONSTRUCTION_TYPES.csv
```

To re-download, fetch each path above from the pinned commit; the hashes must match.
