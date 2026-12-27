from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Optional
from cromos_alfa.agente.ferramentas import FerramentaSpec, ResultadoFerramenta

MAX_CHARS_FATO = 500
MAX_CHARS_CHAVE = 60
MAX_FATOS_POR_TURNO = 5
IMPORTANCIA_PADRAO = 3

SalvarMemoriaCallback = Callable[[str, str, str, int], None]
GerarTextoCallback = Callable[[str, str], str]

def _normalizar_chave(valor: Any) -> str:
    texto = str(valor or "").strip().lower()
    texto = re.sub(r"[^\w-]+", "_", texto, flags=re.UNICODE).strip("_- ")
    return texto[:MAX_CHARS_CHAVE]

def _normalizar_importancia(valor: Any) -> int:
    try:
        nivel = int(valor)
    except (TypeError, ValueError):
        return IMPORTANCIA_PADRAO
    return max(1, min(5, nivel))

def _salvar_fato_json(chave: str, fato: str, importancia: int) -> None:
    #? Fallback sem banco: data/memoria.json no formato lido por
    #? memorias.buscar_memorias_json_fallback ({"memorias": [...]}).
    from cromos_alfa.nlp.config import CAMINHO_MEMORIA_JSON

    caminho: Path = CAMINHO_MEMORIA_JSON
    caminho.parent.mkdir(parents=True, exist_ok=True)
    itens: list[Any] = []
    if caminho.exists():
        try:
            bruto = json.loads(caminho.read_text(encoding="utf-8"))
            if isinstance(bruto, dict) and isinstance(bruto.get("memorias"), list):
                itens = bruto["memorias"]
            elif isinstance(bruto, list):
                itens = bruto
        except (OSError, json.JSONDecodeError):
            itens = []
    itens.append({"chave": chave, "conteudo": fato, "importancia": importancia})
    caminho.write_text(
        json.dumps({"memorias": itens}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

def salvar_memoria_direto(
    chave: Any,
    fato: Any,
    importancia: Any = IMPORTANCIA_PADRAO,
    *,
    salvar_no_banco: Optional[SalvarMemoriaCallback] = None,
) -> ResultadoFerramenta:
    chave_norm = _normalizar_chave(chave)
    fato_limpo = str(fato or "").strip()
    if not fato_limpo:
        return {"ok": False, "texto": "Fato vazio: nada para salvar na memoria."}
    if len(fato_limpo) > MAX_CHARS_FATO:
        fato_limpo = fato_limpo[:MAX_CHARS_FATO]
    nivel = _normalizar_importancia(importancia)
    if not chave_norm:
        chave_norm = _normalizar_chave(fato_limpo[:40]) or "fato"

    try:
        if salvar_no_banco is not None:
            salvar_no_banco("fato", chave_norm, fato_limpo, nivel)
        else:
             _salvar_fato_json(chave_norm, fato_limpo, nivel)
    except Exception as exc:
        return {"ok": False, "texto": f"Erro ao salvar memoria '{chave_norm}': {exc}"}

    return {
        "ok": True,
        "texto": f"Fato '{chave_norm}' salvo na memoria.",
        "dados": {"chave": chave_norm, "fato": fato_limpo, "importancia": nivel},
    }

def spec_salvar_memoria(
    salvar_no_banco: Optional[SalvarMemoriaCallback] = None,
) -> FerramentaSpec:
    def _handler(args: dict[str, Any], entrada_usuario: str = "") -> ResultadoFerramenta:
        _ = entrada_usuario
        return salvar_memoria_direto(
            args.get("chave") or args.get("titulo") or "",
            args.get("fato") or args.get("conteudo") or args.get("texto") or "",
            args.get("importancia", IMPORTANCIA_PADRAO),
            salvar_no_banco=salvar_no_banco,
        )

    return FerramentaSpec(
        nome="salvar_memoria",
        descricao=(
            "Salva um fato duravel sobre o usuario/projeto na memoria de longo prazo "
            "(preferencias, decisoes, rotinas). Use quando o usuario afirmar algo "
            "que deve ser lembrado em conversas futuras."
        ),
        parametros={
            "type": "object",
            "properties": {
                "chave": {"type": "string", "description": "Identificador curto, ex.: prefere_tema_escuro"},
                "fato": {"type": "string", "description": "Texto curto e objetivo do fato"},
                "importancia": {"type": "integer", "description": "1 a 5 (padrao 3)"},
            },
            "required": ["fato"],
        },
        handler=_handler,
    )

def _extrair_fatos_json(texto: str) -> list[dict[str, Any]]:
    bruto = (texto or "").strip()
    if not bruto:
        return []
    bruto = re.sub(r"^```(?:json)?\s*|\s*```$", "", bruto, flags=re.IGNORECASE | re.DOTALL).strip()
    match = re.search(r"\{.*\}", bruto, flags=re.DOTALL)
    if not match:
        return []

    try:
        dados = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    if not isinstance(dados, dict):
        return []
    fatos = dados.get("fatos")
    if not isinstance(fatos, list):
        return []
    return [f for f in fatos if isinstance(f, dict)]

def extrair_e_salvar_fatos(
    entrada_usuario: str,
    resposta_ia: str,
    fatos_conhecidos: list[str],
    gerar_texto: GerarTextoCallback,
    salvar_no_banco: Optional[SalvarMemoriaCallback] = None,
) -> list[dict[str, Any]]:
    #? Extrai fatos novos do turno e salva sozinho (banco ou JSON fallback).
    #? Falha aqui nunca derruba a resposta: retorna [] em qualquer erro.
    try:
        from cromos_alfa.agente.mensagens_agente import (SYSTEM_EXTRATOR_FATOS, montar_prompt_extracao_fatos )
        prompt = montar_prompt_extracao_fatos(entrada_usuario, resposta_ia, list(fatos_conhecidos or []))
        bruto = gerar_texto(SYSTEM_EXTRATOR_FATOS, prompt)
        salvos: list[dict[str, Any]] = []
        conhecidos = {str(f).strip().lower() for f in (fatos_conhecidos or []) if f}
        visto_neste_turno: set[str] = set()
        for item in _extrair_fatos_json(bruto)[:MAX_FATOS_POR_TURNO]:
            fato = str(item.get("fato") or item.get("conteudo") or "").strip() 
            if not fato or fato.lower() in conhecidos or fato.lower() in visto_neste_turno:
                continue
            visto_neste_turno.add(fato.lower())
            res = salvar_memoria_direto(
                item.get("chave") or "",
                fato,
                item.get("importancia", IMPORTANCIA_PADRAO),
                salvar_no_banco=salvar_no_banco,
            )
            if res.get("ok"):
                salvos.append(res.get("dados", {}))
        return salvos
    except Exception:
        return []
