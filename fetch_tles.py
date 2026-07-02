#!/usr/bin/env python3
"""Download current TLE orbital elements for all active satellites from CelesTrak.

Usage:
    python fetch_tles.py                    # -> data/active.tle (10,000+ satellites)
    python fetch_tles.py --group starlink   # just the Starlink constellation
"""

from __future__ import annotations

import argparse
from pathlib import Path

import requests

CELESTRAK_GP = "https://celestrak.org/NORAD/elements/gp.php"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", default="active",
                        help="CelesTrak group (active, starlink, stations, gps-ops, ...)")
    parser.add_argument("--out", default="data/active.tle")
    args = parser.parse_args()

    print(f"fetching TLEs for group '{args.group}' from CelesTrak ...")
    resp = requests.get(
        CELESTRAK_GP,
        params={"GROUP": args.group, "FORMAT": "tle"},
        timeout=120,
    )
    resp.raise_for_status()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(resp.text, encoding="utf-8")
    n_sats = sum(1 for line in resp.text.splitlines() if line.startswith("1 "))
    print(f"wrote {n_sats} satellites to {out}")


if __name__ == "__main__":
    main()
