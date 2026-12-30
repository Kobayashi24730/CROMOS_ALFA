import os
from typing import Any, Callable, Optional
import ollama

from cromos_alfa.nlp.config import (
    MODELO_OLLAMA,
    OLLAMA_HOST,
    OLLAMA_KEEP_ALIVE,
    OLLAMA_NUM_CTX,
    OLLAMA_TIMEOUT,
)

#? Chamadas estruturadas (planejador/seletor/extrator) pedem JSON. Os
#? marcadores sao os campos do pedido, nao listas de ferramentas.
_MARCADORES_PLANEJADOR = ("PEDIDO:", "CONVERSA_RECENTE:", "PASSO_ATUAL:", "FERRAMENTAS_CANDIDATAS:", "FATOS_CONHECIDOS:", '"passos"', '"ferramenta"')
_CLIENTES_CACHE: dict[tuple[str, float], ollama.Client] = {}

def _resolver_host(host: Optional[str] = None) -> str:
    env_host = os.getenv("OLLAMA_HOST")
    return (host or env_host or OLLAMA_HOST or "http://127.0.0.1:11434").strip()

def _obter_cliente(host: Optional[str] = None, timeout: Optional[float] = None) -> ollama.Client:
    import os as _os

    host_efetivo = (host or _os.getenv("OLLAMA_HOST") or OLLAMA_HOST or "http://127.0.0.1:11434").strip()
    timeout_efetivo = float(timeout if timeout is not None else OLLAMA_TIMEOUT)
    chave = (host_efetivo, timeout_efetivo)

    cliente = _CLIENTES_CACHE.get(chave)
    if cliente is None:
        cliente = ollama.Client(host=host_efetivo, timeout=timeout_efetivo)
        _CLIENTES_CACHE[chave] = cliente
    return cliente

def _montar_opcoes(temperature: Optional[float] = None, num_ctx: Optional[int] = None) -> dict[str, Any]:
    opcoes: dict[str, Any] = {
        "num_ctx": int(num_ctx if num_ctx is not None else OLLAMA_NUM_CTX),
    }
    if temperature is not None:
        opcoes["temperature"] = float(temperature)
    return opcoes

def _extrair_conteudo(response: Any) -> str:
    if isinstance(response, dict):
        msg = response.get("message") or {}
        return str(msg.get("content") or "").strip()
    msg = getattr(response, "message", None)
    if msg is not None:
        return str(getattr(msg, "content", "") or "").strip()
    return ""

def consultar_llm(
    mensagens: list[dict[str, str]],
    modelo: str = MODELO_OLLAMA,
    *,
    temperature: Optional[float] = None,
    num_ctx: Optional[int] = None,
    keep_alive: Optional[str] = None,
    host: Optional[str] = None,
) -> str:
    cliente = _obter_cliente(host=host)
    response = cliente.chat(
        model=modelo or MODELO_OLLAMA,
        messages=list(mensagens),
        keep_alive=keep_alive if keep_alive is not None else OLLAMA_KEEP_ALIVE,
        options=_montar_opcoes(temperature=temperature, num_ctx=num_ctx),
    )
    return _extrair_conteudo(response)

def _eh_chamada_planejador(system: str, user: str) -> bool:
    sys_low = (system or "").lower()
    if ("planejador" in sys_low or "seletor" in sys_low) and "json" in sys_low:
         return True
    return any(marcador in user for marcador in _MARCADORES_PLANEJADOR)

def criar_gerador_texto(
    modelo: str = MODELO_OLLAMA,
    *,
    forcar_json_planejador: bool = True,
    temperature: Optional[float] = None,
    num_ctx: Optional[int] = None,
    keep_alive: Optional[str] = None,
    host: Optional[str] = None,
) -> Callable[[str, str], str]:
    #? Retorna um callable gerar_texto(system, user) -> str compatível com rodar_laco_agente.

    def gerar_texto(system: str, user: str) -> str:
        mensagens = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

        usar_json = forcar_json_planejador and _eh_chamada_planejador(system, user)
        kwargs: dict[str, Any] = {
            "model": modelo or MODELO_OLLAMA,
            "messages": mensagens,
            "keep_alive": keep_alive if keep_alive is not None else OLLAMA_KEEP_ALIVE,
            "options": _montar_opcoes(temperature=temperature, num_ctx=num_ctx),
        }

        if usar_json:
            kwargs["format"] = "json"
            #? JSON estruturado e curto: limita a saida (no 3B em CPU cada token custa ~0,25 s)
            kwargs["options"] = {**kwargs["options"], "num_predict": 200}

        cliente = _obter_cliente(host=host)
        response = cliente.chat(**kwargs)
        return _extrair_conteudo(response)
    return gerar_texto