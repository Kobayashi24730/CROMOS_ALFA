from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _checar_ollama() -> tuple[bool, str]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.5) as resp:
            dados = json.loads(resp.read().decode("utf-8", errors="replace"))
        modelos = [m.get("name", "") for m in dados.get("models", []) if isinstance(m, dict)]
        if any("llama3.2:3b" in n for n in modelos):
            return True, "online (llama3.2:3b disponível)"
        return True, f"online (modelos: {', '.join(modelos) or 'nenhum'})"
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return False, f"offline ({exc})"


def _ultimo_relatorio_json(log_dir: Path) -> Path | None:
    arquivos = sorted(log_dir.glob("acoes_teste_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    return arquivos[0] if arquivos else None


def formatar_resumo_logs(raiz_projeto: Path | None = None) -> str:
    raiz = raiz_projeto or Path(__file__).resolve().parents[2]
    log_dir = Path(os.environ.get("CROMOS_LOG_DIR") or (raiz / "logs"))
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
                linhas_falha.append(f"- {r.get('caso')}: {r.get('motivo') or r.get('excecao')}")

    agent_log = os.environ.get("CROMOS_AGENT_LOG", "")
    erros_agent_log = 0
    if agent_log and Path(agent_log).exists():
        texto_log = Path(agent_log).read_text(encoding="utf-8", errors="replace")
        erros_agent_log = sum(
            1 for l in texto_log.splitlines()
            if any(tok in l for tok in ("ERROR", "Traceback", "Falha", "❌", "ABORT"))
        )

    partes = [
        "Resumo do diagnóstico CROMOS_ALFA:",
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