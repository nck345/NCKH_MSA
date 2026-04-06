from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.app.api.deps import get_manager
from backend.app.core.simulation_manager import SimulationManager

router = APIRouter(prefix="/api/maps", tags=["maps"])


@router.get("")
async def list_maps(manager: SimulationManager = Depends(get_manager)):
    maps = manager.list_maps()
    return [
        {
            "id": scenario.id,
            "name": scenario.name,
            "description": scenario.description,
            "defaults": scenario.defaults,
            "topology": scenario.topology,
            "speed_limits": scenario.speed_limits,
            "spawn_profile": scenario.spawn_profile,
            "event_zones": scenario.event_zones,
        }
        for scenario in maps
    ]

