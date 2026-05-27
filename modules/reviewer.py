from __future__ import annotations

from datetime import datetime
from typing import Any


SEVERITY_COST = {
    "critical": 25,
    "warning": 10,
    "info": 4,
}


def review_module(
    manifest: dict[str, Any],
    structured: dict[str, Any],
    entities: dict[str, Any],
    chunks: list[dict[str, Any]],
) -> dict[str, Any]:
    """Rule-based module review focused on runtime robustness, not spoilers."""
    issues: list[dict[str, Any]] = []
    auto_fixes: dict[str, Any] = {}

    def add_issue(code: str, severity: str, message: str, fix: dict[str, Any] | None = None):
        issue = {"code": code, "severity": severity, "message": message}
        if fix:
            issue["fix"] = fix
            auto_fixes.update(fix)
        issues.append(issue)

    summary = str(structured.get("summary") or manifest.get("summary") or "").strip()
    entry_hook = str(structured.get("entry_hook") or "").strip()
    initial_objectives = structured.get("initial_objectives") or []
    scenes = list(structured.get("scenes") or entities.get("locations") or [])
    npcs = list(structured.get("npcs") or entities.get("npcs") or [])
    clues = list(structured.get("clues") or entities.get("clues") or [])
    chunk_count = len(chunks)
    first_scene_name = _first_name(scenes)
    module_name = manifest.get("name") or manifest.get("id") or "this case"

    if not summary:
        fallback = _first_chunk_text(chunks) or f"A Call of Cthulhu scenario: {module_name}."
        add_issue(
            "missing_summary",
            "warning",
            "Module has no summary; runtime context may be vague.",
            {"summary": fallback[:240]},
        )

    if not entry_hook:
        hook = f"The investigator is asked to look into {module_name}."
        if first_scene_name:
            hook = f"The investigator is asked to begin the inquiry at {first_scene_name}."
        add_issue(
            "missing_entry_hook",
            "critical",
            "Module has no entry hook; opening narration may drift.",
            {"entry_hook": hook},
        )

    if not initial_objectives:
        objective = f"Investigate {module_name} and establish the first lead."
        if first_scene_name:
            objective = f"Go to {first_scene_name} and look for the first lead."
        add_issue(
            "missing_initial_objectives",
            "critical",
            "Module has no initial objectives; the quest panel may start empty.",
            {"initial_objectives": [objective]},
        )

    if not scenes:
        add_issue("missing_scenes", "critical", "No scenes/locations were extracted.")
    elif len(scenes) < 2:
        add_issue("thin_scenes", "warning", "Only one scene/location was found; navigation may feel shallow.")

    if not npcs:
        add_issue("missing_npcs", "warning", "No NPCs were extracted; social play may be weak.")

    if not clues:
        add_issue("missing_clues", "critical", "No clues were extracted; investigation flow may stall.")

    scene_clue_count = sum(len(scene.get("clues") or []) for scene in scenes if isinstance(scene, dict))
    if clues and scenes and scene_clue_count == 0:
        add_issue(
            "unbound_clues",
            "warning",
            "Global clues exist, but no clues are bound to scenes.",
        )

    if chunk_count == 0:
        add_issue("missing_chunks", "critical", "Module has no retrieval chunks.")
    elif chunk_count < 3:
        add_issue("thin_chunks", "info", "Very few retrieval chunks were generated.")

    score = max(0, 100 - sum(SEVERITY_COST.get(issue["severity"], 5) for issue in issues))
    return {
        "schema_version": 1,
        "reviewed_at": datetime.now().isoformat(),
        "score": score,
        "status": "ready" if score >= 80 else "needs_fix" if auto_fixes else "needs_attention",
        "issues": issues,
        "auto_fixes": auto_fixes,
        "metrics": {
            "chunks": chunk_count,
            "scenes": len(scenes),
            "npcs": len(npcs),
            "clues": len(clues),
            "scene_bound_clues": scene_clue_count,
        },
    }


def apply_auto_fixes(structured: dict[str, Any], review: dict[str, Any]) -> dict[str, Any]:
    fixed = dict(structured or {})
    for key, value in (review.get("auto_fixes") or {}).items():
        if key not in fixed or fixed.get(key) in ("", [], None):
            fixed[key] = value
    return fixed


def _first_name(items: list[Any]) -> str:
    for item in items:
        if isinstance(item, dict) and item.get("name"):
            return str(item["name"])
    return ""


def _first_chunk_text(chunks: list[dict[str, Any]]) -> str:
    for chunk in chunks:
        text = str(chunk.get("text") or "").strip()
        if text:
            return text
    return ""
