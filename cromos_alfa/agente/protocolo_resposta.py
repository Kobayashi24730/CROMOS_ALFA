"""Contrato de eventos entre o agente, o chat e a camada de apresentação.

Eventos de progresso e de execução nunca encerram o turno. Somente `final`
com `finalizado=True` sinaliza que o texto final já foi produzido.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

TipoEventoResposta = Literal[
    "pensando",
    "plano_pronto",
    "etapa_iniciada",
    "etapa_concluida",
    "etapa_falhou",
    "etapa_pulada",
    "preparando_resposta",
    "final",
]


@dataclass(frozen=True)
class EventoResposta:
    tipo: TipoEventoResposta
    mensagem: str = ""
    ok: bool | None = None
    finalizado: bool = False
    dados: dict[str, Any] = field(default_factory=dict)

    def para_dict(self) -> dict[str, Any]:
        """Serializa o evento para o callback legado baseado em dicionários."""
        categoria = "final" if self.tipo == "final" else (
            "evento" if self.tipo in {"etapa_concluida", "etapa_falhou", "etapa_pulada"} else "progresso"
        )
        return {
            "tipo": self.tipo,
            "categoria": categoria,
            "mensagem": self.mensagem,
            "ok": self.ok,
            "finalizado": self.finalizado,
            "dados": dict(self.dados),
        }


def criar_evento_final(resposta: str, *, ok: bool = True) -> dict[str, Any]:
    """Cria o único sinal de encerramento do turno.

    O conteúdo final continua sendo retornado por `chat_process`; o evento
    apenas informa à interface que a geração terminou e que ela pode trocar
    o indicador de atividade pelo painel da resposta.
    """
    return EventoResposta(
        tipo="final",
        mensagem="Resposta final pronta.",
        ok=ok,
        finalizado=True,
        dados={"tamanho_resposta": len(resposta or "")},
    ).para_dict()


def normalizar_evento_resposta(evento: dict[str, Any]) -> dict[str, Any]:
    """Aplica os campos comuns do protocolo sem promover progresso a final."""
    resultado = dict(evento or {})
    tipo = str(resultado.get("tipo") or "").strip().lower()
    if tipo in {"final", "resposta_final"}:
        resultado["tipo"] = "final"
        resultado["categoria"] = "final"
        resultado["finalizado"] = resultado.get("finalizado") is True
        return resultado

    resultado.setdefault(
        "categoria",
        "evento" if tipo in {"etapa_concluida", "etapa_falhou", "etapa_pulada"} else "progresso",
    )
    resultado["finalizado"] = False
    if "ok" not in resultado and "sucesso" in resultado:
        resultado["ok"] = bool(resultado.get("sucesso"))
    return resultado
