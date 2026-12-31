from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _resolver_ollama_host() -> str:
    host = (os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11435").strip()
    if not host.startswith(("http://", "https://")):
        host = f"http://{host}"
    return host.rstrip("/")


def _checar_ollama() -> tuple[bool, str]:
    host = _resolver_ollama_host()
    modelo_alvo = (os.environ.get("MODELO_OLLAMA") or "llama3.2:3b").strip()
    url = f"{host}/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            dados = json.loads(resp.read().decode("utf-8", errors="replace"))
        modelos = [
            str(m.get("name", ""))
            for m in dados.get("models", [])
            if isinstance(m, dict)
        ]
        if any(modelo_alvo in n for n in modelos):
            return True, f"online em {host} ({modelo_alvo} disponível)"
        lista = ", ".join(modelos) or "nenhum"
        return True, f"online em {host} (modelos: {lista})"
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return False, f"offline em {host} ({exc})"


def _ultimo_relatorio_json(log_dir: Path) -> Path | None:
    arquivos = sorted(
        log_dir.glob("acoes_teste_*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return arquivos[0] if arquivos else None


def formatar_resumo_logs(raiz_projeto: Path | None = None) -> str:
    raiz = raiz_projeto or Path(__file__).resolve().parents[2]
    log_dir = Path(os.environ.get("CROMO_TERM_LOG_DIR") or (raiz / "logs"))
    ollama_ok, ollama_desc = _checar_ollama()

    relatorio = _ultimo_relatorio_json(log_dir)
    linhas_falha: list[str] = []
    resumo_testes = "nenhum relatório JSON encontrado"

    if relatorio and relatorio.exists():
        registros: list[dict[str, Any]] = json.loads(relatorio.read_text(encoding="utf-8"))
        total = len(registros)
        passou = sum(1 for r in registros if r.get("aprovado"))
        resumo_testes = f"{passou}/{total} aprovados ({relatorio.name})"
        for r in registros:
            if not r.get("aprovado"):
                motivo = r.get("motivo") or r.get("excecao") or "falha"
                linhas_falha.append(f"- {r.get('caso')}: {motivo}")

    agent_log = os.environ.get("CROMO_TERM_AGENT_LOG", "")
    erros_agent_log = 0
    if agent_log and Path(agent_log).exists():
        texto_log = Path(agent_log).read_text(encoding="utf-8", errors="replace")
        erros_agent_log = sum(
            1
            for linha in texto_log.splitlines()
            if any(tok in linha for tok in ("ERROR", "Traceback", "Falha", "❌", "ABORT"))
        )

    partes = [
        "Resumo do diagnóstico cromo_term:",
        f"- Ollama: {ollama_desc} ({'OK' if ollama_ok else 'ATENÇÃO'})",
        f"- Testes de ações: {resumo_testes}",
        f"- Erros no log do agente: {erros_agent_log}",
    ]
    if linhas_falha:
        partes.append("- Falhas detectadas:")
        partes.extend(linhas_falha)
    else:
        partes.append("- Falhas detectadas: nenhuma")
    return "\n".join(partes)