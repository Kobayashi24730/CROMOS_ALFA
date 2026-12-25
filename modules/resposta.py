from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Optional

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

"""
#? Modo de uso

from modules.resposta import apresentar_chat, entregar_resposta, preparar_audio

#? Só chat bonito (estilo ChatGPT)
apresentar_chat(resultado.resposta, ok=not resultado.abortado_por_erro)

#? Só áudio (ex.: modo voz / resposta falada)
texto_tts, caminho_wav = preparar_audio(
    resultado.resposta,
    sintetizador=meu_tts,  # (texto_limpo, cfg) -> caminho/bytes/None
    config_audio={"voz": "pt_BR", "velocidade": 1.05},
)

#? Texto + áudio juntos (passando o sintetizador só quando quiser)
entregar_resposta(
    resultado.resposta,
    modo="ambos",
    sintetizador_audio=meu_tts,
    ok=not resultado.abortado_por_erro,
)

"""

SintetizadorAudioCallback = Callable[[str, dict[str, Any]], Any]

@dataclass
class ResultadoResposta:
    texto_exibido: str
    texto_audio: str
    audio_gerado: Any = None
    pulou_audio: bool = False

def _console_padrao() -> Console:
    return Console(highlight=False)

def sanitizar_texto_para_audio(texto: str, max_chars: int = 900) -> str:
    #? Remove formatação visual que soa ruim em TTS, sem alterar o texto do chat.
    limpo = texto or ""

    #? Substitui blocos de código por aviso curto
    limpo = re.sub(r"```[\s\S]*?```", " Trecho de código omitido no áudio. ", limpo)
    #? Remove inline code mas mantém o nome curto
    limpo = re.sub(r"`([^`]+)`", r"\1", limpo)
    #? Links Markdown [texto](url) -> texto
    limpo = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", limpo)
    #? URLs soltas
    limpo = re.sub(r"https?://\S+", " link ", limpo)
    #? Cabeçalhos, negrito, itálico, citação e marcadores
    limpo = re.sub(r"^#{1,6}\s*", "", limpo, flags=re.MULTILINE)
    limpo = re.sub(r"^\s*[-*+]\s+", "", limpo, flags=re.MULTILINE)
    limpo = re.sub(r"^\s*>\s*", "", limpo, flags=re.MULTILINE)
    limpo = re.sub(r"\*\*([^*]+)\*\*", r"\1", limpo)
    limpo = re.sub(r"\*([^*]+)\*", r"\1", limpo)
    limpo = re.sub(r"__([^_]+)__", r"\1", limpo)
    limpo = re.sub(r"_([^_]+)_", r"\1", limpo)

    #? Normaliza espaços e quebras
    limpo = re.sub(r"\s+", " ", limpo).strip()

    if max_chars > 0 and len(limpo) > max_chars:
        corte = limpo[:max_chars].rsplit(" ", 1)[0].strip()
        limpo = f"{corte}... restante no chat."

    return limpo

def apresentar_chat(
    texto: str,
    *,
    titulo: str = "CROMOS_ALFA",
    subtitulo: Optional[str] = None,
    ok: bool = True,
    console: Optional[Console] = None,
    usar_painel: bool = True,
    imprimir: bool = True,
) -> str:
    #? Formata e (opcionalmente) imprime a resposta no chat com Markdown/Rich.
    conteudo = (texto or "").strip() or "(sem resposta)"
    renderable: Any = Markdown(conteudo, code_theme="monokai")

    if usar_painel:
        borda = "cyan" if ok else "red"
        renderable = Panel(
            renderable,
            title=f"[bold {borda}]{titulo}[/bold {borda}]",
            subtitle=subtitulo,
            border_style=borda,
            padding=(0, 1),
        )

    if imprimir:
        alvo = console or _console_padrao()
        alvo.print(renderable)

    return conteudo

def preparar_audio(
    texto: str,
    *,
    sintetizador: Optional[SintetizadorAudioCallback] = None,
    config_audio: Optional[dict[str, Any]] = None,
    max_chars: int = 900,
    forcar_fala: bool = False,
) -> tuple[str, Any]:
    #? Prepara o texto para TTS e, se houver sintetizador plugado, gera/toca o áudio.
    texto_audio = sanitizar_texto_para_audio(texto, max_chars=max_chars)
    if not texto_audio:
        return "", None

    if sintetizador is None:
        return texto_audio, None

    cfg = dict(config_audio or {})
    if forcar_fala:
        cfg["forcar_fala"] = True

    saida = sintetizador(texto_audio, cfg)
    return texto_audio, saida

def entregar_resposta(
    texto: str,
    *,
    modo: str = "texto",  # "texto" | "audio" | "ambos"
    sintetizador_audio: Optional[SintetizadorAudioCallback] = None,
    config_audio: Optional[dict[str, Any]] = None,
    titulo: str = "CROMOS_ALFA",
    ok: bool = True,
    console: Optional[Console] = None,
    usar_painel: bool = True,
    max_chars_audio: int = 900,
) -> ResultadoResposta:
    #? Fachada única: chama apresentar_chat, preparar_audio ou ambos conforme pedido.
    modo_norm = (modo or "texto").strip().lower()
    if modo_norm not in ("texto", "audio", "ambos"):
        raise ValueError(f"Modo de resposta inválido: {modo}")

    texto_exibido = ""
    if modo_norm in ("texto", "ambos"):
        texto_exibido = apresentar_chat(
            texto,
            titulo=titulo,
            ok=ok,
            console=console,
            usar_painel=usar_painel,
            imprimir=True,
        )
    else:
        texto_exibido = (texto or "").strip()

    texto_audio = ""
    audio_gerado = None
    pulou_audio = True

    if modo_norm in ("audio", "ambos"):
        pulou_audio = False
        texto_audio, audio_gerado = preparar_audio(
            texto,
            sintetizador=sintetizador_audio,
            config_audio=config_audio,
            max_chars=max_chars_audio,
        )

    return ResultadoResposta(
        texto_exibido=texto_exibido,
        texto_audio=texto_audio,
        audio_gerado=audio_gerado,
        pulou_audio=pulou_audio,
    )

