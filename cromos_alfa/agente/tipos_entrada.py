from __future__ import annotations

import json
import re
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
    sem_acentos = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    # Mantem + e # porque fazem parte de nomes como C++ e C#.
    sem_pontuacao = re.sub(r"[^\w+#]+", " ", sem_acentos, flags=re.UNICODE)
    return re.sub(r"\s+", " ", sem_pontuacao).strip()


def _contem_frase(texto_normalizado: str, frase: str) -> bool:
    alvo = _norm(frase)
    if not alvo:
        return False
    return f" {alvo} " in f" {texto_normalizado} "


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
    return Path(__file__).resolve().parent.parent.parent / "data" / "tipos_entrada.json"


def carregar_tipos_entrada(caminho: Path) -> list[TipoEntrada]:
    try:
        if not caminho.is_file():
            return []
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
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


def classificar_entrada_heuristica(
    texto: str, tipos: list[TipoEntrada]
) -> TipoEntrada | None:
    """Classifica a mensagem original; a ordem da lista desempata por prioridade.

    Exemplos positivos têm peso alto; exemplos negativos vetam aquele tipo para
    evitar que uma dúvida técnica seja confundida com uma declaração de estado.
    """
    alvo = _norm(texto)
    if not alvo:
        return None
    eh_pergunta = (texto or "").strip().endswith("?")

    melhor: TipoEntrada | None = None
    melhor_score = 0
    for tipo in tipos:  # a lista já vem na prioridade definida no JSON
        negativos = [e for e in tipo.exemplos_negativos if _contem_frase(alvo, e)]
        if negativos:
            continue

        positivos = [e for e in tipo.exemplos_positivos if _contem_frase(alvo, e)]
        score = 100 + max((len(_norm(e)) for e in positivos), default=0) if positivos else 0

        for palavra in tipo.palavras_chave:
            frase = _norm(palavra)
            if frase and _contem_frase(alvo, frase):
                score += 12 if " " in frase else 4

        # Perguntas de recuperação têm precedência sobre uma palavra como
        # "estudando" que também possa aparecer numa declaração de estado.
        if tipo.chave == "consulta_memoria" and eh_pergunta:
            if any(q in alvo for q in ("o que ", "qual ", "quais ", "lembra", "tenho algo")) and any(
                termo in alvo for termo in ("estud", "lembra", "nota", "amanha", "combin", "salv")
            ):
                score += 30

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
    if not tipos:
        return ""
    linhas = [
        "TIPOS_DE_ENTRADA (resultado de classificacao; use como restricao de fluxo):"
    ]
    for tipo in tipos:
        alvo = tipo.nota_alvo or "-"
        linhas.append(f"- {tipo.chave} | notas:{tipo.politica_notas} | alvo:{alvo}")
    return "\n".join(linhas)
