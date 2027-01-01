import os
from typing import Any, Callable, Optional
try:
    import ollama
except ImportError:  # permite importar utilitários sem o cliente instalado
    ollama = None  # type: ignore[assignment]
import requests
import time
import random

from cromo_term.nlp.config import (
    MODELO_OLLAMA,
    OLLAMA_HOST,
    OLLAMA_KEEP_ALIVE,
    OLLAMA_NUM_CTX,
    OLLAMA_TIMEOUT,
)

#? Chamadas estruturadas (planejador/seletor/extrator) pedem JSON. Os
#? marcadores sao os campos do pedido, nao listas de ferramentas.
_MARCADORES_PLANEJADOR = ("PEDIDO:", "CONVERSA_RECENTE:", "PASSO_ATUAL:", "FERRAMENTAS_CANDIDATAS:", "FATOS_CONHECIDOS:", '"passos"', '"ferramenta"')
_CLIENTES_CACHE: dict[tuple[str, float], Any] = {}
OPENROUTER_BASE_URL_PADRAO = "https://openrouter.ai/api/v1"
OPENROUTER_MODELO_PADRAO = "openrouter/free"

#? padrão do provedor
def _provedor_ativo() -> str:
    return (os.getenv("LLM_PROVIDER") or "ollama").strip().lower()

def _resolver_host(host: Optional[str] = None) -> str:
    env_host = os.getenv("OLLAMA_HOST")
    return (host or env_host or OLLAMA_HOST or "http://127.0.0.1:11434").strip()

def _int_env(nome: str, padrao: int) -> int:
    #? Lê um inteiro do ambiente sem interromper o programa por configuração inválida.
    try:
        valor = int(os.getenv(nome, str(padrao)))
        return max(1, valor)
    except (TypeError, ValueError):
        return padrao

def _extrair_conteudo_openrouter(data: dict[str, Any]) -> str:
    choices = data.get("choices") or []

    if not choices:
        return ""

    mensagem = (choices[0] or {}).get("message") or {}
    conteudo = mensagem.get("content")

    if isinstance(conteudo, str):
        return conteudo.strip()
    if isinstance(conteudo, list):
        partes = []
        for item in conteudo:
            if isinstance(item, dict):
                texto = item.get("text") or item.get("texto")
                if texto:
                    partes.append(str(texto))

        return "\n".join(partes).strip()
    return ""

def _obter_cliente(host: Optional[str] = None, timeout: Optional[float] = None) -> Any:
    if ollama is None:
        raise RuntimeError("Cliente Ollama ausente. Instale as dependências do projeto.")
    host_efetivo = (host or os.getenv("OLLAMA_HOST") or OLLAMA_HOST or "http://127.0.0.1:11434").strip()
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

def _extrair_conteudo_ollama(response: Any) -> str:
    if isinstance(response, dict):
        msg = response.get("message") or {}
        return str(msg.get("content") or "").strip()
    msg = getattr(response, "message", None)
    if msg is not None: 
        return str(getattr(msg, "content", "") or "").strip()
    return ""

def _eh_chamada_planejador(system: str, user: str) -> bool:
    sys_low = (system or "").lower()
    #? A resposta final ao usuario e texto livre, mesmo que o payload cite "ferramenta"/"passos".
    if "[resposta_final]" in sys_low:
        return False   
    if ("planejador" in sys_low or "seletor" in sys_low) and "json" in sys_low:
        return True
    return any(marcador in user for marcador in _MARCADORES_PLANEJADOR)

def _resolver_modelo_openrouter(modelo: Optional[str]) -> str:
    env_model = (os.getenv("OPENROUTER_MODEL") or "").strip()
    if env_model:
        return env_model
    if modelo and "/" in modelo:
        return modelo.strip()
    return OPENROUTER_MODELO_PADRAO

