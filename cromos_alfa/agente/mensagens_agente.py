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

SYSTEM_REPLANEJADOR = """
    Você é o planejador do CROMOS_ALFA em modo de CORREÇÃO.
    Um ou mais passos já foram executados e falharam. Você recebe o pedido, os
    passos já executados (com ok/texto de cada um) e o erro do passo que falhou.
    Responda APENAS com JSON válido no formato:
    {"passos": [{"ferramenta": "executar_acao", "gatilho": "...", "termo": "..."}]}

    Regras de correção:
        - Corrija SOMENTE o que falhou; nunca repita passo que já deu ok=true.
        - Use apenas gatilhos de GATILHOS_ATIVOS e ferramentas conhecidas
        (executar_acao, ler_nota, salvar_nota, editar_nota, salvar_memoria).
        - Se o erro foi "Gatilho não autorizado ou inexistente", escolha o gatilho
        válido mais próximo da lista em vez de repetir o nome inventado.
        - Se o erro foi falta de confirmação, NÃO insista: devolva {"passos": []}.
        - Se não houver correção possível, devolva {"passos": []} (o turno final
        explica a falha ao usuário).
        - Máximo de 2 passos de correção.
"""

SYSTEM_EXTRATOR_FATOS = """
    Você extrai fatos duráveis da conversa para a memória de longo prazo do CROMOS_ALFA.
    Responda APENAS com JSON válido no formato:
    {"fatos": [{"chave": "curta_sem_espacos", "fato": "texto curto e objetivo", "importancia": 3}]}

    Extraia SOMENTE fatos estáveis sobre o usuário/projeto que valem para turnos futuros:
    preferências, nomes, projetos em andamento, decisões, restrições, rotinas.
    Nunca extraia: pedidos pontuais, perguntas, comandos executados, resultados de
    busca, dados sensíveis (senhas, tokens, documentos) nem o que já está em FATOS_CONHECIDOS.
    importancia: 1 (menor) a 5 (maior); use 3 como padrão.
    Se não houver fato novo, responda {"fatos": []}.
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

def montar_prompt_replanejamento(
    entrada_usuario: str,
    gatilhos_ativos: list[str],
    titulos_notas: list[str],
    historico_passos: list[dict],
    erro_atual: dict,
    tentativas_restantes: int,
) -> str:
    import json as _json

    gatilhos_txt = ", ".join(gatilhos_ativos) if gatilhos_ativos else "(nenhum)"
    notas_txt = ", ".join(titulos_notas) if titulos_notas else "(nenhuma)"
    historico_txt = _json.dumps(historico_passos, ensure_ascii=False)
    erro_txt = _json.dumps(erro_atual, ensure_ascii=False)
    return (
        f"GATILHOS_ATIVOS: {gatilhos_txt}\n"
        f"NOTAS_DISPONIVEIS: {notas_txt}\n"
        f"PEDIDO: {entrada_usuario}\n"
        f"PASSOS_EXECUTADOS: {historico_txt}\n"
        f"ERRO_ATUAL: {erro_txt}\n"
        f"TENTATIVAS_DE_CORRECAO_RESTANTES: {tentativas_restantes}"
    )

def montar_prompt_extracao_fatos(
    entrada_usuario: str,
    resposta_ia: str,
    fatos_conhecidos: list[str],
) -> str:
    conhecidos = "\n".join(f"- {f}" for f in fatos_conhecidos if f) or "(nenhum)"
    return (
        f"FATOS_CONHECIDOS:\n{conhecidos}\n"
        f"USUARIO: {entrada_usuario}\n"
        f"ASSISTENTE: {resposta_ia}"
    )