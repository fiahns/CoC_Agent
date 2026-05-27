from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import uuid4


@dataclass
class EventLog:
    """Append-only in-memory event log for deterministic state changes."""

    events: list[dict[str, Any]] = field(default_factory=list)

    def append(self, event_type: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        event = {
            "id": uuid4().hex,
            "type": event_type,
            "payload": payload or {},
            "created_at": datetime.now().isoformat(),
        }
        self.events.append(event)
        return event

    def to_list(self) -> list[dict[str, Any]]:
        return list(self.events)

    def load(self, events: list[dict[str, Any]] | None):
        self.events = list(events or [])

