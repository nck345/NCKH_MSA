from __future__ import annotations

from dataclasses import dataclass

from backend.app.models.schemas import AgentAction, VehicleProfile


@dataclass(slots=True)
class EngineCommand:
    accel_mps2: float
    lane_change: int


def to_engine_command(action: AgentAction, profile: VehicleProfile) -> EngineCommand:
    throttle = max(-1.0, min(1.0, action.throttle_brake))
    if throttle >= 0:
        accel = throttle * profile.max_accel_mps2
    else:
        accel = throttle * profile.max_brake_mps2
    lane_change = int(max(-1, min(1, action.lane_change)))
    return EngineCommand(accel_mps2=accel, lane_change=lane_change)

