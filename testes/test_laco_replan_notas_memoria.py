"""Testes das atualizacoes do laco do agente, notas ligadas e memoria.

Cobre:
1. Correcao do falso "passo_invalido" apos sucesso (cadeia inventada pelo
   planejador nao derruba um pedido ja cumprido).
2. Replanejamento: o erro volta ao modelo, que corrige o passo
   (max_replans), mantendo a trava de max_erros_seguidos.
3. Notas ligadas com [[links]] e backlinks automaticos em data/notas/.
4. Ferramenta salvar_memoria e extracao automatica de fatos no fim do turno.

Sem Ollama, sem banco e sem pytest: usa um gerar_texto simulado.
Roda com pytest ou direto:  python testes/test_laco_replan_notas_memoria.py
"""
from __future__ import annotations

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
from cromos_alfa.agente.notas import (  # noqa: E402
    PASTA_NOTAS_PADRAO,
    backlinks_de,
    extrair_links,
    specs_notas,
    titulos_notas,
)
from cromos_alfa.agente.registro_padrao import montar_registro  # noqa: E402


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


def _eh_replan(system: str) -> bool:
    return "CORRE" in (system or "").upper()


def _eh_planejador(system: str) -> bool:
    return "planejador" in (system or "").lower() and not _eh_replan(system)


# --------------------------------------------------------------------------
# 1) passo_invalido depois de sucesso nao derruba o pedido cumprido
# --------------------------------------------------------------------------

def test_passo_invalido_apos_sucesso_nao_aborta() -> None:
    def gerar(system: str, prompt: str) -> str:
        if _eh_planejador(system):
            return (
                '{"passos": ['
                '{"ferramenta": "executar_acao", "gatilho": "PESQUISAR_NO_YOUTUBE", "termo": "gatos"},'
                '{"ferramenta": "executar_acao", "gatilho": "ABRIR_YOUTUBE_RESULTADO", "termo": "gatos"},'
                '{"ferramenta": "executar_acao", "gatilho": "CLICAR_PRIMEIRO_VIDEO", "termo": "gatos"}]}'
            )
        return "Pesquisa aberta no YouTube."

    out = rodar_laco_agente(
        "pesquisa gatos no youtube", _registro_simples(), gerar
    )
    assert not out.abortado_por_erro
    assert out.erros_seguidos == 0
    assert len(out.passos_executados) == 1
    assert out.passos_executados[0]["resultado"]["ok"] is True


def test_gatilho_com_sufixo_resolve_por_prefixo() -> None:
    def gerar(system: str, prompt: str) -> str:
        if _eh_planejador(system):
            return (
                '{"passos": [{"ferramenta": "executar_acao", '
                '"gatilho": "PESQUISAR_NO_YOUTUBE_COM_TERMO", "termo": "gatos"}]}'
            )
        return "FINAL"

    out = rodar_laco_agente(
        "pesquisa gatos no youtube", _registro_simples(), gerar
    )
    assert out.passos_executados[0]["resultado"]["ok"] is True
    assert out.passos_executados[0]["ferramenta"] == "executar_acao"


# --------------------------------------------------------------------------
# 2) Replanejamento: erro volta ao modelo e ele corrige o passo
# --------------------------------------------------------------------------

def test_replan_corrige_gatilho_inventado() -> None:
    chamadas = {"planner": 0, "replan": 0, "final": 0}

    def gerar(system: str, prompt: str) -> str:
        if _eh_replan(system):
            chamadas["replan"] += 1
            # o erro precisa voltar para o modelo corrigir
            assert "ERRO_ATUAL" in prompt
            assert "PASSOS_EXECUTADOS" in prompt
            assert "PESQUISAR_YOUTUBE_VIDEOS" in prompt
            return (
                '{"passos": [{"ferramenta": "executar_acao", '
                '"gatilho": "PESQUISAR_NO_YOUTUBE", "termo": "gatos"}]}'
            )
        if _eh_planejador(system):
            chamadas["planner"] += 1
            return (
                '{"passos": [{"ferramenta": "executar_acao", '
                '"gatilho": "PESQUISAR_YOUTUBE_VIDEOS", "termo": "gatos"}]}'
            )
        chamadas["final"] += 1
        return "FINAL"

    out = rodar_laco_agente(
        "pesquisa gatos no youtube", _registro_simples(), gerar
    )
    assert chamadas == {"planner": 1, "replan": 1, "final": 1}
    assert out.replans == 1
    assert not out.abortado_por_erro
    assert out.passos_executados[0]["resultado"]["ok"] is False
    assert out.passos_executados[-1]["resultado"]["ok"] is True


def test_sem_correcao_mantem_trava_de_erros_seguidos() -> None:
    def gerar(system: str, prompt: str) -> str:
        if _eh_planejador(system):
            return (
                '{"passos": ['
                '{"ferramenta": "executar_acao", "gatilho": "INVENTADO_A"},'
                '{"ferramenta": "executar_acao", "gatilho": "INVENTADO_B"},'
                '{"ferramenta": "executar_acao", "gatilho": "INVENTADO_C"}]}'
            )
        if _eh_replan(system):
            return '{"passos": []}'  # modelo nao consegue corrigir
        return "FINAL"

    out = rodar_laco_agente("faz algo inventado", _registro_simples(), gerar)
    assert out.abortado_por_erro is True
    assert len(out.passos_executados) == 3
    assert out.erros_seguidos == 3


