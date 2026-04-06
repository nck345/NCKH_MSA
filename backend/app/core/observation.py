from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(slots=True)
class ObsContext:
    max_speed_mps: float
    lane_count: int
    speed_mps: float
    accel_mps2: float
    headway_m: float
    relative_speed_mps: float
    lane_index: int
    left_gap_front_m: float
    left_gap_back_m: float
    right_gap_front_m: float
    right_gap_back_m: float
    red_light_ahead: bool
    local_density_veh_km: float


def build_observation(ctx: ObsContext) -> list[float]:
    speed_norm = _clip01(ctx.speed_mps / max(ctx.max_speed_mps, 1e-3))
    accel_norm = _clip01((ctx.accel_mps2 + 5.0) / 10.0)
    headway_norm = _clip01(ctx.headway_m / 100.0)

    if ctx.relative_speed_mps > 0.1:
        ttc = ctx.headway_m / ctx.relative_speed_mps
    else:
        ttc = 10.0
    ttc_norm = _clip01(ttc / 10.0)

    if ctx.lane_count <= 1:
        lane_norm = 0.0
    else:
        lane_norm = _clip01(ctx.lane_index / (ctx.lane_count - 1))

    left_front = _clip01(ctx.left_gap_front_m / 60.0)
    left_back = _clip01(ctx.left_gap_back_m / 60.0)
    right_front = _clip01(ctx.right_gap_front_m / 60.0)
    right_back = _clip01(ctx.right_gap_back_m / 60.0)
    red_light = 1.0 if ctx.red_light_ahead else 0.0
    density_norm = _clip01(ctx.local_density_veh_km / 220.0)

    return [
        speed_norm,
        accel_norm,
        headway_norm,
        ttc_norm,
        lane_norm,
        left_front,
        left_back,
        right_front,
        right_back,
        red_light,
        density_norm,
    ]


def _clip01(value: float) -> float:
    return min(1.0, max(0.0, value))

