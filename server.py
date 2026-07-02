#!/usr/bin/env python3
"""API + static frontend for the satellite tracker.

Run:
    uvicorn server:app --reload
Then open http://localhost:8000
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import db

app = FastAPI(title="satellite-tracker")
conn = db.connect()

FRONTEND = Path(__file__).parent / "frontend"


@app.get("/api/positions")
def positions() -> dict:
    rows = db.latest_snapshot(conn)
    if not rows:
        raise HTTPException(
            status_code=404,
            detail="no snapshots yet -- run 'python track.py --synthetic 800' first",
        )
    return {
        "ts": rows[0]["ts"],
        "count": len(rows),
        "satellites": [
            {"id": r["sat_id"], "name": r["name"], "lat": r["lat"],
             "lon": r["lon"], "alt_km": r["alt_km"]}
            for r in rows
        ],
    }


@app.get("/api/history/{sat_id}")
def sat_history(sat_id: str, limit: int = 500) -> dict:
    rows = db.history(conn, sat_id, limit)
    if not rows:
        raise HTTPException(status_code=404, detail=f"no data for satellite {sat_id}")
    return {"sat_id": sat_id, "points": rows}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
