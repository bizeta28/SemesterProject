"""Write the profile CSVs of every case from data/raw/ (one script for all cases).

The YAML files of a case are hand-written (decided 27 Nov 2026); this script
writes only the CSVs they point to, using the writers in prep.py. Each case is
one entry of CASES and holds only what differs between cases. Usage, from the
repository root:

    python src/build_cases.py                 # all cases
    python src/build_cases.py 01_noDC_test    # one case
    python src/main.py 01_noDC_test           # then solve

Files written per case (hub = site code, e.g. ZH; tech ids end in _<code>):

    basic/profiles/demands.csv           MT / HT / LT / El demand [kW]       (specs 01, 02)
    basic/profiles/hp_air_cop.csv        COP of HP_AIR_<code> [kW/kW]         (spec 05)
    basic/profiles/chiller_eer.csv       EER of CH_<code> [kW/kW]             (spec 06)
    basic/profiles/import_co2_price.csv  grid price [CHF/kWh] + CO2 [kg/kWh]  (specs 03, 04; git-ignored)
    renewables/solar_irradiation.csv     GHI [kW/m^2]
    renewables/solar_areas.csv           roof area [m^2]

Needs the Electricity Maps files in data/raw/grid_co2/ (local only, spec 04).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

import prep

CASES_DIR = prep.REPO_ROOT / "cases"
STAGE = "S1"  # one ehubx stage (2027) in every case so far

# Site -> code used for hub id, solar carrier and tech-id suffix.
SITE_CODE = {"Zurich": "ZH", "Lugano": "LU", "Lausanne": "LA"}

# One entry per case: only what differs. Keys:
#   scenario     building scenario of specs 01-03 (S1 office, S2 clinic, S3 research)
#   sites        list of sites; one hub per site
#   pv_area_m2   optional override of the PV area per hub [m^2];
#                default = roof area = GWR footprint A_fp of the building (spec 01, Eq. Aroof)
CASES: dict[str, dict] = {
    "01_noDC_test": {  # brief 03, D-016 to D-018
        "scenario": "S1",
        "sites": ["Zurich"],
        "pv_area_m2": 400.0,  # PLACEHOLDER old fork (NEST), D-018; must equal cap_max of PV_ZH in hubs.yaml
    },
}


def pv_area_m2(case: dict) -> float:
    """PV area per hub [m^2]: override, else roof area = GWR footprint (spec 01)."""
    if case.get("pv_area_m2") is not None:
        return float(case["pv_area_m2"])
    return prep.gwr_geometry(case["scenario"])["A_fp_m2"]


def cap_max_kw(hubs_yaml: Path) -> dict[str, float]:
    """cap_max [kW] per tech id from hubs.yaml (for the check only; kW entries only)."""
    caps, tech = {}, None
    for line in hubs_yaml.read_text().splitlines():
        if m := re.match(r"\s*- tech_id:\s*(\S+)", line):
            tech = m.group(1)
        elif tech and (m := re.match(r"\s*cap_max:\s*([\d.]+)\s*kW\b", line)):
            caps[tech] = float(m.group(1))
    return caps


def build(name: str) -> None:
    case = CASES[name]
    inputs = CASES_DIR / name / "inputs"
    profiles = inputs / "basic" / "profiles"
    scenario = case["scenario"]
    sites = case["sites"]
    area = pv_area_m2(case)

    demands, hps, chillers, solar = {}, [], [], {}
    price_co2, headers = {}, {k: [] for k in ("stage_id", "hub_id", "ec_id", "profile_key", "unit")}
    checks = []
    el, _ = prep.electricity_demand(scenario)  # same at all sites (spec 02)
    co2 = prep.import_co2()  # one zone CH (spec 04)
    for site in sites:
        code, station = SITE_CODE[site], prep.SITE_STATIONS[site]
        heat, _ = prep.simulate_heat_demand(scenario, station)
        demands |= {
            ("MT", STAGE, code): heat["Q_H_kW"],     # space heating
            ("HT", STAGE, code): heat["Q_DHW_kW"],   # DHW
            ("LT", STAGE, code): heat["Q_C_kW"],     # space cooling
            ("El", STAGE, code): el["P_el_kW"],      # non-IT electricity
        }
        hps.append((STAGE, f"HP_AIR_{code}", "MT", station))
        chillers.append((STAGE, f"CH_{code}", "LT", station))
        solar[f"SOL_{code}"] = station

        # Grid import (spec 03: operator default LV tariff, building-only estimate)
        operator = prep.OPERATOR_OF[(scenario, site)]
        E_hat, P_hat = prep.estimated_import(scenario, site)
        tariff = prep.assign_tariff(operator, E_hat, P_hat)
        price_co2[f"price_{code}"] = prep.electricity_price(operator, tariff)
        price_co2[f"co2_{code}"] = co2
        for key, unit in (("price", "CHF/kWh"), ("co2", "kg/kWh")):
            for k, v in zip(headers, (STAGE, code, "El", key, unit)):
                headers[k].append(v)

        # Peaks to compare with cap_max. HP_AIR: MT incl. the booster's MT draw
        # (3.5 of 4.5 kWh HT) if DHW comes straight from the booster.
        checks.append((site, operator, tariff, E_hat, P_hat, {
            f"HP_AIR_{code}": (heat["Q_H_kW"] + 3.5 / 4.5 * heat["Q_DHW_kW"]).max(),
            f"HP_BOOST_{code}": heat["Q_DHW_kW"].max(),
            f"CH_{code}": heat["Q_C_kW"].max(),
        }))

    prep.write_demands(profiles / "demands.csv", demands)
    cop = prep.write_hp_cop(profiles / "hp_air_cop.csv", hps)
    eer = prep.write_chiller_eer(profiles / "chiller_eer.csv", chillers)
    prep._write_ehubx_csv(profiles / "import_co2_price.csv", headers, pd.DataFrame(price_co2))
    prep.write_solar_irradiation(inputs / "renewables" / "solar_irradiation.csv", solar, [STAGE])
    hubs = ",".join(SITE_CODE[s] for s in sites)
    (inputs / "renewables" / "solar_areas.csv").write_text(
        f"stage_id,{','.join([STAGE] * len(sites))}\nhub_id,{hubs}\nunit,{','.join(['m^2'] * len(sites))}\n"
        + "".join(f"{ec}," + ",".join(f"{area:g}" if ec == f"SOL_{SITE_CODE[s]}" else "0" for s in sites) + "\n"
                  for ec in solar)
    )

    # Report
    caps = cap_max_kw(inputs / "basic" / "hubs.yaml")
    print(f"[{name}] scenario {scenario}, sites {', '.join(sites)}: written to {inputs}")
    print(f"  PV area per hub {area:.0f} m^2 ({'override' if case.get('pv_area_m2') is not None else 'GWR footprint'})")
    print(f"  COP HP_air mean {cop.mean().round(2).tolist()}, EER chiller mean {eer.mean().round(2).tolist()}")
    for site, operator, tariff, E_hat, P_hat, peaks in checks:
        print(f"  {site}: tariff {operator} '{tariff}' (E_hat {E_hat:.0f} MWh/a, P_hat {P_hat:.0f} kW)")
        for x, peak in peaks.items():
            cap = caps.get(x)
            flag = "no cap_max in hubs.yaml" if cap is None else ("OK" if peak < cap else "BINDS -> tell Bea before solving")
            print(f"    {x:13} peak {peak:6.1f} kW vs cap_max {cap if cap is not None else '-':>5} kW: {flag}")
    for k, v in demands.items():
        print(f"    demand {k[0]:2} {k[2]}: {v.sum() / 1e3:7.1f} MWh/a, peak {v.max():6.1f} kW")


def main(argv: list[str]) -> int:
    names = argv or list(CASES)
    unknown = [n for n in names if n not in CASES]
    if unknown:
        raise SystemExit(f"Unknown case(s) {unknown}. Defined: {sorted(CASES)}")
    for name in names:
        build(name)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
