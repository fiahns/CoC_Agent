from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from config import MODULE_LIBRARY_DIR
from modules.text_importer import chunk_text, extract_entities_rule_based
from modules.reviewer import apply_auto_fixes, review_module


def _safe_module_id(module_id: str) -> str:
    safe = "".join(ch.lower() if ch.isalnum() else "_" for ch in module_id.strip())
    safe = "_".join(part for part in safe.split("_") if part)
    return safe or "text_module"


class ModuleRepository:
    def __init__(self, root: str = MODULE_LIBRARY_DIR):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def module_path(self, module_id: str) -> Path:
        return self.root / _safe_module_id(module_id)

    def _unique_id(self, preferred_id: str) -> str:
        module_id = _safe_module_id(preferred_id)
        base = module_id
        suffix = 2
        while self.module_path(module_id).exists():
            module_id = f"{base}_{suffix}"
            suffix += 1
        return module_id

    def create_package(
        self,
        name: str,
        source_kind: str,
        source_text: str = "",
        structured: dict[str, Any] | None = None,
        era: str = "1920s",
        language: str = "zh",
        module_id: str | None = None,
        generator: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        module_id = self._unique_id(module_id or name)
        path = self.module_path(module_id)
        path.mkdir(parents=True, exist_ok=True)
        structured = structured or self._structured_from_text(source_text)
        if not source_text:
            source_text = render_structured_markdown({"id": module_id, "name": name, "era": era, **structured})
        manifest = {
            "id": module_id,
            "name": name,
            "format": "package",
            "source_kind": source_kind,
            "era": era,
            "language": language,
            "schema_version": 1,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "parser_version": 1,
            "summary": structured.get("summary") or source_text.strip().splitlines()[0][:120] if source_text.strip() else "",
        }
        if generator:
            manifest["generator"] = generator
        self.write_json(module_id, "manifest.json", manifest)
        self.write_json(module_id, "structured.json", structured)
        (path / "source.md").write_text(source_text, encoding="utf-8")
        chunks = chunk_text(source_text)
        self.write_chunks(module_id, chunks)
        entities = entities_from_structured(structured) if structured else extract_entities_rule_based(chunks)
        if not any(entities.values()):
            entities = extract_entities_rule_based(chunks)
        self.write_json(module_id, "entities.json", entities)
        self.write_json(module_id, "secrets.json", secrets_from_structured(structured))
        self.write_json(module_id, "review.json", review_module(manifest, structured, entities, chunks))
        return manifest

    def create_text_module(self, name: str, source_text: str, era: str = "1920s", language: str = "zh") -> dict[str, Any]:
        return self.create_package(
            name=name,
            source_kind="text_import",
            source_text=source_text,
            era=era,
            language=language,
        )

    def create_structured_module(
        self,
        data: dict[str, Any],
        source_kind: str = "json_import",
        generator: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        name = data.get("name") or data.get("id") or "module"
        era = data.get("era", "1920s")
        source_text = render_structured_markdown(data)
        structured = normalize_structured(data)
        return self.create_package(
            name=name,
            source_kind=source_kind,
            source_text=source_text,
            structured=structured,
            era=era,
            language=data.get("language", "zh"),
            module_id=data.get("id"),
            generator=generator,
        )

    def exists(self, module_id: str) -> bool:
        return (self.module_path(module_id) / "manifest.json").exists()

    def read_source(self, module_id: str) -> str:
        return (self.module_path(module_id) / "source.md").read_text(encoding="utf-8")

    def read_json(self, module_id: str, filename: str, default=None):
        path = self.module_path(module_id) / filename
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))

    def write_json(self, module_id: str, filename: str, data):
        path = self.module_path(module_id)
        path.mkdir(parents=True, exist_ok=True)
        (path / filename).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def write_chunks(self, module_id: str, chunks: list[dict[str, Any]]):
        path = self.module_path(module_id)
        path.mkdir(parents=True, exist_ok=True)
        with (path / "chunks.jsonl").open("w", encoding="utf-8") as f:
            for chunk in chunks:
                f.write(json.dumps(chunk, ensure_ascii=False) + "\n")

    def read_chunks(self, module_id: str) -> list[dict[str, Any]]:
        path = self.module_path(module_id) / "chunks.jsonl"
        if not path.exists():
            return []
        chunks = []
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    chunks.append(json.loads(line))
        return chunks

    def review(self, module_id: str) -> dict[str, Any]:
        manifest = self.read_json(module_id, "manifest.json", {}) or {}
        structured = self.read_json(module_id, "structured.json", {}) or {}
        entities = self.read_json(module_id, "entities.json", {}) or {}
        chunks = self.read_chunks(module_id)
        review = review_module(manifest, structured, entities, chunks)
        self.write_json(module_id, "review.json", review)
        return review

    def apply_review_fixes(self, module_id: str) -> dict[str, Any]:
        review = self.read_json(module_id, "review.json", {}) or self.review(module_id)
        structured = self.read_json(module_id, "structured.json", {}) or {}
        fixed = apply_auto_fixes(structured, review)
        self.write_json(module_id, "structured.json", fixed)
        entities = entities_from_structured(fixed)
        if not any(entities.values()):
            entities = extract_entities_rule_based(self.read_chunks(module_id))
        self.write_json(module_id, "entities.json", entities)
        return self.review(module_id)

    def list_modules(self) -> list[dict[str, Any]]:
        modules = []
        if not self.root.exists():
            return modules
        for child in sorted(self.root.iterdir()):
            if child.is_dir() and (child / "manifest.json").exists():
                manifest = json.loads((child / "manifest.json").read_text(encoding="utf-8"))
                module_id = manifest.get("id", child.name)
                review = self.read_json(module_id, "review.json", {})
                if not review:
                    review = self.review(module_id)
                modules.append({
                    "id": module_id,
                    "name": manifest.get("name", child.name),
                    "era": manifest.get("era", ""),
                    "location": manifest.get("location", ""),
                    "summary": manifest.get("summary", ""),
                    "format": manifest.get("format", "package"),
                    "source_kind": manifest.get("source_kind", "unknown"),
                    "review": review,
                })
        return modules

    def list_text_modules(self) -> list[dict[str, Any]]:
        return self.list_modules()

    def delete(self, module_id: str) -> bool:
        path = self.module_path(module_id)
        if not path.exists():
            return False
        for root, dirs, files in os.walk(path, topdown=False):
            for name in files:
                os.remove(Path(root) / name)
            for name in dirs:
                os.rmdir(Path(root) / name)
        os.rmdir(path)
        return True

    @staticmethod
    def _structured_from_text(source_text: str) -> dict[str, Any]:
        first_line = source_text.strip().splitlines()[0][:120] if source_text.strip() else ""
        return {
            "summary": first_line,
            "background": "",
            "entry_hook": "",
            "initial_objectives": [],
            "scenes": [],
            "npcs": [],
            "clues": [],
            "monsters": [],
            "items": [],
            "timeline": [],
            "keeper_notes": [],
            "incomplete": True,
        }


