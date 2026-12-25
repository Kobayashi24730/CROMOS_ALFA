from typing import Callable, Optional
import ollama
from cromos_alfa.nlp.config import MODELO_OLLAMA

_MARCADORES_PLANEJADOR = ("GATILHOS_ATIVOS", "NOTAS_DISPONIVEIS", "passos")

def consultar_llm(mensagens: list[dict[str, str]], modelo: str = MODELO_OLLAMA) -> str:
    response = ollama.chat(model=modelo, messages=mensagens)
    return response["message"]["content"].strip()

def _eh_chamada_planejador(system: str, user: str) -> bool:
    sys_low = (system or "").lower()
    if "planejador" in sys_low and "json" in sys_low:
        return True
    return any(marcador in user for marcador in _MARCADORES_PLANEJADOR)

def criar_gerador_texto(
    modelo: str = MODELO_OLLAMA,
    *,
    forcar_json_planejador: bool = True,
    temperature: Optional[float] = None,
) -> Callable[[str, str], str]:
    #? Retorna um callable gerar_texto(system, user) -> str compatível com rodar_laco_agente.

    def gerar_texto(system: str, user: str) -> str:
        mensagens = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

        usar_json = forcar_json_planejador and _eh_chamada_planejador(system, user)
        kwargs: dict[str, object] = {
            "model": modelo,
            "messages": mensagens,
        }

        if usar_json:
            kwargs["format"] = "json"
        if temperature is not None:
            kwargs["options"] = {"temperature": temperature}

        response = ollama.chat(**kwargs)
        conteudo = response.get("message", {}).get("content", "")
        return str(conteudo).strip()
    return gerar_texto