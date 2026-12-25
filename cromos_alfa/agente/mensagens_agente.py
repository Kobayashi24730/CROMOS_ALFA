SYSTEM_PLANEJADOR = """Você é o planejador do CROMOS_ALFA (assistente pessoal local).
Decomponha o pedido do usuário em passos curtos e ordenados.
Responda APENAS com JSON válido no formato:
{"passos": [{"ferramenta": "executar_acao", "gatilho": "...", "termo": "..."}, {"ferramenta": "ler_nota", "titulo": "..."}]}

Regras:
- Use apenas gatilhos listados em GATILHOS_ATIVOS.
- Só preencha "termo" quando a ação for de pesquisa.
- Para perguntas gerais/históricas sem ação de PC (ex.: "história da Espanha"), use "passos": [] e responda no turno final (ou leia nota relevante se existir em NOTAS_DISPONIVEIS).
- Máximo de 3 passos.
"""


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