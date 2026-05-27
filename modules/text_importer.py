from __future__ import annotations

import re
from typing import Any
from uuid import uuid4


SECTION_TAGS = {
    "背景": ["背景", "真相", "导入", "概述"],
    "地点": ["地点", "场景", "房间", "区域"],
    "NPC": ["npc", "人物", "角色"],
    "线索": ["线索", "证据", "发现"],
    "怪物": ["怪物", "敌人", "神话生物", "战斗"],
}


def _guess_section(title: str, text: str) -> str:
    haystack = f"{title}\n{text}".lower()
    for section, keywords in SECTION_TAGS.items():
        if any(k.lower() in haystack for k in keywords):
            return section
    return "正文"


def _guess_visibility(section: str, text: str) -> str:
    if section in {"背景", "怪物"}:
        return "keeper_only"
    if any(word in text for word in ["真相", "秘密", "幕后", "实际", "隐藏"]):
        return "keeper_only"
    return "conditional"


def chunk_text(source_text: str, max_chars: int = 1600) -> list[dict[str, Any]]:
    """Rule-based chunking for plain text or Markdown scenario modules."""
    text = source_text.strip()
    if not text:
        return []

    heading_pattern = re.compile(r"^(#{1,4})\s+(.+)$", re.MULTILINE)
    matches = list(heading_pattern.finditer(text))
    raw_sections: list[tuple[str, str]] = []

    if matches:
        preface = text[:matches[0].start()].strip()
        if preface:
            raw_sections.append(("导入", preface))
        for i, match in enumerate(matches):
            title = match.group(2).strip()
            start = match.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            body = text[start:end].strip()
            raw_sections.append((title, body))
    else:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        raw_sections = [("正文", "\n\n".join(paragraphs))]

    chunks: list[dict[str, Any]] = []
    for title, body in raw_sections:
        parts = []
        current = ""
        for para in [p for p in re.split(r"\n\s*\n", body) if p.strip()]:
            if len(current) + len(para) + 2 > max_chars and current:
                parts.append(current.strip())
                current = para
            else:
                current = f"{current}\n\n{para}".strip() if current else para
        if current:
            parts.append(current.strip())
        if not parts and title:
            parts = [""]

        for idx, part in enumerate(parts):
            section = _guess_section(title, part)
            tags = [section]
            chunks.append({
                "id": uuid4().hex,
                "title": title if len(parts) == 1 else f"{title} ({idx + 1})",
                "section": section,
                "visibility": _guess_visibility(section, part),
                "tags": tags,
                "text": part,
            })
    return chunks


def extract_entities_rule_based(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    """Conservative local extraction. LLM extraction can refine this later."""
    entities = {"npcs": [], "locations": [], "clues": [], "monsters": [], "items": []}
    seen = {key: set() for key in entities}
    for chunk in chunks:
        title = chunk.get("title", "")
        section = chunk.get("section", "")
        text = chunk.get("text", "")
        item = {"name": title, "description": text[:240], "chunk_id": chunk.get("id")}
        if section == "NPC" and title not in seen["npcs"]:
            entities["npcs"].append(item)
            seen["npcs"].add(title)
        elif section == "地点" and title not in seen["locations"]:
            entities["locations"].append(item)
            seen["locations"].add(title)
        elif section == "线索" and title not in seen["clues"]:
            entities["clues"].append(item)
            seen["clues"].add(title)
        elif section == "怪物" and title not in seen["monsters"]:
            entities["monsters"].append(item)
            seen["monsters"].add(title)
    return entities

