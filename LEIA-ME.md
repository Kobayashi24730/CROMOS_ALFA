# Fases A + B (risco/canal + pacote de projetos)

Extraia na raiz do projeto (CROMOS_ALFA), aceitando substituir os 3 arquivos existentes:
`acoes/executor.py`, `agente/ferramentas.py`, `agente/registro_padrao.py`.

Novos: `agente/risco.py`, `agente/canal.py`, `agente/pacotes/{__init__,projetos}.py`,
`testes/test_05_risco_canal.py`, `testes/test_06_projetos.py`.

Testar:
    & $PenvPy -X utf8 testes\test_05_risco_canal.py
    & $PenvPy -X utf8 testes\test_06_projetos.py

## .env (opcional)
    PACOTES=projetos            # pacotes de ferramentas (padrão: projetos)
    PASTA_PROJETOS=C:\Users\Ajent\cromos_projetos   # padrão: data\projetos
    MODELO_CODIGO=              # modelo usado por gerar_codigo (padrão: MODELO_OLLAMA)
    AUDITORIA=1                 # grava data\auditoria.jsonl (uma linha por execução)

## Frases para testar no terminal
    crie um projeto chamado meu-site
    escreva um arquivo index.html no projeto meu-site com uma página de boas-vindas
    gere o css style.css do projeto meu-site com tema escuro
    abra o projeto meu-site no vscode
    inicie o servidor do projeto meu-site      (pede confirmação)

## Regras de segurança
- risco: leitura | escrita_sandbox | executa | externo. Banco só ELEVA. 'externo' confirma sempre.
- origem "remoto" (futuro Telegram/X) só dispara leitura e escrita_sandbox.
- confirmações vão para o canal ativo (terminal por padrão): `agente/canal.py`.
- projetos: nomes/caminhos validados, só extensões de código, sem symlink, sem shell livre.
- gerar_codigo envia o pedido e o index.html do projeto ao modelo configurado (se for
  OpenRouter, isso sai da sua máquina; não coloque dados pessoais nos projetos).
