"""Cobre o que falhou no uso real: 'coloque nas suas notas' (sem conteudo), resposta em JSON
e replan abrindo o Google. Rode: python -X utf8 testes\\test_conversa_e_falhas.py"""
from __future__ import annotations

import json
import sys
import tempfile
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from cromos_alfa.agente.ferramentas import FerramentaSpec, GatilhoRegra, RegistroFerramentas  # noqa: E402
from cromos_alfa.agente.laco import rodar_laco_agente  # noqa: E402
from cromos_alfa.agente.notas import specs_notas  # noqa: E402

CONVERSA = [
    {"role": "user", "content": "eu gosto de café sem açúcar e de música lo-fi"},
    {"role": "assistant", "content": "Anotei seus gostos: café sem açúcar e lo-fi."},
]


def _registro(pasta: Path) -> tuple[RegistroFerramentas, list[str]]:
    abertas: list[str] = []
    reg = RegistroFerramentas()
    for spec in specs_notas(pasta=pasta):
        reg.registrar(spec)

    def _acao(args: dict, entrada: str = "") -> dict:
        abertas.append(str(args.get("termo")))
        return {"ok": True, "texto": f"URL aberta: {args.get('termo')}"}

    reg.registrar(FerramentaSpec(
        nome="executar_acao", descricao="executa acao local",
        parametros={"type": "object", "properties": {"gatilho": {"type": "string"}}},
        handler=_acao,
    ))
    reg.registrar_gatilho(GatilhoRegra(
        gatilho="PESQUISAR GOOGLE", ferramenta="executar_acao",
        argumentos_padrao={"gatilho": "PESQUISAR GOOGLE"},
        descricao="pesquisar buscar google", aceita_termo=True,
    ))
    return reg, abertas


def _llm(planejador: str, seletor: str | None = None, replan: str = '{"passos": []}'):
    log: list[tuple[str, str]] = []

    def gerar(system: str, prompt: str) -> str:
        s = system.lower()
        log.append((s[:40], prompt))
        if "seletor" in s:
            return seletor or '{"ferramenta": null}'
        if "correção" in s or "correcao" in s:
            return replan
        if "planejador" in s:
            return planejador
        return "RESPOSTA LIVRE DO MODELO"

    return gerar, log


def test_coloque_nas_notas_usa_a_conversa_recente() -> None:
    with tempfile.TemporaryDirectory() as td:
        reg, _ = _registro(Path(td))
        gerar, log = _llm(
            '{"passos": [{"descricao": "guardar nos gostos que o usuario gosta de cafe", '
            '"titulo": "Gostos", "conteudo": "Gosta de café sem açúcar e de lo-fi."}]}',
            '{"ferramenta": "salvar_nota", "gatilho": null, "args": {}}',
        )
        out = rodar_laco_agente("coloque nas suas notas", reg, gerar, contexto_recente=CONVERSA)
        assert "CONVERSA_RECENTE:" in log[0][1] and "café sem açúcar" in log[0][1]
        assert out.passos_executados and out.passos_executados[0]["resultado"]["ok"] is True
        assert "lo-fi" in (Path(td) / "Gostos.md").read_text(encoding="utf-8")


def test_sem_conteudo_nao_replaneja_nem_abre_google_nem_devolve_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        reg, abertas = _registro(Path(td))
        gerar, log = _llm(
            '{"passos": [{"descricao": "salvar uma nota", "titulo": "Gostos"}]}',
            '{"ferramenta": "salvar_nota", "gatilho": null, "args": {}}',
            replan='{"passos": [{"descricao": "pesquisar Gostos.md no google", "termo": "Gostos.md"}]}',
        )
        out = rodar_laco_agente("coloque nas suas notas", reg, gerar)
        assert out.replans == 0, "faltar dado nao e erro que outra ferramenta resolva"
        assert abertas == [], "nao pode abrir pesquisa por causa de nota"
        assert not out.resposta.lstrip().startswith("{") and '"resultados"' not in out.resposta
        assert "Faltam dados" in out.resposta and "conteudo" in out.resposta
        assert not any("PASSOS_EXECUTADOS" in p for _, p in log)


