"""Testes das atualizacoes do laco do agente, notas ligadas e memoria.

Cobre:
1. Correcao do falso "passo_invalido" apos sucesso e resolucao de gatilho.
2. Replanejamento com erro de volta ao modelo, trava de erros e confirmacao.
3. Notas ligadas com [[links]], subpastas, backlinks e seguranca de pasta.
4. Ferramenta salvar_memoria e extracao automatica de fatos sem duplicar.
5. Fluxo em 2 etapas (planejador -> buscar_candidatas -> seletor),
   tipos_entrada.json e anti-falsa-confirmacao.

Sem Ollama, sem banco e sem pytest: usa um gerar_texto simulado.
Roda direto: python testes/test_laco_replan_notas_memoria.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from cromos_alfa.agente.ferramentas import (  # noqa: E402
    FerramentaSpec,
    GatilhoRegra,
    RegistroFerramentas,
)
from cromos_alfa.agente.laco import rodar_laco_agente  # noqa: E402
from cromos_alfa.agente.memorias_agente import (  # noqa: E402
    extrair_e_salvar_fatos,
    salvar_memoria_direto,
    spec_salvar_memoria,
)
from cromos_alfa.agente.mensagens_agente import (  # noqa: E402
    SYSTEM_PLANEJADOR,
    montar_prompt_planejamento,
)
from cromos_alfa.agente.notas import (  # noqa: E402
    PASTA_NOTAS_PADRAO,
    backlinks_de,
    buscar_nota_relacionada,
    editar_nota,
    extrair_links,
    ler_nota,
    salvar_nota,
    specs_notas,
    titulos_notas,
)
from cromos_alfa.agente.registro_padrao import montar_registro  # noqa: E402
from cromos_alfa.agente.tipos_entrada import (  # noqa: E402
    carregar_tipos_entrada,
    carregar_tipos_padrao,
    classificar_entrada_heuristica,
    resumir_tipos_para_prompt,
)
from cromos_alfa.nlp.prompt import system_prompt  # noqa: E402


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _registro_simples() -> RegistroFerramentas:
    reg = RegistroFerramentas()
    reg.registrar(
        FerramentaSpec(
            nome="executar_acao",
            descricao="Executa gatilho local (simulado)",
            parametros={"type": "object", "properties": {}},
            handler=lambda a, e="": {
                "ok": True,
                "texto": f"URL aberta termo={a.get('termo', '')}",
            },
        )
    )
    reg.registrar_gatilho(
        GatilhoRegra(
            gatilho="PESQUISAR_NO_YOUTUBE",
            ferramenta="executar_acao",
            argumentos_padrao={"gatilho": "PESQUISAR_NO_YOUTUBE"},
        )
    )
    return reg


def _registro_com_notas(pasta: Path) -> tuple[RegistroFerramentas, list[dict[str, Any]]]:
    reg = _registro_simples()
    log_chamadas: list[dict[str, Any]] = []
    for spec in specs_notas(pasta=pasta):
        original = spec.handler

        def _wrapped(args: dict[str, Any], entrada: str = "", _fn=original, _nome=spec.nome) -> dict[str, Any]:
            res = _fn(args, entrada)
            log_chamadas.append({"ferramenta": _nome, "args": args, "ok": res.get("ok")})
            return res

        reg.registrar(
            FerramentaSpec(
                nome=spec.nome,
                descricao=spec.descricao,
                parametros=spec.parametros,
                handler=_wrapped,
            )
        )
    return reg, log_chamadas


def _eh_replan(system: str) -> bool:
    return "CORRE" in (system or "").upper()


def _eh_seletor(system: str) -> bool:
    return "seletor" in (system or "").lower()


def _eh_planejador(system: str) -> bool:
    low = (system or "").lower()
    return "planejador" in low and not _eh_replan(system) and not _eh_seletor(system)


def _extrair_candidatas_do_prompt(prompt: str) -> list[dict[str, Any]]:
    marcador = "FERRAMENTAS_CANDIDATAS:"
    if marcador not in prompt:
        return []
    trecho = prompt.split(marcador, 1)[1].strip()
    try:
        dados = json.loads(trecho)
        return dados if isinstance(dados, list) else []
    except Exception:
        return []


# --------------------------------------------------------------------------
# 1) Legado concreto / passo_invalido / prefixo de gatilho
# --------------------------------------------------------------------------

def test_passo_invalido_apos_sucesso_nao_aborta() -> None:
    def gerar(system: str, prompt: str) -> str:
        if _eh_planejador(system):
            return json.dumps({
                "passos": [
                    {"ferramenta": "executar_acao", "gatilho": "PESQUISAR_NO_YOUTUBE", "termo": "gatos"},
                    {"ferramenta": "executar_acao", "gatilho": "ABRIR_YOUTUBE_RESULTADO", "termo": "gatos"},
                    {"ferramenta": "executar_acao", "gatilho": "CLICAR_PRIMEIRO_VIDEO", "termo": "gatos"},
                ]
            })
        return "Pesquisa aberta no YouTube."

    out = rodar_laco_agente("pesquisa gatos no youtube", _registro_simples(), gerar)
    assert not out.abortado_por_erro
    assert out.erros_seguidos == 0
    assert len(out.passos_executados) == 1
    assert out.passos_executados[0]["resultado"]["ok"] is True


def test_gatilho_com_sufixo_resolve_por_prefixo() -> None:
    def gerar(system: str, prompt: str) -> str:
        if _eh_planejador(system):
            return json.dumps({
                "passos": [
                    {
                        "ferramenta": "executar_acao",
                        "gatilho": "PESQUISAR_NO_YOUTUBE_COM_TERMO",
                        "termo": "gatos",
                    }
                ]
            })
        return "FINAL"

    out = rodar_laco_agente("pesquisa gatos no youtube", _registro_simples(), gerar)
    assert out.passos_executados[0]["resultado"]["ok"] is True
    assert out.passos_executados[0]["ferramenta"] == "executar_acao"


# --------------------------------------------------------------------------
# 2) Replanejamento, trava de erros e confirmacao
# --------------------------------------------------------------------------

def test_replan_corrige_gatilho_inventado() -> None:
    chamadas = {"planner": 0, "replan": 0, "final": 0}

    def gerar(system: str, prompt: str) -> str:
        if _eh_replan(system):
            chamadas["replan"] += 1
            assert "ERRO_ATUAL" in prompt
            assert "PASSOS_EXECUTADOS" in prompt
            assert "PESQUISAR_YOUTUBE_VIDEOS" in prompt
            return json.dumps({
                "passos": [
                    {"ferramenta": "executar_acao", "gatilho": "PESQUISAR_NO_YOUTUBE", "termo": "gatos"}
                ]
            })
        if _eh_planejador(system):
            chamadas["planner"] += 1
            return json.dumps({
                "passos": [
                    {"ferramenta": "executar_acao", "gatilho": "PESQUISAR_YOUTUBE_VIDEOS", "termo": "gatos"}
                ]
            })
        chamadas["final"] += 1
        return "FINAL"

    out = rodar_laco_agente("pesquisa gatos no youtube", _registro_simples(), gerar)
    assert chamadas["planner"] == 1
    assert chamadas["replan"] == 1
    assert out.replans == 1
    assert not out.abortado_por_erro
    assert out.passos_executados[0]["resultado"]["ok"] is False
    assert out.passos_executados[-1]["resultado"]["ok"] is True


def test_sem_correcao_mantem_trava_de_erros_seguidos() -> None:
    def gerar(system: str, prompt: str) -> str:
        if _eh_planejador(system):
            return json.dumps({
                "passos": [
                    {"ferramenta": "executar_acao", "gatilho": "INVENTADO_A"},
                    {"ferramenta": "executar_acao", "gatilho": "INVENTADO_B"},
                    {"ferramenta": "executar_acao", "gatilho": "INVENTADO_C"},
                ]
            })
        if _eh_replan(system):
            return '{"passos": []}'
        return "FINAL"

    out = rodar_laco_agente("faz algo inventado", _registro_simples(), gerar)
    assert out.abortado_por_erro is True
    assert len(out.passos_executados) == 3
    assert out.erros_seguidos == 3


def test_replan_nao_repete_passo_que_falhou() -> None:
    def gerar(system: str, prompt: str) -> str:
        if _eh_planejador(system):
            return '{"passos": [{"ferramenta": "executar_acao", "gatilho": "INVENTADO_A"}]}'
        if _eh_replan(system):
            return '{"passos": [{"ferramenta": "executar_acao", "gatilho": "INVENTADO_A"}]}'
        return "FINAL"

    out = rodar_laco_agente("faz algo inventado", _registro_simples(), gerar)
    assert out.replans >= 1
    assert len(out.passos_executados) == 1
    assert out.passos_executados[0]["resultado"]["ok"] is False


def test_erro_de_confirmacao_nao_entra_em_replan() -> None:
    reg = RegistroFerramentas()
    reg.registrar(
        FerramentaSpec(
            nome="executar_acao",
            descricao="x",
            parametros={},
            handler=lambda a, e="": {
                "ok": False,
                "texto": "'executar_acao' cancelada: confirmacao necessaria.",
            },
        )
    )
    reg.registrar_gatilho(
        GatilhoRegra(
            gatilho="DESLIGAR_PC",
            ferramenta="executar_acao",
            argumentos_padrao={"gatilho": "DESLIGAR_PC"},
            requer_confirmacao=True,
        )
    )
    replans = {"n": 0}

    def gerar(system: str, prompt: str) -> str:
        if _eh_replan(system):
            replans["n"] += 1
            return '{"passos": []}'
        if _eh_planejador(system):
            return '{"passos": [{"ferramenta": "executar_acao", "gatilho": "DESLIGAR_PC"}]}'
        return "FINAL"

    out = rodar_laco_agente("desliga o pc", reg, gerar)
    assert replans["n"] == 0
    assert out.replans == 0
    assert out.passos_executados[0]["resultado"]["ok"] is False


# --------------------------------------------------------------------------
# 3) Notas recursivas, subpastas, [[links]], backlinks e seguranca
# --------------------------------------------------------------------------

def test_pasta_notas_padrao_ancorada_no_projeto() -> None:
    esperado = RAIZ / "data" / "notas"
    assert PASTA_NOTAS_PADRAO.resolve() == esperado.resolve()


def test_extrair_links_com_alias_e_dedup() -> None:
    texto = "Ver [[Projeto Alfa]] e [[Projeto Alfa|o projeto]] e [[Checklist]]"
    assert extrair_links(texto) == ["Projeto-Alfa", "Checklist"]


def test_notas_ligadas_e_backlinks() -> None:
    with tempfile.TemporaryDirectory() as td:
        pasta = Path(td)
        spec_ler, spec_salvar, _spec_editar = specs_notas(pasta=pasta)

        r1 = spec_salvar.handler(
            {
                "titulo": "Projeto Alfa",
                "conteudo": "# Projeto Alfa\nObjetivo: [[Notas de Reuniao]] e [[Checklist]]",
            },
            "",
        )
        assert r1["ok"] is True
        assert r1["dados"]["links"] == ["Notas-de-Reuniao", "Checklist"]
        assert r1["dados"]["links_quebrados"] == ["Notas-de-Reuniao", "Checklist"]
        assert r1["dados"]["backlinks"] == []

        r2 = spec_salvar.handler(
            {
                "titulo": "Notas de Reuniao",
                "conteudo": "Decisoes da semana. Ver [[Projeto Alfa|o projeto]].",
            },
            "",
        )
        assert r2["ok"] is True
        assert r2["dados"]["links_quebrados"] == []
        assert r2["dados"]["backlinks"] == ["Projeto-Alfa"]

        leitura = spec_ler.handler({"titulo": "Projeto Alfa"}, "")
        assert leitura["ok"] is True
        assert leitura["dados"]["links_quebrados"] == ["Checklist"]
        assert leitura["dados"]["backlinks"] == ["Notas-de-Reuniao"]
        assert "Notas que linkam para ca" in leitura["texto"]
        assert "[[Notas-de-Reuniao]]" in leitura["texto"]

        assert backlinks_de("Projeto Alfa", pasta=pasta) == ["Notas-de-Reuniao"]
        assert titulos_notas(pasta=pasta) == ["Notas-de-Reuniao", "Projeto-Alfa"]


def test_notas_em_subpasta_e_bloqueio_path_traversal() -> None:
    with tempfile.TemporaryDirectory() as td:
        pasta = Path(td)
        sub = pasta / "estudo"
        sub.mkdir(parents=True)
        (sub / "cafe.md").write_text("# Café\nMétodos: V60.\n", encoding="utf-8")

        achada = buscar_nota_relacionada("estou estudando sobre cafe", pasta=pasta)
        assert achada is not None and achada.name == "cafe.md"

        r_ler = ler_nota({"titulo": "cafe"}, _pasta=pasta)
        assert r_ler["ok"] is True and "V60" in r_ler["texto"]

        r_edit = editar_nota(
            {"titulo": "cafe", "modo": "anexar", "conteudo": "Aeropress."},
            _pasta=pasta,
        )
        assert r_edit["ok"] is True
        assert "Aeropress." in (sub / "cafe.md").read_text(encoding="utf-8")

        for mal in ["../fora", r"..\..\windows\system32", "C:\\segredo.md", ""]:
            assert salvar_nota({"titulo": mal, "conteudo": "x"}, _pasta=pasta)["ok"] is False


def test_pasta_notas_nao_vem_dos_args_do_modelo() -> None:
    with tempfile.TemporaryDirectory() as td:
        pasta = Path(td)
        spec_ler, spec_salvar, _ = specs_notas(pasta=pasta)
        spec_salvar.handler({"titulo": "Segredo", "conteudo": "conteudo certo"}, "")
        res = spec_ler.handler({"titulo": "Segredo", "_pasta_notas": "/tmp/fora"}, "")
        assert res["ok"] is True
        assert "conteudo certo" in res["texto"]


# --------------------------------------------------------------------------
# 4) Memoria e extracao de fatos
# --------------------------------------------------------------------------

def test_salvar_memoria_direto_normaliza_e_chama_banco() -> None:
    salvos: list[tuple[str, str, str, int]] = []

    def banco(tipo: str, chave: str, fato: str, importancia: int) -> None:
        salvos.append((tipo, chave, fato, importancia))

    res = salvar_memoria_direto(
        "Prefere Tema Escuro!",
        "Usuario prefere tema escuro no editor",
        9,
        salvar_no_banco=banco,
    )
    assert res["ok"] is True
    assert salvos == [("fato", "prefere_tema_escuro", "Usuario prefere tema escuro no editor", 5)]

    vazio = salvar_memoria_direto("x", "   ", 3, salvar_no_banco=banco)
    assert vazio["ok"] is False
    assert len(salvos) == 1


def test_spec_salvar_memoria_registrada_no_registro_padrao() -> None:
    salvos: list[tuple[str, str, str, int]] = []
    registro = montar_registro(
        {},
        executar_acao_tipada=lambda g, a, e: {"ok": True, "texto": "ok"},
        salvar_memoria_banco=lambda t, c, f, i: salvos.append((t, c, f, i)),
    )
    assert "salvar_memoria" in registro.nomes()

    res = registro.executar(
        "salvar_memoria",
        {"chave": "rotina", "fato": "Usuario revisa o projeto toda segunda", "importancia": 2},
        "toda segunda eu reviso o projeto",
    )
    assert res["ok"] is True
    assert salvos == [("fato", "rotina", "Usuario revisa o projeto toda segunda", 2)]


def test_extrair_e_salvar_fatos_sem_duplicar_no_turno() -> None:
    salvos: list[tuple[str, str, str, int]] = []

    def banco(tipo: str, chave: str, fato: str, importancia: int) -> None:
        salvos.append((tipo, chave, fato, importancia))

    def gerar(system: str, prompt: str) -> str:
        assert "FATOS_CONHECIDOS" in prompt
        return json.dumps({
            "fatos": [
                {"chave": "prefere_tema_escuro", "fato": "Usuario prefere tema escuro", "importancia": 4},
                {"chave": "tema", "fato": "Usuario prefere tema escuro", "importancia": 3},
                {"chave": "ja_conhecido", "fato": "Usuario mora em Sao Paulo", "importancia": 3},
            ]
        })

    resultado = extrair_e_salvar_fatos(
        "prefiro tema escuro",
        "Anotado!",
        ["Usuario mora em Sao Paulo"],
        gerar,
        salvar_no_banco=banco,
    )
    assert len(resultado) == 1
    assert salvos == [("fato", "prefere_tema_escuro", "Usuario prefere tema escuro", 4)]
    assert spec_salvar_memoria(banco).nome == "salvar_memoria"


def test_extrair_fatos_sem_fato_novo_retorna_vazio() -> None:
    resultado = extrair_e_salvar_fatos(
        "pesquisa gatos no youtube",
        "Pesquisa aberta.",
        [],
        lambda s, p: '{"fatos": []}',
        salvar_no_banco=lambda *a: None,
    )
    assert resultado == []


# --------------------------------------------------------------------------
# 5) Fluxo 2 etapas, tipos_entrada.json e anti-falsa-confirmacao
# --------------------------------------------------------------------------

def test_prompt_inicial_nao_informa_ferramentas() -> None:
    prompt = montar_prompt_planejamento("pesquisa gatos no youtube")
    assert "GATILHOS_ATIVOS" not in prompt
    assert "PESQUISAR_NO_YOUTUBE" not in prompt
    assert "executar_acao" not in prompt
    assert "GATILHOS_ATIVOS" not in SYSTEM_PLANEJADOR

    sp = system_prompt(
        memorias=[],
        acoes={"PESQUISAR_NO_YOUTUBE": object(), "ABRIR_YOUTUBE": object()},
    )
    assert "Ações válidas" not in sp
    assert "PESQUISAR_NO_YOUTUBE" not in sp
    assert "[ACAO" not in sp


def test_fluxo_duas_etapas_planeja_busca_seleciona_executa() -> None:
    reg = _registro_simples()
    for g in ("PESQUISAR_NO_GOOGLE", "ABRIR_YOUTUBE"):
        reg.registrar_gatilho(
            GatilhoRegra(
                gatilho=g,
                ferramenta="executar_acao",
                argumentos_padrao={"gatilho": g},
            )
        )

    ordem: list[str] = []

    def gerar(system: str, prompt: str) -> str:
        if _eh_seletor(system):
            ordem.append("SELETOR")
            cands = _extrair_candidatas_do_prompt(prompt)
            assert any(c.get("gatilho") == "PESQUISAR_NO_YOUTUBE" for c in cands)
            return json.dumps({
                "ferramenta": "executar_acao",
                "gatilho": "PESQUISAR_NO_YOUTUBE",
                "args": {"termo": "gatos"},
            })
        if _eh_planejador(system):
            ordem.append("PLANEJADOR")
            assert "GATILHOS_ATIVOS" not in prompt
            return json.dumps({
                "passos": [{"descricao": "pesquisar gatos no youtube", "termo": "gatos"}]
            })
        if _eh_replan(system):
            ordem.append("REPLAN")
            return '{"passos": []}'
        ordem.append("FINAL")
        return "Pesquisa aberta."

    out = rodar_laco_agente("pesquisa gatos no youtube", reg, gerar)
    assert ordem in (["PLANEJADOR", "SELETOR"], ["PLANEJADOR", "SELETOR", "FINAL"])
    assert out.selecoes == 1
    assert not out.abortado_por_erro
    assert out.passos_executados[0]["args"]["gatilho"] == "PESQUISAR_NO_YOUTUBE"
    assert out.passos_executados[0]["args"]["termo"] == "gatos"


def test_seletor_fora_da_lista_e_barrado() -> None:
    reg = _registro_simples()

    def gerar(system: str, prompt: str) -> str:
        if _eh_seletor(system):
            return '{"ferramenta": "executar_acao", "gatilho": "FORMATAR_DISCO", "args": {}}'
        if _eh_planejador(system):
            return '{"passos": [{"descricao": "pesquisar gatos no youtube", "termo": "gatos"}]}'
        if _eh_replan(system):
            return '{"passos": []}'
        return "FINAL"

    out = rodar_laco_agente("pesquisa gatos no youtube", reg, gerar)
    assert out.passos_executados == []
    assert out.selecoes == 0
    assert not out.abortado_por_erro


def test_seletor_sem_ferramenta_evita_falsa_confirmacao_em_lembrete() -> None:
    with tempfile.TemporaryDirectory() as td:
        reg, chamadas = _registro_com_notas(Path(td))

        def gerar(system: str, prompt: str) -> str:
            if _eh_seletor(system):
                return '{"ferramenta": null}'
            if _eh_planejador(system):
                return '{"passos": [{"descricao": "anotar lembrete de lavar sapato"}]}'
            if _eh_replan(system):
                return '{"passos": []}'
            return "Pronto, criei sua nota de lembrete!"

        out = rodar_laco_agente("me lembre de lavar o sapato amanha", reg, gerar)
        assert out.selecoes == 0
        assert chamadas == []


def test_fluxo_lembrete_executa_salvar_nota_de_fato() -> None:
    with tempfile.TemporaryDirectory() as td:
        pasta = Path(td)
        reg, chamadas = _registro_com_notas(pasta)

        def gerar(system: str, prompt: str) -> str:
            if _eh_seletor(system):
                return json.dumps({
                    "ferramenta": "salvar_nota",
                    "gatilho": None,
                    "args": {
                        "titulo": "Lembretes",
                        "conteudo": "- Lembrar Guilherme de lavar o sapato amanha.",
                    },
                })
            if _eh_planejador(system):
                return '{"passos": [{"descricao": "salvar lembrete de lavar o sapato amanha", "titulo": "Lembretes"}]}'
            return "Lembrete salvo."

        out = rodar_laco_agente("quero que me lembre de lavar o sapato amanha", reg, gerar)
        assert out.selecoes == 1
        assert len(chamadas) == 1 and chamadas[0]["ferramenta"] == "salvar_nota"
        assert (pasta / "Lembretes.md").is_file()


def test_tipos_entrada_politicas_e_fallback() -> None:
    tipos = carregar_tipos_padrao()
    if tipos:
        assert tipos[0].chave == "correcao_estado"
        assert classificar_entrada_heuristica("estou estudando c++", tipos).chave == "fato_estado"
        assert classificar_entrada_heuristica("parei de estudar c++", tipos).chave == "correcao_estado"
        resumo = resumir_tipos_para_prompt(tipos)
        assert "TIPOS_DE_ENTRADA" in resumo
        assert '"tipos"' not in resumo
        assert '"exemplos_positivos"' not in resumo

    with tempfile.TemporaryDirectory() as td:
        ruim = Path(td) / "tipos.json"
        ruim.write_text("{json quebrado", encoding="utf-8")
        assert carregar_tipos_entrada(ruim) == []
        assert carregar_tipos_entrada(Path(td) / "inexistente.json") == []


def test_buscar_candidatas_respeita_nao_salvar_e_pedido_explicito() -> None:
    with tempfile.TemporaryDirectory() as td:
        reg, _ = _registro_com_notas(Path(td))

        cands_cmd = reg.buscar_candidatas("abre o youtube")
        assert all(c["ferramenta"] != "salvar_nota" for c in cands_cmd)

        cands_cod = reg.buscar_candidatas("Trecho de c++ código de c++")
        assert all(c["ferramenta"] != "salvar_nota" for c in cands_cod)

        cands_expl = reg.buscar_candidatas("salva uma nota sobre o youtube")
        assert any(c["ferramenta"] == "salvar_nota" for c in cands_expl)

        cands_fato = reg.buscar_candidatas("estou estudando c++")
        nomes_fato = {c["ferramenta"] for c in cands_fato}
        assert "salvar_nota" in nomes_fato or "editar_nota" in nomes_fato


# --------------------------------------------------------------------------
# Runner manual
# --------------------------------------------------------------------------

if __name__ == "__main__":
    testes = [
        (nome, obj)
        for nome, obj in sorted(globals().items())
        if nome.startswith("test_") and callable(obj)
    ]
    falhas = 0
    for nome, fn in testes:
        try:
            fn()
            print(f"PASS {nome}")
        except Exception as exc:  # noqa: BLE001
            falhas += 1
            print(f"FAIL {nome}: {exc!r}")
    print(f"\n{len(testes) - falhas}/{len(testes)} testes passaram.")
    sys.exit(1 if falhas else 0)