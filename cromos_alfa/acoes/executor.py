import os
import re
import shlex
import subprocess
import webbrowser
from typing import Any
from urllib.parse import quote_plus

from cromos_alfa.acoes.busca import (
    deve_resolver_busca,
    extrair_termo_busca,
    resolver_url_busca,
)
from cromos_alfa.nlp.config import console

_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z0-9_]+\}")
_COMANDO_DESTRUTIVO_RE = re.compile(
    r"\b("
    r"shutdown|restart|del|erase|rmdir|rd|format|"
    r"taskkill|remove-item|ri|clear-content|diskpart|bcdedit|cipher"
    r")\b",
    flags=re.IGNORECASE,
)


def confirmar_execucao_acao(nome: str, alvo: str, motivo: str) -> bool:
    console.print(f"[yellow]⚠️ Confirmação necessária para '{nome}' ({motivo}): {alvo}[/yellow]")
    try:
        resp = input(f"Confirmar execução de '{nome}' [s/N]? ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        console.print("[yellow]Cancelado.[/yellow]")
        return False

    if resp not in ("s", "sim"):
        console.print("[yellow]Cancelado.[/yellow]")
        return False
    return True


def _url_tem_query_vazia(url: str) -> bool:
    if _PLACEHOLDER_RE.search(url):
        return True
    if re.search(r"(?:[?&](?:q|query|search_query|k|text))=($|&)", url, flags=re.IGNORECASE):
        return True
    return False


def _extrair_termo_local(texto_ia: str, entrada_usuario: str) -> str:
    for base in (entrada_usuario or "", texto_ia or ""):
        limpo = base.strip()
        if not limpo:
            continue
        m = re.search(
            r"\b(?:pesquisa(?:r)?|busca(?:r)?|procura(?:r)?)\s+(?:no\s+youtube\s+)?(?:por\s+)?(.+)$",
            limpo,
            flags=re.IGNORECASE,
        )
        if m:
            termo = m.group(1).strip().strip('"').strip("'")
            if termo.lower() not in {"", "{termo}", "termo", "none", "null"}:
                return termo
    return ""


def executar_acao_tipada(
    tipo_acao: str,
    alvo: str,
    texto_ia: str,
    entrada_usuario: str,
    gatilho: str = "",
    ja_confirmado: bool = False,
) -> dict[str, Any]:
    tipo = (tipo_acao or "").strip().lower()
    alvo_limpo = (alvo or "").strip()

    if not alvo_limpo and tipo in {"abrir_url", "pesquisar", "navegar"}:
        return {"ok": False, "texto": "alvo vazio para acao web"}

    if tipo in {"abrir_url", "pesquisar", "navegar"}:
        url = alvo_limpo

        if deve_resolver_busca(gatilho, alvo_limpo):
            # Prioriza o termo já extraído pelo adaptador do chat.py.
            termo_direto = (texto_ia or "").strip().strip('"').strip("'")

            if termo_direto and termo_direto.lower() not in {
                "{termo}",
                "termo",
                "none",
                "null",
            }:
                termo = termo_direto
            else:
                termo = (extrair_termo_busca(texto_ia, entrada_usuario) or "").strip()

            if not termo or termo.lower() in {"{termo}", "termo", "none", "null"}:
                termo = _extrair_termo_local(texto_ia, entrada_usuario)

            # Remove indicação da plataforma caso ainda esteja presente.
            termo = re.sub(r"\s+(?:no|na)\s+youtube\s*$", "", termo, flags=re.IGNORECASE).strip()
            if not termo:
                return {"ok": False, "texto": f"termo de busca ausente para '{gatilho or tipo}'"}

            url = resolver_url_busca(alvo_limpo, termo, gatilho=gatilho)
            if _PLACEHOLDER_RE.search(url):
                url = _PLACEHOLDER_RE.sub(quote_plus(termo), url)

        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"

        if _url_tem_query_vazia(url):
            return {"ok": False, "texto": f"URL de busca incompleta: {url}"}

        console.print(f"[bold #4cc2ff]🌐 Abrindo URL:[/bold #4cc2ff] {url}")
        webbrowser.open(url)
        return {"ok": True, "texto": f"URL aberta: {url}"}

    if tipo == "exec_app":
        if not alvo_limpo:
            return {"ok": False, "texto": "alvo vazio para exec_app"}

        console.print(f"[bold #4cc2ff]🪟 Abrindo app:[/bold #4cc2ff] {alvo_limpo}")
        try:
            if os.path.exists(alvo_limpo) and " " not in alvo_limpo:
                os.startfile(alvo_limpo)
                return {"ok": True, "texto": f"App aberto: {alvo_limpo}"}
            subprocess.Popen(shlex.split(alvo_limpo, posix=False), shell=False)
            return {"ok": True, "texto": f"App iniciado: {alvo_limpo}"}
        except OSError as e_popen:
            try:
                subprocess.Popen(alvo_limpo, shell=True)
                return {"ok": True, "texto": f"App iniciado via shell: {alvo_limpo}"}
            except OSError as e_shell:
                msg = f"Falha ao abrir app '{alvo_limpo}': {e_shell or e_popen}"
                console.print(f"[red]❌ {msg}[/red]")
                return {"ok": False, "texto": msg}

    if tipo == "comando_sistema":
        if not alvo_limpo:
            return {"ok": False, "texto": "alvo vazio para comando_sistema"}

        if not ja_confirmado and _COMANDO_DESTRUTIVO_RE.search(alvo_limpo):
            if not confirmar_execucao_acao(
                gatilho or "COMANDO", alvo_limpo, "comando destrutivo"
            ):
                return {"ok": False, "texto": "cancelado"}

        console.print(f"[bold #4cc2ff]⚙️ Comando:[/bold #4cc2ff] {alvo_limpo}")
        alvo_sem_start = re.sub(
            r"^start\s+(?:/[a-z]+\s+)*", "", alvo_limpo, flags=re.IGNORECASE
        ).strip()

        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", alvo_sem_start):
            try:
                os.startfile(alvo_sem_start)
                return {"ok": True, "texto": f"URI aberta: {alvo_sem_start}"}
            except OSError as e:
                console.print(
                    f"[yellow]⚠️ Falha no startfile ('{alvo_sem_start}'), tentando shell: {e}[/yellow]"
                )

        try:
            args = shlex.split(alvo_sem_start, posix=False)
            if not args:
                return {"ok": False, "texto": "comando vazio"}
            if args[0].lower().endswith((".msc", ".cpl", ".lnk")):
                os.startfile(args[0])
                return {"ok": True, "texto": f"Atalho aberto: {args[0]}"}
            subprocess.Popen(args, shell=False)
            return {"ok": True, "texto": f"Comando iniciado: {alvo_sem_start}"}
        except OSError as e:
            console.print(f"[yellow]⚠️ Popen falhou, tentando fallback shell: {e}[/yellow]")

        try:
            subprocess.Popen(alvo_limpo, shell=True)
            return {"ok": True, "texto": f"Comando iniciado via shell: {alvo_limpo}"}
        except OSError as e:
            msg = f"Falha ao executar comando '{alvo_limpo}': {e}"
            console.print(f"[red]❌ {msg}[/red]")
            return {"ok": False, "texto": msg}

    msg = f"Tipo de ação desconhecido: '{tipo_acao}'"
    console.print(f"[yellow]⚠️ {msg}[/yellow]")
    return {"ok": False, "texto": msg}