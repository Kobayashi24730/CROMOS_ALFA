import ollama
from memory.pront import system_prompt
import dotenv
import os
import json

CAMINHO_HISTORICO_JSON = "memory/historico.json"
MODELO_OLLAMA = "llama3"
LIMITE_HISTORICO = 16

def _carregar_historico() -> list[dict[str, str]]:
    if os.path.exists(CAMINHO_HISTORICO_JSON):
        try:
            with open(CAMINHO_HISTORICO_JSON, "r", encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
                if isinstance(dados, list):
                    return [
                        item for item in dados if isinstance(item, dict) and item.get("role") in ["user", "assistant"] and isinstance(item.get("content"), str)
                    ]
        except (json.JSONDecodeError, OSError):
            pass
    return []

def _salvar_historico(historico: list[dict[str, str]]) -> None:
    pasta = os.path.dirname(CAMINHO_HISTORICO_JSON)
    if pasta:
        os.makedirs(pasta, exist_ok=True)
        with open(CAMINHO_HISTORICO_JSON, "w", encoding="utf-8") as arquivo:
            json.dump(historico, arquivo, ensure_ascii=False, indent=2)

historico: list[dict[str, str]] = _carregar_historico()


def _montar_mensagens(texto_usuario: str) -> list[dict[str, str]]:
    mensagens: list[dict[str, str]] = []
    if system_prompt:
        mensagens.append({'role': 'system', 'content': str(system_prompt)})

    mensagens.extend(historico[-LIMITE_HISTORICO:])
    mensagens.append({'role': 'user', 'content': texto_usuario})
    return mensagens

def chat_process(texto_usuario: str) -> str:
    global historico

    texto_limpo = texto_usuario.strip()
    if not texto_limpo:
        return ""
    mensagens_envio = _montar_mensagens(texto_limpo)

    try:
        response = ollama.chat(model="llama3", messages=mensagens_envio)
        resposta_ia = response['message']['content'].strip()
        historico.append({'role': 'user', 'content': texto_limpo})
        historico.append({'role': 'assistant', 'content': resposta_ia})
        _salvar_historico(historico)
        return resposta_ia
    except Exception as e:
        return f"Erro ao connectar {e}"

