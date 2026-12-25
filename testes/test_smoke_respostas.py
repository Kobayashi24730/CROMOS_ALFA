from cromos_alfa.agente.ferramentas import (
    FerramentaRuntime,
    FerramentaSpec,
    GatilhoRegra,
    RegistroFerramentas,
    normalizar_resultado,
)
from cromos_alfa.agente.laco import _extrair_json_plano, rodar_laco_agente
from modules.resposta import apresentar_chat, preparar_audio


def _handler_acao(args: dict, entrada: str) -> dict:
    return {
        "ok": True,
        "texto": f"Executado {args.get('gatilho')} ({args.get('termo', '')})".strip(),
        "gatilho": args.get("gatilho"),
    }


def _handler_falha(args: dict, entrada: str) -> dict:
    return {"erro": "falha simulada"}


def test_registro_e_overlay():
    reg = RegistroFerramentas()
    reg.registrar(
        FerramentaSpec(
            nome="executar_acao",
            descricao="Executa gatilho local",
            parametros={"type": "object", "properties": {"gatilho": {"type": "string"}}},
            handler=_handler_acao,
        )
    )
    reg.registrar_gatilho(GatilhoRegra(gatilho="ABRIR_YOUTUBE", ferramenta="executar_acao"))
    reg.registrar_gatilho(
        GatilhoRegra(
            gatilho="PESQUISAR_YOUTUBE",
            ferramenta="executar_acao",
            argumentos_padrao={"gatilho": "PESQUISAR_YOUTUBE"},
        )
    )

    # Banco NÃO pode criar ferramenta nova
    overlay = reg.aplicar_config_banco(
        [
            {"nome": "ferramenta_fantasma", "descricao": "hack", "ativo": True},
            {"nome": "executar_acao", "descricao": "Overlay OK", "ativo": True},
        ]
    )
    assert "ferramenta_fantasma" in overlay["ignoradas"]
    assert "executar_acao" in overlay["aplicadas"]

    # Contrato normalizado
    norm = normalizar_resultado(_handler_falha({}, ""))
    assert norm["ok"] is False and "falha simulada" in norm["texto"]

    res = reg.executar_gatilho("ABRIR_YOUTUBE", {}, "abre yt")
    assert res["ok"] is True


def test_laco_e_resposta():
    reg = RegistroFerramentas()
    reg.registrar(
        FerramentaSpec(
            nome="executar_acao",
            descricao="Executa gatilho local",
            parametros={"type": "object", "properties": {"gatilho": {"type": "string"}}},
            handler=_handler_acao,
        )
    )
    reg.registrar_gatilho(GatilhoRegra(gatilho="ABRIR_YOUTUBE", ferramenta="executar_acao"))
    reg.registrar_gatilho(GatilhoRegra(gatilho="PESQUISAR_YOUTUBE", ferramenta="executar_acao"))

    eventos = []
    chamadas_llm = {"n": 0}

    def fake_llm(system: str, prompt: str) -> str:
        chamadas_llm["n"] += 1
        if chamadas_llm["n"] == 1:
            return """```json
            {"passos": [
                {"ferramenta": "executar_acao", "gatilho": "ABRIR_YOUTUBE"},
                {"ferramenta": "executar_acao", "gatilho": "PESQUISAR_YOUTUBE", "termo": "gatinhos"},
                {"ferramenta": "executar_acao", "gatilho": "ABRIR_YOUTUBE"},
                {"ferramenta": "executar_acao", "gatilho": "ABRIR_YOUTUBE"}
            ]}
            ```"""
        return "**Pronto!** Abri o YouTube e pesquisei por `gatinhos`."

    out = rodar_laco_agente(
        entrada_usuario="abre o youtube e pesquisa gatinhos",
        registro=reg,
        gerar_texto=fake_llm,
        registrar_evento=eventos.append,
        sessao_id="00000000-0000-0000-0000-000000000000",
        max_rodadas=3,
    )

    # Limite de 3 rodadas + 1 evento de resposta_final
    assert len(out.passos_executados) == 3
    assert len(eventos) == 4
    assert not out.abortado_por_erro

    apresentar_chat(out.resposta, titulo="CROMOS_ALFA", ok=True)
    texto_tts, _ = preparar_audio(out.resposta)
    assert "```" not in texto_tts and "gatinhos" in texto_tts


if __name__ == "__main__":
    test_registro_e_overlay()
    test_laco_e_resposta()
    print("SMOKE TEST OK")