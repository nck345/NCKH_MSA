from __future__ import annotations

from dataclasses import dataclass

from backend.app.models.schemas import RewardBreakdown


@dataclass(slots=True)
class RewardWeights:
    progress: float = 1.0
    speed: float = 0.5
    collision: float = 8.0
    near_miss: float = 1.5
    harsh_brake: float = 1.0
    unsafe_lane_change: float = 0.8


def compute_reward(
    vehicle_id: str,
    progress_delta_m: float,
    speed_mps: float,
    target_speed_mps: float,
    accel_mps2: float,
    lane_change: int,
    min_side_gap_m: float,
    collision: bool,
    near_miss: bool,
    weights: RewardWeights | None = None,
) -> RewardBreakdown:
    w = weights or RewardWeights()
    target = max(target_speed_mps, 1e-3)

    progress_reward = w.progress * max(0.0, min(progress_delta_m / 5.0, 1.5))
    speed_reward = w.speed * (1.0 - min(abs(speed_mps - target) / target, 1.0))
    safety_penalty = 0.0
    if collision:
        safety_penalty -= w.collision
    elif near_miss:
        safety_penalty -= w.near_miss

    comfort_penalty = 0.0
    if accel_mps2 < -3.0:
        comfort_penalty -= w.harsh_brake * min(abs(accel_mps2 + 3.0) / 2.0, 1.0)

    lane_change_penalty = 0.0
    if lane_change != 0 and min_side_gap_m < 8.0:
        lane_change_penalty -= w.unsafe_lane_change * (1.0 - min_side_gap_m / 8.0)

    total = progress_reward + speed_reward + safety_penalty + comfort_penalty + lane_change_penalty
    return RewardBreakdown(
        vehicle_id=vehicle_id,
        progress_reward=progress_reward,
        speed_reward=speed_reward,
        safety_penalty=safety_penalty,
        comfort_penalty=comfort_penalty,
        lane_change_penalty=lane_change_penalty,
        total=total,
    )

