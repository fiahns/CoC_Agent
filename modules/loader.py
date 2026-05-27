import json
import os
from dataclasses import dataclass, field
from config import MODULES_DIR
from modules.repository import ModuleRepository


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
    repo = ModuleRepository()
    manifest = repo.read_json(scenario_id, "manifest.json")
    if manifest:
        structured = repo.read_json(scenario_id, "structured.json", {}) or {}
        entities = repo.read_json(scenario_id, "entities.json", {}) or {}
        chunks = repo.read_chunks(scenario_id)
        overview = "\n".join(
            f"- {chunk.get('title')}: {chunk.get('text', '')[:180]}"
            for chunk in chunks[:5]
        )
        return Scenario(
            id=manifest.get("id", scenario_id),
            name=manifest.get("name", scenario_id),
            era=manifest.get("era", "1920s"),
            location=manifest.get("location", ""),
            summary=structured.get("summary", manifest.get("summary", "")),
            background=(structured.get("background") or f"统一模组包。运行时将按当前场景检索相关片段。\n{overview}").strip(),
            npcs=[ScenarioNPC(**_npc_for_dataclass(npc)) for npc in entities.get("npcs", [])],
            scenes=[ScenarioScene(**_scene_for_dataclass(scene)) for scene in entities.get("locations", [])],
            clues=entities.get("clues", []),
            monsters=entities.get("monsters", []),
            notes=structured.get("notes", ""),
        )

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
    manifest = ModuleRepository().create_structured_module(data, source_kind=data.get("source_kind", "ai_generated"))
    return manifest["id"]


def list_scenarios() -> list[dict]:
    return ModuleRepository().list_modules()


def delete_scenario(scenario_id: str) -> bool:
    return ModuleRepository().delete(scenario_id)


def migrate_legacy_scenarios() -> int:
    """Import legacy modules/scenarios/*.json into unified module packages."""
    if not os.path.exists(MODULES_DIR):
        return 0
    repo = ModuleRepository()
    migrated = 0
    for filename in os.listdir(MODULES_DIR):
        if not filename.endswith(".json"):
            continue
        filepath = os.path.join(MODULES_DIR, filename)
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        module_id = data.get("id", filename.replace(".json", ""))
        if repo.exists(module_id):
            continue
        data["source_kind"] = "legacy_json"
        repo.create_structured_module(data, source_kind="legacy_json")
        migrated += 1
    return migrated


def _npc_for_dataclass(data: dict) -> dict:
    return {
        "name": data.get("name", ""),
        "description": data.get("description", ""),
        "attitude": data.get("attitude", "中立"),
        "location": data.get("location", ""),
        "secrets": data.get("secrets", ""),
    }


def _scene_for_dataclass(data: dict) -> dict:
    return {
        "name": data.get("name", ""),
        "description": data.get("description", ""),
        "clues": data.get("clues", []),
        "connections": data.get("connections", []),
        "events": data.get("events", []),
    }
