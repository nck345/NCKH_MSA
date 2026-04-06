import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("duckdb")
pytest.importorskip("pydantic")
pytest.importorskip("numpy")

from fastapi.testclient import TestClient

from backend.app.main import app


def test_maps_endpoint():
    with TestClient(app) as client:
        res = client.get("/api/maps")
        assert res.status_code == 200
        data = res.json()
        assert isinstance(data, list)
        assert len(data) >= 7


def test_create_simulation_and_control():
    with TestClient(app) as client:
        create = client.post(
            "/api/simulations",
            json={
                "map_id": "on_ramp_metering",
                "seed": 42,
                "vehicle_profile": {
                    "inflow_vph": 3000,
                    "onramp_vph": 800,
                    "truck_percent": 8,
                    "max_speed_kmh": 100,
                    "max_accel_mps2": 2.0,
                    "max_brake_mps2": 4.5,
                },
                "learning_config": {
                    "enabled": True,
                    "backend": "numpy",
                    "update_batch_size": 128,
                },
            },
        )
        assert create.status_code == 200
        simulation_id = create.json()["simulation_id"]

        control = client.post(f"/api/simulations/{simulation_id}/control", json={"command": "play"})
        assert control.status_code == 200
        assert control.json()["status"] == "running"

