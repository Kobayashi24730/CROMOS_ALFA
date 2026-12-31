"""Recuperação de falhas: o que fazer quando uma ferramenta devolve erro.

Regras determinísticas e seguras, baseadas em `resultado["dados"]["codigo"]` (as ferramentas
dizem POR QUE falharam). O laço aplica a recomendação no máximo uma vez por passo:

  tratar_como_ok  a falha na verdade é um estado aceitável (ex.: o projeto já existia)
  retentar        corrige os argumentos e roda de novo (nome inválido, porta ocupada, nome parecido)
  perguntar       não dá para decidir sozinho: devolve uma pergunta clara ao usuário

Nada aqui chama o LLM nem executa ferramenta; só decide.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Any, Optional

PREFIXO_PERGUNTA = "Preciso saber:"
#? Só ferramentas que não gravam podem "adivinhar" o projeto pelo nome parecido.
_SEGURAS_PARA_NOME_PARECIDO = {"abrir_no_vscode", "servidor_local", "servidor_parar", "arquivo_ler", "projeto_listar"}


def slug_projeto(texto: str) -> str:
    base = unicodedata.normalize("NFD", str(texto or ""))
    base = "".join(c for c in base if unicodedata.category(c) != "Mn")
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip("-._")
    base = re.sub(r"-{2,}", "-", base)
    return base[:60].strip("-._")


def recuperar_falha(ferramenta: str, args: dict[str, Any], resultado: dict[str, Any]) -> Optional[dict[str, Any]]:
    if resultado.get("ok"):
        return None
    dados = resultado.get("dados") or {}
    codigo = str(dados.get("codigo") or "")
    texto = str(resultado.get("texto") or "")

    if codigo == "ja_existe" and ferramenta == "projeto_criar":
        nome = dados.get("projeto") or args.get("nome")
        return {"tipo": "tratar_como_ok", "texto": f"O projeto '{nome}' já existia; vou usar ele."}

    if codigo == "nome_invalido" and ferramenta == "projeto_criar":
        novo = slug_projeto(args.get("nome"))
        if novo and novo != str(args.get("nome")):
            return {"tipo": "retentar", "args": {"nome": novo},
                    "motivo": f"o nome '{args.get('nome')}' não era válido; usei '{novo}'"}
        return {"tipo": "perguntar",
                "texto": f"{PREFIXO_PERGUNTA} qual nome o projeto deve ter? (use letras, números, - ou _)"}

    if codigo == "projeto_inexistente":
        existentes = [str(x) for x in (dados.get("existentes") or [])]
        pedido = str(args.get("projeto") or "")
        if ferramenta in _SEGURAS_PARA_NOME_PARECIDO and pedido:
            parecidos = difflib.get_close_matches(pedido.lower(), [e.lower() for e in existentes], n=2, cutoff=0.75)
            if len(parecidos) == 1:
                real = next(e for e in existentes if e.lower() == parecidos[0])
                return {"tipo": "retentar", "args": {"projeto": real},
                        "motivo": f"o projeto '{pedido}' não existe; usei o parecido '{real}'"}
        lista = ", ".join(existentes) if existentes else "nenhum ainda"
        return {"tipo": "perguntar",
                "texto": f"{PREFIXO_PERGUNTA} não achei o projeto '{pedido}'. Projetos existentes: {lista}. "
                         f"Qual deles, ou quer que eu crie um novo?"}

    if codigo == "porta_ocupada" and ferramenta == "servidor_local":
        return {"tipo": "retentar", "args": {"porta": None},
                "motivo": f"a porta {args.get('porta')} estava ocupada; escolhi outra livre"}

    if codigo == "servidor_ja_ativo":
        return {"tipo": "tratar_como_ok", "texto": texto}

    return None
