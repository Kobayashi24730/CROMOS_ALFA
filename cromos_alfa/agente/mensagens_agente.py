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

SYSTEM_PLANEJADOR = """
Você é o planejador do CROMOS_ALFA (assistente pessoal local).
Decomponha o pedido do usuário em passos curtos e ordenados.
Responda APENAS com JSON válido no formato:
{"passos": [{"ferramenta": "executar_acao", "gatilho": "...", "termo": "..."}, {"ferramenta": "ler_nota", "titulo": "..."}]}

Regras:
    - Use apenas gatilhos listados em GATILHOS_ATIVOS.
    - Só preencha "termo" quando a ação for de pesquisa.
    - Para perguntas gerais/históricas sem ação de PC (ex.: "história da Espanha"), use "passos": [] e responda no turno final (ou leia nota relevante se existir em NOTAS_DISPONIVEIS).
    - Máximo de 3 passos.

REGRAS DE SELEÇÃO DE FERRAMENTAS:
    1. Utilize exclusivamente gatilhos existentes em GATILHOS_ATIVOS.
    2. Copie o nome do gatilho exatamente como apresentado.
    3. Nunca invente nomes de ferramentas ou gatilhos.
    4. Nunca altere o nome de um gatilho.
    5. Se nenhuma ferramenta for compatível, retorne passos vazios.
    6. Separe o termo da pesquisa do nome da plataforma.
    7. Preserve acentos, caracteres especiais e números.

- Para um pedido que solicita uma única pesquisa,
  gere exatamente um passo.

- Nunca gere uma segunda pesquisa para o mesmo pedido.

- O campo "gatilho" deve ser copiado exatamente
  de GATILHOS_ATIVOS.

- Não interprete números, hashtags ou partes do
  termo pesquisado como novos gatilhos.

- Não invente ações complementares.
"""

def _normalizar_chave(valor: Any) -> str:
    texto = str(valor or "").strip().lower()
    texto = re.sub("[^\w-]+", "_", texto, flags=re.UNICODE).strip("_- ")
    return texto[:MAX_CHARS_CHAVE]

def montar_prompt_planejamento(
    entrada_usuario: str,
    gatilhos_ativos: list[str],
    titulos_notas: list[str],
) -> str:
    gatilhos_txt = ", ".join(gatilhos_ativos) if gatilhos_ativos else "(nenhum)"
    notas_txt = ", ".join(titulos_notas) if titulos_notas else "(nenhuma)"
    return (
        f"GATILHOS_ATIVOS: {gatilhos_txt}\n"
        f"NOTAS_DISPONIVEIS: {notas_txt}\n"
        f"PEDIDO: {entrada_usuario}"
    )