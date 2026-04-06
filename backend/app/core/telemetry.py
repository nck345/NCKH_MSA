from __future__ import annotations

import datetime as dt
from pathlib import Path
from threading import Lock

import duckdb

from backend.app.models.schemas import SegmentMetric, SimulationSummary


class TelemetryPipeline:
    def __init__(self, root_dir: Path) -> None:
        self._root_dir = root_dir
        self._root_dir.mkdir(parents=True, exist_ok=True)
        self._db_path = self._root_dir / "telemetry.duckdb"
        self._lock = Lock()
        self._init_db()

    def _init_db(self) -> None:
        with duckdb.connect(str(self._db_path)) as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS tick_metrics (
                    run_id VARCHAR,
                    map_id VARCHAR,
                    ts TIMESTAMP,
                    sim_time_s DOUBLE,
                    segment_id VARCHAR,
                    flow_veh_h DOUBLE,
                    speed_kmh DOUBLE,
                    density_veh_km DOUBLE,
                    vehicle_count INTEGER,
                    throughput INTEGER,
                    mean_reward DOUBLE,
                    collision_count INTEGER,
                    near_miss_count INTEGER
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS run_meta (
                    run_id VARCHAR PRIMARY KEY,
                    map_id VARCHAR,
                    started_at TIMESTAMP,
                    ended_at TIMESTAMP
                )
                """
            )

    def start_run(self, run_id: str, map_id: str, started_at: dt.datetime) -> None:
        with self._lock, duckdb.connect(str(self._db_path)) as con:
            con.execute(
                """
                INSERT OR REPLACE INTO run_meta(run_id, map_id, started_at, ended_at)
                VALUES (?, ?, ?, NULL)
                """,
                [run_id, map_id, started_at],
            )

    def end_run(self, run_id: str, ended_at: dt.datetime) -> None:
        with self._lock, duckdb.connect(str(self._db_path)) as con:
            con.execute("UPDATE run_meta SET ended_at=? WHERE run_id=?", [ended_at, run_id])

    def record_tick(
        self,
        run_id: str,
        map_id: str,
        sim_time_s: float,
        segments: list[SegmentMetric],
        vehicle_count: int,
        throughput: int,
        mean_reward: float,
        collision_count: int,
        near_miss_count: int,
    ) -> None:
        timestamp = dt.datetime.utcnow()
        rows = [
            (
                run_id,
                map_id,
                timestamp,
                sim_time_s,
                segment.segment_id,
                segment.flow_veh_h,
                segment.speed_kmh,
                segment.density_veh_km,
                vehicle_count,
                throughput,
                mean_reward,
                collision_count,
                near_miss_count,
            )
            for segment in segments
        ]

        with self._lock, duckdb.connect(str(self._db_path)) as con:
            con.executemany(
                """
                INSERT INTO tick_metrics (
                    run_id, map_id, ts, sim_time_s, segment_id,
                    flow_veh_h, speed_kmh, density_veh_km,
                    vehicle_count, throughput, mean_reward,
                    collision_count, near_miss_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def export_run_parquet(self, run_id: str, map_id: str) -> Path:
        date_partition = dt.datetime.utcnow().date().isoformat()
        out_dir = self._root_dir / f"run_id={run_id}" / f"date={date_partition}" / f"map_id={map_id}"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "tick_metrics.parquet"
        safe_out = str(out_file).replace("\\", "/").replace("'", "''")

        with self._lock, duckdb.connect(str(self._db_path)) as con:
            con.execute(
                f"COPY (SELECT * FROM tick_metrics WHERE run_id = ?) TO '{safe_out}' (FORMAT PARQUET)",
                [run_id],
            )
        return out_file

    def get_summary(self, run_id: str) -> SimulationSummary:
        with self._lock, duckdb.connect(str(self._db_path)) as con:
            meta = con.execute(
                """
                SELECT run_id, map_id, started_at, ended_at
                FROM run_meta WHERE run_id = ?
                """,
                [run_id],
            ).fetchone()
            if meta is None:
                raise KeyError(f"Unknown run_id: {run_id}")

            agg = con.execute(
                """
                SELECT
                    COALESCE(AVG(flow_veh_h), 0),
                    COALESCE(AVG(speed_kmh), 0),
                    COALESCE(AVG(density_veh_km), 0),
                    COALESCE(MAX(collision_count), 0),
                    COALESCE(MAX(near_miss_count), 0),
                    COALESCE(MAX(throughput), 0),
                    COALESCE(AVG(mean_reward), 0)
                FROM tick_metrics
                WHERE run_id = ?
                """,
                [run_id],
            ).fetchone()

        run_id_db, map_id, started_at, ended_at = meta
        avg_flow, avg_speed, avg_density, collisions, near_miss, throughput, mean_reward = agg
        return SimulationSummary(
            simulation_id=run_id_db,
            map_id=map_id,
            started_at=started_at,
            ended_at=ended_at,
            avg_flow_veh_h=float(avg_flow),
            avg_speed_kmh=float(avg_speed),
            avg_density_veh_km=float(avg_density),
            total_collisions=int(collisions),
            total_near_miss=int(near_miss),
            throughput=int(throughput),
            mean_reward=float(mean_reward),
        )
