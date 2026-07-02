# satellite-tracker

A real-time satellite tracker: fetch live orbital elements for 10,000+ active satellites,
propagate their positions with SGP4, store snapshots in a time-series table, and render
everything on an interactive 3D globe in the browser.

There are more than 10,000 active satellites overhead right now (6,000+ of them Starlink).
Tracking a fleet like that every few minutes generates time-series data fast — which is why
the storage layer here mirrors a production time-series database design:

- Locally the tracker writes to **SQLite** so everything runs with zero infrastructure.
- `sql/timescale.sql` contains the equivalent **TimescaleDB** schema for the production
  path: a hypertable partitioned by time (each query touches only the relevant chunk) plus a
  continuous aggregate that answers rollups like "average Starlink altitude over 24 hours"
  from pre-computed summaries. A managed instance can be provisioned from inside a coding
  agent with the open-source [Tiger CLI / MCP server](https://github.com/timescale/tiger-cli)
  (Tiger Cloud = managed TimescaleDB on Postgres), which is how the original build drove the
  whole thing from a single Claude Code session.

An offline **synthetic mode** generates a plausible LEO constellation so the full pipeline
(compute → store → serve → globe) runs without any network access at all.

## CODE MAP

| File | Responsibility |
|------|----------------|
| `fetch_tles.py` | Downloads current TLE element sets from [CelesTrak](https://celestrak.org) (whole active catalog or a named group like `starlink`). |
| `track.py` | Position engine: SGP4 propagation of real TLEs *or* synthetic Keplerian orbits; ECI→lat/lon/alt conversion (GMST); appends snapshots to the store; `--loop` for continuous tracking. |
| `db.py` | SQLite storage with a schema that mirrors the Timescale hypertable (`positions` rows keyed by timestamp + satellite). |
| `server.py` | FastAPI: `/api/positions` (latest snapshot), `/api/history/{sat_id}`, and serves the frontend. |
| `frontend/index.html` | Three.js globe: altitude-colored point cloud, drag/zoom, 10 s auto-refresh. |
| `sql/timescale.sql` | Production schema: hypertable, indexes, continuous aggregate + refresh policy. |
| `requirements.txt` | fastapi, uvicorn, requests, sgp4. |
| `.gitignore` | Data files, DB, caches, artifacts. |

## Architecture

```mermaid
flowchart LR
    CT[CelesTrak GP API] -->|TLEs| F[fetch_tles.py]
    F --> TLE[data/active.tle]
    TLE --> T[track.py<br/>SGP4 propagation]
    SYN[synthetic mode<br/>Keplerian orbits] --> T
    T -->|snapshot every N min| DB[(positions table<br/>SQLite / TimescaleDB hypertable)]
    DB --> S[server.py<br/>FastAPI]
    S -->|/api/positions JSON| G[frontend/index.html<br/>Three.js globe]
```

## Run

```bash
pip install -r requirements.txt

# Option A: fully offline demo (800 synthetic satellites)
python track.py --synthetic 800

# Option B: real data
python fetch_tles.py                      # whole active catalog (10,000+)
python fetch_tles.py --group starlink     # or just Starlink
python track.py                           # one snapshot
python track.py --loop 300                # keep tracking every 5 minutes

# serve the API + globe
uvicorn server:app
# open http://localhost:8000
```

Tip: `python track.py --limit 2000` propagates only the first 2,000 TLEs if you want faster
cycles on the full catalog.

## Production path (TimescaleDB)

Apply `sql/timescale.sql` to any Postgres instance with the TimescaleDB extension (for
example one provisioned via Tiger CLI: `tiger auth login`, `tiger service create`, then the
MCP server gives your coding agent direct SQL access). Point an ingest at it with the same
rows `track.py` produces and the hypertable + continuous aggregate take care of keeping
queries fast as snapshots accumulate. Set the connection string via an env var placeholder,
e.g. `export DATABASE_URL="postgres://user:pass@host:5432/tsdb"` — never commit credentials.
