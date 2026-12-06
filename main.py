import os
import sys
import time
from speech.stt import gravar_audio, transcrever_audio
from nlp.chat import chat_process
from memory.memory_acoes import acoes_disponiveis
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
import cromos_core

console = Console()

def render_layout_cromos() -> None:
    console.clear()
    status = cromos_core.status_cromos()
    total = cromos_core.somar_metricas(10, 15)
    tabela = Table(show_header=True, box=None, padding=(0,1))
    tabela.add_row("[bold green]Status[/bold green]", "Online")
    tabela.add_row("[bold yellow]Núcleo C++[/bold yellow]", status)
    tabela.add_row("[bold cyan]Métrica[/bold cyan]", str(total))
    tabela.add_row("[bold magenta]Saída[/bold magenta]", "Digite /sair para encerrar")
    painel = Panel(tabela, title="[bold magenta]PAINEL CROMOS[/bold magenta]", border_style="magenta", expand=False)
    console.print(painel)

#def executar_acao(comando_ia):
#    comando_ia_upper = comando_ia.upper()
#    if "ACAO:" in comando_ia_upper or "ACÂO:" in comando_ia_upper:
#        print(f"⚙️ Gatilho detectado {comando_ia_upper}")
#        ##acao = comando_ia.split("ACAO:")[1].split("]")[0].strip()
#        acao_executada = False
#
#        for palavra_chave, comando_sistema in acoes_disponiveis.items():
#            if palavra_chave in comando_ia_upper():
#                print("🪟 Executando: {palavra_chave} -> {comando_sistema}.")
#                os.system(comando_sistema)
#                acao_executada = True
#                break
#       if not acao_executada:
#            print("⚠️ Ação reconhecida pela CROMOS mas nao mapeada.")
#        print("-" * 30)

def main():
    render_layout_cromos()
    while True:
        try:
            entrada = input("\x1b[36mcromos-term\x1b[0m > ").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\nEncerrando...")
            break

        if not entrada:
            continue
        if entrada == "/cromos":
            render_layout_cromos()
        elif entrada == "/limpar":
            console.clear()
        elif entrada == "/sair":
            console.print("Encerrando...")
            break
        else:
            console.print(f"[red]Comando não reconhecido:[/red] {entrada}")


            #gravar_audio()
            #texto_ditado = transcrever_audio()
            #if not texto_ditado or len(texto_ditado):
            #    print("❌ Não entendi o que você quis dizer.")
            #    time.sleep(1)
            #    continue
            #print(f"🗣️ Você quis dizer {texto_ditado}")
            #if any(palavra in texto_ditado.lower() for list_p in ['sair', 'encerrar', 'fechar assistente'] for palavra in list_p.split()):
            #    print("👋 Ate logo, CROMOS esta encerrando...")
            #    break

            #print("🧠 Pensando...")
            #resposta_ia = chat_process(texto_ditado)
            #executar_acao(resposta_ia)

if __name__ == "__main__":
    main()
