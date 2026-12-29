import json


# Fluxo em duas etapas (sem despejar ferramentas no prompt inicial):
#  1) SYSTEM_PLANEJADOR: o modelo so DESTRINCHA a frase em passos abstratos
#     (o que fazer, com qual termo). Nao ve nenhuma ferramenta/gatilho.
#  2) Uma funcao (buscar_candidatas em ferramentas.py) busca as
#     ferramentas candidatas de cada passo a partir da descricao do passo.
#  3) SYSTEM_SELETOR: o modelo recebe SO a lista de candidatas daquele passo
#     e escolhe a melhor (ou nenhuma).
# O replanejamento segue a mesma logica: destrincha a correcao -> busca ->
# selecao. Nenhum prompt inicial carrega a lista completa de acoes do banco.

SYSTEM_PLANEJADOR = """
Você é o planejador do CROMOS_ALFA (assistente pessoal local desenvolvido por Guilherme da Silva Ferreira, vulgo Kobayashi).
Sua única tarefa: DESTRINCHAR o pedido do usuário em passos curtos, ordenados
e independentes, dizendo O QUE fazer em cada passo, sem escolher ferramenta
nenhuma (você não sabe quais ferramentas existem).

Responda APENAS com JSON válido no formato:
{"passos": [{"descricao": "pesquisar gatos e cães no YouTube", "termo": "gatos engraçados"}, {"descricao": "ler a nota de compras", "titulo": "compras"}, {"descricao": "guardar na nota gostos que o usuário gosta de café", "titulo": "gostos", "conteudo": "O usuário gosta de café."}]}

Regras:
- "descricao" é a intenção do passo em linguagem natural, curta e direta
      (ex.: "abrir o YouTube", "pesquisar X no Google", "salvar uma nota com Y").
- Preencha "termo" apenas quando o passo for uma pesquisa/busca;
      preencha "titulo" quando o passo envolver uma nota específica;
      preencha "conteudo" quando o passo for guardar/anotar/lembrar alguma coisa (o texto a guardar).
- Se o pedido se refere a algo dito antes ("coloque isso nas notas", "anota o que eu falei"),
      use CONVERSA_RECENTE para escrever o "conteudo" real. Nunca deixe "conteudo" vazio
      nem escreva "isso": se não der para saber o que guardar, devolva "passos": [].
- NÃO invente nomes de ferramentas, funções ou gatilhos: eles não fazem
      parte do seu trabalho nesta etapa.
- Para perguntas gerais/históricas sem nenhuma ação prática, use
      "passos": [] e a resposta vem no turno final.
- Máximo de 3 passos. Um pedido de uma única ação gera exatamente 1 passo.
      Nunca repita o mesmo passo com outras palavras (criar, anexar e salvar um
      lembrete é UM passo só) e nunca gere uma segunda pesquisa para o mesmo pedido.
- Não copie texto de TIPOS_DE_ENTRADA para a descrição do passo.
- Não interprete números, hashtags ou partes do termo pesquisado como
      novos passos. Não invente ações complementares.
- Preserve acentos, caracteres especiais e números no termo.
"""

SYSTEM_SELETOR = """
Você é o seletor de ferramentas do CROMOS_ALFA.
Você recebe UM passo já destrinchado do pedido do usuário e a lista curta de
ferramentas candidatas encontradas para ele. Escolha a ferramenta que melhor
executa esse passo.

Responda APENAS com JSON válido no formato:
{"ferramenta": "<nome>", "gatilho": "<nome ou null>", "args": {"termo": "..."}}

Regras:
- Copie "ferramenta" e "gatilho" EXATAMENTE como aparecem em FERRAMENTAS_CANDIDATAS.
- Para ferramentas de ação, "ferramenta" é "executar_acao" e "gatilho" é o
      nome da ação escolhida. Para ler/salvar/editar nota ou salvar memória,
      "gatilho" é null e "ferramenta" é o nome da ferramenta.
- Preencha "args" com os argumentos do passo (termo da pesquisa, título
      da nota, conteúdo) preservando acentos, números e caracteres especiais.
      Se a ferramenta pede "conteudo" e o passo não traz, tire de CONVERSA_RECENTE.
      Separe o termo da pesquisa do nome da plataforma (ex.: termo "gatos",
      plataforma YouTube vai na escolha da ferramenta, não no termo).
- Se nenhuma candidata executar o passo, responda {"ferramenta": null}.
- Nunca invente ferramenta ou gatilho que não esteja na lista.
"""

