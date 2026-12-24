import os
import re
import shlex
import subprocess
import webbrowser
from cromos_alfa.acoes.busca import deve_resolver_busca, extrair_termo_busca, resolver_url_busca
from cromos_alfa.nlp.config import console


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


def executar_acao_tipada(
    tipo_acao: str,
    alvo: str,
    texto_ia: str,
    entrada_usuario: str,
    gatilho: str = "",
    ja_confirmado: bool = False,
) -> None:
    tipo = (tipo_acao or "").strip().lower()
    alvo_limpo = (alvo or "").strip()
    if not alvo_limpo:
        console.print("[yellow]⚠️ Ação sem alvo configurado.[/yellow]")
        return

    if tipo == "abrir_url":
        url = alvo_limpo
        if deve_resolver_busca(gatilho, alvo_limpo):
            termo = extrair_termo_busca(texto_ia, entrada_usuario)
            url = resolver_url_busca(alvo_limpo, termo, gatilho=gatilho)
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"
        console.print(f"[bold #4cc2ff]🌐 Abrindo URL:[/bold #4cc2ff] {url}")
        webbrowser.open(url)
        return

    if tipo == "exec_app":
        console.print(f"[bold #4cc2ff]🪟 Abrindo app:[/bold #4cc2ff] {alvo_limpo}")
        try:
            if os.path.exists(alvo_limpo) and " " not in alvo_limpo:
                os.startfile(alvo_limpo)
            else:
                subprocess.Popen(shlex.split(alvo_limpo, posix=False), shell=False)
        except OSError:
            subprocess.Popen(alvo_limpo, shell=True)
        return

    if tipo == "comando_sistema":
        if not ja_confirmado and re.search(r"\b(shutdown|restart|del|rmdir|format)\b", alvo_limpo, re.IGNORECASE):
            if not confirmar_execucao_acao(gatilho or "COMANDO", alvo_limpo, "comando destrutivo"):
                return
        console.print(f"[bold #4cc2ff]⚙️ Comando:[/bold #4cc2ff] {alvo_limpo}")

        alvo_sem_start = re.sub(r"^start\s+(?:/[a-z]+\s+)*", "", alvo_limpo, flags=re.IGNORECASE).strip()

        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", alvo_sem_start):
            try:
                os.startfile(alvo_sem_start)
                return
            except OSError as e:
                console.print(f"[yellow]⚠️ Falha no startfile ('{alvo_sem_start}'), tentando shell: {e}[/yellow]")

        try:
            args = shlex.split(alvo_sem_start, posix=False)
            if not args:
                return
            if args[0].lower().endswith((".msc", ".cpl", ".lnk")):
                os.startfile(args[0])
                return
            subprocess.Popen(args, shell=False)
            return
        except OSError as e:
            console.print(f"[yellow]⚠️ Popen falhou, tentando fallback shell: {e}[/yellow]")

        try:
            subprocess.Popen(alvo_limpo, shell=True)
        except OSError as e:
            console.print(f"[red]❌ Falha ao executar comando '{alvo_limpo}': {e}[/red]")
        return 
    console.print(f"[yellow]⚠️ Tipo de ação desconhecido: '{tipo_acao}'[/yellow]")