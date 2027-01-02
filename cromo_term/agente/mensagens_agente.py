import json


# Fluxo de planejamento e execucao (sem despejar ferramentas no prompt inicial):
#  1) SYSTEM_PLANEJADOR recebe a MENSAGEM INTEIRA e identifica objetivos,
#     intenções, necessidade de resposta, dependências e operações abstratas.
#     Não recebe nomes de ferramentas nem gatilhos.
#  2) O Intent Engine valida os tipos e as permissões localmente e transforma
#     intenções conhecidas em operações permitidas.
#  3) Para cada operação, buscar_candidatas encontra ferramentas compatíveis.
#  4) SYSTEM_SELETOR recebe apenas as candidatas daquela operação e escolhe
#     uma delas (ou nenhuma). O laço executa o plano respeitando dependências.
# O segmentador/classificador por regras é apenas fallback se o plano global
# estiver indisponível ou for inválido. O replanejamento corrige somente passos
# que falharam, sem repetir operações já concluídas.

SYSTEM_PLANEJADOR = """
Você é o PLANEJADOR DE INTENÇÕES do cromo_term.
Sua tarefa é analisar a MENSAGEM COMPLETA do usuário como um único pedido e
montar um plano de execução. Não dependa de conjunções, vírgulas ou palavras
específicas para descobrir quantos objetivos existem: identifique a intenção
semântica de cada parte, mesmo quando os pedidos estiverem colados na mesma
frase ou forem formulados sem pontuação.

Responda APENAS com JSON válido neste formato:
{
  "resumo": "registrar o estudo atual e fornecer um exemplo de código C++",
  "intencoes": [
    {
      "tipo": "fato_estado",
      "texto": "Estou estudando C++",
      "objetivo": "Registrar o estudo atual do usuário",
      "responder": false,
      "depende_de": [],
      "passos": []
    },
    {
      "tipo": "conteudo_tecnico",
      "texto": "me mandar um exemplo de lista encadeada em C++",
      "objetivo": "Produzir e explicar o exemplo de código solicitado",
      "responder": true,
      "depende_de": [],
      "passos": []
    }
  ]
}

TIPOS DE INTENÇÃO PERMITIDOS:
- fato_estado: declaração atual e duradoura (ex.: usuário está estudando Python).
- lembrete_tarefa: pedido para lembrar de uma tarefa em uma data/horário.
- preferencia_gosto: gosto, preferência ou aversão estável.
- correcao_estado: atualizar, concluir ou remover algo registrado.
- consulta_memoria: perguntar, consultar ou ler informações das notas/memória.
- pedido_nota: pedido explícito para criar, salvar ou editar uma nota.
- acao_externa: abrir, pesquisar, tocar ou executar algo fora das notas.
- conteudo_tecnico: pergunta, explicação, exemplo, código ou solução técnica.
- conversa: saudação, conversa geral ou pedido que não se encaixa nos tipos acima.

REGRAS OBRIGATÓRIAS DO PLANEJAMENTO:
1. Analise a mensagem inteira antes de separar intenções. Cada intenção deve
   representar um objetivo distinto do usuário, não um fragmento criado por
   pontuação. Uma mensagem pode conter várias intenções sem conectivos.
2. Preserve o sentido e o conteúdo de cada intenção em "texto". Não misture
   o tópico de um fato com o texto do pedido seguinte. Ex.: em
   "Estou estudando Python pode me mandar um código que faça um print",
   registre "Estou estudando Python" e identifique separadamente o pedido
   de código como conteudo_tecnico.
3. "responder" deve ser true quando o usuário espera conteúdo conversacional
   (resposta, explicação, código, orientação ou resultado de consulta). É false
   para uma declaração que apenas deve ser registrada ou uma ação sem pergunta.
   Uma ação e uma pergunta na mesma mensagem precisam continuar independentes.
4. "passos" contém SOMENTE operações que precisam ser executadas. Descreva
   cada operação de forma abstrata, sem escolher nomes de ferramentas/gatilhos.
   Ex.: {"descricao":"abrir o YouTube"};
        {"descricao":"pesquisar por X no YouTube","termo":"X"};
        {"descricao":"ler a nota de estudos","titulo":"estudo/Python"}.
5. Para fato_estado, lembrete_tarefa, preferencia_gosto, correcao_estado e
   consulta_memoria, normalmente deixe passos vazio: o Intent Engine local
   gera a operação permitida a partir do tipo e do texto. Não invente passos
   adicionais para essas intenções.
6. Para pedido_nota, acao_externa ou outra ação explícita, inclua os passos
   abstratos necessários, em ordem. Um pedido de salvar e depois ler a mesma
   nota contém duas operações em ordem, com a segunda referenciando a nota
   recém-criada quando possível.

7. "depende_de" representa dependências REAIS entre intenções.
   Os índices são baseados em zero e correspondem à posição da intenção
   no array "intencoes".

   Uma intenção depende de outra somente quando precisa que a operação
   anterior seja concluída para poder executar corretamente.

   Não confunda ordem de execução com dependência:
   - Se duas operações são independentes, use [] na segunda, mesmo que
     ela venha depois da primeira.
   - Se uma operação utiliza o resultado ou recurso produzido por outra,
     registre o índice da intenção anterior em depende_de.
   - Só indique índices de intenções anteriores.
   - Uma intenção pode depender de mais de uma intenção.

   Exemplos:

   A) "Abra o YouTube, pesquise gatinhos nele e abra o VS Code."

   Intenção 0: abrir YouTube.
   "depende_de": []

   Intenção 1: pesquisar gatinhos no YouTube.
   "depende_de": [0]

   Intenção 2: abrir VS Code.
   "depende_de": []

   B) "Abra o YouTube e abra o VS Code."

   Intenção 0: abrir YouTube.
   "depende_de": []

   Intenção 1: abrir VS Code.
   "depende_de": []

   C) "Crie uma nota sobre Python e depois leia essa nota."

   Intenção 0: criar nota.
   "depende_de": []

   Intenção 1: ler a nota criada.
   "depende_de": [0]

   D) "Pesquise Python e depois abra o VS Code."

   As operações são independentes.
   Ambas devem ter "depende_de": [].

8. Não crie dependências apenas porque o usuário usou palavras como
   "depois", "em seguida", "também" ou "e".
   Considere o que é necessário para executar cada objetivo.

9. Nunca salve perguntas ou pedidos técnicos como fatos pessoais. A política
   de notas do tipo deve ser respeitada. Não crie nota sem pedido ou fato claro.
10. Não invente detalhes, prazos, nomes, conteúdo de nota ou resultados.
    Se faltar dado essencial para uma operação, descreva a intenção e não crie
    um passo com argumentos inventados.
11. Máximo de 8 intenções e 8 passos por intenção. Não duplique operações.
12. Se for apenas uma pergunta geral sem ação prática, use uma intenção
    conteudo_tecnico ou conversa com responder=true e passos=[].

Não escolha ferramentas, funções, gatilhos, bibliotecas nem comandos locais.
A seleção de ferramenta será realizada posteriormente por outro componente.
"""

# Planejador legado de uma única operação abstrata, usado somente como fallback
# quando o plano global estiver inválido e o classificador local precisar de um passo.
SYSTEM_PLANEJADOR_PASSOS = """
Você destrincha UMA intenção operacional em passos abstratos, sem escolher ferramenta.
Responda APENAS com JSON: {"passos":[{"descricao":"...","termo":"...","titulo":"...","conteudo":"..."}]}
Use no máximo 3 passos, não invente argumentos e devolva passos=[] se não houver ação.
"""

SYSTEM_SELETOR = """
Você é o seletor de ferramentas do cromo_term.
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
Você é o planejador do cromo_term (desenvolvido por Guilherme da Silva Ferreira, vulgo Kobayashi) em modo de CORREÇÃO.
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
Você extrai fatos duráveis da conversa para a memória de longo prazo do cromo_term.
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
        from cromo_term.agente.tipos_entrada import (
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