"""02 TESTE_LACO: executa todas as intencoes do plano, na ordem, sem inventar passos.
Entrada: Salve que estou estudando Python e depois consulte essa nota.
Esperado: salvar a nota e executar a consulta, sem acoes extras."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comum as c  # noqa: E402

FRASE = "Salve que estou estudando Python e depois consulte essa nota."
LEITURA = ("ler_nota", "buscar_notas", "consultar_nota", "listar_notas")


class TesteLaco(unittest.TestCase):
    def setUp(self):
        self._td = c.pasta_temp()
        self.out, self.chamadas, self.modelo = c.rodar_laco(FRASE, Path(self._td.name))
        self.nomes = [n for n, _, _ in self.chamadas]

    def tearDown(self):
        self._td.cleanup()

    def test_nao_perde_intencao_salvar(self):
        self.assertIn("salvar_nota", self.nomes)

    def test_nao_perde_intencao_consultar(self):
        self.assertTrue(any(n in LEITURA for n in self.nomes), f"ferramentas={self.nomes}")

    def test_ordem_salvar_antes_de_consultar(self):
        s = [i for i, n in enumerate(self.nomes) if n == "salvar_nota"]
        l = [i for i, n in enumerate(self.nomes) if n in LEITURA]
        self.assertTrue(s and l and s[0] < l[0], f"ferramentas={self.nomes}")

    def test_nao_inventa_passos_complementares(self):
        extras = [n for n in self.nomes if n not in ("salvar_nota", "editar_nota") + LEITURA]
        self.assertEqual(extras, [])

    def test_titulo_da_nota_nao_carrega_a_segunda_intencao(self):
        titulos = [str(a.get("titulo", "")) for n, a, _ in self.chamadas if n == "salvar_nota"]
        self.assertTrue(titulos)
        for t in titulos:
            self.assertNotIn("consulte", t.lower(), t)
            self.assertIn("python", t.lower())
            self.assertEqual(t, "estudo/Python")

    def test_consulta_usa_exatamente_a_nota_que_foi_criada(self):
        leituras = [a for n, a, _ in self.chamadas if n in LEITURA]
        self.assertTrue(leituras)
        self.assertEqual(leituras[0].get("titulo"), "estudo/Python")

    def test_todos_os_passos_ok_e_sem_abortar(self):
        self.assertFalse(self.out.abortado_por_erro)
        self.assertTrue(all(r.get("ok") for _, _, r in self.chamadas))

    def test_eventos_de_progresso_nao_substituem_a_resposta_final(self):
        eventos = []
        with c.pasta_temp() as td:
            out, chamadas, _ = c.rodar_laco(FRASE, Path(td), on_progresso=eventos.append)

        tipos = [e.get("tipo") for e in eventos]
        self.assertIn("plano_pronto", tipos)
        self.assertIn("etapa_iniciada", tipos)
        self.assertIn("etapa_concluida", tipos)
        self.assertEqual(tipos[-1], "preparando_resposta")
        for evento in eventos:
            self.assertIn(evento.get("categoria"), ("progresso", "evento"))
            self.assertIs(evento.get("finalizado"), False)
        conclusoes = [e for e in eventos if e.get("tipo") == "etapa_concluida"]
        self.assertTrue(conclusoes)
        self.assertTrue(all(e.get("categoria") == "evento" for e in conclusoes))
        self.assertGreaterEqual(tipos.count("etapa_concluida"), 2)
        self.assertTrue(out.resposta.strip(), "o progresso não pode substituir a resposta final")
        self.assertEqual(len(chamadas), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
