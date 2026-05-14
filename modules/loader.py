import json
import os
from dataclasses import dataclass, field
from config import MODULES_DIR


@dataclass
class ScenarioNPC:
    name: str
    description: str
    attitude: str = "中立"
    location: str = ""
    secrets: str = ""


@dataclass
class ScenarioScene:
    name: str
    description: str
    clues: list[str] = field(default_factory=list)
    connections: list[str] = field(default_factory=list)
    events: list[str] = field(default_factory=list)


@dataclass
class Scenario:
    id: str
    name: str
    era: str = "1920s"
    location: str = ""
    summary: str = ""
    background: str = ""
    npcs: list[ScenarioNPC] = field(default_factory=list)
    scenes: list[ScenarioScene] = field(default_factory=list)
    clues: list[dict] = field(default_factory=list)
    monsters: list[dict] = field(default_factory=list)
    notes: str = ""

    def to_context_string(self) -> str:
        parts = [f"模组: {self.name}", f"时代: {self.era}", f"地点: {self.location}"]
        if self.summary:
            parts.append(f"概要: {self.summary}")
        if self.background:
            parts.append(f"背景: {self.background}")
        if self.npcs:
            parts.append("NPC:")
            for npc in self.npcs:
                parts.append(f"  - {npc.name}: {npc.description} (态度:{npc.attitude}, 位置:{npc.location})")
        if self.scenes:
            parts.append("场景:")
            for scene in self.scenes:
                parts.append(f"  - {scene.name}: {scene.description}")
                if scene.clues:
                    parts.append(f"    线索: {', '.join(scene.clues)}")
        return "\n".join(parts)


def load_scenario(scenario_id: str) -> Scenario | None:
    filepath = os.path.join(MODULES_DIR, f"{scenario_id}.json")
    if not os.path.exists(filepath):
        return None
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)

    npcs = [ScenarioNPC(**npc) for npc in data.get("npcs", [])]
    scenes = [ScenarioScene(**scene) for scene in data.get("scenes", [])]

    return Scenario(
        id=data.get("id", scenario_id),
        name=data.get("name", ""),
        era=data.get("era", "1920s"),
        location=data.get("location", ""),
        summary=data.get("summary", ""),
        background=data.get("background", ""),
        npcs=npcs,
        scenes=scenes,
        clues=data.get("clues", []),
        monsters=data.get("monsters", []),
        notes=data.get("notes", ""),
    )


def save_scenario(data: dict) -> str:
    scenario_id = data.get("id", "generated")
    filepath = os.path.join(MODULES_DIR, f"{scenario_id}.json")
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return scenario_id


def list_scenarios() -> list[dict]:
    scenarios = []
    if not os.path.exists(MODULES_DIR):
        return scenarios
    for filename in os.listdir(MODULES_DIR):
        if filename.endswith(".json"):
            filepath = os.path.join(MODULES_DIR, filename)
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            scenarios.append({
                "id": data.get("id", filename.replace(".json", "")),
                "name": data.get("name", ""),
                "era": data.get("era", ""),
                "location": data.get("location", ""),
                "summary": data.get("summary", ""),
            })
    return scenarios
