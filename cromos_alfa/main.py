import os
import sys
import time
import re
from rich.console import Console
from cromos_alfa.speech.stt import gravar_audio, transcrever_audio
from cromos_alfa.nlp.chat import chat_process
from native.memory.memory_acoes import acoes_disponiveis
from cromos_alfa.layout.estrutura import render_layout_cromos

console = Console()

def executar_acao(comando_ia: str) -> None:
    comando_ia_upper = comando_ia.upper()
    if "ACAO:" in comando_ia_upper or "ACÂO:" in comando_ia_upper:
        console.print(f"[bold #4cc2ff]⚙️ Gatilho detectado:[/bold #4cc2ff] {comando_ia}")
        acao_executada = False

        for palavra_chave, comando_sistema in acoes_disponiveis.items():
            if palavra_chave.upper() in comando_ia_upper:
                m = re.search(r"\[A[CÇ][AÃ]O:\s*(.+?)\]", comando_ia, re.IGNORECASE)
                nome = m.group(1).strip().upper() if m else None    
                comando = acoes_disponiveis.get(nome)
                console.print(f"[bold #4cc2ff]🪟 Executando:[/bold #4cc2ff] {palavra_chave} -> {comando_sistema}")
                os.system(comando)
                acao_executada = True
                break
        if not acao_executada:
            console.print("[yellow]⚠️ Ação reconhecida pela CROMOS mas não mapeada.[/yellow]")
        console.print("-" * 30)

def processar_turno_ia(texto_usuario: str) -> None:
    if not texto_usuario or not texto_usuario.strip():
        console.print("[yellow]❌ Não entendi o que você quis dizer.[/yellow]")
        time.sleep(1)
        return True
    texto_limpo = texto_usuario.strip()
    if any(
        palavra in texto_limpo.lower()
        for list_p in ["sair", "encerrar", "fechar assistente"]
        for palavra in list_p.split()
    ) : 
        console.print("[bold #4cc2ff]👋 Até logo, CROMOS está encerrando...[/bold #4cc2ff]")
        return False

    console.print("[dim bright_white]🧠 Pensando...[/dim bright_white]")
    resposta_ia = chat_process(texto_limpo)
    console.print(f"[bold #4cc2ff]CROMOS:[/bold #4cc2ff] {resposta_ia}")
    executar_acao(resposta_ia)
    return True

def fluxo_voz() -> None:
    gravar_audio()
    texto_audio = transcrever_audio()
    return processar_turno_ia(texto_audio)


def main():
    render_layout_cromos()

    while True:
        try:
            entrada = input("\x1b[38;2;76;204;255mcromos-term\x1b[0m > ").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\nEncerrando...")
            break

        if not entrada:
            continue
        elif entrada == "/cromos":
            render_layout_cromos()
        elif entrada == "/voz":
            continuar = fluxo_voz()
            if not continuar:
                break
        elif entrada == "/limpar":
            console.clear()
        elif entrada == "/sair":
            console.print("Encerrando...")
            break
        else:
            continuar = processar_turno_ia(entrada)
            if not continuar:   
                break

if __name__ == "__main__":
    main()
