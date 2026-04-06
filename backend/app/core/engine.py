from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Protocol

from backend.app.core.action_adapter import EngineCommand
from backend.app.models.schemas import SegmentMetric, VehicleProfile, VehicleState


@dataclass(slots=True)
class EngineSnapshot:
    sim_time_s: float
    vehicles: dict[str, VehicleState]
    collisions: set[str]
    near_miss: set[str]
    throughput: int
    segment_metrics: list[SegmentMetric]


class SimulationEngine(Protocol):
    def reset(self, seed: int, profile: VehicleProfile) -> None:
        ...

    def update_profile(self, profile: VehicleProfile) -> None:
        ...

    def step(self, commands: dict[str, EngineCommand], dt_s: float) -> EngineSnapshot:
        ...

    def get_snapshot(self) -> EngineSnapshot:
        ...


@dataclass(slots=True)
class _Vehicle:
    vehicle_id: str
    lane_index: int
    x: float
    y: float
    speed_mps: float
    accel_mps2: float
    is_truck: bool
    completed: bool = False


@dataclass(slots=True)
class MockRoadTopology:
    road_length_m: float
    lane_count: int
    lane_width_m: float = 4.0
    segment_count: int = 4


class MockEngine:
    """CPU-friendly fallback engine.

    This is intentionally deterministic and lightweight so the whole stack
    runs before SUMO is installed. The interface is compatible with the
    SUMO-backed engine adapter planned for production.
    """

    def __init__(self, topology: MockRoadTopology, speed_limit_kmh: float) -> None:
        self._topology = topology
        self._speed_limit_mps = speed_limit_kmh / 3.6
        self._vehicles: dict[str, _Vehicle] = {}
        self._sim_time_s = 0.0
        self._throughput = 0
        self._profile = VehicleProfile()
        self._spawn_accumulator_main = 0.0
        self._spawn_accumulator_ramp = 0.0
        self._rng = random.Random(42)
        self._last_snapshot = EngineSnapshot(
            sim_time_s=0.0,
            vehicles={},
            collisions=set(),
            near_miss=set(),
            throughput=0,
            segment_metrics=[],
        )
        self._counter = 0

    def reset(self, seed: int, profile: VehicleProfile) -> None:
        self._rng = random.Random(seed)
        self._vehicles.clear()
        self._sim_time_s = 0.0
        self._throughput = 0
        self._profile = profile
        self._spawn_accumulator_main = 0.0
        self._spawn_accumulator_ramp = 0.0
        self._counter = 0
        self._last_snapshot = self.get_snapshot()

    def update_profile(self, profile: VehicleProfile) -> None:
        self._profile = profile
        self._speed_limit_mps = profile.max_speed_kmh / 3.6

    def step(self, commands: dict[str, EngineCommand], dt_s: float) -> EngineSnapshot:
        collisions: set[str] = set()
        near_miss: set[str] = set()

        self._spawn_vehicles(dt_s)

        lane_groups = self._lane_groups()

        # Lane-change first.
        for vehicle in self._vehicles.values():
            command = commands.get(vehicle.vehicle_id)
            if command is None or command.lane_change == 0:
                continue
            target_lane = vehicle.lane_index + command.lane_change
            if target_lane < 0 or target_lane >= self._topology.lane_count:
                continue
            if self._lane_change_safe(vehicle, target_lane):
                vehicle.lane_index = target_lane
                vehicle.y = self._lane_y(target_lane)

        lane_groups = self._lane_groups()
        vehicle_length = 7.5
        min_gap = 3.0
        safe_gap = vehicle_length + min_gap

        for lane_idx, lane_vehicles in lane_groups.items():
            lane_vehicles.sort(key=lambda veh: veh.x)
            for i, vehicle in enumerate(lane_vehicles):
                lead = lane_vehicles[i + 1] if i + 1 < len(lane_vehicles) else None
                command = commands.get(vehicle.vehicle_id, EngineCommand(accel_mps2=0.0, lane_change=0))
                accel = command.accel_mps2

                if lead:
                    gap = lead.x - vehicle.x - vehicle_length
                    rel_speed = max(0.0, vehicle.speed_mps - lead.speed_mps)
                    desired_gap = 2.0 + vehicle.speed_mps * 0.6
                    if gap < desired_gap:
                        accel -= min(4.0, (desired_gap - gap) * 0.4 + rel_speed * 0.5)
                    if gap < vehicle_length * 0.5:
                        collisions.add(vehicle.vehicle_id)
                        collisions.add(lead.vehicle_id)
                    elif gap < min_gap:
                        near_miss.add(vehicle.vehicle_id)
                        near_miss.add(lead.vehicle_id)

                max_vehicle_speed = self._speed_limit_mps * (0.72 if vehicle.is_truck else 1.0)
                accel = max(-self._profile.max_brake_mps2, min(self._profile.max_accel_mps2, accel))
                new_speed = max(0.0, min(max_vehicle_speed, vehicle.speed_mps + accel * dt_s))
                new_x = vehicle.x + new_speed * dt_s

                # Hard safety envelope to prevent geometric overlap in one tick.
                if lead is not None:
                    max_x = lead.x - safe_gap
                    if new_x > max_x:
                        new_x = max(vehicle.x, max_x)
                        new_speed = min(new_speed, max(0.0, lead.speed_mps - 0.2))
                        accel = (new_speed - vehicle.speed_mps) / max(dt_s, 1e-6)
                        if lead.x - new_x <= vehicle_length + 0.2:
                            near_miss.add(vehicle.vehicle_id)
                            near_miss.add(lead.vehicle_id)
                        if lead.x - new_x <= vehicle_length:
                            collisions.add(vehicle.vehicle_id)
                            collisions.add(lead.vehicle_id)

                vehicle.accel_mps2 = accel
                vehicle.speed_mps = new_speed
                vehicle.x = new_x

                if vehicle.x >= self._topology.road_length_m:
                    vehicle.completed = True
                    self._throughput += 1

        for vehicle_id in [v.vehicle_id for v in self._vehicles.values() if v.completed]:
            self._vehicles.pop(vehicle_id, None)

        self._sim_time_s += dt_s
        self._last_snapshot = self._build_snapshot(collisions, near_miss)
        return self._last_snapshot

    def get_snapshot(self) -> EngineSnapshot:
        return self._last_snapshot

    def _spawn_vehicles(self, dt_s: float) -> None:
        main_per_second = self._profile.inflow_vph / 3600.0
        ramp_per_second = self._profile.onramp_vph / 3600.0
        self._spawn_accumulator_main += main_per_second * dt_s
        self._spawn_accumulator_ramp += ramp_per_second * dt_s

        main_count = int(self._spawn_accumulator_main)
        ramp_count = int(self._spawn_accumulator_ramp)
        self._spawn_accumulator_main -= main_count
        self._spawn_accumulator_ramp -= ramp_count

        for _ in range(main_count):
            lane = self._rng.randrange(0, max(1, self._topology.lane_count - 1))
            self._spawn_vehicle(lane, x0=self._rng.uniform(0, 3))
        for _ in range(ramp_count):
            lane = self._topology.lane_count - 1
            self._spawn_vehicle(lane, x0=self._rng.uniform(0, 2))

    def _spawn_vehicle(self, lane_idx: int, x0: float = 0.0) -> None:
        if not self._spawn_slot_available(lane_idx, x0):
            return
        self._counter += 1
        is_truck = self._rng.random() < self._profile.truck_percent / 100.0
        base_speed = self._speed_limit_mps * self._rng.uniform(0.25, 0.45)
        vehicle = _Vehicle(
            vehicle_id=f"veh-{self._counter}",
            lane_index=lane_idx,
            x=x0,
            y=self._lane_y(lane_idx),
            speed_mps=base_speed,
            accel_mps2=0.0,
            is_truck=is_truck,
        )
        self._vehicles[vehicle.vehicle_id] = vehicle

    def _spawn_slot_available(self, lane_idx: int, x0: float) -> bool:
        for veh in self._vehicles.values():
            if veh.lane_index == lane_idx and abs(veh.x - x0) < 18.0:
                return False
        return True

    def _lane_groups(self) -> dict[int, list[_Vehicle]]:
        lanes = {idx: [] for idx in range(self._topology.lane_count)}
        for vehicle in self._vehicles.values():
            lanes[vehicle.lane_index].append(vehicle)
        return lanes

    def _lane_change_safe(self, vehicle: _Vehicle, target_lane: int) -> bool:
        front_gap = float("inf")
        back_gap = float("inf")
        for other in self._vehicles.values():
            if other.vehicle_id == vehicle.vehicle_id or other.lane_index != target_lane:
                continue
            dx = other.x - vehicle.x
            if dx >= 0:
                front_gap = min(front_gap, dx)
            else:
                back_gap = min(back_gap, abs(dx))
        return front_gap > 14.0 and back_gap > 10.0

    def _build_snapshot(self, collisions: set[str], near_miss: set[str]) -> EngineSnapshot:
        vehicles: dict[str, VehicleState] = {}
        for vehicle in self._vehicles.values():
            vehicles[vehicle.vehicle_id] = VehicleState(
                vehicle_id=vehicle.vehicle_id,
                x=vehicle.x,
                y=vehicle.y,
                heading_deg=0.0,
                speed_mps=vehicle.speed_mps,
                accel_mps2=vehicle.accel_mps2,
                lane_id=f"lane-{vehicle.lane_index}",
                lane_index=vehicle.lane_index,
                route_progress=min(1.0, max(0.0, vehicle.x / self._topology.road_length_m)),
                is_truck=vehicle.is_truck,
            )

        segments = self._compute_segment_metrics(vehicles.values())
        return EngineSnapshot(
            sim_time_s=self._sim_time_s,
            vehicles=vehicles,
            collisions=collisions,
            near_miss=near_miss,
            throughput=self._throughput,
            segment_metrics=segments,
        )

    def _compute_segment_metrics(self, vehicles: list[VehicleState] | tuple[VehicleState, ...]) -> list[SegmentMetric]:
        segment_len = self._topology.road_length_m / self._topology.segment_count
        buckets: list[list[VehicleState]] = [[] for _ in range(self._topology.segment_count)]
        for vehicle in vehicles:
            idx = min(int(vehicle.x / segment_len), self._topology.segment_count - 1)
            buckets[idx].append(vehicle)

        metrics: list[SegmentMetric] = []
        for idx, bucket in enumerate(buckets):
            density = 0.0
            speed_kmh = 0.0
            if bucket:
                avg_speed = sum(v.speed_mps for v in bucket) / len(bucket)
                speed_kmh = avg_speed * 3.6
                length_km = max(segment_len / 1000.0, 1e-3)
                density = len(bucket) / length_km / max(self._topology.lane_count, 1)
            flow = density * speed_kmh
            metrics.append(
                SegmentMetric(
                    segment_id=f"seg-{idx + 1}",
                    flow_veh_h=flow,
                    speed_kmh=speed_kmh,
                    density_veh_km=density,
                )
            )
        return metrics

    def _lane_y(self, lane_idx: int) -> float:
        center_offset = (self._topology.lane_count - 1) / 2.0
        return (lane_idx - center_offset) * self._topology.lane_width_m


class SumoEngine:
    """Placeholder adapter for SUMO/TraCI integration.

    The API matches `MockEngine`. The implementation can be extended without
    touching SimulationCore or API layers.
    """

    def __init__(self) -> None:
        raise NotImplementedError(
            "SUMO adapter scaffold exists but requires SUMO + TraCI runtime wiring. "
            "Use MockEngine for immediate local execution."
        )
