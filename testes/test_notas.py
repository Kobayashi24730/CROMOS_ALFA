"""Teste de fumaca das notas: roda com
    python -X utf8 testes\\test_notas_funcionando.py
Usa pasta temporaria; nao toca em data/notas.
"""
from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from cromos_alfa.agente.notas import (  # noqa: E402
    MAX_CHARS_CONTEUDO,
    backlinks_de,
    specs_notas,
    titulos_notas,
)


def _specs(pasta: Path):
    ler, salvar, editar = specs_notas(pasta=pasta)
    return ler.handler, salvar.handler, editar.handler


def test_salvar_e_ler_com_acentos() -> None:
    with tempfile.TemporaryDirectory() as td:
        pasta = Path(td)
        ler, salvar, _ = _specs(pasta)
        r = salvar({"titulo": "Lista de Compras", "conteudo": "Pão, café e açúcar"}, "")
        assert r["ok"] is True and r["dados"]["modo"] == "criada"
        assert (pasta / "Lista-de-Compras.md").exists()
        r = ler({"titulo": "Lista de Compras"}, "")
        assert r["ok"] is True and "Pão, café e açúcar" in r["texto"]


def test_salvar_de_novo_marca_como_atualizada() -> None:
    with tempfile.TemporaryDirectory() as td:
        _, salvar, _ = _specs(Path(td))
        salvar({"titulo": "X", "conteudo": "um"}, "")
        r = salvar({"titulo": "X", "conteudo": "dois"}, "")
        assert r["ok"] is True and r["dados"]["modo"] == "atualizada"


def test_ler_nota_inexistente_falha_sem_criar() -> None:
    with tempfile.TemporaryDirectory() as td:
        pasta = Path(td)
        ler, _, _ = _specs(pasta)
        r = ler({"titulo": "nao existe"}, "")
        assert r["ok"] is False
        assert list(pasta.glob("*.md")) == []


def test_editar_substituir_e_anexar() -> None:
    with tempfile.TemporaryDirectory() as td:
        ler, salvar, editar = _specs(Path(td))
        salvar({"titulo": "Tarefas", "conteudo": "- comprar pao\n- estudar"}, "")
        r = editar({"titulo": "Tarefas", "trecho_antigo": "comprar pao",
                    "trecho_novo": "comprar leite"}, "")
        assert r["ok"] is True
        r = editar({"titulo": "Tarefas", "modo": "anexar", "conteudo": "- dormir"}, "")
        assert r["ok"] is True
        texto = ler({"titulo": "Tarefas"}, "")["texto"]
        assert "comprar leite" in texto and "comprar pao" not in texto
        assert "- dormir" in texto and "- estudar" in texto


def test_editar_trecho_repetido_exige_substituir_tudo() -> None:
    with tempfile.TemporaryDirectory() as td:
        ler, salvar, editar = _specs(Path(td))
        salvar({"titulo": "Rep", "conteudo": "a b a"}, "")
        r = editar({"titulo": "Rep", "trecho_antigo": "a", "trecho_novo": "z"}, "")
        assert r["ok"] is False  # ambiguo: nao pode editar em silencio
        assert ler({"titulo": "Rep"}, "")["texto"].startswith("a b a")
        r = editar({"titulo": "Rep", "trecho_antigo": "a", "trecho_novo": "z",
                    "substituir_tudo": True}, "")
        assert r["ok"] is True
        assert ler({"titulo": "Rep"}, "")["texto"].startswith("z b z")


def test_editar_trecho_inexistente_e_nota_inexistente() -> None:
    with tempfile.TemporaryDirectory() as td:
        _, salvar, editar = _specs(Path(td))
        salvar({"titulo": "N", "conteudo": "abc"}, "")
        assert editar({"titulo": "N", "trecho_antigo": "zzz", "trecho_novo": "y"}, "")["ok"] is False
        assert editar({"titulo": "Fantasma", "modo": "anexar", "conteudo": "x"}, "")["ok"] is False
        assert editar({"titulo": "N", "modo": "apagar"}, "")["ok"] is False


def test_titulos_perigosos_sao_recusados() -> None:
    with tempfile.TemporaryDirectory() as td:
        pasta = Path(td) / "notas"
        _, salvar, _ = _specs(pasta)
        for ruim in ("../fora", "..\\fora", "C:\\x", "/etc/passwd", "a/b", "", "   ", "..", 123, None):
            r = salvar({"titulo": ruim, "conteudo": "x"}, "")
            assert r["ok"] is False, f"aceitou titulo perigoso: {ruim!r}"
        assert list(Path(td).rglob("*.md")) == []


def test_limite_de_tamanho_e_conteudo_invalido() -> None:
    with tempfile.TemporaryDirectory() as td:
        pasta = Path(td)
        _, salvar, _ = _specs(pasta)
        assert salvar({"titulo": "Gigante", "conteudo": "x" * (MAX_CHARS_CONTEUDO + 1)}, "")["ok"] is False
        assert salvar({"titulo": "Num", "conteudo": 42}, "")["ok"] is False
        assert list(pasta.glob("*.md")) == []


def test_backlinks_e_listagem() -> None:
    with tempfile.TemporaryDirectory() as td:
        pasta = Path(td)
        _, salvar, _ = _specs(pasta)
        salvar({"titulo": "Ideias", "conteudo": "ver [[Projeto Alfa]]"}, "")
        salvar({"titulo": "Projeto Alfa", "conteudo": "fim"}, "")
        assert backlinks_de("Projeto Alfa", pasta=pasta) == ["Ideias"]
        assert titulos_notas(pasta=pasta) == ["Ideias", "Projeto-Alfa"]


def test_registro_padrao_expoe_as_tres_ferramentas_de_nota() -> None:
    from cromos_alfa.agente.registro_padrao import montar_registro

    registro = montar_registro({}, executar_acao_tipada=lambda g, a, e: {"ok": True, "texto": ""})
    nomes = set(registro.nomes())
    assert {"ler_nota", "salvar_nota", "editar_nota"} <= nomes, nomes


def main() -> int:
    testes = [(n, f) for n, f in sorted(globals().items())
              if n.startswith("test_") and callable(f)]
    ok = 0
    for nome, fn in testes:
        try:
            fn()
            print(f"PASS {nome}")
            ok += 1
        except Exception as exc:
            print(f"FAIL {nome}: {exc!r}")
            traceback.print_exc(limit=2)
    print(f"\n{ok}/{len(testes)} testes passaram.")
    return 0 if ok == len(testes) else 1


if __name__ == "__main__":
    raise SystemExit(main())