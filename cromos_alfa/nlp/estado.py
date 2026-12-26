from __future__ import annotations
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from modules.cromos_bridge import CromosRuntime

runtime_instancia: Optional[CromosRuntime] = None
sessao_atual: Optional[str] = None
ultimo_match_acao: Any = None
ultimo_evento_id: Optional[int] = None
ultima_entrada_usuario: str = ""
runtime_falhou_em: Optional[float] = None
tentativa_runtime_feita: bool = False
historico_sessao: list[dict[str, str]] = []
ultimo_turno_usou_agente: bool = False