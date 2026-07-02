#!/usr/bin/env python3
"""Compute satellite positions and append snapshots to the time-series store.

Two modes:

- real:      propagate TLEs (from fetch_tles.py) with SGP4 -> true positions.
- synthetic: generate N plausible circular LEO orbits, no network or TLEs needed,
             so the full pipeline runs offline.

Usage:
    python track.py --synthetic 800            # one offline snapshot
    python track.py                            # one snapshot from data/active.tle
    python track.py --loop 300                 # snapshot every 5 minutes
"""

from __future__ import annotations

import argparse
import math
import time
from pathlib import Path

import db

EARTH_RADIUS_KM = 6371.0
MU = 398600.4418  # km^3/s^2


# ---------------------------------------------------------------------------
# Coordinate helpers
# ---------------------------------------------------------------------------
def gmst_degrees(unix_ts: float) -> float:
    """Greenwich mean sidereal time in degrees (good enough for visualization)."""
    jd = unix_ts / 86400.0 + 2440587.5
    d = jd - 2451545.0
    t = d / 36525.0
    gmst = (280.46061837 + 360.98564736629 * d
            + 0.000387933 * t * t - t * t * t / 38710000.0)
    return gmst % 360.0


def eci_to_geodetic(x: float, y: float, z: float, unix_ts: float) -> tuple[float, float, float]:
    """ECI km -> (lat deg, lon deg, alt km), spherical-earth approximation."""
    r = math.sqrt(x * x + y * y + z * z)
    lat = math.degrees(math.asin(z / r))
    lon = (math.degrees(math.atan2(y, x)) - gmst_degrees(unix_ts)) % 360.0
    if lon > 180.0:
        lon -= 360.0
    return lat, lon, r - EARTH_RADIUS_KM


# ---------------------------------------------------------------------------
# Real mode: SGP4 propagation of TLEs
# ---------------------------------------------------------------------------
def load_tles(path: Path) -> list[tuple[str, str, str]]:
    """Parse a 3LE file into (name, line1, line2) triples."""
    sats = []
    name = "UNKNOWN"
    lines = path.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if line.startswith("1 ") and i + 1 < len(lines) and lines[i + 1].startswith("2 "):
            sats.append((name.strip(), line, lines[i + 1].rstrip()))
            name = "UNKNOWN"
            i += 2
        else:
            if line:
                name = line
            i += 1
    return sats


def snapshot_real(tle_path: Path, unix_ts: float, limit: int | None) -> list[tuple]:
    from sgp4.api import Satrec, jday  # imported lazily; synthetic mode needs no sgp4

    triples = load_tles(tle_path)
    if limit:
        triples = triples[:limit]
    dt = time.gmtime(unix_ts)
    jd, fr = jday(dt.tm_year, dt.tm_mon, dt.tm_mday,
                  dt.tm_hour, dt.tm_min, dt.tm_sec)
    rows = []
    for name, l1, l2 in triples:
        try:
            sat = Satrec.twoline2rv(l1, l2)
            err, r, _v = sat.sgp4(jd, fr)
        except Exception:
            continue
        if err != 0:
            continue
        lat, lon, alt = eci_to_geodetic(r[0], r[1], r[2], unix_ts)
        if alt < 100:  # decayed / bad elements
            continue
        sat_id = l1[2:7].strip()
        rows.append((sat_id, name, lat, lon, alt))
    return rows


# ---------------------------------------------------------------------------
# Synthetic mode: circular Keplerian orbits (offline demo)
# ---------------------------------------------------------------------------
def synthetic_fleet(n: int, seed: int = 42) -> list[dict]:
    import random

    rng = random.Random(seed)
    fleet = []
    for i in range(n):
        # Bias toward Starlink-like shells plus a spread of other LEO/MEO orbits.
        if i % 3 == 0:
            alt = rng.uniform(540, 570)
            inc = math.radians(53.0)
        else:
            alt = rng.uniform(400, 2000)
            inc = math.radians(rng.uniform(20, 99))
        fleet.append({
            "sat_id": f"SYN{i:05d}",
            "name": f"SYNTH-{i:05d}",
            "a": EARTH_RADIUS_KM + alt,
            "inc": inc,
            "raan": rng.uniform(0, 2 * math.pi),
            "phase": rng.uniform(0, 2 * math.pi),
        })
    return fleet


def snapshot_synthetic(n: int, unix_ts: float) -> list[tuple]:
    rows = []
    for sat in synthetic_fleet(n):
        a = sat["a"]
        mean_motion = math.sqrt(MU / a ** 3)          # rad/s
        u = sat["phase"] + mean_motion * unix_ts       # argument of latitude
        xp, yp = a * math.cos(u), a * math.sin(u)      # orbital plane
        ci, si = math.cos(sat["inc"]), math.sin(sat["inc"])
        co, so = math.cos(sat["raan"]), math.sin(sat["raan"])
        x = xp * co - yp * ci * so
        y = xp * so + yp * ci * co
        z = yp * si
        lat, lon, alt = eci_to_geodetic(x, y, z, unix_ts)
        rows.append((sat["sat_id"], sat["name"], lat, lon, alt))
    return rows


# ---------------------------------------------------------------------------
def take_snapshot(args) -> int:
    ts = time.time()
    if args.synthetic:
        rows = snapshot_synthetic(args.synthetic, ts)
    else:
        tle_path = Path(args.tles)
        if not tle_path.exists():
            raise SystemExit(
                f"{tle_path} not found. Run 'python fetch_tles.py' first, "
                "or use --synthetic N for the offline demo."
            )
        rows = snapshot_real(tle_path, ts, args.limit)
    conn = db.connect(args.db)
    db.insert_snapshot(conn, ts, rows)
    print(f"[{time.strftime('%H:%M:%S')}] stored snapshot: {len(rows)} satellites")
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tles", default="data/active.tle")
    parser.add_argument("--db", default=str(db.DB_PATH))
    parser.add_argument("--limit", type=int, default=None,
                        help="propagate at most N TLEs (speeds up big catalogs)")
    parser.add_argument("--synthetic", type=int, default=0, metavar="N",
                        help="generate N synthetic satellites instead of using TLEs")
    parser.add_argument("--loop", type=float, default=0, metavar="SECONDS",
                        help="keep snapshotting every SECONDS (e.g. 300)")
    args = parser.parse_args()

    take_snapshot(args)
    while args.loop:
        time.sleep(args.loop)
        take_snapshot(args)


if __name__ == "__main__":
    main()
