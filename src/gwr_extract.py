"""Cut the small GWR extract that is committed to the repo.

The full GWR building tables (data/raw/gwr/<canton>/gebaeude_batiment_edificio.csv,
BFS public data, level A) are 35-80 MB per canton and are NOT committed. This
script keeps only what spec 01 (docs/formulation/inputs/01_building_heat_demand.tex,
Eq. gwr) needs and writes data/raw/gwr/gwr_extract.csv:

- cantons ZH, TI, VD (the three sites);
- existing buildings only (GSTAT 1004);
- classes GKLAS 1220 office, 1263 school/university/research, 1264 hospital;
- all construction periods (GBAUP), so other periods can be tested later;
- columns as in the GWR, values unmodified (no cleaning, no imputation).

Run once after downloading the canton files:  python src/gwr_extract.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_GWR = REPO_ROOT / "data" / "raw" / "gwr"

CANTONS = ["ZH", "TI", "VD"]
GSTAT_EXISTING = "1004"
GKLAS_KEEP = {"1220": "office", "1263": "school/university/research", "1264": "hospital"}
COLUMNS = [
    "EGID", "GDEKT", "GGDENR", "GGDENAME", "GSTAT", "GKAT", "GKLAS", "GBAUJ", "GBAUP",
    "GAREA",     # building footprint area [m2]
    "GVOL",      # building volume [m3]
    "GVOLNORM",  # norm of GVOL (961 SIA 116, 962 SIA 416, 969 unknown)
    "GVOLSCE",   # source of GVOL
    "GASTW",     # number of storeys [-]
    "GEBF",      # energy reference area [m2] (often empty)
    "GEXPDAT",   # export date of the GWR file
]


def make_extract(out_path: Path = RAW_GWR / "gwr_extract.csv") -> pd.DataFrame:
    """Filter the canton files and write the extract. Everything is read as text,
    so codes and numbers are written back exactly as in the GWR file."""
    parts = []
    for canton in CANTONS:
        f = RAW_GWR / canton / "gebaeude_batiment_edificio.csv"
        df = pd.read_csv(f, sep="\t", dtype=str, usecols=COLUMNS, keep_default_na=False)
        df = df[(df["GSTAT"] == GSTAT_EXISTING) & df["GKLAS"].isin(GKLAS_KEEP)]
        parts.append(df[COLUMNS])
    out = pd.concat(parts, ignore_index=True).sort_values(["GDEKT", "GKLAS", "EGID"], key=lambda s: s if s.name != "EGID" else s.astype(int))
    out.to_csv(out_path, index=False)
    print(f"wrote {out_path} ({len(out)} buildings)")
    return out


if __name__ == "__main__":
    make_extract()
