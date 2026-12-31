"""Contratos independentes de ferramentas para a arquitetura cromo_term.

O catálogo deve receber ferramentas locais e ferramentas MCP por adaptadores,
sem acoplar o planejador ao mecanismo de transporte.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping

ToolHandler = Callable[[Mapping[str, Any]], Any | Awaitable[Any]]

@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    input_schema: Mapping[str, Any]
    handler: ToolHandler = field(compare=False, repr=False)
    source: str = "local"  # local | mcp:<server-id>
    requires_confirmation: bool = False
    risk: str = "read_only"

@dataclass(frozen=True, slots=True)
class ToolResult:
    ok: bool
    content: Any = None
    error: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

class ToolCatalog:
    """Registro único; rejeita colisões para evitar sobrescrita silenciosa."""
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        key = spec.name.strip()
        if not key:
            raise ValueError("O nome da ferramenta não pode ser vazio.")
        if key in self._tools:
            raise ValueError(f"Ferramenta já registrada: {key}")
        self._tools[key] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def describe(self) -> list[dict[str, Any]]:
        return [{"name": t.name, "description": t.description,
                 "input_schema": dict(t.input_schema), "source": t.source,
                 "requires_confirmation": t.requires_confirmation, "risk": t.risk}
                for t in self._tools.values()]
