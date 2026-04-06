from backend.app.core.reward import compute_reward


def test_reward_positive_when_progress_and_safe():
    reward = compute_reward(
        vehicle_id="veh-1",
        progress_delta_m=4.0,
        speed_mps=20.0,
        target_speed_mps=25.0,
        accel_mps2=0.3,
        lane_change=0,
        min_side_gap_m=20.0,
        collision=False,
        near_miss=False,
    )
    assert reward.total > 0


def test_reward_heavy_penalty_on_collision():
    reward = compute_reward(
        vehicle_id="veh-2",
        progress_delta_m=1.0,
        speed_mps=12.0,
        target_speed_mps=20.0,
        accel_mps2=-3.5,
        lane_change=1,
        min_side_gap_m=3.0,
        collision=True,
        near_miss=False,
    )
    assert reward.total < -5.0