def normalize_structured(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "summary": data.get("summary", ""),
        "background": data.get("background", ""),
        "entry_hook": data.get("entry_hook", data.get("hook", "")),
        "initial_objectives": list(data.get("initial_objectives", [])),
        "scenes": list(data.get("scenes", [])),
        "npcs": list(data.get("npcs", [])),
        "clues": list(data.get("clues", [])),
        "monsters": list(data.get("monsters", [])),
        "items": list(data.get("items", [])),
        "timeline": list(data.get("timeline", [])),
        "keeper_notes": data.get("keeper_notes", data.get("notes", "")),
        "notes": data.get("notes", ""),
        "incomplete": bool(data.get("incomplete", False)),
    }


def render_structured_markdown(data: dict[str, Any]) -> str:
    structured = normalize_structured(data)
    lines = [f"# {data.get('name', data.get('id', '未命名模组'))}", ""]
    if data.get("era"):
        lines.extend(["## 时代", str(data.get("era")), ""])
    if data.get("location"):
        lines.extend(["## 地点", str(data.get("location")), ""])
    for title, key in [("概要", "summary"), ("导入钩子", "entry_hook"), ("背景真相", "background")]:
        if structured.get(key):
            lines.extend([f"## {title}", str(structured[key]), ""])
    if structured.get("initial_objectives"):
        lines.append("## Initial Objectives")
        for objective in structured["initial_objectives"]:
            lines.append(f"- {objective}")
        lines.append("")
    if structured["scenes"]:
        lines.append("## 场景")
        for scene in structured["scenes"]:
            lines.extend([f"### {scene.get('name', '未命名场景')}", scene.get("description", "")])
            if scene.get("clues"):
                lines.append("线索: " + "；".join(map(str, scene.get("clues", []))))
            if scene.get("events"):
                lines.append("事件: " + "；".join(map(str, scene.get("events", []))))
            lines.append("")
    if structured["npcs"]:
        lines.append("## NPC")
        for npc in structured["npcs"]:
            lines.extend([f"### {npc.get('name', '未命名NPC')}", npc.get("description", "")])
            if npc.get("secrets"):
                lines.append(f"秘密: {npc.get('secrets')}")
            lines.append("")
    if structured["clues"]:
        lines.append("## 线索")
        for clue in structured["clues"]:
            lines.append(f"- {clue.get('name', '线索')}: {clue.get('description', clue)}")
        lines.append("")
    if structured["monsters"]:
        lines.append("## 怪物")
        for monster in structured["monsters"]:
            lines.append(f"### {monster.get('name', '未命名怪物')}")
            lines.append(json.dumps(monster, ensure_ascii=False))
            lines.append("")
    if structured.get("notes") or structured.get("keeper_notes"):
        lines.extend(["## KP备注", str(structured.get("keeper_notes") or structured.get("notes")), ""])
    return "\n".join(lines).strip() + "\n"


def entities_from_structured(structured: dict[str, Any]) -> dict[str, Any]:
    return {
        "npcs": list(structured.get("npcs", [])),
        "locations": list(structured.get("scenes", [])),
        "clues": list(structured.get("clues", [])),
        "monsters": list(structured.get("monsters", [])),
        "items": list(structured.get("items", [])),
    }


def secrets_from_structured(structured: dict[str, Any]) -> dict[str, Any]:
    items = []
    if structured.get("background"):
        items.append({"type": "background", "text": structured["background"]})
    for npc in structured.get("npcs", []):
        if npc.get("secrets"):
            items.append({"type": "npc_secret", "name": npc.get("name", ""), "text": npc.get("secrets", "")})
    for monster in structured.get("monsters", []):
        if monster.get("weakness"):
            items.append({"type": "monster_weakness", "name": monster.get("name", ""), "text": monster.get("weakness", "")})
    return {"items": items}
