# cromo_term — apresentação do projeto

## Visão geral

O **cromo_term** é um agente pessoal local em desenvolvimento. Ele recebe mensagens em linguagem natural, identifica intenções independentes, executa operações autorizadas e mantém conhecimento recuperável em notas Markdown.

A arquitetura procura evitar que uma única mensagem seja reduzida a uma única ação. Por exemplo, ao dizer que está estudando C++ e pedir um exemplo de código, o agente deve registrar o estudo e também responder ao pedido técnico.

## Como o projeto está organizado

```text
Entrada do usuário
       |
       v
Planejador semântico (LLM)
  - recebe a mensagem inteira
  - identifica objetivos e intenções independentes
  - propõe operações abstratas e dependências
        |
        v
Intent Engine (validação local)
  - valida tipos e políticas
  - extrai dados seguros
  - restringe ferramentas permitidas
       |
       v
Laço do agente
  - executa os passos autorizados
  - coleta resultados reais
  - mantém a ordem das intenções
       |
       +-------------------+
       |                   |
       v                   v
Notas Markdown       Ferramentas / ações
       |                   |
       +---------+---------+
                 |
                 v
          Resposta do chat
                 |
                 v
        Evento FINAL explícito
                 |
                 v
        Interface apresenta texto
```

### Componentes principais

- `cromo_term/agente/interpretador_entrada.py`: solicita e valida o plano semântico da mensagem inteira, converte intenções em operações permitidas e mantém fallback local se o planejador falhar.
- `data/tipos_entrada.json` e `cromo_term/agente/tipos_entrada.py`: catálogo e classificação dos tipos de entrada.
- `cromo_term/agente/laco.py`: execução ordenada das ferramentas autorizadas, registro de resultados e eventos de progresso.
- `cromo_term/agente/protocolo_resposta.py`: contrato padronizado dos eventos e sinal explícito de encerramento.
- `cromo_term/agente/notas.py`: gravação, leitura, edição e relacionamento de notas Markdown.
- `cromo_term/nlp/chat.py`: coordenação do turno e geração da resposta final com o modelo configurado.
- `modules/resposta.py`: apresentação do progresso, confirmação de etapas, resposta em Markdown e preparação de áudio.
- `modules/cromos_bridge.py` e `native/memory/`: integração Python/C++ e fontes nativas para os recursos de memória/runtime.
- `cromo_term/speech/`: entrada de voz e transcrição, conforme as dependências do ambiente.

## Correções desta revisão

### 1. Planejamento semântico da mensagem inteira

A correção principal é que o planejador agora recebe a mensagem completa em uma única chamada. Ele não depende de conjunções, vírgulas ou regras de segmentação para descobrir os objetivos. O modelo devolve um plano JSON com:

- resumo do que o usuário quer;
- intenções independentes e o texto correspondente a cada uma;
- objetivo de cada intenção;
- indicação de quais intenções exigem resposta;
- operações abstratas, sem escolher ferramentas;
- dependências e ordem entre intenções.

Exemplo: “Estou estudando Python pode me mandar um código que faça um print” deve produzir `fato_estado` para registrar `estudo/Python` e `conteudo_tecnico` para gerar o código, mesmo sem conjunção ou vírgula. A política de notas e a lista de ferramentas permitidas são definidas e validadas localmente; o LLM não pode escolher livremente ferramentas.

O segmentador antigo permanece somente como fallback quando o modelo não estiver disponível ou produzir um plano inválido. O laço recebe o mesmo plano que o chat utilizou para decidir o roteamento.

Também foi incluída a apresentação do resumo e dos objetivos do plano na interface de progresso. Referências como “depois leia essa nota” são resolvidas para a nota criada anteriormente no mesmo plano.

### 2. Protocolo de resposta

O projeto distingue três categorias:

| Categoria | Exemplos | Efeito |
|---|---|---|
| `progresso` | `plano_pronto` com objetivos, `etapa_iniciada`, `preparando_resposta` | Mostra o plano e atualiza o indicador de atividade; não encerra o turno. |
| `evento` | `etapa_concluida`, `etapa_falhou` | Informa o resultado de uma ferramenta; não encerra o turno. |
| `final` | `tipo="final"`, `finalizado=True` | Confirma que `chat_process()` terminou de produzir a resposta. |

O sinal final não substitui a mensagem. O texto continua sendo retornado por `chat_process()` e exibido uma única vez por `entregar_resposta()`. Assim, uma confirmação como “Nota criada com sucesso” não pode ser confundida com a resposta completa.

O contrato completo está em `guia_eventos_respostas.md`.

## Testes e validação

A suíte automatizada foi executada neste pacote:

- **TESTE_CHAT:** 6 aprovados; 1 ignorado porque requer o Ollama real.
- **TESTE_LACO:** 9 aprovados.
- **TESTE_FERRAMENTAS:** 6 aprovados.
- **TESTE_MODELO:** 9 aprovados.

**Total: 31 testes encontrados, 30 aprovados, 1 ignorado e nenhuma falha.**

Também foram validados:

- compilação sintática dos módulos Python;
- estrutura JSON de `data/tipos_entrada.json`;
- fluxo de salvar uma nota e consultar exatamente essa nota;
- planejador recebendo a mensagem completa em uma chamada;
- identificação de dois pedidos colados, sem conjunção ou vírgula;
- preservação da intenção técnica após registrar o estudo;
- registro de objetivos e dependências entre intenções;
- bloqueio de uma etapa dependente quando a operação pré-requisito falha;
- exibição do plano na interface Rich antes das operações.
- sinal `final` que encerra o indicador sem duplicar a resposta.

O teste que usa o modelo real foi ignorado nesta execução. Portanto, os testes confirmam a interpretação, o laço e as ferramentas com o modelo simulado, mas não certificam a qualidade do código produzido pelo Ollama real.

## Execução no Windows

No PowerShell, a partir da pasta do projeto, configure o interpretador Python que possui as dependências instaladas e execute:

```powershell
$PenvPy = "$env:USERPROFILE\.platformio\penv\Scripts\python.exe"
$env:PATH = "C:\msys64\ucrt64\bin;$env:PATH"
$env:PYTHONPATH = (Get-Location).Path

& $PenvPy -X utf8 -m unittest discover -s .\testes -v
& $PenvPy -X utf8 -m cromo_term.main
```

O Ollama precisa estar ativo, com o modelo configurado e acessível pelo endpoint definido no ambiente. Para executar o teste reservado ao modelo real:

```powershell
$env:CROMO_TERM_MODELO_REAL = "1"
& $PenvPy -X utf8 -m unittest .\testes\test_01_chat.py -v
Remove-Item Env:CROMO_TERM_MODELO_REAL
```

## Observações de integração e segurança

- O `.env` com valores privados não acompanha o pacote. Use `.env.example` como referência e restaure as configurações locais sem publicar credenciais.
- O código-fonte C++ e a ponte Python/C++ estão presentes no projeto, mas a integração com PostgreSQL/runtime não foi exercitada neste ambiente de testes.
- A extensão `cromo_term_core.cp313-win_amd64.pyd` fornecida no ZIP original é específica de Windows x64 e CPython 3.13. Se o ambiente local usar outra versão de Python, será necessário recompilar a extensão.
- As notas pessoais em `data/notas/` foram preservadas. Uma nota antiga criada por uma interpretação incorreta não foi apagada automaticamente; a correção evita novas ocorrências, sem remover dados do usuário.

---

**cromo_term — interpretar, organizar, relacionar e agir com conhecimento persistente.**
