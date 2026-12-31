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


def _tipo_por_chave(tipos: list[TipoEntrada], chave: str) -> TipoEntrada | None:
    return next((tipo for tipo in tipos if tipo.chave == chave and tipo.ativo), None)


def classificar_entrada_heuristica(
    texto: str, tipos: list[TipoEntrada]
) -> TipoEntrada | None:
    """Classifica a intenção sem confundir pedidos de lembrete com consultas.

    A prioridade do JSON desempata pontuações; frases positivas reforçam a classe
    e exemplos negativos vetam falsos positivos. Intenções inequívocas de edição,
    criação de lembrete e consulta são resolvidas antes da pontuação genérica.
    """
    alvo = _norm(texto)
    if not alvo:
        return None

    # Gestão explícita da nota de lembretes é uma correção, não a criação de
    # um lembrete novo. Ex.: "apague os lembretes", "edite o lembrete".
    menciona_lembrete = any(x in alvo for x in ("lembrete", "lembretes")) or "[]" in (texto or "")
    verbo_gestao = re.search(
        r"\b(?:apague|apagar|delete|deletar|limpe|limpar|edite|editar|ajuste|ajustar|"
        r"altere|alterar|troque|trocar|substitua|substituir|remova|remover|tire|tirar)\b",
        alvo,
    )
    if menciona_lembrete and verbo_gestao:
        tipo = _tipo_por_chave(tipos, "correcao_estado")
        if tipo:
            return tipo

    eh_pergunta = (texto or "").strip().endswith("?")
    # Consulta exige uma construção interrogativa/recuperativa real. A palavra
    # isolada "lembrar" não transforma "me lembrar de lavar" em consulta.
    consulta_explicita = any(
        frase in alvo for frase in (
            "o que eu to", "o que eu estou", "o que estou", "o que eu tenho",
            "quais sao meus lembretes", "o que tem nos lembretes",
            "tenho algo pra", "tenho algo para", "lembra o que eu",
            "lembra o que combinamos", "me lembra o que", "minhas notas", "o que foi salvo",
        )
    ) or bool(re.search(
        r"\b(?:leia|ler|consulte|consultar|abra|abrir|mostre|mostrar)\s+"
        r"(?:(?:essa|esta|a|minha)\s+)?nota\b",
        alvo,
    ))
    consulta_de_contexto = eh_pergunta and (
        ("lembrete" in alvo and any(x in alvo for x in ("no lembrete", "nos lembretes", "esse lembrete")))
        or ("nota" in alvo and any(x in alvo for x in ("minha", "minhas", "o que tem")))
    )
    if consulta_explicita or consulta_de_contexto:
        tipo = _tipo_por_chave(tipos, "consulta_memoria")
        if tipo:
            return tipo

    # Pedidos diretos como "você consegue me lembrar de X amanhã?" continuam
    # sendo criação de lembrete mesmo quando a frase termina com interrogação.
    pedido_lembrete = re.search(
        r"\b(?:me lembre|me lembra|me lembrar|lembre-me|lembra-me|"
        r"consegue me lembrar|pode me lembrar|poderia me lembrar|lembrar de|"
        r"nao esquecer de|nao posso esquecer de)\b",
        alvo,
    ) or (re.search(r"\btenho que\b", alvo) and re.search(r"\b(amanha|hoje|\d{1,2}/\d{1,2})\b", alvo))
    if pedido_lembrete:
        tipo = _tipo_por_chave(tipos, "lembrete_tarefa")
        if tipo:
            return tipo

    melhor: TipoEntrada | None = None
    melhor_score = 0
    for tipo in tipos:  # a lista já vem na prioridade definida no JSON
        if any(_contem_frase(alvo, e) for e in tipo.exemplos_negativos):
            continue
        positivos = [e for e in tipo.exemplos_positivos if _contem_frase(alvo, e)]
        score = 100 + max((len(_norm(e)) for e in positivos), default=0) if positivos else 0
        for palavra in tipo.palavras_chave:
            frase = _norm(palavra)
            if frase and _contem_frase(alvo, frase):
                score += 12 if " " in frase else 4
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
