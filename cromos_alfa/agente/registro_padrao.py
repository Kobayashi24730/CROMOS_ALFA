from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Callable, Optional

from cromos_alfa.agente.ferramentas import (
    FerramentaSpec,
    GatilhoRegra,
    RegistroFerramentas,
    ResultadoFerramenta,
    normalizar_resultado,
)
from cromos_alfa.agente.notas import specs_notas
from cromos_alfa.agente.memorias_agente import spec_salvar_memoria

ExecutarAcaoTipadaCallback = Callable[[str, dict[str, Any], str], Any]

_AUSENTE = object()


def _normalizar_gatilho(nome: Any) -> str:
    return str(nome or "").strip().upper()

def _ler_campo(meta: Any, chave: str, padrao: Any = _AUSENTE) -> Any:
    if meta is None:
        return padrao

    if isinstance(meta, Mapping):
        if chave in meta:
            return meta[chave]
        
        return padrao

    valor = getattr(meta, chave, _AUSENTE)
    if valor is not _AUSENTE:
        return valor

    return padrao

def _descricao_gatilho(meta: Any) -> str:
    #? Palavras-chave do banco (acoes.palavras_chave) para a busca de candidatas.
    palavras = _ler_campo(meta, "palavras_chave", None) or []
    if isinstance(palavras, str):
        palavras = [palavras]
    return ", ".join(str(p) for p in list(palavras)[:10])

def _extrair_flag_bool(meta: Any, *chaves: str, padrao: bool = False) -> bool:
    for chave in chaves:
        valor = _ler_campo(meta, chave, _AUSENTE)
        if valor is not _AUSENTE and valor is not None:
            return bool(valor)
    return padrao

def _criar_handler_executar_acao(
    executar_acao_tipada: ExecutarAcaoTipadaCallback,
) -> Callable[[dict[str, Any], str], ResultadoFerramenta]:
    def _handler(args: dict[str, Any], entrada_usuario: str) -> ResultadoFerramenta:
        gatilho = _normalizar_gatilho(args.get("gatilho") or args.get("acao"))
        if not gatilho:
            return {"ok": False, "texto": "Gatilho da ação não informado."}

        args_acao = {
            k: v
            for k, v in args.items()
            if k not in ("gatilho", "acao") and not str(k).startswith("_")
        }

        try:
            bruto = executar_acao_tipada(gatilho, args_acao, entrada_usuario)
        except Exception as exc:
            return {"ok": False, "texto": f"Erro ao executar '{gatilho}': {exc}"}
        return normalizar_resultado(bruto)

    return _handler

def montar_registro(
    acoes_mapa: Mapping[str, Mapping[str, Any]],
    *,
    executar_acao_tipada: ExecutarAcaoTipadaCallback,
    incluir_editar_nota: bool = True,
    salvar_memoria_banco: Optional[Callable[[str, str, str, int], None]] = None,
    linhas_config_banco: Optional[list[dict[str, Any]]] = None,
    pacotes: Optional[list[str]] = None,
    config_pacotes: Optional[dict[str, Any]] = None,
) -> RegistroFerramentas:
    #? Monta o RegistroFerramentas padrão do CROMOS_ALFA a partir do mapa de ações.
    registro = RegistroFerramentas()

    spec_executar_acao = FerramentaSpec(
        nome="executar_acao",
        descricao="Executa uma ação local cadastrada no CROMOS_ALFA a partir de um gatilho.",
        parametros={
            "type": "object",
            "properties": {
                "gatilho": {"type": "string", "description": "Nome do gatilho em MAIÚSCULAS"},
                "termo": {"type": "string", "description": "Termo opcional para busca/ação"},
            },
            "required": ["gatilho"],
        },
        handler=_criar_handler_executar_acao(executar_acao_tipada),
    )

    spec_ler_nota, spec_salvar_nota, spec_editar_nota = specs_notas()
    registro.registrar(spec_executar_acao)
    registro.registrar(spec_ler_nota)
    registro.registrar(spec_salvar_nota)
    registro.registrar(spec_salvar_memoria(salvar_memoria_banco))
    if incluir_editar_nota:
        registro.registrar(spec_editar_nota)

    for chave_raw, meta in (acoes_mapa or {}).items():
        if meta is None:
            continue

        gatilho = _normalizar_gatilho(_ler_campo(meta, "gatilho", "") or chave_raw)
        if not gatilho:
            continue

        permitido_user = _extrair_flag_bool(
            meta,
            "permitido_user",
            "permitido_usuario",
            padrao=False,
        )
        if not permitido_user:
            continue

        requer_confirmacao = _extrair_flag_bool(
            meta,
            "requer_confirmacao",
            padrao=False,
        )

        ativo = _extrair_flag_bool(
            meta,
            "ativo",
            padrao=True,
        )

        registro.registrar_gatilho(
            GatilhoRegra(
                gatilho=gatilho,
                ferramenta="executar_acao",
                argumentos_padrao={"gatilho": gatilho},
                requer_confirmacao=requer_confirmacao,
                ativo=ativo,
                descricao=_descricao_gatilho(meta),
                aceita_termo="{termo}" in str(_ler_campo(meta, "alvo", "") or "").lower(),
            )
        )

    #? Riscos das ferramentas embutidas (ver risco.py). executar_acao continua com a
    #? confirmação definida no banco, como antes; só ganha o bloqueio para origem remota.
    registro.elevar_risco("executar_acao", "executa")
    for nome_nota in ("salvar_nota", "editar_nota", "salvar_memoria"):
        registro.elevar_risco(nome_nota, "escrita_sandbox")

    #? Pacotes opcionais (PACOTES=projetos,...): agente/pacotes/<nome>.py com specs().
    from cromos_alfa.agente.pacotes import carregar_pacotes
    carregar_pacotes(registro, pacotes, **(config_pacotes or {}))

    if linhas_config_banco:
        registro.aplicar_config_banco(linhas_config_banco)

    from cromos_alfa.agente.risco import auditor_padrao
    registro.auditor = auditor_padrao()

    return registro
