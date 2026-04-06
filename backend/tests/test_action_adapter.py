from backend.app.core.action_adapter import to_engine_command
from backend.app.models.schemas import AgentAction, VehicleProfile


def test_action_adapter_maps_throttle_and_lane_change():
    profile = VehicleProfile(max_accel_mps2=2.5, max_brake_mps2=4.5)
    command = to_engine_command(
        AgentAction(throttle_brake=-0.5, lane_change=1),
        profile=profile,
    )
    assert command.accel_mps2 == -2.25
    assert command.lane_change == 1