def test_resposta_de_falha_e_texto_e_sem_chamar_o_modelo_de_novo() -> None:
    with tempfile.TemporaryDirectory() as td:
        reg, _ = _registro(Path(td))
        gerar, log = _llm(
            '{"passos": [{"descricao": "ler a nota inexistente", "titulo": "Nada"}]}',
            '{"ferramenta": "ler_nota", "gatilho": null, "args": {}}',
        )
        out = rodar_laco_agente("le a nota Nada", reg, gerar)
        assert out.resposta.startswith("Não consegui concluir:"), out.resposta
        assert "RESPOSTA LIVRE" not in out.resposta
        # planejador + seletor + 1 replan (que desiste); nenhuma chamada final de texto livre
        assert len(log) == 3 and "PASSOS_EXECUTADOS" in log[2][1], [x[0] for x in log]


def test_conversa_pura_e_delegada_ao_chat() -> None:
    with tempfile.TemporaryDirectory() as td:
        reg, _ = _registro(Path(td))
        gerar, log = _llm('{"passos": []}')
        out = rodar_laco_agente("oi, tudo bem?", reg, gerar, delegar_conversa=True)
        assert out.sem_passos is True and out.resposta == ""
        assert len(log) == 1  # so o planejador


def test_passo_sem_ferramenta_adequada_tambem_vira_conversa() -> None:
    with tempfile.TemporaryDirectory() as td:
        reg, _ = _registro(Path(td))
        gerar, _ = _llm('{"passos": [{"descricao": "cumprimentar o usuario"}]}')
        out = rodar_laco_agente("oi", reg, gerar, delegar_conversa=True)
        assert out.sem_passos is True


def test_candidatas_sem_relacao_nao_entram_na_lista() -> None:
    with tempfile.TemporaryDirectory() as td:
        reg, _ = _registro(Path(td))
        nomes = [(c["ferramenta"], c["gatilho"]) for c in reg.buscar_candidatas("salvar nota Gostos.md")]
        assert ("executar_acao", "PESQUISAR GOOGLE") not in nomes
        assert ("salvar_nota", None) in nomes
        assert reg.buscar_candidatas("xyzzy qwerty") == []


def test_palavras_chave_do_banco_ajudam_a_achar_a_acao() -> None:
    with tempfile.TemporaryDirectory() as td:
        reg, _ = _registro(Path(td))
        nomes = [c["gatilho"] for c in reg.buscar_candidatas("busca receitas na internet no google")]
        assert "PESQUISAR GOOGLE" in nomes


def _tipos_de_teste():
    from cromos_alfa.agente.tipos_entrada import TipoEntrada
    return [TipoEntrada(
        chave="lembrete_tarefa", descricao="", politica_notas="anexar", nota_alvo="Lembretes.md",
        estilo_registro="", palavras_chave=("me lembre", "me lembra", "lembrar"),
        exemplos_positivos=("quero que me lembre de lavar o sapato amanhã",), exemplos_negativos=(),
        ferramentas_sugeridas=("salvar_nota",),
    )]


