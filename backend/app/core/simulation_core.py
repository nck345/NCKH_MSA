from __future__ import annotations

import math
from dataclasses import dataclass

from backend.app.core.action_adapter import to_engine_command
from backend.app.core.engine import EngineSnapshot, MockEngine, MockRoadTopology
from backend.app.core.observation import ObsContext, build_observation
from backend.app.core.policy_trainer import OnlineSharedPolicyTrainer
from backend.app.core.reward import compute_reward
from backend.app.core.telemetry import TelemetryPipeline
from backend.app.models.schemas import (
    AgentAction,
    IncidentEvent,
    ScenarioConfig,
    SegmentMetricsEvent,
    TickFrame,
    TrainingStats,
    VehicleDelta,
    VehicleProfile,
)


@dataclass(slots=True)
class StepEvents:
    tick_frame: TickFrame
    vehicle_delta: VehicleDelta
    segment_metrics: SegmentMetricsEvent
    training_stats: TrainingStats
    incident: IncidentEvent


class SimulationCore:
    def __init__(
        self,
        simulation_id: str,
        scenario: ScenarioConfig,
        vehicle_profile: VehicleProfile,
        trainer: OnlineSharedPolicyTrainer,
        telemetry: TelemetryPipeline,
        fps_estimate: float,
    ) -> None:
        self.simulation_id = simulation_id
        self.scenario = scenario
        self.vehicle_profile = vehicle_profile
        self.trainer = trainer
        self.telemetry = telemetry
        self.fps_estimate = fps_estimate
        self._collision_count = 0
        self._near_miss_count = 0
        self._prev_snapshot: EngineSnapshot | None = None
        self._last_actions: dict[str, AgentAction] = {}

        topology = scenario.topology
        self.engine = MockEngine(
            topology=MockRoadTopology(
                road_length_m=float(topology.get("length_m", 2200)),
                lane_count=int(topology.get("lanes", 3)),
                lane_width_m=float(topology.get("lane_width_m", 4.0)),
                segment_count=int(topology.get("segment_count", 4)),
            ),
            speed_limit_kmh=float(self.vehicle_profile.max_speed_kmh),
        )

    def reset(self, seed: int) -> None:
        self.trainer.reset()
        self.engine.reset(seed=seed, profile=self.vehicle_profile)
        self._collision_count = 0
        self._near_miss_count = 0
        self._prev_snapshot = self.engine.get_snapshot()
        self._last_actions.clear()

    def update_profile(self, profile: VehicleProfile) -> None:
        self.vehicle_profile = profile
        self.engine.update_profile(profile)

    def set_learning_enabled(self, enabled: bool) -> None:
        self.trainer.set_learning_enabled(enabled)

    def step(self, dt_s: float) -> StepEvents:
        prev = self._prev_snapshot or self.engine.get_snapshot()
        observations = self._build_observations(prev)
        actions = self.trainer.compute_actions(observations)

        commands = {vehicle_id: to_engine_command(action, self.vehicle_profile) for vehicle_id, action in actions.items()}
        curr = self.engine.step(commands, dt_s=dt_s)

        self._collision_count += len(curr.collisions)
        self._near_miss_count += len(curr.near_miss)

        next_obs = self._build_observations(curr)
        rewards = self._build_rewards(prev, curr, actions)
        done_flags = self._build_done_flags(prev, curr)
        self.trainer.record_transition(observations, actions, rewards, next_obs, done_flags)
        self.trainer.maybe_update()

        trainer_stats = self.trainer.stats()
        self.telemetry.record_tick(
            run_id=self.simulation_id,
            map_id=self.scenario.id,
            sim_time_s=curr.sim_time_s,
            segments=curr.segment_metrics,
            vehicle_count=len(curr.vehicles),
            throughput=curr.throughput,
            mean_reward=float(trainer_stats["mean_reward"]),
            collision_count=self._collision_count,
            near_miss_count=self._near_miss_count,
        )

        self._prev_snapshot = curr
        self._last_actions = actions

        return StepEvents(
            tick_frame=TickFrame(
                simulation_id=self.simulation_id,
                sim_time_s=curr.sim_time_s,
                fps_estimate=self.fps_estimate,
                vehicle_count=len(curr.vehicles),
                throughput=curr.throughput,
            ),
            vehicle_delta=VehicleDelta(simulation_id=self.simulation_id, vehicles=list(curr.vehicles.values())),
            segment_metrics=SegmentMetricsEvent(simulation_id=self.simulation_id, segments=curr.segment_metrics),
            training_stats=TrainingStats(
                simulation_id=self.simulation_id,
                backend=str(trainer_stats["backend"]),
                updates=int(trainer_stats["updates"]),
                buffer_size=int(trainer_stats["buffer_size"]),
                mean_reward=float(trainer_stats["mean_reward"]),
                learning_enabled=bool(trainer_stats["learning_enabled"]),
            ),
            incident=IncidentEvent(
                simulation_id=self.simulation_id,
                collision_count=self._collision_count,
                near_miss_count=self._near_miss_count,
            ),
        )

    def _build_observations(self, snapshot: EngineSnapshot) -> dict[str, list[float]]:
        observations: dict[str, list[float]] = {}
        lane_count = int(self.scenario.topology.get("lanes", 3))
        max_speed_mps = self.vehicle_profile.max_speed_kmh / 3.6
        for vehicle in snapshot.vehicles.values():
            gaps = self._neighbor_gaps(vehicle.vehicle_id, snapshot, lane_count=lane_count)
            red_light_ahead = self._red_light_ahead(snapshot.sim_time_s, vehicle.x)
            ctx = ObsContext(
                max_speed_mps=max_speed_mps,
                lane_count=lane_count,
                speed_mps=vehicle.speed_mps,
                accel_mps2=vehicle.accel_mps2,
                headway_m=gaps["headway"],
                relative_speed_mps=gaps["relative_speed"],
                lane_index=vehicle.lane_index,
                left_gap_front_m=gaps["left_front"],
                left_gap_back_m=gaps["left_back"],
                right_gap_front_m=gaps["right_front"],
                right_gap_back_m=gaps["right_back"],
                red_light_ahead=red_light_ahead,
                local_density_veh_km=gaps["local_density"],
            )
            observations[vehicle.vehicle_id] = build_observation(ctx)
        return observations

    def _build_rewards(
        self,
        prev: EngineSnapshot,
        curr: EngineSnapshot,
        actions: dict[str, AgentAction],
    ) -> dict[str, float]:
        rewards: dict[str, float] = {}
        speed_target = self.vehicle_profile.max_speed_kmh / 3.6
        for vehicle_id, vehicle in curr.vehicles.items():
            prev_vehicle = prev.vehicles.get(vehicle_id)
            if prev_vehicle is None:
                progress = 0.0
            else:
                progress = vehicle.x - prev_vehicle.x

            gaps = self._neighbor_gaps(vehicle_id, curr, lane_count=int(self.scenario.topology.get("lanes", 3)))
            action = actions.get(vehicle_id, AgentAction(throttle_brake=0.0, lane_change=0))
            reward = compute_reward(
                vehicle_id=vehicle_id,
                progress_delta_m=progress,
                speed_mps=vehicle.speed_mps,
                target_speed_mps=speed_target,
                accel_mps2=vehicle.accel_mps2,
                lane_change=action.lane_change,
                min_side_gap_m=min(gaps["left_front"], gaps["right_front"]),
                collision=vehicle_id in curr.collisions,
                near_miss=vehicle_id in curr.near_miss,
            )
            rewards[vehicle_id] = reward.total
        return rewards

    @staticmethod
    def _build_done_flags(prev: EngineSnapshot, curr: EngineSnapshot) -> dict[str, bool]:
        done: dict[str, bool] = {}
        prev_ids = set(prev.vehicles.keys())
        curr_ids = set(curr.vehicles.keys())
        for vehicle_id in prev_ids - curr_ids:
            done[vehicle_id] = True
        return done

    def _neighbor_gaps(self, vehicle_id: str, snapshot: EngineSnapshot, lane_count: int) -> dict[str, float]:
        vehicle = snapshot.vehicles[vehicle_id]
        vehicles = list(snapshot.vehicles.values())

        def gaps_for_lane(target_lane: int) -> tuple[float, float]:
            if target_lane < 0 or target_lane >= lane_count:
                return 0.0, 0.0
            front = float("inf")
            back = float("inf")
            for other in vehicles:
                if other.vehicle_id == vehicle_id or other.lane_index != target_lane:
                    continue
                dx = other.x - vehicle.x
                if dx >= 0:
                    front = min(front, dx)
                else:
                    back = min(back, abs(dx))
            if math.isinf(front):
                front = 120.0
            if math.isinf(back):
                back = 120.0
            return front, back

        headway, _ = gaps_for_lane(vehicle.lane_index)
        lead_speed = 0.0
        for other in vehicles:
            if other.lane_index == vehicle.lane_index and other.x > vehicle.x:
                if other.x - vehicle.x <= headway:
                    lead_speed = other.speed_mps
                    break

        rel_speed = max(0.0, vehicle.speed_mps - lead_speed)
        left_front, left_back = gaps_for_lane(vehicle.lane_index - 1)
        right_front, right_back = gaps_for_lane(vehicle.lane_index + 1)

        window = 120.0
        local_vehicles = sum(1 for other in vehicles if abs(other.x - vehicle.x) <= window / 2.0)
        local_density = local_vehicles / max(window / 1000.0, 1e-3)

        return {
            "headway": headway,
            "relative_speed": rel_speed,
            "left_front": left_front,
            "left_back": left_back,
            "right_front": right_front,
            "right_back": right_back,
            "local_density": local_density,
        }

    def _red_light_ahead(self, sim_time_s: float, vehicle_x: float) -> bool:
        for signal in self.scenario.signal_cycles:
            position = float(signal.get("position_m", 0.0))
            cycle = float(signal.get("cycle_s", 60.0))
            red_duration = float(signal.get("red_s", 20.0))
            if position < vehicle_x:
                continue
            if position - vehicle_x > 80.0:
                continue
            phase = sim_time_s % cycle
            if phase < red_duration:
                return True
        return False
