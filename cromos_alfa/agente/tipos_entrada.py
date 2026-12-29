from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class TipoEntrada:
    chave: str
    descricao: str
    politica_notas: str
    nota_alvo: str | None
    estilo_registro: str
    palavras_chave: tuple[str, ...]
    exemplos_positivos: tuple[str, ...]
    exemplos_negativos: tuple[str, ...]
    ferramentas_sugeridas: tuple[str, ...]
    ativo: bool = True


def _norm(texto: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _str_tuple(valor: Any) -> tuple[str, ...]:
    if not isinstance(valor, (list, tuple)):
        return ()
    itens: list[str] = []
    for v in valor:
        if v is None or isinstance(v, (dict, list, tuple, set)):
            continue
        texto = str(v).strip()
        if texto:
            itens.append(texto)
    return tuple(itens)

def caminho_padrao_tipos() -> Path:
    #? data/tipos_entrada.json na raiz do projeto (dois niveis acima de
    #? cromos_alfa/agente/). Reutilizavel: nome do usuario NAO vai aqui.
    return Path(__file__).resolve().parent.parent.parent / "data" / "tipos_entrada.json"


def carregar_tipos_entrada(caminho: Path) -> list[TipoEntrada]:
    #? Fallback seguro: arquivo ausente/quebrado -> [] (fluxo segue sem tipos).
    try:
        if not caminho.is_file():
            return []
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:
        return []
    tipos_raw = dados.get("tipos") if isinstance(dados, dict) else {}
    if not isinstance(tipos_raw, dict):
        return []

    ordem = dados.get("prioridade_ordem") if isinstance(dados, dict) else []
    if not isinstance(ordem, list):
        ordem = []
    chaves_ordenadas = [c for c in ordem if c in tipos_raw] + [
        c for c in tipos_raw if c not in ordem
    ]

    resultado: list[TipoEntrada] = []
    for chave in chaves_ordenadas:
        item = tipos_raw.get(chave)
        if not isinstance(item, dict) or not item.get("ativo", True):
            continue
        nota_alvo = item.get("nota_alvo")
        resultado.append(
            TipoEntrada(
                chave=str(chave),
                descricao=str(item.get("descricao") or ""),
                politica_notas=str(item.get("politica_notas") or "nao_salvar"),
                nota_alvo=str(nota_alvo) if nota_alvo else None,
                estilo_registro=str(item.get("estilo_registro") or ""),
                palavras_chave=_str_tuple(item.get("palavras_chave")),
                exemplos_positivos=_str_tuple(item.get("exemplos_positivos")),
                exemplos_negativos=_str_tuple(item.get("exemplos_negativos")),
                ferramentas_sugeridas=_str_tuple(item.get("ferramentas_sugeridas")),
                ativo=True,
            )
        )
    return resultado


def carregar_tipos_padrao() -> list[TipoEntrada]:
    return carregar_tipos_entrada(caminho_padrao_tipos())


def classificar_entrada_heuristica(texto: str, tipos: list[TipoEntrada]) -> TipoEntrada | None:
    alvo = _norm(texto)
    if not alvo.strip():
        return None

    melhor: TipoEntrada | None = None
    melhor_score = 0
    for tipo in tipos:
        score = 0
        for kw in tipo.palavras_chave:
            k = _norm(kw)
            if k and k in alvo:
                score += 2 if " " in k else 1
        for neg in tipo.exemplos_negativos:
            n = _norm(neg)
            if n and n in alvo:
                score -= 3
        if score > melhor_score:
            melhor_score = score
            melhor = tipo
    return melhor


_POLITICA_TEXTO = {
    "anexar": "guardar acrescentando ao fim da nota {alvo}",
    "atualizar_ou_remover": "atualizar ou remover da nota {alvo}",
    "somente_leitura": "so consultar as notas, nao guardar nada",
    "criar_ou_editar_3a_pessoa": "guardar na nota {alvo}, escrito em terceira pessoa",
    "editar_secao": "guardar na nota {alvo}",
    "nao_salvar": "nao guardar nada, so executar ou responder",
}


def resumir_tipos_para_prompt(tipos: list[TipoEntrada]) -> str:
    #? Resumo compacto p/ o planejador, em portugues corrido: os rotulos internos
    #? (politica_notas) NAO aparecem, porque o 3B os copiava para as descricoes dos passos.
    if not tipos:
        return ""
    linhas = []
    for tipo in tipos:
        exemplo = tipo.exemplos_positivos[0] if tipo.exemplos_positivos else ""
        alvo = tipo.nota_alvo if tipo.nota_alvo and tipo.nota_alvo != "auto" else "adequada"
        modelo = _POLITICA_TEXTO.get(tipo.politica_notas, tipo.politica_notas)
        linhas.append(f'- "{exemplo}" -> {modelo.format(alvo=alvo)}')
    return "TIPOS_DE_ENTRADA:\n" + "\n".join(linhas)
