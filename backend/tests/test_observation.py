from backend.app.core.observation import ObsContext, build_observation


def test_observation_shape_and_range():
    features = build_observation(
        ObsContext(
            max_speed_mps=30.0,
            lane_count=4,
            speed_mps=15.0,
            accel_mps2=0.5,
            headway_m=28.0,
            relative_speed_mps=4.0,
            lane_index=2,
            left_gap_front_m=16.0,
            left_gap_back_m=11.0,
            right_gap_front_m=25.0,
            right_gap_back_m=18.0,
            red_light_ahead=False,
            local_density_veh_km=85.0,
        )
    )
    assert len(features) == 11
    assert all(0.0 <= value <= 1.0 for value in features)

