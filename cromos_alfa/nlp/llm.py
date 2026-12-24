import ollama
from cromos_alfa.nlp.config import MODELO_OLLAMA


def consultar_llm(mensagens: list[dict[str, str]], modelo: str = MODELO_OLLAMA) -> str:
    response = ollama.chat(model=modelo, messages=mensagens)
    return response["message"]["content"].strip()
