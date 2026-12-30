# CROMOS_ALFA

## Agente pessoal local com interpretação de intenções e conhecimento persistente

O **CROMOS_ALFA** é um projeto de agente pessoal local em desenvolvimento. A proposta é transformar mensagens em linguagem natural em ações e respostas coordenadas, mantendo conhecimento útil em notas Markdown e memórias persistentes.

Em vez de tratar cada mensagem como uma única tarefa, o CROMOS está sendo organizado para reconhecer **várias intenções independentes no mesmo texto**. Assim, uma mensagem como:

> Estou estudando C++ e quero um exemplo de lista encadeada.

pode produzir duas responsabilidades: registrar o estudo de C++ e responder ao pedido técnico com um exemplo de código. O caminho principal não depende de encontrar palavras como “e” ou vírgulas: o planejador recebe a mensagem inteira e decide semanticamente quantas intenções existem, quais operações cada uma exige e se alguma delas precisa de uma resposta.

---

## Visão do projeto

O CROMOS_ALFA busca reunir em um único agente:

- **Conversação:** compreender mensagens e produzir respostas em português.
- **Conhecimento persistente:** registrar fatos, estudos, projetos, preferências e lembretes em notas Markdown.
- **Recuperação de contexto:** consultar notas anteriores para responder a perguntas posteriores.
- **Relacionamento entre notas:** conectar assuntos com links no formato `[[Nome da nota]]` e identificar backlinks.
- **Execução de ferramentas:** encaminhar ações autorizadas para ferramentas locais ou ações cadastradas.
- **Integração local:** utilizar Ollama para inferência e uma ponte externa C++/runtime para os recursos de banco e integração do ambiente.
- **Voz:** disponibilizar captura e transcrição de áudio por meio dos módulos de áudio e Whisper, quando as dependências estiverem instaladas.

O objetivo é que a conversa, as notas e as ferramentas trabalhem como partes de um mesmo agente, e não como funcionalidades isoladas.

## Arquitetura atual

```text
Mensagem completa do usuário
        |
        v
Planejador semântico (uma chamada)
        |
        +--> identifica objetivos e intenções independentes
        +--> decide o que responder e o que executar
        +--> define ordem e dependências
        +--> descreve operações abstratas (sem nomes de ferramentas)
        |
        v
Intent Engine — validação local
        |
        +--> valida tipos, políticas e permissões
        +--> converte intenções em operações permitidas
        +--> rejeita argumentos e operações fora do contrato
        |
        v
Laço do agente
        |
        +--> executa as operações na ordem definida
        +--> valida as permissões de cada ferramenta
        +--> registra resultados reais e falhas
        |
        +----------------------+----------------------+
        |                      |                      |
        v                      v                      v
Notas Markdown          Ferramentas locais       Resposta do chat
        |                      |                      |
        v                      v                      v
data/notas/             ações cadastradas       Ollama / LLM
        |
        v
Contexto recuperável em conversas futuras
```

### CROMOS Intent Engine

O módulo `cromos_alfa/agente/interpretador_entrada.py` é o ponto central de interpretação. No caminho principal, ele envia a mensagem completa ao `SYSTEM_PLANEJADOR` em uma única chamada. O modelo devolve um plano semântico com resumo, intenções atômicas, objetivos, operações abstratas, necessidades de resposta e dependências entre intenções.

O planejador decide **o que o usuário quer alcançar**, quantas intenções existem, quais precisam de resposta, quais exigem operações, a ordem e as dependências. Ele não escolhe ferramentas, não define permissões e não executa ações. Depois que o plano é validado, o Intent Engine:

1. Confere cada tipo contra `data/tipos_entrada.json` e deriva as permissões localmente.
2. Extrai deterministicamente argumentos seguros para fatos, lembretes, preferências, correções e consultas.
3. Mantém operações externas e pedidos explícitos de nota como passos abstratos, que passarão pela seleção restrita de ferramentas.
4. Resolve referências como “depois consulte essa nota”, apontando para a nota criada anteriormente no mesmo plano.
5. Preserva quais intenções exigem uma resposta conversacional, para a resposta final atender também pedidos técnicos que acompanhem uma ação.

