# Roadmap CROMOS_ALFA

## Agente 1: assistente do PC
1. [feito] Conferir o modelo: `llama3.2:3b` tem `tools`.
2. [feito] Ferramentas: `executar_acao` (gatilhos do banco), `ler_nota`, `salvar_nota`, `editar_nota`.
   - [falta] criar arquivo, abrir arquivo, rodar comando (cada um com confirmação).
3. [feito] Planejamento em JSON (`agente/laco.py`).
4. Laço de execução
   - [feito] executa passo a passo, para após 3 erros seguidos, confirma ações perigosas.
   - [falta] devolver o erro ao modelo para ele corrigir o passo (hoje o plano é feito uma vez só).
5. [feito] Memória em Markdown (`data/notas/`).
   - [falta] notas ligadas entre si e o agente salvar fatos novos sozinho.
6. [falta] Visão da tela: `qwen2.5vl:3b`, primeiro só `descrever_tela`; depois print, decidir, agir. Atalho de teclado antes do mouse.
7. [falta] Personalidade com LoRA (por último, só jeito de falar, sem fatos).

## Agente 2: projetos no 99Freelas
1. Ler os termos do site sobre automação e ver se há API oficial.
2. Playwright conectado ao Opera em modo de depuração, com perfil separado (login uma vez).
3. Uma aba só, um projeto por vez, com pausas e limite diário.
4. Filtrar pelo seu gosto e anotar os projetos já vistos.
5. Escrever a carta e esperar você revisar e enviar.
6. Verificação do Cloudflare: o agente para e chama você.
7. Fora de casa: aviso por bot do Telegram e envio via AnyDesk ou Chrome Remote Desktop, com o PC ligado.

## Notas de ambiente
- CPU only (Ryzen 5 5500U, 16 GB, Radeon integrada sem suporte): ficar em modelos de 3B.
- Ollama próprio em `http://127.0.0.1:11435` (`OLLAMA_HOST`).
- Um modelo carregado por vez (`OLLAMA_MAX_LOADED_MODELS=1`).