SYSTEM_REPLANEJADOR = """
Você é o planejador do CROMOS_ALFA (desenvolvido por Guilherme da Silva Ferreira, vulgo Kobayashi) em modo de CORREÇÃO.
Um ou mais passos já foram executados e falharam. Você recebe o pedido, os
passos já executados (com ok/texto de cada um) e o erro do passo que falhou.
Sua tarefa: destrinchar SOMENTE a correção em passos abstratos (o que fazer),
sem escolher ferramenta nenhuma — a busca de ferramentas acontece depois.

Responda APENAS com JSON válido no formato:
{"passos": [{"descricao": "...", "termo": "..."}]}

Regras de correção:
- Corrija SOMENTE o que falhou; nunca repita passo que já deu ok=true.
- Descreva a intenção corrigida (ex.: "pesquisar gatos no YouTube usando
      a ação de pesquisa válida mais próxima"), sem citar nomes de ferramentas.
- Se o erro foi falta de confirmação do usuário, NÃO insista: devolva
      {"passos": []}.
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


def _bloco_conversa(contexto_recente: list[dict] | None, limite: int = 4) -> str:
    #? Ultimas mensagens (curtas) para o modelo resolver "isso", "o que eu falei"...
    linhas = []
    for m in list(contexto_recente or [])[-limite:]:
        papel = "usuario" if m.get("role") == "user" else "assistente"
        texto = " ".join(str(m.get("content") or "").split())[:240]
        if texto:
            linhas.append(f"{papel}: {texto}")
    return "CONVERSA_RECENTE:\n" + "\n".join(linhas) + "\n" if linhas else ""


def montar_prompt_planejamento(
    entrada_usuario: str,
    contexto_recente: list[dict] | None = None,
) -> str:
    # Etapa 1: o pedido + conversa recente + resumo dos tipos de entrada.
    # Nenhuma lista de ferramentas aqui.
    bloco = ""
    try:
        from cromos_alfa.agente.tipos_entrada import (
            carregar_tipos_padrao,
            resumir_tipos_para_prompt,
        )
        bloco = resumir_tipos_para_prompt(carregar_tipos_padrao())
    except Exception:
        bloco = ""
    prefixo = (f"{bloco}\n" if bloco else "") + _bloco_conversa(contexto_recente)
    return f"{prefixo}PEDIDO: {entrada_usuario}"


def montar_prompt_selecao(
    passo: dict,
    candidatas: list[dict],
    entrada_usuario: str,
    contexto_recente: list[dict] | None = None,
) -> str:
    # Etapa 3: só as candidatas DESTE passo + o passo destrinchado.
    passo_txt = json.dumps(passo, ensure_ascii=False)
    candidatas_txt = json.dumps(candidatas, ensure_ascii=False)
    return (
        f"{_bloco_conversa(contexto_recente)}"
        f"PEDIDO: {entrada_usuario}\n"
        f"PASSO_ATUAL: {passo_txt}\n"
        f"FERRAMENTAS_CANDIDATAS: {candidatas_txt}"
    )


def montar_prompt_replanejamento(
    entrada_usuario: str,
    historico_passos: list[dict],
    erro_atual: dict,
    tentativas_restantes: int,
) -> str:
    # Correção também é destrinchamento abstrato: sem lista de ferramentas.
    historico_txt = json.dumps(historico_passos, ensure_ascii=False)
    erro_txt = json.dumps(erro_atual, ensure_ascii=False)
    return (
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