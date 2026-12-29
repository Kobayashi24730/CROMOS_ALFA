import tempfile
from pathlib import Path

from cromos_alfa.agente.ferramentas import RegistroFerramentas
from cromos_alfa.agente.laco import rodar_laco_agente
from cromos_alfa.agente.notas import (
    backlinks_de,
    buscar_nota_relacionada,
    editar_nota,
    ler_nota,
    salvar_nota,
    specs_notas,
    titulos_notas,
)


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        pasta = Path(tmp) / "notas"
        (pasta / "estudo").mkdir(parents=True)
        (pasta / "estudo" / "cafe.md").write_text(
            "# Café Especial\nMétodos: V60 e Prensa Francesa.\nVer também [[Rotina]].\n",
            encoding="utf-8",
        )
        (pasta / "Rotina.md").write_text(
            "# Rotina\nEstudar café pela manhã.\n",
            encoding="utf-8",
        )

        # 1. spec_salvar.descricao deve ser str (não tuple)
        s_ler, s_salvar, s_editar = specs_notas(pasta=pasta)
        assert isinstance(s_salvar.descricao, str), f"descricao virou {type(s_salvar.descricao)}"
        print("OK 1 - specs_notas descricao é str")

        # 2. Registro populado + buscar_candidatas
        reg = RegistroFerramentas()
        for spec in (s_ler, s_salvar, s_editar):
            reg.registrar(spec)
        cands = reg.buscar_candidatas("salvar uma nota sobre café")
        nomes = [c["ferramenta"] for c in cands]
        assert "salvar_nota" in nomes, f"salvar_nota ausente: {nomes}"
        print("OK 2 - buscar_candidatas encontra salvar_nota:", nomes)

        # 3. Busca recursiva com normalização de acento
        achada = buscar_nota_relacionada("estou estudando sobre cafe", pasta=pasta)
        assert achada is not None and achada.name == "cafe.md", f"Achou: {achada}"
        print("OK 3 - buscar_nota_relacionada achou:", achada.relative_to(pasta))

        # 4. titulos_notas e backlinks recursivos
        titulos = titulos_notas(pasta=pasta)
        assert "cafe" in titulos and "Rotina" in titulos, titulos
        assert "cafe" in backlinks_de("Rotina", pasta=pasta)
        print("OK 4 - titulos_notas e backlinks_de recursivos:", titulos)

        # 5. ler_nota e editar_nota encontrando nota dentro de subpasta
        r_ler = ler_nota({"titulo": "cafe"}, _pasta=pasta)
        assert r_ler["ok"] and "V60" in r_ler["texto"], r_ler
        r_edit = editar_nota(
            {"titulo": "cafe", "modo": "anexar", "conteudo": "Novo teste: Aeropress."},
            _pasta=pasta,
        )
        assert r_edit["ok"] and "Aeropress" in (pasta / "estudo" / "cafe.md").read_text(encoding="utf-8")
        print("OK 5 - ler_nota/editar_nota funcionaram em subpasta")

        # 6. Segurança: bloquear path traversal
        for mal in ["../fora", r"..\..\windows\system32", "C:\\segredo.md", ""]:
            res = salvar_nota({"titulo": mal, "conteudo": "x"}, _pasta=pasta)
            assert not res["ok"], f"Deveria bloquear: {mal}"
        print("OK 6 - path traversal bloqueado")

        # 7. Laço em 2 etapas (mock determinístico do LLM)
        def fake_llm(system: str, user: str) -> str:
            if "DESTINCHAR" in system or "PLANEJ" in system.upper():
                return '{"passos": [{"descricao": "editar a nota de cafe", "titulo": "cafe"}]}'
            if "seletor" in system.lower():
                return '{"ferramenta": "editar_nota", "gatilho": null, "args": {"titulo": "cafe", "modo": "anexar", "conteudo": "Linha via laco"}}'
            return "Feito."

        resultado = rodar_laco_agente(
            entrada_usuario="estou estudando sobre cafe, anota isso",
            registro=reg,
            gerar_texto=fake_llm,
        )
        assert resultado.selecoes == 1, f"selecoes={resultado.selecoes}"
        assert not resultado.abortado_por_erro
        assert "Linha via laco" in (pasta / "estudo" / "cafe.md").read_text(encoding="utf-8")
        print("OK 7 - fluxo 2 etapas no laco executou editar_nota na subpasta")

    print("\nTODOS OS 7 TESTES PESADOS PASSARAM.")


if __name__ == "__main__":
    main()
