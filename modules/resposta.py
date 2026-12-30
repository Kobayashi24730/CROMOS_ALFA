from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Optional

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.status import Status
from rich.text import Text


SintetizadorAudioCallback = Callable[[str, dict[str, Any]], Any]


@dataclass
class ResultadoResposta:
    texto_exibido: str
    texto_audio: str
    audio_gerado: Any = None
    pulou_audio: bool = False


class ProgressoResposta:
    """Exibe eventos de trabalho sem confundi-los com a resposta final.

    Eventos aceitos:
      - plano_pronto / pensando: o pedido está sendo interpretado ou respondido;
      - etapa_iniciada: uma ferramenta/etapa começou;
      - etapa_concluida / etapa_falhou / etapa_pulada: resultado de uma operação;
      - preparando_resposta: o agente está compondo a resposta final;
      - final + finalizado=True: chat_process terminou de produzir a resposta.

    Concluir uma etapa nunca encerra o turno. Somente o evento `final` com
    `finalizado=True` marca a geração como concluída.
    """

    def __init__(
        self,
        *,
        console: Optional[Console] = None,
        mensagem_inicial: str = "Analisando sua solicitação...",
        spinner: str = "dots",
    ) -> None:
        self.console = console or _console_padrao()
        self.mensagem_inicial = mensagem_inicial
        self.spinner = spinner
        self.status: Optional[Status] = None
        self._ativo = False
        self.finalizado = False
        self.evento_final: Optional[dict[str, Any]] = None

    def __enter__(self) -> "ProgressoResposta":
        self.finalizado = False
        self.evento_final = None
        self.status = self.console.status(Text(self.mensagem_inicial), spinner=self.spinner)
        self.status.start()
        self._ativo = True
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.encerrar()
        return False

    def encerrar(self) -> None:
        if self.status is not None and self._ativo:
            self.status.stop()
        self._ativo = False

    def processar_evento(self, evento: dict[str, Any]) -> None:
        """Atualiza o status e registra conclusões/falhas sem interromper o agente."""
        if not isinstance(evento, dict):
            return

        tipo = str(evento.get("tipo") or "").strip().lower()
        mensagem = str(evento.get("mensagem") or "").strip()

        # O sinal final encerra o indicador de atividade, mas não imprime o
        # conteúdo da resposta. O painel completo será entregue por
        # entregar_resposta() depois que chat_process() retornar.
        if tipo in {"final", "resposta_final"} and evento.get("finalizado") is True:
            self.finalizado = True
            self.evento_final = dict(evento)
            self.encerrar()
            return

        if not self._ativo or self.status is None:
            return

        if tipo == "etapa_concluida":
            self.console.print(Text("✓ ", style="green") + Text(mensagem or "Etapa concluída."))
            self.status.update(Text("Preparando as próximas etapas...", style="dim"))
        elif tipo == "etapa_falhou":
            self.console.print(Text("! ", style="yellow") + Text(mensagem or "A etapa não foi concluída."))
            self.status.update(Text("Ajustando a execução...", style="dim"))
        elif tipo == "etapa_pulada":
            self.console.print(Text("↷ ", style="yellow") + Text(mensagem or "Etapa ignorada por dependência."))
            self.status.update(Text("Reorganizando as próximas etapas...", style="dim"))
        elif tipo == "etapa_iniciada":
            self.status.update(Text("⏳ " + (mensagem or "Executando etapa...")))
        elif tipo == "preparando_resposta":
            self.status.update(Text("✍️ Preparando a resposta final..."))
        elif tipo == "plano_pronto":
            self.status.update(Text("🧭 " + (mensagem or "Plano de execução preparado...")))
            intencoes = evento.get("intencoes")
            if isinstance(intencoes, list) and intencoes:
                linhas = []
                for item in intencoes[:8]:
                    if not isinstance(item, dict):
                        continue
                    objetivo = str(item.get("objetivo") or item.get("tipo") or "Objetivo")
                    indice = item.get("indice")
                    try:
                        numero = int(indice) + 1 if indice is not None else len(linhas) + 1
                    except (TypeError, ValueError):
                        numero = len(linhas) + 1
                    linhas.append(Text(f"{numero}. ", style="cyan") + Text(objetivo))
                    operacoes = item.get("operacoes")
                    if isinstance(operacoes, list):
                        for operacao in operacoes[:8]:
                            linhas.append(Text("   ↳ ", style="dim") + Text(str(operacao)))
                if linhas:
                    self.console.print(Panel.fit(
                        Text.assemble(*[parte for linha in linhas for parte in (linha, Text("\n"))]),
                        title="Plano do CROMOS",
                        border_style="cyan",
                        padding=(0, 1),
                    ))
        elif tipo == "pensando":
            self.status.update(Text("🧠 " + (mensagem or "Processando...")))


def _console_padrao() -> Console:
    return Console(highlight=False)


def sanitizar_texto_para_audio(texto: str, max_chars: int = 900) -> str:
    """Remove formatação que costuma soar ruim no TTS, sem alterar o chat."""
    limpo = texto or ""
    limpo = re.sub(r"```[\s\S]*?```", " Trecho de código omitido no áudio. ", limpo)
    limpo = re.sub(r"`([^`]+)`", r"\1", limpo)
    limpo = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", limpo)
    limpo = re.sub(r"https?://\S+", " link ", limpo)
    limpo = re.sub(r"^#{1,6}\s*", "", limpo, flags=re.MULTILINE)
    limpo = re.sub(r"^\s*[-*+]\s+", "", limpo, flags=re.MULTILINE)
    limpo = re.sub(r"^\s*>\s*", "", limpo, flags=re.MULTILINE)
    limpo = re.sub(r"\*\*([^*]+)\*\*", r"\1", limpo)
    limpo = re.sub(r"\*([^*]+)\*", r"\1", limpo)
    limpo = re.sub(r"__([^_]+)__", r"\1", limpo)
    limpo = re.sub(r"_([^_]+)_", r"\1", limpo)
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
        (console or _console_padrao()).print(renderable)
    return conteudo


def preparar_audio(
    texto: str,
    *,
    sintetizador: Optional[SintetizadorAudioCallback] = None,
    config_audio: Optional[dict[str, Any]] = None,
    max_chars: int = 900,
    forcar_fala: bool = False,
) -> tuple[str, Any]:
    texto_audio = sanitizar_texto_para_audio(texto, max_chars=max_chars)
    if not texto_audio:
        return "", None
    if sintetizador is None:
        return texto_audio, None

    cfg = dict(config_audio or {})
    if forcar_fala:
        cfg["forcar_fala"] = True
    return texto_audio, sintetizador(texto_audio, cfg)


def entregar_resposta(
    texto: str,
    *,
    modo: str = "texto",
    sintetizador_audio: Optional[SintetizadorAudioCallback] = None,
    config_audio: Optional[dict[str, Any]] = None,
    titulo: str = "CROMOS_ALFA",
    ok: bool = True,
    console: Optional[Console] = None,
    usar_painel: bool = True,
    max_chars_audio: int = 900,
) -> ResultadoResposta:
    modo_norm = (modo or "texto").strip().lower()
    if modo_norm not in ("texto", "audio", "ambos"):
        raise ValueError(f"Modo de resposta inválido: {modo}")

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
