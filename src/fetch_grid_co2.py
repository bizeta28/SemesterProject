"""Download the hourly grid carbon intensity of Switzerland from Electricity Maps.

Spec 04 (docs/formulation/inputs/04_grid_carbon_intensity.tex), "Data request".

    python src/fetch_grid_co2.py                     # base: 2025, direct, flow-traced
    python src/fetch_grid_co2.py --years 2024 2025 2026
    python src/fetch_grid_co2.py --factor lifecycle  # sensitivity
    python src/fetch_grid_co2.py --production        # sensitivity: flowTraced=false

Needs your own API key in the environment variable ELECTRICITYMAPS_API_KEY
(academic licence). Never put the key in the repository.

Writes data/raw/grid_co2/em_CH_<year>_<factor>_<flowtraced|production>.csv
with columns datetime_utc (start of hour), g_co2_kWh, is_estimated,
estimation_method, is_resampled. These files are git-ignored: the Electricity Maps terms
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

# Endpoint (spec 04): carbon intensity, time range. v5 path from the API
# playground (7 Dec 2026). v4 = fallback (older API, field "carbonIntensity").
# The script uses the first path the API knows and prints which one.
BASE_URL = "https://api.electricitymaps.com"
PATHS = [
    "/v5/carbon-intensity/actuals/range",
    "/v4/carbon-intensity/past-range",
]
PATH = PATHS[0]
ZONE = "CH"
# Days per request. The maximum range per request is not documented on the
# pages read (7 Dec 2026); 10 days of hourly data is a safe guess.
CHUNK_DAYS = 10


class UnknownEndpoint(Exception):
    pass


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
            if e.code == 404 and "Unknown endpoint" in body:
                raise UnknownEndpoint(PATH) from None
            raise SystemExit(f"HTTP {e.code} for {url}\n{body}") from None
    raise SystemExit(f"no answer from {url}")


def _check_settings(r: dict, factor: str, flow_traced: bool) -> None:
    """Stop if the API echoes other settings than requested (e.g. an old API
    version that ignores emissionFactorType or flowTraced)."""
    for d in [r, *r.get("data", [])[:1]]:
        if "emissionFactorType" in d and d["emissionFactorType"] != factor:
            raise SystemExit(f"API returned emissionFactorType={d['emissionFactorType']}, asked {factor}")
        if "flowTraced" in d and bool(d["flowTraced"]) != flow_traced:
            raise SystemExit(f"API returned flowTraced={d['flowTraced']}, asked {flow_traced}")


def choose_path(params: dict, key: str) -> None:
    """Set PATH to the first entry of PATHS the API knows."""
    global PATH
    for p in PATHS:
        PATH = p
        try:
            r = _get(params, key)
        except UnknownEndpoint:
            print(f"  {p}: unknown endpoint")
            continue
        print(f"  using {p}; response keys: {sorted(r)}")
        if r.get("data"):
            print(f"  first data point: {r['data'][0]}")
        return
    raise SystemExit(f"none of {PATHS} is known to the API: check the API reference")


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
        r = _get(params, key)
        _check_settings(r, factor, flow_traced)
        for d in r.get("data", []):
            rows.append({
                "datetime_utc": pd.Timestamp(d["datetime"]).tz_convert("UTC"),
                # v4 calls the value "carbonIntensity", v5 "value"
                "g_co2_kWh": d.get("carbonIntensity", d.get("value")),
                "is_estimated": bool(d.get("isEstimated", False)),
                "estimation_method": d.get("estimationMethod") or "",
                # v5: True if EM filled the hour by resampling (default FFILL)
                "is_resampled": bool(d.get("isResampled", False)),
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
    y = args.years[0]
    choose_path({"zone": ZONE, "start": f"{y}-01-01T00:00Z", "end": f"{y}-01-01T03:00Z",
                 "temporalGranularity": "hourly", "emissionFactorType": args.factor,
                 "flowTraced": str(not args.production).lower()}, key)
    for year in args.years:
        print(f"{ZONE} {year}, {args.factor}, flowTraced={not args.production}")
        df = fetch_year(year, key, args.factor, not args.production)
        path = raw_path(year, args.factor, not args.production)
        df.to_csv(path, index=False, date_format="%Y-%m-%dT%H:%MZ")
        print(f"  -> {path.relative_to(REPO_ROOT)}: {len(df)} h, "
              f"{df.is_estimated.mean():.1%} estimated, "
              f"mean {df.g_co2_kWh.mean():.0f} g/kWh, {df.g_co2_kWh.isna().sum()} h without value, "
              f"{df.is_resampled.sum()} h resampled")
        print("  estimation methods (share of hours):")
        print(df.estimation_method.replace("", "measured").value_counts(normalize=True)
              .round(3).to_string() + "\n")


if __name__ == "__main__":
    main()