O segmentador por regras não é mais o caminho principal. Ele fica como fallback quando o modelo não está disponível ou devolve um plano inválido. O chat entrega ao laço exatamente o mesmo `PlanoInterpretado`; o laço não classifica novamente a mensagem original.

### Tipos de entrada

O arquivo `data/tipos_entrada.json` define os tipos reconhecidos e suas políticas. Nesta versão estão configurados:

| Tipo | Finalidade | Política geral |
|---|---|---|
| `fato_estado` | Estudos, projetos e fatos atuais | Criar ou atualizar nota em terceira pessoa |
| `lembrete_tarefa` | Lembretes e tarefas futuras | Acrescentar à nota de lembretes |
| `preferencia_gosto` | Preferências e aversões | Atualizar a nota de gostos |
| `correcao_estado` | Conclusões, mudanças e cancelamentos | Atualizar ou remover informação existente |
| `consulta_memoria` | Perguntas sobre notas e informações registradas | Somente leitura |
| `conteudo_tecnico` | Dúvidas, exemplos e pedidos de código | Responder sem salvar automaticamente |
| `acao_externa` | Ações fora das notas | Encaminhar apenas para ferramentas de ação autorizadas |

As palavras-chave e exemplos positivos/negativos são referências de classificação. A lista de ferramentas permitidas é aplicada ao plano para impedir que uma intenção de estudo, por exemplo, se transforme em uma pesquisa externa não solicitada.

### Notas e conhecimento

As notas ficam em `data/notas/` e usam Markdown. Exemplos de caminhos:

```text
data/
├── tipos_entrada.json
├── memoria.json                 # fallback local de memórias, se usado
└── notas/
    ├── Lembretes.md
    ├── Gostos.md
    └── estudo/
        ├── C++.md
        └── Python.md
```

As operações de notas incluem criação, leitura, edição, anexação, substituição de conteúdo e recuperação de relações. Os caminhos passam por validação para impedir caminhos absolutos e tentativas de sair da pasta de notas.

Os links `[[Python]]` e `[[C++]]` permitem relacionar conhecimentos. Os backlinks ajudam a descobrir quais notas apontam para determinado assunto.

**Importante:** a nota `Lembretes.md` é um registro persistente. Ela, por si só, não agenda uma notificação do Windows nem cria um alarme do sistema. Para isso é necessária uma integração específica com o agendador ou com uma ação externa configurada.

### Ferramentas e execução

`cromos_alfa/agente/ferramentas.py` contém o registro e a validação das ferramentas. `registro_padrao.py` registra as operações padrão, incluindo leitura, gravação e edição de notas.

O laço do agente recebe as operações estruturadas do Intent Engine, publica o resumo e os objetivos do plano, valida cada ferramenta contra as permissões da intenção e executa as operações na ordem planejada. Dependências entre intenções são preservadas no plano e a fila mantém a ordem declarada. Uma resposta de sucesso deve refletir o retorno real do handler; uma operação simulada, recusada ou com erro não deve ser anunciada como gravação real.

Ações externas são encaminhadas pelo registro de ações. A autorização e a confirmação continuam sendo verificadas pelo sistema de execução, e não devem ser concedidas pelo modelo apenas por texto gerado.

### Chat, modelo, progresso e voz

