from __future__ import annotations

from pathlib import Path

import pytest

from backend.app.core.scenario_loader import ScenarioRepository


@pytest.fixture(scope="session")
def scenario_repo() -> ScenarioRepository:
    return ScenarioRepository(Path(__file__).resolve().parent.parent / "app" / "scenarios")

