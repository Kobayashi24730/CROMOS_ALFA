"""Pacotes opcionais de ferramentas.

Cada pacote é um módulo `cromos_alfa/agente/pacotes/<nome>.py` com uma função
`specs(**config) -> list[FerramentaSpec]`. Quais carregar vem de `PACOTES` no .env
(padrão: projetos). Exemplo: PACOTES=projetos,mcp,notificacao
"""
from __future__ import annotations

import importlib
import os
import re
from typing import Any, Optional

PACOTES_PADRAO = "projetos"
_NOME_RE = re.compile(r"^[a-z][a-z0-9_]{0,30}$")


def nomes_configurados() -> list[str]:
    bruto = os.getenv("PACOTES")
    if bruto is None:
        bruto = PACOTES_PADRAO
    return [n.strip().lower() for n in bruto.split(",") if n.strip()]


def carregar_pacotes(registro: Any, nomes: Optional[list[str]] = None, **config: Any) -> dict[str, list[str]]:
    """Registra as ferramentas de cada pacote. Pacote inválido/quebrado é ignorado, não derruba o app."""
    carregados: list[str] = []
    ignorados: list[str] = []
    for nome in (nomes if nomes is not None else nomes_configurados()):
        if not _NOME_RE.match(nome or ""):
            ignorados.append(f"{nome}: nome inválido")
            continue
        try:
            modulo = importlib.import_module(f"cromos_alfa.agente.pacotes.{nome}")
            for spec in modulo.specs(**config):
                registro.registrar(spec)
                registro.elevar_risco(spec.nome, spec.risco)
            carregados.append(nome)
        except Exception as exc:  # noqa: BLE001
            ignorados.append(f"{nome}: {exc}")
    return {"carregados": carregados, "ignorados": ignorados}