def test_replay_do_log_real_um_lembrete_vira_uma_linha_na_nota() -> None:
    #? Saidas EXATAS do 3B no diagnostico: 3 passos duplicados, "termo" no lugar de
    #? titulo/conteudo e "gatilho" inventado ("anexar ao final") em ferramenta comum.
    import cromos_alfa.agente.tipos_entrada as te
    original = te.carregar_tipos_padrao
    te.carregar_tipos_padrao = _tipos_de_teste
    try:
        with tempfile.TemporaryDirectory() as td:
            reg, _ = _registro(Path(td))
            respostas_seletor = iter([
                '{"ferramenta": "salvar_nota", "gatilho": null, "args": {"termo": "lavamento de sapato #1"}}',
                '{"ferramenta": "salvar_nota", "gatilho": "anexar ao final", "args": {"titulo": "Lembretes", "conteudo": "Lavar sapato #1"}}',
                '{"ferramenta": "salvar_nota", "gatilho": null, "args": {"termo": "lavamento de sapato #1", "conteudo": "quero que me lembre de lavar meu sapato amanhã"}}',
            ])

            def gerar(system: str, prompt: str) -> str:
                s = system.lower()
                if "seletor" in s:
                    return next(respostas_seletor)
                if "planejador" in s:
                    return ('{"passos": [{"descricao": "criar um lembrete", "termo": "lavamento de sapato #1"}, '
                            '{"descricao": "anexar o lembrete ao Lembretes.md", "termo": "lavamento de sapato #1"}, '
                            '{"descricao": "salvar o lembrete no Lembretes.md", "termo": "lavamento de sapato #1", '
                            '"conteudo": "quero que me lembre de lavar meu sapato amanhã"}]}')
                return "?"

            out = rodar_laco_agente("Me lembre de lavar meu sapato amanhã", reg, gerar)
            assert len(out.passos_executados) == 1, out.passos_executados
            assert out.passos_executados[0]["resultado"]["ok"] is True, out.resposta
            nota = (Path(td) / "Lembretes.md").read_text(encoding="utf-8")
            assert nota.strip() == "- lavar meu sapato amanhã", repr(nota)
            assert "Faltam dados" not in out.resposta and not out.resposta.startswith("{")
    finally:
        te.carregar_tipos_padrao = original


def test_lembretes_seguintes_acrescentam_na_mesma_nota() -> None:
    import cromos_alfa.agente.tipos_entrada as te
    original = te.carregar_tipos_padrao
    te.carregar_tipos_padrao = _tipos_de_teste
    try:
        with tempfile.TemporaryDirectory() as td:
            reg, _ = _registro(Path(td))

            def gerar(system: str, prompt: str) -> str:
                s = system.lower()
                if "seletor" in s:
                    return '{"ferramenta": "salvar_nota", "gatilho": null, "args": {}}'
                return '{"passos": [{"descricao": "criar um lembrete"}]}'

            rodar_laco_agente("Me lembre de lavar meu sapato amanhã", reg, gerar)
            rodar_laco_agente("me lembra de pagar a luz sexta", reg, gerar)
            linhas = (Path(td) / "Lembretes.md").read_text(encoding="utf-8").strip().splitlines()
            assert linhas == ["- lavar meu sapato amanhã", "- pagar a luz sexta"], linhas
    finally:
        te.carregar_tipos_padrao = original


def test_seletor_ve_os_argumentos_de_cada_candidata() -> None:
    with tempfile.TemporaryDirectory() as td:
        reg, _ = _registro(Path(td))
        cands = {c["ferramenta"]: c for c in reg.buscar_candidatas("salvar uma nota")}
        assert set(cands["salvar_nota"]["args"]) >= {"titulo*", "conteudo*", "anexar"}


def test_args_fora_do_catalogo_sao_descartados() -> None:
    with tempfile.TemporaryDirectory() as td:
        reg, _ = _registro(Path(td))
        gerar, _ = _llm(
            '{"passos": [{"descricao": "salvar uma nota", "titulo": "X", "conteudo": "oi", "termo": "lixo", "_pasta": "/etc"}]}',
            '{"ferramenta": "salvar_nota", "gatilho": null, "args": {"termo": "lixo", "_pasta_notas": "/tmp"}}',
        )
        out = rodar_laco_agente("anota oi na nota X", reg, gerar)
        args = out.passos_executados[0]["args"]
        assert set(args) <= {"titulo", "conteudo", "anexar"}, args


def main() -> int:
    testes = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    ok = 0
    for nome, fn in testes:
        try:
            fn(); print(f"PASS {nome}"); ok += 1
        except Exception as exc:
            print(f"FAIL {nome}: {exc!r}"); traceback.print_exc(limit=3)
    print(f"\n{ok}/{len(testes)} testes passaram.")
    return 0 if ok == len(testes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
