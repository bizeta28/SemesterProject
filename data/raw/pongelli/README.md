# Pongelli et al. (2023): Swiss building archetypes from energy performance certificates

Source: A. Pongelli, Y. D. Priore, J.-P. Bacher, T. Jusselme, "Definition of Building Archetypes
Based on the Swiss Energy Performance Certificates Database", *Buildings* 13(1), 40 (2023),
doi [10.3390/buildings13010040](https://doi.org/10.3390/buildings13010040).
Files are the article's supplementary material,
<https://www.mdpi.com/article/10.3390/buildings13010040/s1>, downloaded 1 Dec 2026, **unmodified**.

## Licence

CC BY (article page footer: CC BY 4.0; page metadata says 3.0). Both allow redistribution with
attribution; cite the article above.

## Files

| File | Content | Used? |
|---|---|---|
| `Multi Family House.xlsx` | 9 sheets, one per construction period (before 1919 … 2011–2019). For each variable: sample count, 25th percentile, median, 75th percentile. Variables: ERA, form factor, floors, floor height, U-values and surfaces of roof, walls, windows, floor; window-to-ERA ratio; final energy for heating and DHW (kWh/m²); counts by construction type (heavy/medium/light) and by heating energy source | Yes: U-values, construction type (spec 01) |
| `Single Family House.xlsx` | Same layout for single-family houses | No |
| `Building Archetypes description sheets.pdf` | Figures S1–S9: one datasheet per period, SFH and MFH side by side (same values as the xlsx, plus shares) | Reference only |

## What spec 01 takes (MFH sheet `1971-1980`, medians)

Base case 1971–1980 (decided 1 Dec 2026); sensitivity: sheet `2011-2019`.

| Variable in xlsx | Median | Spec 01 symbol |
|---|---|---|
| Walls: U-value | 0.67 W/(m²·K) | U^wall |
| Roof: U-value | 0.49 W/(m²·K) | U^roof |
| Floors: U-value | 1.00 W/(m²·K) | U^floor |
| Windows: U-value | 1.8 W/(m²·K) | U^win |
| Window to ERA ratio | 0.16 | not used (shallow flats; gives 60–71 % glazing on deep S2/S3). Window-to-wall ratio comes from CEA |
| Construction type counts (Heavy 2273 / Medium 873 / Light 26 / Very light 3) | heavy | construction class m (0.5 MJ/(m²·K), SIA 380/1) |

`src/prep.py` reads these values from the xlsx; nothing is copied by hand.

## Caveats

- **Residential archetypes** applied to office, hospital and lab buildings: no non-residential
  equivalent with open data was found. Assumption.
- **Window to ERA ratio** is exactly 0.16 at the median (often also at the 75th percentile) in
  every period from 1946 on. This suggests many certificates use a default value rather than a
  measured one. Kept as is, no sensitivity.
- **"Final energy heating"** is delivered final energy (fuel or electricity, after the heating
  system), not useful heat demand. Not usable as a validation benchmark without per-carrier
  efficiencies.
- Values describe certified buildings, including renovated ones; the sample is not the full stock.
- The sheet title row has a typo ("Referemce"), and "Final energy DHN" is DHW. Kept unmodified.

## SHA-256 (as downloaded)

```
e662a8633ba5c1b2f0371c1bb183ae7c9366b50514980a19477964c19b6f577e  Building Archetypes description sheets.pdf
d7e410131d827d00e7f8c862a528cfb4edf75da1608cee9252bdb872f780270c  Multi Family House.xlsx
a13d3b2b7594b34c0f6bcea4626157b7fb818cdbaa678f811fde6ba496558177  Single Family House.xlsx
```
