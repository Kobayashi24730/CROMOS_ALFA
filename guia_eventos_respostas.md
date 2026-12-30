# Guia — protocolo de eventos e resposta final do CROMOS_ALFA

## Objetivo

Separar o que o agente está fazendo, o que uma ferramenta concluiu e a resposta definitiva. Uma ferramenta pode terminar com sucesso sem encerrar o turno. O encerramento só é sinalizado quando `chat_process()` termina de produzir o texto final.

## Ciclo de uma interação

```text
Entrada do usuário
    |
    v
Planejador semântico recebe a mensagem inteira
    |-- identifica objetivos e intenções independentes
    |-- informa operações abstratas e dependências
    v
Intent Engine valida tipos, permissões e argumentos
    |
    v
Laço do agente
    |-- plano_pronto (progresso)
    |-- etapa_iniciada (progresso)
    |-- etapa_concluida OU etapa_falhou (evento de ferramenta)
    |-- continua a fila de intenções, quando houver
    |
    v
preparando_resposta (progresso)
    |
    v
chat_process produz o texto final
    |
    v
final + finalizado=True (sinal de encerramento)
    |
    v
entregar_resposta apresenta o texto final
```

## Contrato dos eventos

Todo evento transportado pelo callback possui os campos comuns `tipo`, `categoria` e `finalizado`. Eventos de progresso e de ferramenta sempre carregam `finalizado=False`.

| `tipo` | `categoria` | Significado | Encerra o turno? |
|---|---|---|---|
| `pensando` | `progresso` | Modelo está gerando uma resposta | Não |
| `plano_pronto` | `progresso` | Plano semântico está pronto; pode incluir resumo, intenções, objetivos e operações | Não |
| `etapa_iniciada` | `progresso` | Ferramenta/etapa começou | Não |
| `etapa_concluida` | `evento` | Ferramenta retornou sucesso | Não |
| `etapa_falhou` | `evento` | Ferramenta retornou falha | Não |
| `etapa_pulada` | `evento` | Operação dependente foi bloqueada porque seu pré-requisito falhou | Não |
| `preparando_resposta` | `progresso` | O agente está compondo a resposta | Não |
| `final` | `final` | O texto final já foi produzido | **Sim, quando `finalizado=True`** |

### Evento de ferramenta

```python
{
    "tipo": "etapa_concluida",
    "categoria": "evento",
    "mensagem": "Pasta criada com sucesso.",
    "sucesso": True,
    "ok": True,
    "finalizado": False,
}
```

### Sinal de resposta final

```python
{
    "tipo": "final",
    "categoria": "final",
    "mensagem": "Resposta final pronta.",
    "ok": True,
    "finalizado": True,
    "dados": {"tamanho_resposta": 120},
}
```

O conteúdo da resposta não é repetido dentro do evento. Ele continua sendo retornado por `chat_process()`, evitando duplicação de texto no terminal. O evento serve para a interface saber que pode parar o indicador de atividade e apresentar o painel final.

## Responsabilidades por arquivo

- `cromos_alfa/agente/protocolo_resposta.py`: contrato `EventoResposta`, normalização dos eventos e fábrica do sinal final.
- `cromos_alfa/agente/interpretador_entrada.py`: envia a mensagem inteira ao planejador semântico, valida o plano de intenções, define as permissões localmente e mantém o segmentador antigo apenas como fallback.
- `cromos_alfa/agente/tipos_entrada.py` e `data/tipos_entrada.json`: reconhecem comandos explícitos de leitura de notas e pedidos de exemplos/código.
- `cromos_alfa/agente/laco.py`: publica o resumo e os objetivos do plano, executa todas as etapas autorizadas e emite progresso/eventos com `finalizado=False`.
- `cromos_alfa/nlp/chat.py`: emite o único evento `final` quando o turno estiver pronto, tanto no fluxo do agente quanto no chat direto.
- `modules/resposta.py`: apresenta progresso e eventos; ao receber `final` + `finalizado=True`, encerra o status sem imprimir a resposta duas vezes.
- `cromos_alfa/main.py`: entrega o texto retornado por `chat_process()` por meio de `entregar_resposta()`.

## Regra de encerramento

Não use `ok=True` como sinal de que a conversa acabou. `ok` significa apenas que a operação correspondente teve sucesso. O encerramento do turno é uma condição distinta: `tipo == "final"` e `finalizado is True`.

O módulo visual não decide quando o agente terminou. Ele obedece ao evento emitido por `chat_process()`. Se uma ferramenta criar uma pasta, abrir uma URL ou gravar uma nota, o laço continua processando as demais intenções e só depois o chat envia o sinal final.

## Testes

O evento `plano_pronto` pode carregar também `origem_plano`, `total_intencoes`, `total_operacoes` e uma lista `intencoes` com objetivo, dependências e operações abstratas. Isso permite que a interface mostre o que o agente decidiu fazer antes de executar qualquer ferramenta. Se uma operação pré-requisito falhar, as operações que dependem dela não são executadas: o laço emite `etapa_pulada` e inclui o motivo no contexto da resposta final.

As quatro suítes verificam:

- `TESTE_CHAT`: separar o estudo do pedido técnico e encerrar o status somente ao receber o sinal final.
- `TESTE_LACO`: preservar a ordem das intenções, executar salvar antes de consultar e não confundir eventos de ferramenta com resposta final.
- `TESTE_FERRAMENTAS`: validar gravação, leitura, argumentos e permissões reais em pasta temporária.
- `TESTE_MODELO`: validar as intenções e a estrutura dos dados gerados; o modelo real é um teste separado.

Os testes comuns usam um modelo simulado. A geração efetiva de código pelo Ollama exige executar o teste marcado para modelo real no ambiente do projeto.
