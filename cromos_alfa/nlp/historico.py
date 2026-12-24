import json
from pathlib import Path
from typing import Any, Optional
from cromos_alfa.nlp.config import CAMINHO_HISTORICO_JSON
from cromos_alfa.nlp.runtime import obter_runtime


def carregar_historico_json() -> list[dict[str, str]]:
    if CAMINHO_HISTORICO_JSON.exists():
        try:
            with CAMINHO_HISTORICO_JSON.open("r", encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
                if isinstance(dados, list):
                    return [
                        item for item in dados
                        if isinstance(item, dict)
                        and item.get("role") in ("user", "assistant")
                        and isinstance(item.get("content"), str)
                    ]
        except (json.JSONDecodeError, OSError):
            pass
    return []


def salvar_historico_json(historico_atual: list[dict[str, str]]) -> None:
    try:
        CAMINHO_HISTORICO_JSON.parent.mkdir(parents=True, exist_ok=True)
        with CAMINHO_HISTORICO_JSON.open("w", encoding="utf-8") as arquivo:
            json.dump(historico_atual, arquivo, ensure_ascii=False, indent=2)
    except OSError:
        pass


def normalizar_mensagens_db(rows: Any, limite: int = 20) -> list[dict[str, str]]:
    if not rows:
        return []

    normalizadas: list[dict[str, str]] = []
    for item in rows:
        if isinstance(item, dict):
            role = item.get("role") or item.get("papel") or "user"
            content = item.get("content") or item.get("conteudo") or item.get("texto") or ""
        else:
            role = getattr(item, "role", None) or getattr(item, "papel", "user")
            content = (
                getattr(item, "content", None)
                or getattr(item, "conteudo", None)
                or getattr(item, "texto", "")
            )

        if content:
            normalizadas.append({"role": str(role), "content": str(content)})
    return normalizadas[-limite:] if limite > 0 else normalizadas


def carregar_historico_json_fallback(caminho_json: Path, limite: int = 20) -> list[dict[str, str]]:
    if not caminho_json.exists():
        return []
    try:
        dados = json.loads(caminho_json.read_text(encoding="utf-8"))
    except Exception:
        return []

    if isinstance(dados, dict):
        dados = dados.get("mensagens", [])
    if not isinstance(dados, list):
        return []
    return normalizar_mensagens_db(dados, limite=limite)


def obter_historico_ollama(
    sessao_id: str,
    runtime: Optional[Any] = None,
    caminho_json_fallback: Optional[Path] = None,
    limite: int = 20,
) -> list[dict[str, str]]:
    rt = runtime if runtime is not None else obter_runtime()

    if rt is not None and getattr(rt, "mensagens", None) is not None and sessao_id:
        try:
            rows = rt.mensagens.listar(sessao_id)
            historico_db = normalizar_mensagens_db(rows, limite=limite)
            if historico_db:
                return historico_db
        except Exception:
            pass

    if caminho_json_fallback is not None:
        return carregar_historico_json_fallback(caminho_json_fallback, limite=limite)

    return []
