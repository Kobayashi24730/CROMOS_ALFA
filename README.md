# CROMOS_ALFA

Assistente de linha de comando (TUI) modular em Python 3.13 integrado a um núcleo nativo em C++ (`cromos_core` via `pybind11`), com suporte a chat via Ollama, captura e transcrição de voz (PyAudio + Whisper), contexto dinâmico com memórias persistidas em PostgreSQL e execução controlada de ações do sistema.

---

## Arquitetura e Fluxo

* **Interface e Loop Principal (`cromos_alfa/main.py`):** renderiza a interface via `rich`, gerencia o loop interativo (`texto` e `/voz`), interpreta comandos internos e extrai tags `[ACAO: NOME]` da resposta do modelo para acionar entradas mapeadas em `acoes_disponiveis` sem busca parcial por trecho.
* **Pipeline NLP e Prompt (`cromos_alfa/nlp/`):** monta as mensagens da conversa com `system_prompt(memorias)` — injetando dinamicamente as ações válidas de `acoes_disponiveis` e as memórias ativas recuperadas — e envia ao Ollama (`ollama>=0.6.2`).
* **Áudio e Transcrição (`cromos_alfa/speech/stt.py`):** grava áudio (`int16` / `paInt16`) com detecção de fala e silêncio, salva em WAV e transcreve em português com `openai-whisper`.
* **Núcleo Nativo (`cromos_core` & `native/memory/`):** extensão C++ compilada com `pybind11` e MSVC para Python 3.13 (`cromos_core.cp313-win_amd64.pyd`), além da camada de memória e mapeamento de ações (`memory_acoes.py`).

---

## Pré-requisitos

* **Python 3.13** (Windows x64)
* **Ollama** instalado e rodando localmente com o modelo configurado no projeto
* **Microsoft Visual Studio (MSVC)** com ferramentas de build C++ para compilar a extensão `cromos_core`
* **PostgreSQL** acessível (hospedado ou local) para persistência de memórias
* **FFmpeg** disponível no `PATH` caso o Whisper precise decodificar formatos adicionais de áudio

---

## Instalação

1. Clone ou acesse a pasta do projeto:

   ```powershell
   cd C:\Users\Ajent\IdeaProjects\CROMOS_ALFA