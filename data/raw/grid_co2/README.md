# Grid carbon intensity (Electricity Maps)

Hourly CO2 intensity of electricity consumed in Switzerland (spec 04).
**The CSV files are not in the repository**: the Electricity Maps terms forbid
redistribution, and this repository is public. Fetch them yourself with your
own API key (academic access):

```
$env:ELECTRICITYMAPS_API_KEY = "<your key>"      # PowerShell
python src/fetch_grid_co2.py                      # base: 2025, direct, flow-traced
python src/fetch_grid_co2.py --years 2024 2026    # year check / sensitivity
```

| File | Content |
|---|---|
| `em_CH_<year>_<direct\|lifecycle>_<flowtraced\|production>.csv` | `datetime_utc` (start of hour, UTC), `g_co2_kWh` [g CO2/kWh], `is_estimated`, `estimation_method`, `is_resampled` |

Base case: 2025, `emissionFactorType=direct` (operational), `flowTraced=true`
(consumption mix incl. imports). Source to cite in any figure or report:
Electricity Maps, https://www.electricitymaps.com.
