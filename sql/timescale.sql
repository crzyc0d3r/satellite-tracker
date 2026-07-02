-- Production-path schema: TimescaleDB (Postgres) instead of the local SQLite file.
-- Tracking thousands of satellites every few minutes generates time-series data fast;
-- hypertables partition it by time automatically so queries only touch relevant chunks,
-- and continuous aggregates answer rollup questions from pre-computed summaries.
--
-- Works on any TimescaleDB, e.g. a managed instance provisioned with the open-source
-- Tiger CLI / MCP server (https://github.com/timescale/tiger-cli) from inside your
-- coding agent.

CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE IF NOT EXISTS positions (
    ts      TIMESTAMPTZ      NOT NULL,
    sat_id  TEXT             NOT NULL,
    name    TEXT             NOT NULL,
    lat     DOUBLE PRECISION NOT NULL,
    lon     DOUBLE PRECISION NOT NULL,
    alt_km  DOUBLE PRECISION NOT NULL
);

-- Turn the plain table into a hypertable partitioned by time.
SELECT create_hypertable('positions', 'ts', if_not_exists => TRUE);

CREATE INDEX IF NOT EXISTS idx_positions_sat_ts ON positions (sat_id, ts DESC);

-- Continuous aggregate: hourly per-satellite altitude stats, served from
-- pre-computed summaries instead of rescanning raw snapshots every query.
CREATE MATERIALIZED VIEW IF NOT EXISTS positions_hourly
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 hour', ts) AS bucket,
    sat_id,
    avg(alt_km)  AS avg_alt_km,
    min(alt_km)  AS min_alt_km,
    max(alt_km)  AS max_alt_km,
    count(*)     AS samples
FROM positions
GROUP BY bucket, sat_id
WITH NO DATA;

-- Refresh policy: keep the aggregate up to date automatically.
SELECT add_continuous_aggregate_policy('positions_hourly',
    start_offset      => INTERVAL '3 hours',
    end_offset        => INTERVAL '10 minutes',
    schedule_interval => INTERVAL '30 minutes');

-- Example rollup query ("average Starlink altitude over the last 24 hours"):
--   SELECT bucket, avg(avg_alt_km)
--   FROM positions_hourly
--   WHERE sat_id IN (SELECT DISTINCT sat_id FROM positions WHERE name ILIKE 'STARLINK%')
--     AND bucket > now() - INTERVAL '24 hours'
--   GROUP BY bucket ORDER BY bucket;
