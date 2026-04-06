from __future__ import annotations

import asyncio
import datetime as dt
import uuid
from dataclasses import dataclass, field

from fastapi import WebSocket

from backend.app.config import Settings
from backend.app.core.policy_trainer import OnlineSharedPolicyTrainer
from backend.app.core.scenario_loader import ScenarioRepository
from backend.app.core.simulation_core import SimulationCore
from backend.app.core.telemetry import TelemetryPipeline
from backend.app.models.schemas import (
    RuntimeControlParams,
    SimulationCreateRequest,
    SimulationSessionInfo,
    VehicleProfile,
)


@dataclass(slots=True)
class SimulationSession:
    simulation_id: str
    map_id: str
    created_at: dt.datetime
    seed: int
    status: str
    timewarp: float
    core: SimulationCore
    telemetry: TelemetryPipeline
    websocket_clients: set[WebSocket] = field(default_factory=set)
    loop_task: asyncio.Task | None = None
    profile: VehicleProfile = field(default_factory=VehicleProfile)


class SimulationManager:
    def __init__(self, settings: Settings, scenarios: ScenarioRepository, telemetry: TelemetryPipeline) -> None:
        self.settings = settings
        self.scenarios = scenarios
        self.telemetry = telemetry
        self._sessions: dict[str, SimulationSession] = {}
        self._lock = asyncio.Lock()

    async def create_session(self, req: SimulationCreateRequest) -> SimulationSessionInfo:
        scenario = self.scenarios.get(req.map_id)
        simulation_id = f"sim-{uuid.uuid4().hex[:12]}"
        trainer = OnlineSharedPolicyTrainer(config=req.learning_config, obs_dim=11)
        core = SimulationCore(
            simulation_id=simulation_id,
            scenario=scenario,
            vehicle_profile=req.vehicle_profile,
            trainer=trainer,
            telemetry=self.telemetry,
            fps_estimate=self.settings.tick_rate_hz,
        )
        core.reset(seed=req.seed)
        created_at = dt.datetime.utcnow()
        session = SimulationSession(
            simulation_id=simulation_id,
            map_id=req.map_id,
            created_at=created_at,
            seed=req.seed,
            status="paused",
            timewarp=self.settings.default_timewarp,
            core=core,
            telemetry=self.telemetry,
            profile=req.vehicle_profile,
        )
        self.telemetry.start_run(simulation_id, req.map_id, created_at)
        async with self._lock:
            self._sessions[simulation_id] = session
            session.loop_task = asyncio.create_task(self._run_loop(session), name=f"loop-{simulation_id}")
        return self._session_info(session)

    def _session_info(self, session: SimulationSession) -> SimulationSessionInfo:
        snapshot = session.core.engine.get_snapshot()
        return SimulationSessionInfo(
            simulation_id=session.simulation_id,
            map_id=session.map_id,
            status=session.status,  # type: ignore[arg-type]
            sim_time_s=snapshot.sim_time_s,
            seed=session.seed,
            created_at=session.created_at,
        )

    async def control(self, simulation_id: str, command: str, value: float | None, params: RuntimeControlParams | None) -> SimulationSessionInfo:
        session = self._require(simulation_id)

        if command == "play":
            session.status = "running"
        elif command == "pause":
            session.status = "paused"
        elif command == "reset":
            session.core.reset(seed=session.seed)
        elif command == "timewarp":
            if value is None:
                raise ValueError("timewarp command requires `value`")
            session.timewarp = max(0.1, min(10.0, value))
        elif command == "update_params":
            if params is None:
                raise ValueError("update_params command requires `params`")
            self._apply_params(session, params)
        else:
            raise ValueError(f"Unsupported command: {command}")

        return self._session_info(session)

    async def get_summary(self, simulation_id: str):
        self._require(simulation_id)
        return self.telemetry.get_summary(simulation_id)

    async def connect(self, simulation_id: str, websocket: WebSocket) -> None:
        session = self._require(simulation_id)
        await websocket.accept()
        session.websocket_clients.add(websocket)

    async def disconnect(self, simulation_id: str, websocket: WebSocket) -> None:
        session = self._sessions.get(simulation_id)
        if session is None:
            return
        session.websocket_clients.discard(websocket)

    def list_maps(self):
        return self.scenarios.list()

    def _apply_params(self, session: SimulationSession, params: RuntimeControlParams) -> None:
        profile = session.profile.model_copy(deep=True)
        if params.inflow_vph is not None:
            profile.inflow_vph = params.inflow_vph
        if params.onramp_vph is not None:
            profile.onramp_vph = params.onramp_vph
        if params.truck_percent is not None:
            profile.truck_percent = params.truck_percent
        if params.max_speed_kmh is not None:
            profile.max_speed_kmh = params.max_speed_kmh
        if params.max_accel_mps2 is not None:
            profile.max_accel_mps2 = params.max_accel_mps2
        if params.max_brake_mps2 is not None:
            profile.max_brake_mps2 = params.max_brake_mps2
        if params.timewarp is not None:
            session.timewarp = max(0.1, min(10.0, params.timewarp))
        if params.learning_enabled is not None:
            session.core.set_learning_enabled(params.learning_enabled)

        session.profile = profile
        session.core.update_profile(profile)

    def _require(self, simulation_id: str) -> SimulationSession:
        session = self._sessions.get(simulation_id)
        if session is None:
            raise KeyError(f"Unknown simulation_id: {simulation_id}")
        return session

    async def _run_loop(self, session: SimulationSession) -> None:
        base_dt = 1.0 / self.settings.tick_rate_hz
        while True:
            try:
                if session.status == "running":
                    step_dt = base_dt * session.timewarp
                    events = session.core.step(dt_s=step_dt)
                    await self._broadcast(session, events)
                await asyncio.sleep(base_dt)
            except asyncio.CancelledError:
                break
            except Exception:
                # Keep loop alive after transient runtime errors.
                await asyncio.sleep(base_dt)

    async def _broadcast(self, session: SimulationSession, events) -> None:
        if not session.websocket_clients:
            return
        payloads = [
            events.tick_frame.model_dump(),
            events.vehicle_delta.model_dump(),
            events.segment_metrics.model_dump(),
            events.training_stats.model_dump(),
            events.incident.model_dump(),
        ]
        stale: list[WebSocket] = []
        for ws in session.websocket_clients:
            try:
                for payload in payloads:
                    await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            session.websocket_clients.discard(ws)

    async def shutdown(self) -> None:
        async with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for session in sessions:
            if session.loop_task is not None:
                session.loop_task.cancel()
                try:
                    await session.loop_task
                except asyncio.CancelledError:
                    pass
            self.telemetry.end_run(session.simulation_id, dt.datetime.utcnow())
            self.telemetry.export_run_parquet(session.simulation_id, session.map_id)

