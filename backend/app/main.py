from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.maps import router as maps_router
from backend.app.api.simulations import router as simulations_router
from backend.app.config import get_settings
from backend.app.core.scenario_loader import ScenarioRepository
from backend.app.core.simulation_manager import SimulationManager
from backend.app.core.telemetry import TelemetryPipeline


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    scenario_repo = ScenarioRepository(Path(__file__).parent / "scenarios")
    telemetry = TelemetryPipeline(settings.telemetry_dir)
    manager = SimulationManager(settings=settings, scenarios=scenario_repo, telemetry=telemetry)
    app.state.simulation_manager = manager
    try:
        yield
    finally:
        await manager.shutdown()


app = FastAPI(title="NCKH_MSA Traffic Simulation API", lifespan=lifespan)
app.include_router(maps_router)
app.include_router(simulations_router)

frontend_dir = Path("frontend")
if frontend_dir.exists():
    app.mount("/static", StaticFiles(directory=frontend_dir), name="static")


@app.middleware("http")
async def no_cache_middleware(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


@app.get("/")
async def index():
    file_path = Path("frontend/index.html")
    if file_path.exists():
        return FileResponse(
            file_path,
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )
    return {"status": "ok", "message": "Frontend not found. Create frontend/index.html"}
