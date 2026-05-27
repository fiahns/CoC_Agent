from __future__ import annotations

import re
from collections import Counter
from typing import Any

from modules.repository import ModuleRepository


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[\w\u4e00-\u9fff]+", text.lower())
    tokens: list[str] = []
    for word in words:
        if len(word) <= 8:
            tokens.append(word)
        else:
            tokens.extend(word[i:i + 2] for i in range(0, len(word) - 1))
    return tokens


class RetrievalService:
    def __init__(self, repository: ModuleRepository | None = None):
        self.repository = repository or ModuleRepository()

    def retrieve(
        self,
        module_id: str,
        query: str,
        current_scene: str = "",
        max_chunks: int = 5,
        include_keeper_only: bool = True,
    ) -> list[dict[str, Any]]:
        chunks = self.repository.read_chunks(module_id)
        if not chunks:
            return []
        query_counter = Counter(_tokens(f"{query} {current_scene}"))
        if not query_counter:
            return chunks[:max_chunks]

        scored = []
        for chunk in chunks:
            if not include_keeper_only and chunk.get("visibility") == "keeper_only":
                continue
            text = " ".join([
                chunk.get("title", ""),
                chunk.get("section", ""),
                " ".join(chunk.get("tags", [])),
                chunk.get("text", ""),
            ])
            chunk_counter = Counter(_tokens(text))
            score = sum(min(count, chunk_counter.get(token, 0)) for token, count in query_counter.items())
            if current_scene and current_scene in text:
                score += 5
            if score > 0:
                scored.append((score, chunk))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [chunk for _, chunk in scored[:max_chunks]] or chunks[:max_chunks]

    def context_string(self, module_id: str, query: str, current_scene: str = "", max_chunks: int = 5) -> str:
        chunks = self.retrieve(module_id, query, current_scene, max_chunks=max_chunks)
        if not chunks:
            return ""
        lines = ["## 相关模组片段（按需检索，不代表玩家已知）"]
        for chunk in chunks:
            visibility = chunk.get("visibility", "conditional")
            lines.append(f"\n### {chunk.get('title', '片段')} [{chunk.get('section', '正文')}, {visibility}]")
            if visibility == "keeper_only":
                lines.append("注意：这是KP私密信息，不得直接透露给玩家，只能用于组织剧情。")
            lines.append(chunk.get("text", ""))
        return "\n".join(lines)

