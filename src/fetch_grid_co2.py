"""Download the hourly grid carbon intensity of Switzerland from Electricity Maps.

Spec 04 (docs/formulation/04_grid_carbon_intensity.tex), "Data request".

    python src/fetch_grid_co2.py                     # base: 2025, direct, flow-traced
    python src/fetch_grid_co2.py --years 2024 2025 2026
    python src/fetch_grid_co2.py --factor lifecycle  # sensitivity
    python src/fetch_grid_co2.py --production        # sensitivity: flowTraced=false

Needs your own API key in the environment variable ELECTRICITYMAPS_API_KEY
(academic licence). Never put the key in the repository.

Writes data/raw/grid_co2/em_CH_<year>_<factor>_<flowtraced|production>.csv
with columns datetime_utc (start of hour), g_co2_kWh, is_estimated,
estimation_method. These files are git-ignored: the Electricity Maps terms
forbid redistribution, and this repository is public.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "data" / "raw" / "grid_co2"

# Endpoint (spec 04): carbon intensity, past range. The path follows the v5
# "actuals/latest" reference page; NOT VERIFIED for past-range. If the first
# call returns 404, check the API reference and change it here.
BASE_URL = "https://api.electricitymaps.com"
PATH = "/v5/carbon-intensity/actuals/past-range"
ZONE = "CH"
# Days per request. The maximum range per request is not documented on the
# pages read (7 Dec 2026); 10 days of hourly data is a safe guess.
CHUNK_DAYS = 10


def _get(params: dict, key: str, retries: int = 4) -> dict:
    url = f"{BASE_URL}{PATH}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"auth-token": key})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and attempt < retries - 1:
                time.sleep(2 ** (attempt + 1))
                continue
            body = e.read().decode(errors="replace")[:500]
            raise SystemExit(f"HTTP {e.code} for {url}\n{body}") from None
    raise SystemExit(f"no answer from {url}")


def fetch_year(year: int, key: str, factor: str = "direct", flow_traced: bool = True) -> pd.DataFrame:
    """All hours of ``year`` (UTC) that Electricity Maps has, one row per hour."""
    start = pd.Timestamp(f"{year}-01-01", tz="UTC")
    end = min(pd.Timestamp(f"{year + 1}-01-01", tz="UTC"),
              pd.Timestamp.now(tz="UTC").floor("h"))
    rows = []
    t0 = start
    while t0 < end:
        t1 = min(t0 + pd.Timedelta(days=CHUNK_DAYS), end)
        params = {
            "zone": ZONE,
            "start": t0.strftime("%Y-%m-%dT%H:%MZ"),
            "end": t1.strftime("%Y-%m-%dT%H:%MZ"),
            "temporalGranularity": "hourly",
            "emissionFactorType": factor,
            "flowTraced": str(flow_traced).lower(),
            "disableEstimations": "false",
        }
        for d in _get(params, key).get("data", []):
            rows.append({
                "datetime_utc": pd.Timestamp(d["datetime"]).tz_convert("UTC"),
                "g_co2_kWh": d.get("value"),
                "is_estimated": bool(d.get("isEstimated", False)),
                "estimation_method": d.get("estimationMethod") or "",
            })
        print(f"  {t0:%Y-%m-%d} .. {t1:%Y-%m-%d}: {len(rows)} hours so far")
        t0 = t1
    df = pd.DataFrame(rows)
    if df.empty:
        raise SystemExit(f"no data returned for {ZONE} {year}")
    # the end of one request may equal the start of the next: keep one row per hour
    df = df.drop_duplicates("datetime_utc").sort_values("datetime_utc")
    return df[(df.datetime_utc >= start) & (df.datetime_utc < end)].reset_index(drop=True)


def raw_path(year: int, factor: str = "direct", flow_traced: bool = True) -> Path:
    mix = "flowtraced" if flow_traced else "production"
    return OUT_DIR / f"em_{ZONE}_{year}_{factor}_{mix}.csv"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--years", type=int, nargs="+", default=[2025])
    ap.add_argument("--factor", choices=["direct", "lifecycle"], default="direct")
    ap.add_argument("--production", action="store_true",
                    help="flowTraced=false (production mix only; sensitivity)")
    args = ap.parse_args()

    key = os.environ.get("ELECTRICITYMAPS_API_KEY")
    if not key:
        sys.exit("Set ELECTRICITYMAPS_API_KEY first, e.g. in PowerShell:\n"
                 '  $env:ELECTRICITYMAPS_API_KEY = "<your key>"')

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for year in args.years:
        print(f"{ZONE} {year}, {args.factor}, flowTraced={not args.production}")
        df = fetch_year(year, key, args.factor, not args.production)
        path = raw_path(year, args.factor, not args.production)
        df.to_csv(path, index=False, date_format="%Y-%m-%dT%H:%MZ")
        print(f"  -> {path.relative_to(REPO_ROOT)}: {len(df)} h, "
              f"{df.is_estimated.mean():.1%} estimated, "
              f"mean {df.g_co2_kWh.mean():.0f} g/kWh\n")


if __name__ == "__main__":
    main()
