"""Canais de interação: onde o CROMOS pergunta (confirmações) e avisa.

O terminal é só um canal. Notificação do Windows, Telegram e X implementam a mesma
interface e passam a poder pedir "posso executar?" sem depender de input().
Canais remotos (remoto=True) nunca confirmam execução por conta própria: a política
de origem em risco.py já impede que mensagens remotas disparem 'executa'/'externo'.
"""
from __future__ import annotations

import threading
from typing import Any, Callable, Optional, Protocol, runtime_checkable


@runtime_checkable
class Canal(Protocol):
    nome: str
    remoto: bool

    def perguntar(self, pergunta: str) -> bool: ...
    def avisar(self, texto: str) -> None: ...


class CanalTerminal:
    nome = "terminal"
    remoto = False

    def perguntar(self, pergunta: str) -> bool:
        from cromos_alfa.nlp.config import console

        console.print(f"[yellow]⚠️ {pergunta}[/yellow]")
        try:
            resp = input("Confirmar [s/N]? ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            console.print("[yellow]Cancelado.[/yellow]")
            return False
        if resp not in ("s", "sim"):
            console.print("[yellow]Cancelado.[/yellow]")
            return False
        return True

    def avisar(self, texto: str) -> None:
        from cromos_alfa.nlp.config import console

        console.print(texto)


class CanalNegarTudo:
    """Falha fechado: usado em sessões sem ninguém para confirmar (testes, remoto, headless)."""

    nome = "negar_tudo"
    remoto = True

    def __init__(self) -> None:
        self.avisos: list[str] = []

    def perguntar(self, pergunta: str) -> bool:
        return False

    def avisar(self, texto: str) -> None:
        self.avisos.append(texto)


_lock = threading.Lock()
_canal_atual: Canal = CanalTerminal()


def obter_canal() -> Canal:
    return _canal_atual


def definir_canal(canal: Canal) -> Canal:
    """Troca o canal ativo e devolve o anterior (para restaurar)."""
    global _canal_atual
    if not (callable(getattr(canal, "perguntar", None)) and callable(getattr(canal, "avisar", None))):
        raise TypeError("Canal precisa implementar perguntar() e avisar().")
    with _lock:
        anterior, _canal_atual = _canal_atual, canal
    return anterior


def confirmador_do_canal(canal: Optional[Canal] = None) -> Callable[[str, dict[str, Any], bool], bool]:
    """Adapta um Canal ao ConfirmadorCallback do RegistroFerramentas."""

    def _confirmar(nome: str, args: dict[str, Any], _exige: bool) -> bool:
        from cromos_alfa.agente.risco import redigir_args

        c = canal or obter_canal()
        return bool(c.perguntar(f"Confirmar '{nome}' com {redigir_args(args)}"))

    return _confirmar
