from __future__ import annotations

import json
from pathlib import Path

from backend.app.models.schemas import ScenarioConfig


class ScenarioRepository:
    def __init__(self, scenario_dir: Path) -> None:
        self._scenario_dir = scenario_dir
        self._scenarios = self._load_all()

    def _load_all(self) -> dict[str, ScenarioConfig]:
        scenarios: dict[str, ScenarioConfig] = {}
        for file_path in sorted(self._scenario_dir.glob("*.json")):
            with file_path.open("r", encoding="utf-8") as handle:
                raw = json.load(handle)
            config = ScenarioConfig.model_validate(raw)
            scenarios[config.id] = config
        if not scenarios:
            raise RuntimeError(f"No scenario definitions found in {self._scenario_dir}")
        return scenarios

    def list(self) -> list[ScenarioConfig]:
        return list(self._scenarios.values())

    def get(self, scenario_id: str) -> ScenarioConfig:
        if scenario_id not in self._scenarios:
            known = ", ".join(sorted(self._scenarios.keys()))
            raise KeyError(f"Scenario '{scenario_id}' not found. Known scenarios: {known}")
        return self._scenarios[scenario_id]