def test_replan_nao_repete_passo_que_falhou() -> None:
    # Se o replan devolver o MESMO gatilho+termo que falhou, o laco
    # descarta (filtro de passos novos) e cai na trava de erros.
    def gerar(system: str, prompt: str) -> str:
        if _eh_planejador(system):
            return '{"passos": [{"ferramenta": "executar_acao", "gatilho": "INVENTADO_A"}]}'
        if _eh_replan(system):
            return '{"passos": [{"ferramenta": "executar_acao", "gatilho": "INVENTADO_A"}]}'
        return "FINAL"

    out = rodar_laco_agente("faz algo inventado", _registro_simples(), gerar)
    assert out.replans >= 1
    # O passo repetido foi descartado pelo filtro de passos novos: so o
    # passo original (1 erro) consta no historico, sem loop e sem repetir.
    assert len(out.passos_executados) == 1
    assert out.passos_executados[0]["resultado"]["ok"] is False
    assert all(
        p["args"].get("gatilho") != "PESQUISAR_NO_YOUTUBE"
        for p in out.passos_executados
    )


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
# 3) Notas ligadas ([[links]] + backlinks) em data/notas/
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
        # no instante do 1o save, as duas notas ligadas ainda nao existem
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


def test_pasta_notas_nao_vem_dos_args_do_modelo() -> None:
    # O planejador nao pode injetar caminho via _pasta_notas nos args.
    with tempfile.TemporaryDirectory() as td:
        pasta = Path(td)
        spec_ler, spec_salvar, _ = specs_notas(pasta=pasta)
        spec_salvar.handler(
            {"titulo": "Segredo", "conteudo": "conteudo certo"}, ""
        )
        res = spec_ler.handler(
            {"titulo": "Segredo", "_pasta_notas": "/tmp/fora-do-projeto"}, ""
        )
        assert res["ok"] is True
        assert "conteudo certo" in res["texto"]


# --------------------------------------------------------------------------
# 4) salvar_memoria + agente salvando fatos sozinho
# --------------------------------------------------------------------------

def test_salvar_memoria_direto_normaliza_e_chama_banco() -> None:
    salvos: list[tuple[str, str, str, int]] = []

    def banco(tipo: str, chave: str, fato: str, importancia: int) -> None:
        salvos.append((tipo, chave, fato, importancia))

    res = salvar_memoria_direto(
        "Prefere Tema Escuro!",
        "Usuario prefere tema escuro no editor",
        9,  # fora da faixa: deve clampar para 5
        salvar_no_banco=banco,
    )
    assert res["ok"] is True
    assert salvos == [
        ("fato", "prefere_tema_escuro", "Usuario prefere tema escuro no editor", 5)
    ]

    vazio = salvar_memoria_direto("x", "   ", 3, salvar_no_banco=banco)
    assert vazio["ok"] is False
    assert len(salvos) == 1  # fato vazio nao vai ao banco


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
    assert salvos == [
        ("fato", "rotina", "Usuario revisa o projeto toda segunda", 2)
    ]


def test_extrair_e_salvar_fatos_sem_duplicar_no_turno() -> None:
    salvos: list[tuple[str, str, str, int]] = []

    def banco(tipo: str, chave: str, fato: str, importancia: int) -> None:
        salvos.append((tipo, chave, fato, importancia))

    def gerar(system: str, prompt: str) -> str:
        assert "FATOS_CONHECIDOS" in prompt
        # modelo repete o mesmo fato com outra chave: salva uma vez so
        return (
            '{"fatos": ['
            '{"chave": "prefere_tema_escuro", "fato": "Usuario prefere tema escuro", "importancia": 4},'
            '{"chave": "tema", "fato": "Usuario prefere tema escuro", "importancia": 3},'
            '{"chave": "ja_conhecido", "fato": "Usuario mora em Sao Paulo", "importancia": 3}]}'
        )

    resultado = extrair_e_salvar_fatos(
        "prefiro tema escuro",
        "Anotado!",
        ["Usuario mora em Sao Paulo"],  # ja conhecido: nao salva de novo
        gerar,
        salvar_no_banco=banco,
    )
    assert len(resultado) == 1
    assert salvos == [
        ("fato", "prefere_tema_escuro", "Usuario prefere tema escuro", 4)
    ]

    # spec exposta para o planejador usar como ferramenta
    assert spec_salvar_memoria(banco).nome == "salvar_memoria"


def test_extrair_fatos_sem_fato_novo_retorna_vazio() -> None:
    def gerar(system: str, prompt: str) -> str:
        return '{"fatos": []}'

    resultado = extrair_e_salvar_fatos(
        "pesquisa gatos no youtube",
        "Pesquisa aberta.",
        [],
        gerar,
        salvar_no_banco=lambda *a: None,
    )
    assert resultado == []


# --------------------------------------------------------------------------
# Runner manual (sem pytest): python testes/test_laco_replan_notas_memoria.py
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
        except Exception as exc:  # noqa: BLE001 - runner simples
            falhas += 1
            print(f"FAIL {nome}: {exc!r}")
    print(f"\n{len(testes) - falhas}/{len(testes)} testes passaram.")
    sys.exit(1 if falhas else 0)
