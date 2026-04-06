from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field


class Settings(BaseModel):
    app_name: str = "NCKH_MSA Traffic Simulation"
    tick_rate_hz: float = 10.0
    default_timewarp: float = 1.0
    max_vehicles_target: int = 150
    learning_update_batch_size: int = 2048
    data_dir: Path = Field(default_factory=lambda: Path("data"))
    telemetry_dir: Path = Field(default_factory=lambda: Path("data/telemetry"))
    use_sumo: bool = False
    frontend_dir: Path = Field(default_factory=lambda: Path("frontend"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.telemetry_dir.mkdir(parents=True, exist_ok=True)
    return settings

