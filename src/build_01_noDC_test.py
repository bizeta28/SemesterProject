"""Write the profile CSVs of case 01_noDC_test (brief tasks/03_hub_test_noDC.md).

Plumbing test of the hub without data centre: Zurich, S1 office, one hub "ZH".
The YAML files of the case are hand-written; this script writes only the CSVs
they point to, using the writers in prep.py:

    basic/profiles/demands.csv           MT / HT / LT / El demand [kW]   (specs 01, 02)
    basic/profiles/hp_air_cop.csv        COP of HP_AIR_ZH [kW/kW]         (spec 05)
    basic/profiles/chiller_eer.csv       EER of CH_ZH [kW/kW]             (spec 06)
    basic/profiles/import_co2_price.csv  grid price [CHF/kWh] + CO2 [kg/kWh] (specs 03, 04; git-ignored)
    renewables/solar_irradiation.csv     GHI [kW/m^2]
    renewables/solar_areas.csv           roof area [m^2]

Run from the repository root, then solve:

    python src/build_01_noDC_test.py
    python src/main.py 01_noDC_test

Needs the Electricity Maps files in data/raw/grid_co2/ (local only, spec 04).
"""

from __future__ import annotations

import pandas as pd

import prep

CASE = prep.REPO_ROOT / "cases" / "01_noDC_test" / "inputs"
PROFILES = CASE / "basic" / "profiles"

STAGE = "S1"         # ehubx stage (one stage, 2027)
HUB = "ZH"           # ehubx hub id
SCENARIO = "S1"      # building scenario of spec 01/02 (SME office)
SITE = "Zurich"
STATION = prep.SITE_STATIONS[SITE]  # SMA
SOLAR_EC = "SOL_ZH"
PV_AREA_M2 = 400.0   # PLACEHOLDER old fork (D-016); = cap_max of PV_ZH in hubs.yaml

# cap_max in hubs.yaml, repeated here only for the check below [kW]
CAP_MAX_KW = {"HP_AIR_ZH": 126.0, "HP_BOOST_ZH": 100.0, "CH_ZH": 200.0}


def main() -> None:
    # Demands (spec 01: heat, cooling, DHW; spec 02: non-IT electricity)
    heat, s_heat = prep.simulate_heat_demand(SCENARIO, STATION)
    el, _ = prep.electricity_demand(SCENARIO)
    demands = {
        ("MT", STAGE, HUB): heat["Q_H_kW"],
        ("HT", STAGE, HUB): heat["Q_DHW_kW"],
        ("LT", STAGE, HUB): heat["Q_C_kW"],
        ("El", STAGE, HUB): el["P_el_kW"],
    }
    prep.write_demands(PROFILES / "demands.csv", demands)

    # Conversion efficiencies (specs 05, 06)
    cop = prep.write_hp_cop(PROFILES / "hp_air_cop.csv", [(STAGE, "HP_AIR_ZH", "MT", STATION)])
    eer = prep.write_chiller_eer(PROFILES / "chiller_eer.csv", [(STAGE, "CH_ZH", "LT", STATION)])

    # Grid import: price (spec 03, operator default LV tariff, building-only
    # estimate since there is no DC) and CO2 (spec 04), one file, one import.
    operator = prep.OPERATOR_OF[(SCENARIO, SITE)]
    E_hat, P_hat = prep.estimated_import(SCENARIO, SITE)
    tariff = prep.assign_tariff(operator, E_hat, P_hat)
    price = prep.electricity_price(operator, tariff)
    co2 = prep.import_co2()
    prep._write_ehubx_csv(
        PROFILES / "import_co2_price.csv",
        {
            "stage_id": [STAGE, STAGE],
            "hub_id": [HUB, HUB],
            "ec_id": ["El", "El"],
            "profile_key": ["price", "co2"],
            "unit": ["CHF/kWh", "kg/kWh"],
        },
        pd.DataFrame({"price": price, "co2": co2}),
    )

    # PV: irradiation and area
    prep.write_solar_irradiation(CASE / "renewables" / "solar_irradiation.csv",
                                 {SOLAR_EC: STATION}, [STAGE])
    (CASE / "renewables" / "solar_areas.csv").write_text(
        f"stage_id,{STAGE}\nhub_id,{HUB}\nunit,m^2\n{SOLAR_EC},{PV_AREA_M2:g}\n"
    )

    # Check: peaks against cap_max (cap_max must not bind in a plumbing test).
    # HP_AIR_ZH: MT peak incl. the MT drawn by the booster (3.5 of 4.5 kWh HT),
    # if DHW comes straight from the booster. CH_ZH: LT peak. Booster: HT peak.
    # Storage can shift some of this, so "binds" is a warning, not infeasibility.
    peaks = {
        "HP_AIR_ZH": (heat["Q_H_kW"] + 3.5 / 4.5 * heat["Q_DHW_kW"]).max(),
        "HP_BOOST_ZH": heat["Q_DHW_kW"].max(),
        "CH_ZH": heat["Q_C_kW"].max(),
    }
    print(f"Case 01_noDC_test written to {CASE}")
    print(f"  tariff {operator} '{tariff}' (E_hat {E_hat:.0f} MWh/a, P_hat {P_hat:.0f} kW)")
    print(f"  annual demand [MWh]: MT {heat['Q_H_kW'].sum()/1e3:.1f}, HT {heat['Q_DHW_kW'].sum()/1e3:.1f}, "
          f"LT {heat['Q_C_kW'].sum()/1e3:.1f}, El {el['P_el_kW'].sum()/1e3:.1f}")
    print(f"  COP HP_air mean {cop.mean().iloc[0]:.2f}, EER chiller mean {eer.mean().iloc[0]:.2f}")
    for x, peak in peaks.items():
        flag = "OK" if peak < CAP_MAX_KW[x] else "BINDS -> tell Bea before solving"
        print(f"  {x:12} peak {peak:6.1f} kW vs cap_max {CAP_MAX_KW[x]:5.0f} kW: {flag}")
    print(f"  (A_E {s_heat['A_E_m2']:.0f} m^2; PV area {PV_AREA_M2:g} m^2 placeholder)")


if __name__ == "__main__":
    main()
