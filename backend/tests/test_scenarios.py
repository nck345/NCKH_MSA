def test_has_seven_standard_maps(scenario_repo):
    scenarios = scenario_repo.list()
    assert len(scenarios) >= 7
    ids = {scenario.id for scenario in scenarios}
    assert {
        "on_ramp_metering",
        "bottleneck",
        "lane_closure",
        "roundabout",
        "signalized_intersection",
        "weaving_section",
        "work_zone",
    }.issubset(ids)


def test_map_schema_has_required_sections(scenario_repo):
    scenario = scenario_repo.get("on_ramp_metering")
    assert "lanes" in scenario.topology
    assert "inflow_vph" in scenario.spawn_profile
    assert "mainline_kmh" in scenario.speed_limits

