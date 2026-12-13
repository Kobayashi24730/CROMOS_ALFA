# CROMOS_ALFA

Assistente de linha de comando / TUI com núcleo nativo em C++ (`cromos_core` + `libpqxx`) e camada de interação em Python.

> **Importante:** antes de executar o assistente, você **precisa compilar o módulo nativo `cromos_core`** (em `native/memory/`) para que o Python consiga importá-lo.

## 1. Pré-requisitos
- Python 3.13+
- Compilador C++17 (MSVC no Windows, `g++`/`clang++` no Linux/macOS)
- CMake 3.16+ e `libpqxx` instalado
- Acesso a um banco PostgreSQL (hospedado atualmente; configurável para local no futuro)

## 2. Configuração do ambiente
1. Instale as dependências Python:
   ```bash
   pip install -r requirements.txt