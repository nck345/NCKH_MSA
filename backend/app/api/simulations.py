from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect

from backend.app.api.deps import get_manager
from backend.app.core.simulation_manager import SimulationManager
from backend.app.models.schemas import (
    SimulationControlRequest,
    SimulationCreateRequest,
)

router = APIRouter(tags=["simulations"])


@router.post("/api/simulations")
async def create_simulation(
    payload: SimulationCreateRequest,
    manager: SimulationManager = Depends(get_manager),
):
    try:
        session = await manager.create_session(payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return session


@router.post("/api/simulations/{simulation_id}/control")
async def control_simulation(
    simulation_id: str,
    payload: SimulationControlRequest,
    manager: SimulationManager = Depends(get_manager),
):
    try:
        session = await manager.control(
            simulation_id=simulation_id,
            command=payload.command,
            value=payload.value,
            params=payload.params,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return session


@router.get("/api/simulations/{simulation_id}/summary")
async def simulation_summary(simulation_id: str, manager: SimulationManager = Depends(get_manager)):
    try:
        return await manager.get_summary(simulation_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.websocket("/ws/simulations/{simulation_id}")
async def simulation_stream(websocket: WebSocket, simulation_id: str):
    manager: SimulationManager = websocket.app.state.simulation_manager
    try:
        await manager.connect(simulation_id, websocket)
    except KeyError:
        await websocket.close(code=1008)
        return

    try:
        while True:
            # Keep the socket alive; client can send pings or no-op.
            await websocket.receive_text()
    except WebSocketDisconnect:
        await manager.disconnect(simulation_id, websocket)
    except Exception:
        await manager.disconnect(simulation_id, websocket)
        await websocket.close(code=1011)

