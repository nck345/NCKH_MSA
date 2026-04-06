# NCKH_MSA - Multi-Agent Traffic Simulation (Python-first)

Realtime traffic simulation inspired by `traffic-simulation.de`, where each vehicle is an autonomous agent that learns with reward/penalty signals.

## Architecture

- **Backend:** FastAPI + asyncio simulation loop (`10 Hz`)
- **Traffic core:** SUMO/TraCI adapter (with built-in mock engine fallback for local development)
- **Learning:** online shared-policy trainer (`PPO-style` interface, RLlib-ready adapter point)
- **Telemetry:** DuckDB + Parquet partition export (`run_id/date/map_id`)
- **Frontend:** PixiJS Web UI with control panel and realtime overlays

## Implemented v1 scope

- 7 built-in scenarios:
  - on-ramp metering
  - bottleneck
  - lane closure
  - roundabout
  - signalized intersection
  - weaving section
  - work zone
- REST API:
  - `POST /api/simulations`
  - `POST /api/simulations/{id}/control`
  - `GET /api/maps`
  - `GET /api/simulations/{id}/summary`
- WebSocket stream:
  - `ws://.../ws/simulations/{id}`
  - events: `TickFrame`, `VehicleDelta`, `SegmentMetrics`, `TrainingStats`, `IncidentEvent`

## Quickstart

### 1) Install Python dependencies

```bash
pip install -e .
```

### 2) Run API + UI

```bash
uvicorn backend.app.main:app --reload
```

Open: `http://127.0.0.1:8000`

## SUMO notes

The code includes an engine abstraction:
- If SUMO + TraCI are available and enabled, `SumoEngine` can be used.
- Current default runtime uses `MockEngine` so the stack runs immediately in a clean environment.

## Tests

```bash
pytest -q
```

If FastAPI is not installed yet, API integration tests are skipped automatically.
