import time
from rich.console import Console
from cromos_alfa.acoes import chat_process_sys_acao
from cromos_alfa.layout.estrutura import render_layout_cromos
from cromos_alfa.nlp.chat import chat_process
from cromos_alfa.nlp.runtime import obter_runtime

try:
    from cromos_alfa.speech.stt import gravar_audio, transcrever_audio
except ImportError as e:
    print(f"[bold #4cc2ff] Erro {e}...[/bold #4cc2ff]")
    gravar_audio = None
    transcrever_audio = None

console = Console()


def executar_acao(texto_ia: str) -> None:
    if not texto_ia or not texto_ia.strip():
        return
    chat_process_sys_acao(texto_ia)
    console.print("-" * 30)


def processar_turno_ia(texto_usuario: str) -> bool:
    if not texto_usuario or not texto_usuario.strip():
        console.print("[yellow]❌ Não entendi o que você quis dizer.[/yellow]")
        time.sleep(1)
        return True

    texto_limpo = texto_usuario.strip()
    if any(
        palavra in texto_limpo.lower()
        for list_p in ["sair", "encerrar", "fechar assistente"]
        for palavra in list_p.split()
    ):
        console.print("[bold #4cc2ff]👋 Até logo, CROMOS está encerrando...[/bold #4cc2ff]")
        return False

    console.print("[dim bright_white]🧠 Pensando...[/dim bright_white]")
    resposta_ia = chat_process(texto_limpo)
    console.print(f"[bold #4cc2ff]CROMOS:[/bold #4cc2ff] {resposta_ia}")
    executar_acao(resposta_ia)
    return True


def fluxo_voz() -> bool:
    if gravar_audio is None or transcrever_audio is None:
        console.print("[yellow]⚠️ Módulo de voz não disponível neste ambiente.[/yellow]")
        return True
    gravar_audio()
    texto_audio = transcrever_audio()
    return processar_turno_ia(texto_audio)


def main() -> None:
    render_layout_cromos(obter_runtime())

    while True:
        try:
            entrada = input("\x1b[38;2;76;204;255mcromos-term\x1b[0m > ").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\nEncerrando...")
            break

        if not entrada:
            continue
        if entrada == "/cromos":
            render_layout_cromos(obter_runtime())
        elif entrada == "/voz":
            if not fluxo_voz():
                break
        elif entrada == "/limpar":
            console.clear()
        elif entrada == "/sair":
            console.print("Encerrando...")
            break
        else:
            if not processar_turno_ia(entrada):
                break


if __name__ == "__main__":
    main()