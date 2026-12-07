# Electricity tariffs 2027

Hand-typed from the operators' published 2027 tariffs (spec 03, Tables 2 and 3).
Prices excl. VAT. The source documents themselves are not stored here.

| File | Content |
|---|---|
| `tariffs_2027.csv` | One row per (operator, tariff): voltage (7 low, 5 medium), `default` (1 = assigned by Eq. assign, 0 = opt-in or medium voltage, sensitivity only), consumption range `E_min < E <= E_max` [MWh/a], peak range `P_min <= P < P_max` [kW] (blank = open), HT weekdays and local clock hours `[start, end)` (`none` = single rate), energy and grid prices HT/NT [Rp/kWh], Swissgrid items `c_sys` (0 = included in grid usage), levies `c_lev` (excl. the federal 2.30), demand charge grid and energy part [CHF/(kW month)] and the hours it applies to, fixed fees `F` [CHF/month], source. |
| `elcom_2027_c4.csv` | ElCom 2027 annual means for category C4 (500 MWh/a, 150 kW) of the four operators [Rp/kWh]: energy, grid usage, levies (charge), federal surcharge (aidfee), total. Used for the check in spec 03 and the flat-price sensitivity. |

Sources: ewz Stromtarife 2027 (PDF) and machine-readable JSON; AIL `tariffs_2027`
JSON; SiL Tarifs 2027 (PDF, p. 4) and JSON; SIE `tariffs-sie-2027` JSON; ElCom
tariff database (strompreis.elcom.admin.ch, LINDAS cube
`energy.ld.admin.ch/elcom/electricityprice`). Operator links: ElCom registry
of machine-readable tariffs (StromVV Art. 7b).

AIL `c_sys` = 1.50 = 0.55 Swissgrid + 0.95 calibration to the ElCom grid
price (assumption, spec 03 note †). AIL levies 2.22 from ElCom; the AIL JSON
lists only 1.20.
