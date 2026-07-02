"""SQLite storage for position snapshots.

The schema deliberately mirrors a TimescaleDB hypertable (see sql/timescale.sql):
one row per (timestamp, satellite), appended every tracking cycle. SQLite keeps the
demo self-contained; point the same ingest at Postgres+Timescale for production.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

DB_PATH = Path("data") / "tracker.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS positions (
    ts REAL NOT NULL,             -- unix epoch seconds (snapshot time)
    sat_id TEXT NOT NULL,         -- NORAD id or synthetic id
    name TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    alt_km REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_positions_ts ON positions (ts);
CREATE INDEX IF NOT EXISTS idx_positions_sat ON positions (sat_id, ts);
"""


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def insert_snapshot(conn: sqlite3.Connection, ts: float, rows: list[tuple]) -> None:
    """rows: list of (sat_id, name, lat, lon, alt_km)."""
    conn.executemany(
        "INSERT INTO positions (ts, sat_id, name, lat, lon, alt_km)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [(ts, *r) for r in rows],
    )
    conn.commit()


def latest_snapshot(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM positions WHERE ts = (SELECT MAX(ts) FROM positions)"
    ).fetchall()
    return [dict(r) for r in rows]


def history(conn: sqlite3.Connection, sat_id: str, limit: int = 500) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM positions WHERE sat_id = ? ORDER BY ts DESC LIMIT ?",
        (sat_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]
