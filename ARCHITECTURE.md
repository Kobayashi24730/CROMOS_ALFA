# Arquitetura — cromo_term

## Objetivo

Reconstruir o agente como um sistema híbrido Python + C++, com planejamento
global, execução verificável, ferramentas locais e servidores MCP. O nome
canônico do projeto, pacote Python, CLI e módulo nativo passa a ser `cromo_term`.

## Arquitetura alvo

```text
Entrada (terminal / voz)
        |
        v
core/agent + core/turn
        |
        v
intelligence/interpreter -> planner -> plan_validator
        |       (plano completo antes de executar)
        v
execution/tool_catalog -> policy -> executor -> result_handler
        |                       |
        |                       +--> tools/native (Windows local)
        |                       +--> tools/mcp (MCP local/remoto)
        v
presentation/events + response_formatter
        |
        v
Resposta final (eventos de progresso não encerram o turno)

Persistência: infrastructure/database (PostgreSQL) + memory/notes
Núcleo nativo: C++/pybind11 para operações de sistema/banco que justifiquem
a fronteira nativa; Python mantém orquestração e semântica do agente.
```

## Responsabilidades e regras

- **Python:** ciclo do agente, LLM/Ollama, interpretação, planejamento, políticas,
  catálogo e execução de ferramentas, memória semântica e apresentação.
- **C++:** somente operações nativas/performance/integração que se beneficiem
  de código compilado; exposto por `pybind11`. Não duplicar orquestração em C++.
- **PostgreSQL/Supabase:** mensagens, sessões, memórias, aprendizagem e eventos.
  O banco deixa de ser catálogo executável de comandos. Dados históricos não são
  apagados nesta migração.
- **Ferramentas locais:** ações sobre o computador do usuário (apps, arquivos,
  processos e terminal). Permanecem no host Windows.
- **MCP remoto:** ferramentas genéricas hospedadas e compartilháveis. Um serviço
  Render não pode abrir aplicativos nem acessar arquivos do PC do usuário.
- **Planejamento:** o modelo recebe a solicitação completa e constrói o plano
  antes da primeira ação. O executor valida cada chamada contra o catálogo e
  permissões; resultados inesperados podem solicitar replanejamento.
- **Resposta:** eventos de progresso e conclusão de ferramenta nunca finalizam
  a conversa. Só um evento final encerra o turno.

## Estado desta migração

### Preservado

- Agente Python existente, adaptador Ollama, STT/Whisper e protocolo de eventos.
- Núcleo C++/pybind11 e repositório PostgreSQL, como integração de persistência.
- Notas, histórico, dados de projeto, backups SQL e seis suites de testes.

### Alterado nesta etapa

- Pacote `cromos_alfa` renomeado para `cromo_term`.
- Ponte C++ e apresentação movidas para `cromo_term/infrastructure/` e
  `cromo_term/presentation/`.
- Contratos iniciais do catálogo unificado em `execution/contracts.py`.
- Nome da extensão C++ padronizado como `cromo_term_core`.
- Artefatos de build, `.pyc`, `.pyd` e logs descartáveis removidos; fontes e dados
  persistentes foram preservados.

### Migrações ainda pendentes (não fingir que já estão implementadas)

1. Migrar o laço legado para `core/` e `intelligence/` mantendo planejamento global.
2. Substituir o catálogo de ações executáveis do banco por adaptadores locais + MCP.
3. Implementar cliente MCP com descoberta, schemas, timeouts, autenticação e
   política de origem; configurar servidor remoto com segurança antes de publicar.
4. Separar persistência PostgreSQL da execução de ferramentas.
5. Migrar testes para contratos novos e validar os quatro grupos obrigatórios:
   `TESTE_CHAT`, `TESTE_LACO`, `TESTE_FERRAMENTAS`, `TESTE_MODELO`.

A migração é incremental: módulos antigos permanecem identificados como legado
até que o substituto tenha testes equivalentes. Nenhum dado persistente é removido.
