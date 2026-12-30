"""03 TESTE_FERRAMENTAS: ferramentas certas, argumentos certos, gravacao e leitura reais.
Operacao: Crie uma nota chamada Teste_CROMOS com o conteudo "Teste de gravação". Depois leia essa nota.
Esperado: arquivo criado, conteudo recuperado, confirmacao baseada no resultado real."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comum as c  # noqa: E402

FRASE = 'Crie uma nota chamada Teste_CROMOS com o conteúdo "Teste de gravação". Depois leia essa nota.'


class TesteFerramentas(unittest.TestCase):
    def setUp(self):
        self._td = c.pasta_temp()
        self.pasta = Path(self._td.name)
        self.out, self.chamadas, _ = c.rodar_laco(FRASE, self.pasta)
        self.nomes = [n for n, _, _ in self.chamadas]

    def tearDown(self):
        self._td.cleanup()

    def _arquivo(self):
        achados = list(self.pasta.rglob("Teste_CROMOS*.md"))
        return achados[0] if achados else None

    def test_ferramenta_de_criar_foi_encontrada(self):
        self.assertIn("salvar_nota", self.nomes, f"ferramentas={self.nomes}")

    def test_argumentos_corretos(self):
        criar = [a for n, a, _ in self.chamadas if n == "salvar_nota"]
        self.assertTrue(criar)
        self.assertEqual(criar[0].get("titulo"), "Teste_CROMOS")
        self.assertIn("Teste de gravação", str(criar[0].get("conteudo", "")))

    def test_arquivo_realmente_criado_com_o_conteudo(self):
        arq = self._arquivo()
        self.assertIsNotNone(arq, "arquivo Teste_CROMOS nao existe em disco")
        self.assertIn("Teste de gravação", arq.read_text(encoding="utf-8"))

    def test_nota_lida_depois_de_criada_e_conteudo_recuperado(self):
        self.assertIn("ler_nota", self.nomes, f"ferramentas={self.nomes}")
        self.assertLess(self.nomes.index("salvar_nota"), self.nomes.index("ler_nota"))
        args_leitura = [a for n, a, _ in self.chamadas if n == "ler_nota"][0]
        self.assertEqual(args_leitura.get("titulo"), "Teste_CROMOS")
        leitura = [r for n, _, r in self.chamadas if n == "ler_nota"][0]
        self.assertIn("Teste de gravação", json.dumps(leitura, ensure_ascii=False))

    def test_confirmacao_baseada_no_resultado_real(self):
        resp = (self.out.resposta or "").strip()
        self.assertTrue(resp, "resposta vazia")
        self.assertFalse(resp.startswith("{"), "resposta nao pode ser JSON")
        self.assertTrue(all(r.get("ok") for _, _, r in self.chamadas))

    def test_respeita_permissoes_nao_sai_da_pasta_de_notas(self):
        for p in self.pasta.parent.glob("Teste_CROMOS*"):
            self.fail(f"gravou fora da pasta de notas: {p}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
