import time
from typing import Any, Callable, Optional

from rich.console import Console

from cromo_term.acoes import chat_process_sys_acao
from cromo_term.layout.estrutura import render_layout_cromo_term
from cromo_term.nlp import estado
from cromo_term.nlp.chat import chat_process
from cromo_term.nlp.diagnostico_logs import formatar_resumo_logs
from cromo_term.nlp.runtime import obter_runtime
from cromo_term.presentation.response import ProgressoResposta, apresentar_chat, entregar_resposta

try:
    from cromo_term.speech.stt import gravar_audio, transcrever_audio
except ImportError as e:
    gravar_audio = None
    transcrever_audio = None
    _ERRO_STT: Optional[ImportError] = e
else:
    _ERRO_STT = None

console = Console(highlight=False)
SINTETIZADOR_AUDIO: Optional[Callable[[str, dict[str, Any]], Any]] = None

def executar_acao(texto_ia: str) -> None:
    if not texto_ia or not texto_ia.strip():
        return
    chat_process_sys_acao(texto_ia)
    console.print("-" * 30)


def processar_turno_ia(texto_usuario: str,
    *,
    falar: bool = False,
) -> bool:
    if not texto_usuario or not texto_usuario.strip():
        console.print("[yellow]❌ Não entendi o que você quis dizer.[/yellow]")
        time.sleep(1)
        return True

    texto_limpo = texto_usuario.strip()
    tokens = {t.strip(".,!?").lower() for t in texto_limpo.split()}
    if tokens & {"sair", "encerrar"} or "fechar assistente" in texto_limpo.lower():
        apresentar_chat(
            "Até logo, CROMOS está encerrando...",
            titulo="cromo_term",
            console=console,
            usar_painel=False,
        )
        return False

    try:
        with ProgressoResposta(console=console) as progresso:
            # Mantém compatibilidade com a pausa do spinner durante pedidos de confirmação.
            estado.spinner_pensando = progresso.status
            resposta_ia = chat_process(
                texto_limpo,
                on_progresso=progresso.processar_evento,
            )
    finally:
        estado.spinner_pensando = None

    usou_agente = bool(getattr(estado, "ultimo_turno_usou_agente", False))

    modo = "ambos" if (falar and SINTETIZADOR_AUDIO is not None) else "texto"
    entregar_resposta(
        resposta_ia,
        modo=modo,
        sintetizador_audio=SINTETIZADOR_AUDIO,
        titulo="cromo_term",
        ok=bool(resposta_ia and resposta_ia.strip()),
        console=console,
        usar_painel=True,
    )
    if not usou_agente:
        executar_acao(resposta_ia)
    else:
        console.print("-" * 30)
    return True


def fluxo_voz(responder_em_audio: bool = True) -> bool:
    if gravar_audio is None or transcrever_audio is None:
        msg = "⚠️ Módulo de voz não disponível neste ambiente."
        if _ERRO_STT is not None:
            msg = f"{msg} ({_ERRO_STT})"
        console.print(f"[bold #4cc2ff]{msg}[/bold #4cc2ff]")
        return True
    gravar_audio()
    texto_audio = transcrever_audio()
    if texto_audio:
        apresentar_chat(
            texto_audio,
            titulo="Você",
            console=console,
            usar_painel=False,
        )
    return processar_turno_ia(texto_audio, falar=responder_em_audio)


def main() -> None:
    render_layout_cromo_term(obter_runtime())
    audio_ativo = False

    while True:
        try:
            entrada = input("\x1b[38;2;76;204;255mcromos-term\x1b[0m > ").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\nEncerrando...")
            break

        if not entrada:
            continue
        if entrada == "/cromos":
            render_layout_cromo_term(obter_runtime())
        elif entrada == "/audio":
            audio_ativo = not audio_ativo
            estado = "ativado" if audio_ativo else "desativado"
            console.print(f"[bold #4cc2ff]🔊 Áudio de resposta {estado}.[/bold #4cc2ff]")
        elif entrada == "/voz":
            if not fluxo_voz(responder_em_audio=True):
                break
        elif entrada.lower() == "/logs":
            resumo = formatar_resumo_logs()
            entregar_resposta(
                resumo,
                modo="texto",
                sintetizador_audio=None,
                titulo="cromo_term — Diagnóstico",
                ok=True,
                console=console,
                usar_painel=True,
            )
        elif entrada == "/limpar":
            console.clear()
        elif entrada == "/sair":
            console.print("Encerrando...")
            break
        else:
            if not processar_turno_ia(entrada, falar=audio_ativo):
                break


if __name__ == "__main__":
    main()