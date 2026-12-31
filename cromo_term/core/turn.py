"""Estado tipado de um turno, compartilhado entre planejamento e execução."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any

@dataclass(slots=True)
class TurnState:
    turn_id: str
    user_message: str
    plan: dict[str, Any] | None = None
    results: list[dict[str, Any]] = field(default_factory=list)
    status: str = "received"
    final_response: str | None = None
