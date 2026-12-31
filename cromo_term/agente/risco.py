"""Níveis de risco das ferramentas, política por origem e auditoria.

Níveis (do mais seguro ao mais perigoso):
  leitura          lê dados; livre
  escrita_sandbox  grava só dentro de pastas controladas (notas, projetos); livre
  executa          roda processo/abre app; confirmação segue o banco/spec (como antes)
  externo          efeito fora da máquina ou no controle do PC (mouse, postar, código em app);
                   SEMPRE confirma, nada no banco ou no código do modelo desliga isso

Regras fixas:
  * o banco pode ELEVAR o nível de uma ferramenta, nunca rebaixar;
  * a origem "remoto" (Telegram/X/...) só dispara leitura e escrita_sandbox.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Optional

NIVEIS: tuple[str, ...] = ("leitura", "escrita_sandbox", "executa", "externo")
ORIGENS_REMOTAS = {"remoto", "remote"}
_SEGREDO_RE = re.compile(r"(senha|password|token|secret|segredo|api[_-]?key|chave|authorization)", re.I)


def normalizar_nivel(valor: Any, padrao: str = "leitura") -> str:
    texto = str(valor or "").strip().lower()
    return texto if texto in NIVEIS else padrao


def nivel_maximo(a: Any, b: Any) -> str:
    na, nb = normalizar_nivel(a), normalizar_nivel(b)
    return na if NIVEIS.index(na) >= NIVEIS.index(nb) else nb


def exige_confirmacao_sempre(nivel: Any) -> bool:
    return normalizar_nivel(nivel) == "externo"


def origem_remota(origem: Optional[str]) -> bool:
    return str(origem or "").strip().lower() in ORIGENS_REMOTAS


def permitido_para_origem(nivel: Any, origem: Optional[str]) -> bool:
    if not origem_remota(origem):
        return True
    return normalizar_nivel(nivel) in ("leitura", "escrita_sandbox")


def redigir_args(args: Any, limite: int = 200) -> Any:
    """Cópia segura para log: oculta segredos e corta textos longos."""
    if isinstance(args, dict):
        saida: dict[str, Any] = {}
        for chave, valor in args.items():
            saida[str(chave)] = "***" if _SEGREDO_RE.search(str(chave)) else redigir_args(valor, limite)
        return saida
    if isinstance(args, (list, tuple)):
        return [redigir_args(v, limite) for v in list(args)[:20]]
    if isinstance(args, str) and len(args) > limite:
        return args[:limite] + f"...(+{len(args) - limite} caracteres)"
    return args


def caminho_auditoria_padrao() -> Path:
    env = os.getenv("AUDITORIA_ARQUIVO")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2] / "data" / "auditoria.jsonl"


def escrever_auditoria_jsonl(evento: dict[str, Any], caminho: Optional[Path] = None) -> None:
    alvo = Path(caminho) if caminho else caminho_auditoria_padrao()
    try:
        alvo.parent.mkdir(parents=True, exist_ok=True)
        with alvo.open("a", encoding="utf-8") as f:
            f.write(json.dumps(evento, ensure_ascii=False, default=str) + "\n")
    except OSError:
        pass  # auditoria nunca derruba a execução


def auditor_padrao() -> Optional[Callable[[dict[str, Any]], None]]:
    """Opt-in: AUDITORIA=1 grava data/auditoria.jsonl (uma linha por execução)."""
    if os.getenv("AUDITORIA", "0").strip().lower() in ("1", "true", "sim", "on"):
        return escrever_auditoria_jsonl
    return None


def montar_evento(nome: str, nivel: str, origem: str, args: Any, resultado: dict[str, Any]) -> dict[str, Any]:
    return {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "ferramenta": nome,
        "risco": nivel,
        "origem": origem,
        "args": redigir_args(args),
        "ok": bool(resultado.get("ok")),
        "texto": str(resultado.get("texto", ""))[:200],
    }
