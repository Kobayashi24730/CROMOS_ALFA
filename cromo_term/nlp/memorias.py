import json
from typing import Optional
from cromo_term.infrastructure.cpp_bridge import CromoTermRuntime
from cromo_term.nlp.config import CAMINHO_MEMORIA_JSON, console


def buscar_memorias_json_fallback() -> list[str]:
    if not CAMINHO_MEMORIA_JSON.exists():
        return []
    try:
        raw = json.loads(CAMINHO_MEMORIA_JSON.read_text(encoding="utf-8"))
        itens = raw.get("memorias", []) if isinstance(raw, dict) else raw
        if not isinstance(itens, list):
            return []
        fatos: list[str] = []
        for item in itens:
            if isinstance(item, str) and item.strip():
                fatos.append(item.strip())
            elif isinstance(item, dict):
                for chave in ("conteudo", "fato", "memoria", "texto", "valor"):
                    val = item.get(chave)
                    if isinstance(val, str) and val.strip():
                        fatos.append(val.strip())
                        break
        return fatos
    except (OSError, json.JSONDecodeError):
        return []


def buscar_memorias_ativas(rt: Optional[CromoTermRuntime]) -> list[str]:
    if rt is not None:
        try:
            memorias_db = [
                m.conteudo.strip()
                for m in rt.memorias.listar_ativas()
                if getattr(m, "conteudo", "").strip()
            ]
            if memorias_db:
                return memorias_db[:15]
        except Exception as e:
            console.print(f"[yellow]⚠️ Falha ao ler memórias do banco, usando fallback JSON: {e}[/yellow]")
    return buscar_memorias_json_fallback()