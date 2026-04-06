from __future__ import annotations

from fastapi import Request

from backend.app.core.simulation_manager import SimulationManager


def get_manager(request: Request) -> SimulationManager:
    manager = getattr(request.app.state, "simulation_manager", None)
    if manager is None:
        raise RuntimeError("Simulation manager is not initialized")
    return manager

