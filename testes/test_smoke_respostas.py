from __future__ import annotations

from cromos_alfa.agente.ferramentas import FerramentaSpec, GatilhoRegra, RegistroFerramentas
from cromos_alfa.agente.laco import rodar_laco_agente


def _handler_acao(args: dict, entrada_usuario: str = "") -> dict:
    return {"ok": True, "texto": f"executado:{args.get('gatilho')}:{args.get('termo', '')}"}


def _registro() -> RegistroFerramentas:
    reg = RegistroFerramentas()
    reg.registrar(
        FerramentaSpec(
            nome="executar_acao",
            descricao="Executa gatilho local",
            parametros={"type": "object", "properties": {"gatilho": {"type": "string"}}},
            handler=_handler_acao,
        )
    )
    for g in ("ABRIR YOUTUBE", "PESQUISAR YOUTUBE"):
        reg.registrar_gatilho(
            GatilhoRegra(gatilho=g, ferramenta="executar_acao", argumentos_padrao={"gatilho": g})
        )
    reg.registrar_gatilho(
        GatilhoRegra(
            gatilho="DESLIGAR PC",
            ferramenta="executar_acao",
            argumentos_padrao={"gatilho": "DESLIGAR PC"},
            requer_confirmacao=True,
        )
    )
    return reg


def _llm(plano_json: str, final: str = "Pronto!"):
    chamadas = {"n": 0}

    def gerar(system: str, prompt: str) -> str:
        chamadas["n"] += 1
        return plano_json if chamadas["n"] == 1 else final

    return gerar


def test_dois_passos_e_tres_eventos() -> None:
    plano = (
        '{"passos": ['
        '{"ferramenta": "executar_acao", "gatilho": "ABRIR_YOUTUBE"},'
        '{"ferramenta": "executar_acao", "gatilho": "PESQUISAR_YOUTUBE", "termo": "gatos & cães #1"},'
        '{"ferramenta": "executar_acao", "gatilho": "ABRIR_YOUTUBE"}]}'
    )
    eventos: list[dict] = []
    out = rodar_laco_agente(
        entrada_usuario="abre o youtube e pesquisa gatos & cães #1",
        registro=_registro(),
        gerar_texto=_llm(plano),
        registrar_evento=eventos.append,
        sessao_id="s1",
    )
    assert len(out.passos_executados) == 2  # repetição do mesmo gatilho é descartada
    assert len(eventos) == 3  # 2 passos + resposta_final
    assert not out.abortado_por_erro


def test_gatilho_inventado_e_barrado() -> None:
    plano = '{"passos": [{"ferramenta": "executar_acao", "gatilho": "FORMATAR_DISCO"}]}'
    out = rodar_laco_agente(
        entrada_usuario="formata o disco",
        registro=_registro(),
        gerar_texto=_llm(plano),
    )
    assert out.passos_executados
    assert all(not p["resultado"]["ok"] for p in out.passos_executados)


def test_acao_com_confirmacao_sem_confirmador_nao_executa() -> None:
    plano = '{"passos": [{"ferramenta": "executar_acao", "gatilho": "DESLIGAR_PC"}]}'
    out = rodar_laco_agente(
        entrada_usuario="desliga o pc",
        registro=_registro(),
        gerar_texto=_llm(plano),
    )
    assert not out.passos_executados[0]["resultado"]["ok"]


def test_acao_com_confirmacao_aceita_executa() -> None:
    plano = '{"passos": [{"ferramenta": "executar_acao", "gatilho": "DESLIGAR_PC"}]}'
    out = rodar_laco_agente(
        entrada_usuario="desliga o pc",
        registro=_registro(),
        gerar_texto=_llm(plano),
        confirmar=lambda nome, args, _: True,
    )
    assert out.passos_executados[0]["resultado"]["ok"]