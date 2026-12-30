# CROMOS_ALFA — apresentação do projeto

## Visão geral

O **CROMOS_ALFA** é um agente pessoal local em desenvolvimento. Ele recebe mensagens em linguagem natural, identifica intenções independentes, executa operações autorizadas e mantém conhecimento recuperável em notas Markdown.

A arquitetura procura evitar que uma única mensagem seja reduzida a uma única ação. Por exemplo, ao dizer que está estudando C++ e pedir um exemplo de código, o agente deve registrar o estudo e também responder ao pedido técnico.

## Como o projeto está organizado

```text
Entrada do usuário
       |
       v
Intent Engine
  - segmenta pedidos compostos
  - classifica cada intenção
  - extrai dados e permissões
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

- `cromos_alfa/agente/interpretador_entrada.py`: segmentação e interpretação das mensagens em uma ou mais intenções.
- `data/tipos_entrada.json` e `cromos_alfa/agente/tipos_entrada.py`: catálogo e classificação dos tipos de entrada.
- `cromos_alfa/agente/laco.py`: execução ordenada das ferramentas autorizadas, registro de resultados e eventos de progresso.
- `cromos_alfa/agente/protocolo_resposta.py`: contrato padronizado dos eventos e sinal explícito de encerramento.
- `cromos_alfa/agente/notas.py`: gravação, leitura, edição e relacionamento de notas Markdown.
- `cromos_alfa/nlp/chat.py`: coordenação do turno e geração da resposta final com o modelo configurado.
- `modules/resposta.py`: apresentação do progresso, confirmação de etapas, resposta em Markdown e preparação de áudio.
- `modules/cromos_bridge.py` e `native/memory/`: integração Python/C++ e fontes nativas para os recursos de memória/runtime.
- `cromos_alfa/speech/`: entrada de voz e transcrição, conforme as dependências do ambiente.

## Correções desta revisão

### 1. Intenções compostas

A segmentação agora trata a construção “estou estudando C++ então poderia me mandar um código...” como dois pedidos distintos:

1. `fato_estado`: registrar o estudo em `estudo/C++`.
2. `conteudo_tecnico`: gerar o código solicitado, sem salvar automaticamente o pedido técnico como parte do título da nota.

Também foram reconhecidas formas imperativas de consulta, como “depois leia essa nota” e “consulte essa nota”. Quando uma nota é criada na mesma mensagem, a referência “essa nota” é resolvida para o título recém-criado.

### 2. Protocolo de resposta

O projeto distingue três categorias:

| Categoria | Exemplos | Efeito |
|---|---|---|
| `progresso` | `plano_pronto`, `etapa_iniciada`, `preparando_resposta` | Atualiza o indicador de atividade; não encerra o turno. |
| `evento` | `etapa_concluida`, `etapa_falhou` | Informa o resultado de uma ferramenta; não encerra o turno. |
| `final` | `tipo="final"`, `finalizado=True` | Confirma que `chat_process()` terminou de produzir a resposta. |

O sinal final não substitui a mensagem. O texto continua sendo retornado por `chat_process()` e exibido uma única vez por `entregar_resposta()`. Assim, uma confirmação como “Nota criada com sucesso” não pode ser confundida com a resposta completa.

O contrato completo está em `guia_eventos_respostas.md`.

## Testes e validação

A suíte automatizada foi executada neste pacote:

- **TESTE_CHAT:** 5 aprovados; 1 ignorado porque requer o Ollama real.
- **TESTE_LACO:** 8 aprovados.
- **TESTE_FERRAMENTAS:** 6 aprovados.
- **TESTE_MODELO:** 6 aprovados.

**Total: 26 testes encontrados, 25 aprovados, 1 ignorado e nenhuma falha.**

Também foram validados:

- compilação sintática dos módulos Python;
- estrutura JSON de `data/tipos_entrada.json`;
- fluxo de salvar uma nota e consultar exatamente essa nota;
- preservação da intenção técnica após registrar o estudo;
- sinal `final` que encerra o indicador sem duplicar a resposta.

O teste que usa o modelo real foi ignorado nesta execução. Portanto, os testes confirmam a interpretação, o laço e as ferramentas com o modelo simulado, mas não certificam a qualidade do código produzido pelo Ollama real.

## Execução no Windows

No PowerShell, a partir da pasta do projeto, configure o interpretador Python que possui as dependências instaladas e execute:

```powershell
$PenvPy = "$env:USERPROFILE\.platformio\penv\Scripts\python.exe"
$env:PATH = "C:\msys64\ucrt64\bin;$env:PATH"
$env:PYTHONPATH = (Get-Location).Path

& $PenvPy -X utf8 -m unittest discover -s .\testes -v
& $PenvPy -X utf8 -m cromos_alfa.main
```

O Ollama precisa estar ativo, com o modelo configurado e acessível pelo endpoint definido no ambiente. Para executar o teste reservado ao modelo real:

```powershell
$env:CROMOS_MODELO_REAL = "1"
& $PenvPy -X utf8 -m unittest .\testes\test_01_chat.py -v
Remove-Item Env:CROMOS_MODELO_REAL
```

## Observações de integração e segurança

- O `.env` com valores privados não acompanha o pacote. Use `.env.example` como referência e restaure as configurações locais sem publicar credenciais.
- O código-fonte C++ e a ponte Python/C++ estão presentes no projeto, mas a integração com PostgreSQL/runtime não foi exercitada neste ambiente de testes.
- A extensão `cromos_core.cp313-win_amd64.pyd` fornecida no ZIP original é específica de Windows x64 e CPython 3.13. Se o ambiente local usar outra versão de Python, será necessário recompilar a extensão.
- As notas pessoais em `data/notas/` foram preservadas. Uma nota antiga criada por uma interpretação incorreta não foi apagada automaticamente; a correção evita novas ocorrências, sem remover dados do usuário.

---

**CROMOS_ALFA — interpretar, organizar, relacionar e agir com conhecimento persistente.**
