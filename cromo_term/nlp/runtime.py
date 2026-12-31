import time
from typing import Any, Optional
from cromo_term.infrastructure.cpp_bridge import CromoTermRuntime
from cromo_term.nlp import estado
from cromo_term.nlp.config import BASE_DIR, COOLDOWN_RUNTIME_SEG, console
import os
import sys

if sys.platform == "win32":
    for pasta in (
        os.getenv("CROMO_TERM_UCRT_BIN"),
        r"C:\msys64\ucrt64\bin",
    ):
        if pasta and os.path.isdir(pasta):
            try:
                os.add_dll_directory(pasta)
            except (OSError, AttributeError):
                pass

def resetar_runtime(limpar_cooldown: bool = True) -> None:
    estado.runtime_instancia = None
    estado.sessao_atual = None
    estado.tentativa_runtime_feita = False
    if limpar_cooldown:
        estado.runtime_falhou_em = None


def obter_runtime(forcar_tentativa: bool = False) -> Optional[CromoTermRuntime]:
    if estado.runtime_instancia is not None:
        return estado.runtime_instancia

    agora = time.monotonic()
    if (
        not forcar_tentativa
        and estado.tentativa_runtime_feita
        and estado.runtime_falhou_em is not None
        and (agora - estado.runtime_falhou_em) < COOLDOWN_RUNTIME_SEG
    ):
        return None

    estado.tentativa_runtime_feita = True

    try:
        rt = CromoTermRuntime(raiz_projeto=BASE_DIR)
        estado.runtime_instancia = rt
        estado.sessao_atual = rt.iniciar_sessao("Sessao CROMOS")
        estado.runtime_falhou_em = None
        return rt
    except Exception as e:
        estado.runtime_falhou_em = agora
        console.print(
            f"[yellow]⚠️ Runtime C++ indisponível, usando fallback local "
            f"(nova tentativa em {int(COOLDOWN_RUNTIME_SEG)}s): {e}[/yellow]"
        )
        estado.runtime_instancia = None
        return None


def obter_sessao_id(rt: Optional[Any] = None) -> Optional[str]:
    runtime = rt if rt is not None else obter_runtime()
    return estado.sessao_atual if runtime is not None else None


def obter_ultimo_evento_id() -> Optional[int]:
    return estado.ultimo_evento_id


def mapa_acoes_db(rt: Optional[CromoTermRuntime]) -> dict[str, Any]:
    mapa: dict[str, Any] = {}
    if rt is None:
        return mapa
    try:
        listar = getattr(rt.acoes, "listar_ativas", None)
        if not callable(listar):
            return mapa
        for acao in listar():
            gatilho = getattr(acao, "gatilho", "").strip().upper()
            if gatilho and gatilho not in mapa:
                mapa[gatilho] = acao
    except Exception as e:
        console.print(f"[yellow]⚠️ Falha ao listar ações no banco: {e}[/yellow]")
    return mapa