- `cromos_alfa/nlp/chat.py`: coordena o turno, utiliza o Intent Engine e encaminha o mesmo plano ao laço. Também repassa os eventos de progresso à interface.
- `cromos_alfa/agente/laco.py`: emite eventos de início, conclusão e falha de cada etapa, além do aviso de preparação da resposta. Eventos de ferramenta nunca encerram o turno.
- `cromos_alfa/agente/protocolo_resposta.py`: define o contrato comum `EventoResposta`, normaliza categorias e cria o sinal explícito `tipo="final"` com `finalizado=True`.
- `modules/resposta.py`: separa o progresso da resposta final. `ProgressoResposta` encerra o status somente ao receber o sinal final; `entregar_resposta` apresenta o texto final e prepara o áudio.
- `cromos_alfa/nlp/llm.py`: adaptador de chamadas ao Ollama. O modelo padrão configurado no código é `llama3.2:3b`, podendo ser sobrescrito por variável de ambiente.
- `cromos_alfa/speech/stt.py`: captura áudio e realiza transcrição via Whisper, se as dependências estiverem instaladas.
- `cromos_alfa/main.py`: interface de terminal, status de execução e comandos de sessão.

#### Ciclo de planejamento, progresso e resposta

A interface apresenta o plano global antes da execução, em seguida mostra as etapas e só depois entrega a resposta:

1. **Plano pronto:** mostra o resumo, os objetivos identificados e as operações previstas.
2. **Etapa iniciada:** o CROMOS informa qual operação está executando.
3. **Etapa concluída ou com falha:** mostra o resultado real da ferramenta, sem encerrar o turno.
4. **Resposta final:** depois que o laço termina de consumir as intenções e o texto é produzido, `chat_process()` emite `tipo="final"`, `categoria="final"` e `finalizado=True`.

Os eventos de ferramenta usam `categoria="evento"` e sempre `finalizado=False`; os eventos de atividade usam `categoria="progresso"` e também não encerram o turno. O sinal final não transporta o texto, evitando duplicação: `chat_process()` continua retornando a resposta e `entregar_resposta()` a apresenta uma única vez. Falhas do callback visual não interrompem a execução do agente. O guia `guia_eventos_respostas.md` documenta o contrato.

## Exemplo de fluxo

Entrada:

```text
Estou estudando Python e depois consulte essa nota.
```

Plano semântico esperado:

1. `fato_estado`: objetivo “registrar o estudo atual”; gerar a operação de criar/atualizar `data/notas/estudo/Python.md`.
2. `consulta_memoria`: objetivo “consultar a nota recém-criada”; declarar dependência da primeira intenção.
3. Resolver “essa nota” para `estudo/Python`.
4. Executar a gravação antes da leitura e compor a resposta com o resultado real.

Outro exemplo:

```text
Crie uma nota chamada Teste_CROMOS com o conteúdo "Teste de gravação". Depois leia essa nota.
```

O CROMOS extrai o título e o conteúdo, grava a nota e, em seguida, consulta a mesma nota pelo título resolvido.

## Estrutura de código

```text
cromos_alfa/
├── agente/
│   ├── interpretador_entrada.py  # centro de interpretação
│   ├── laco.py                   # coordenação e execução do plano
│   ├── ferramentas.py            # registro e validação das ferramentas
│   ├── registro_padrao.py         # registro das ferramentas padrão
│   ├── notas.py                  # operações Markdown e backlinks
│   ├── tipos_entrada.py          # carregamento/classificação do JSON
│   ├── protocolo_resposta.py     # eventos de progresso e sinal final
│   ├── mensagens_agente.py       # prompts do agente
│   └── memorias_agente.py        # operações de memória
├── nlp/
│   ├── chat.py                   # roteamento do turno e composição da resposta
│   ├── llm.py                    # integração com Ollama
│   ├── mensagens.py              # montagem de mensagens/contexto
│   ├── memorias.py               # leitura de memórias
│   ├── historico.py              # histórico de conversa
│   └── runtime.py                # acesso ao runtime externo
├── acoes/                        # despacho e execução de ações
├── speech/                       # captura e transcrição de voz
├── layout/                       # interface de terminal
├── config/                       # configurações
└── main.py                       # ponto de entrada

data/
├── tipos_entrada.json
└── notas/                        # criado/usado durante a execução

testes/
├── test_01_chat.py
├── test_02_laco.py
├── test_03_ferramentas.py
├── test_04_modelo.py
└── _comum.py
```

## Testes e validação desta versão

