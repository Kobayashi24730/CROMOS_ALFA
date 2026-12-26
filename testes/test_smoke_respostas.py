from __future__ import annotations

from unittest.mock import patch

from cromos_alfa.nlp import laco


def test_smoke_laco_dois_passos_tres_eventos() -> None:
    eventos_registrados: list[dict] = []
    chamadas_ferramenta: list[tuple[str, dict]] = []

    def fake_registrar_evento(**kwargs):
        eventos_registrados.append(kwargs)
        return len(eventos_registrados)

    def fake_executar_ferramenta(gatilho: str, args: dict, entrada_usuario: str = ""):
        chamadas_ferramenta.append((gatilho, args))
        return {"ok": True, "texto": f"executado:{gatilho}"}

    plano_fake = [
        {"gatilho": "ABRIR_YOUTUBE", "args": {}},
        {"gatilho": "PESQUISAR_YOUTUBE", "args": {"termo": "gatos & cães #1"}},
    ]

    with (
        patch.object(laco, "gerar_plano_acoes", return_value=plano_fake, create=True),
        patch.object(laco, "executar_ferramenta", side_effect=fake_executar_ferramenta, create=True),
        patch.object(laco, "registrar_evento_final", side_effect=fake_registrar_evento, create=True),
    ):
        # Ajuste para a função pública do seu laco.py (ex.: executar_laco_agente)
        resultado = laco.executar_laco_agente(
            "abre o youtube e pesquisa gatos & cães #1",
            sessao_id=1,
        )

    assert len(chamadas_ferramenta) == 2
    assert len(eventos_registrados) == 3
    assert "[AÇÃO:" not in str(resultado)