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

def chat_process(Texto_usuario):
    global historico
    historico.append({'role': 'user', 'content': Texto_usuario})
    try:
        response = ollama.chat(model="llama3", messages=historico)
        resposta_ia = response['message']['content']
        historico.append({'role': 'assistant', 'content': resposta_ia})
        return resposta_ia
    except Exception as e:
        return f"Erro ao connectar ollama {e}"