A suíte está organizada nos quatro grupos usados no desenvolvimento:

1. **TESTE_CHAT** — verifica a preservação de múltiplas intenções e o encaminhamento da resposta final.
2. **TESTE_LACO** — verifica ordem, execução de todas as intenções e ausência de etapas inventadas.
3. **TESTE_FERRAMENTAS** — verifica ferramentas, argumentos, gravação real em pasta temporária e leitura posterior.
4. **TESTE_MODELO** — verifica o plano interpretado, os tipos, os argumentos extraídos e as referências entre intenções.

Resultado da suíte executada nesta entrega:

- **26 testes encontrados.**
- **25 aprovados.**
- **1 ignorado intencionalmente**, pois exige o Ollama real para avaliar a geração efetiva de código.
- Nenhuma falha nos testes executados.
- Compilação sintática dos módulos Python concluída sem erros.
- JSON de tipos validado como JSON válido.

O teste com modelo real pode ser executado separadamente no ambiente local, com Ollama iniciado e o modelo configurado:

```powershell
$env:CROMOS_MODELO_REAL = "1"
& $PenvPy -X utf8 -m unittest .\testes\test_01_chat.py -v
Remove-Item Env:CROMOS_MODELO_REAL
```

Os testes automatizados de notas usam uma pasta temporária e não alteram as notas pessoais do projeto.

## Como executar no Windows

O projeto foi usado com Windows PowerShell e um ambiente Python local. Aponte `PenvPy` para o interpretador que contém as dependências instaladas:

```powershell
$PenvPy = "$env:USERPROFILE\.platformio\penv\Scripts\python.exe"
$env:PATH = "C:\msys64\ucrt64\bin;$env:PATH"
Set-Location "C:\Users\Ajent\IdeaProjects\CROMOS_ALFA"
$env:PYTHONPATH = (Get-Location).Path
```

Executar os testes:

```powershell
& $PenvPy -X utf8 -m unittest discover -s .\testes -v
```

Iniciar o agente:

```powershell
& $PenvPy -X utf8 -m cromos_alfa.main
```

O servidor Ollama precisa estar ativo e acessível no host configurado. O modelo pode ser configurado por `MODELO_OLLAMA` e o endpoint por `OLLAMA_HOST`.

## Integrações externas que devem ser preservadas

O pacote desta revisão inclui `modules/resposta.py`, `modules/cromos_bridge.py`, os fontes C++ em `native/memory/` e a extensão compilada fornecida no ZIP original. O arquivo `.env` não é distribuído, pois pode conter credenciais privadas; use `.env.example` como referência e restaure seus próprios valores localmente.

A ponte C++/runtime e o acesso ao PostgreSQL não foram executados neste ambiente de validação. A extensão `.pyd` incluída é específica de Windows/CPython 3.13 x64 e pode precisar ser recompilada se seu ambiente Python for diferente. Os testes desta entrega verificam o fluxo Python e as ferramentas Markdown usando um runtime de teste isolado.

## Escopo e próximos passos

O CROMOS_ALFA está em desenvolvimento. Esta entrega consolida a separação entre interpretação e execução e corrige os cenários cobertos pelos testes. Próximas evoluções naturais incluem:

- validar o plano semântico gerado pelo Ollama real em mensagens livres com várias intenções;
- validar com o modelo real a classificação e a execução condicionada por dependências;
- transferir a persona completa do prompt de conversa para a resposta composta pelo laço;
- validar a composição das respostas técnicas com o modelo Ollama real;
- ampliar a recuperação semântica das notas e seus relacionamentos;
- integrar lembretes a um agendador do sistema, caso o comportamento de notificação seja desejado;
- executar testes integrados com a ponte C++ e PostgreSQL no ambiente completo.

A memória persistente em notas e banco não é fine-tuning: ela fornece contexto recuperável ao agente, mas não altera os pesos do modelo.

---

**CROMOS_ALFA — interpretar, organizar, relacionar e agir com conhecimento persistente.**