def _chamar_openrouter(
    mensagens: list[dict[str, str]],
    *,
    modelo: Optional[str] = None,
    temperature: Optional[float] = None,
    max_tokens: Optional[int] = None,
    forcar_json: bool = False,
    timeout: Optional[float] = None,
) -> str:
    api_key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY não configurada no ambiente.")

    base_url = (os.getenv("OPENROUTER_BASE_URL") or OPENROUTER_BASE_URL_PADRAO).strip().rstrip("/")
    timeout_efetivo = float(timeout if timeout is not None else OLLAMA_TIMEOUT)

    headers: dict[str, str] = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if referer := (os.getenv("OPENROUTER_REFERER") or "").strip():
        headers["HTTP-Referer"] = referer
    if title := (os.getenv("OPENROUTER_TITLE") or "").strip():
        headers["X-OpenRouter-Title"] = title

    #? limite de tokens
    if forcar_json:
        limite_tokens = _int_env("OPENROUTER_JSON_MAX_TOKENS", 600 )
        limite_retry = _int_env("OPENROUTER_JSON_RETRY_MAX_TOKENS", max(limite_tokens * 2, limite_tokens + 256))
    else:
        limite_tokens = max_tokens
        limite_retry = _int_env("OPENROUTER_RETRY_MAX_TOKENS", 1200)

    if max_tokens is not None:
        limite_tokens = int(max_tokens)

    #? payload 
    payload: dict[str, Any] = {
        "model": _resolver_modelo_openrouter(modelo),
        "messages": list(mensagens),
    }
    if temperature is not None:
        payload["temperature"] = float(temperature)
    if limite_tokens is not None:
        payload["max_tokens"] = int(limite_tokens)
    if forcar_json:
        payload["response_format"] = {"type": "json_object"}

    url = f"{base_url}/chat/completions"
    max_tentativas_429 = _int_env("OPENROUTER_429_RETRIES", 4)
    backoff_base = float(os.getenv("OPENROUTER_429_BACKOFF", "2.0"))

    def enviar_com_retry(dados: dict[str, Any]) -> tuple[requests.Response, dict[str, Any]]:
        atual = dict(dados)
        resp = requests.post(url, headers=headers, json=atual, timeout=timeout_efetivo)

        if resp.status_code == 400 and "response_format" in atual:
            atual.pop("response_format", None)
            resp = requests.post(url, headers=headers, json=atual, timeout=timeout_efetivo)

        for tentativa in range(max_tentativas_429):
            if resp.status_code not in (429, 500, 502, 503, 504):
                break
            retry_after = resp.headers.get("Retry-After")
            try:
                espera = float(retry_after) if retry_after else backoff_base * (2 ** tentativa)
            except ValueError:
                espera = backoff_base * (2 ** tentativa)
            espera = min(espera, 30.0) + random.uniform(0.0, 0.5)
            time.sleep(espera)
            resp = requests.post(url, headers=headers, json=atual, timeout=timeout_efetivo)

        return resp, atual

    #? primeira tentativa
    resp, payload_atual = enviar_com_retry(payload)
    resp.raise_for_status()
    data = resp.json()
    conteudo = _extrair_conteudo_openrouter(data)

    #? retry para resposta vazia
    if not conteudo:
        tokens_atuais = int(payload_atual.get("max_tokens") or limite_retry)
        novo_limite = max(limite_retry, tokens_atuais * 2, tokens_atuais + 256)
        payload_retry = dict(payload_atual)
        payload_retry["max_tokens"] = novo_limite
        resp_retry, _ = enviar_com_retry(payload_retry)
        resp_retry.raise_for_status()
        data_retry = resp_retry.json()
        conteudo = _extrair_conteudo_openrouter(data_retry)

    return conteudo

def consultar_llm(
    mensagens: list[dict[str, str]],
    modelo: str = MODELO_OLLAMA,
    *,
    temperature: Optional[float] = None,
    num_ctx: Optional[int] = None,
    keep_alive: Optional[str] = None,
    host: Optional[str] = None,
) -> str:
    if _provedor_ativo() == "openrouter":
        return _chamar_openrouter(
            mensagens,
            modelo=modelo,
            temperature=temperature,
        )
    
    cliente = _obter_cliente(host=host)
    response = cliente.chat(
        model=modelo or MODELO_OLLAMA,
        messages=list(mensagens),
        keep_alive=keep_alive if keep_alive is not None else OLLAMA_KEEP_ALIVE,
        options=_montar_opcoes(temperature=temperature, num_ctx=num_ctx),
    )
    return _extrair_conteudo_ollama(response)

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
        if _provedor_ativo() == "openrouter":
            return _chamar_openrouter(
                mensagens,
                modelo=modelo,
                temperature=temperature,
                forcar_json=usar_json,
            )
        kwargs: dict[str, Any] = {
            "model": modelo or MODELO_OLLAMA,
            "messages": mensagens,
            "keep_alive": keep_alive if keep_alive is not None else OLLAMA_KEEP_ALIVE,
            "options": _montar_opcoes(temperature=temperature, num_ctx=num_ctx),
        }

        if usar_json:
            kwargs["format"] = "json"
            # Limite configurável para respostas estruturadas.
            limite_json = _int_env("OLLAMA_JSON_MAX_TOKENS", 512)
            kwargs["options"] = {**kwargs["options"], "num_predict": limite_json}

        timeout_json = _int_env("OLLAMA_JSON_TIMEOUT", 150)
        cliente = _obter_cliente(host=host, timeout=timeout_json if usar_json else None)
        response = cliente.chat(**kwargs)
        return _extrair_conteudo_ollama(response)
    return gerar_texto