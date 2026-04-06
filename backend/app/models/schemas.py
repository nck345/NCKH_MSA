from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class VehicleState(BaseModel):
    vehicle_id: str
    x: float
    y: float
    heading_deg: float
    speed_mps: float
    accel_mps2: float
    lane_id: str
    lane_index: int
    route_progress: float = Field(ge=0.0, le=1.0)
    is_truck: bool = False


class AgentObservation(BaseModel):
    vehicle_id: str
    features: list[float]


class AgentAction(BaseModel):
    throttle_brake: float = Field(ge=-1.0, le=1.0)
    lane_change: int = Field(ge=-1, le=1)


class RewardBreakdown(BaseModel):
    vehicle_id: str
    progress_reward: float = 0.0
    speed_reward: float = 0.0
    safety_penalty: float = 0.0
    comfort_penalty: float = 0.0
    lane_change_penalty: float = 0.0
    total: float = 0.0


class SegmentMetric(BaseModel):
    segment_id: str
    flow_veh_h: float
    speed_kmh: float
    density_veh_km: float


class TrainingConfig(BaseModel):
    enabled: bool = True
    backend: Literal["rllib", "numpy"] = "rllib"
    learning_rate: float = 3e-4
    gamma: float = 0.99
    clip_eps: float = 0.2
    update_batch_size: int = 2048
    entropy_coef: float = 0.01
    warmup_steps: int = 250


class VehicleProfile(BaseModel):
    inflow_vph: int = 4500
    onramp_vph: int = 1200
    truck_percent: int = 10
    max_speed_kmh: float = 108.0
    max_accel_mps2: float = 2.5
    max_brake_mps2: float = 4.5


class RuntimeControlParams(BaseModel):
    inflow_vph: int | None = None
    onramp_vph: int | None = None
    truck_percent: int | None = None
    max_speed_kmh: float | None = None
    max_accel_mps2: float | None = None
    max_brake_mps2: float | None = None
    timewarp: float | None = Field(default=None, gt=0)
    learning_enabled: bool | None = None


class SimulationCreateRequest(BaseModel):
    map_id: str
    seed: int = 42
    vehicle_profile: VehicleProfile = Field(default_factory=VehicleProfile)
    learning_config: TrainingConfig = Field(default_factory=TrainingConfig)


class SimulationControlRequest(BaseModel):
    command: Literal["play", "pause", "reset", "timewarp", "update_params"]
    value: float | None = None
    params: RuntimeControlParams | None = None


class ScenarioConfig(BaseModel):
    id: str
    name: str
    description: str
    topology: dict[str, Any]
    spawn_profile: dict[str, Any]
    speed_limits: dict[str, Any]
    signal_cycles: list[dict[str, Any]] = Field(default_factory=list)
    event_zones: list[dict[str, Any]] = Field(default_factory=list)
    defaults: dict[str, Any] = Field(default_factory=dict)


class SimulationSessionInfo(BaseModel):
    simulation_id: str
    map_id: str
    status: Literal["paused", "running", "stopped"]
    sim_time_s: float
    seed: int
    created_at: datetime


class TickFrame(BaseModel):
    type: Literal["TickFrame"] = "TickFrame"
    simulation_id: str
    sim_time_s: float
    fps_estimate: float
    vehicle_count: int
    throughput: int


class VehicleDelta(BaseModel):
    type: Literal["VehicleDelta"] = "VehicleDelta"
    simulation_id: str
    vehicles: list[VehicleState]


class SegmentMetricsEvent(BaseModel):
    type: Literal["SegmentMetrics"] = "SegmentMetrics"
    simulation_id: str
    segments: list[SegmentMetric]


class TrainingStats(BaseModel):
    type: Literal["TrainingStats"] = "TrainingStats"
    simulation_id: str
    backend: str
    updates: int
    buffer_size: int
    mean_reward: float
    learning_enabled: bool


class IncidentEvent(BaseModel):
    type: Literal["IncidentEvent"] = "IncidentEvent"
    simulation_id: str
    collision_count: int
    near_miss_count: int


class SimulationSummary(BaseModel):
    simulation_id: str
    map_id: str
    started_at: datetime
    ended_at: datetime | None = None
    avg_flow_veh_h: float = 0.0
    avg_speed_kmh: float = 0.0
    avg_density_veh_km: float = 0.0
    total_collisions: int = 0
    total_near_miss: int = 0
    throughput: int = 0
    mean_reward: float = 0.0

