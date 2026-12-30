"""04 TESTE_MODELO: o que o LLM/Intent Engine realmente devolve.
Entrada: Estou estudando C++ e quero um codigo de lista.
Esperado: duas intencoes independentes: salvar o estudo e gerar o codigo.
Rode com $env:CROMOS_MODELO_REAL='1' para imprimir prompts e JSON reais."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comum as c  # noqa: E402

FRASE = "Estou estudando C++ e quero um código de lista."


class TesteModelo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cromos_alfa.agente.interpretador_entrada import interpretar_entrada
        cls.modelo = c.ModeloGravador()
        cls.plano = interpretar_entrada(FRASE, None, cls.modelo)
        print("\n--- intencoes ---")
        for i in cls.plano.intencoes:
            print(f"{i.indice}: {i.tipo} responder={i.responder} passos={json.dumps(list(i.passos), ensure_ascii=False)}")
        print(f"--- origem do plano: {cls.plano.origem}; resumo: {cls.plano.resumo} ---")
        print(f"--- chamadas ao LLM: {len(cls.modelo.chamadas)} ---")
        for n, ch in enumerate(cls.modelo.chamadas, 1):
            print(f"#{n} prompt={ch['prompt']!r}\n   saida={ch['saida']!r}")

    def test_duas_intencoes_independentes(self):
        self.assertEqual(len(self.plano.intencoes), 2, [i.tipo for i in self.plano.intencoes])
        self.assertEqual(self.plano.origem, "planejador_llm")

    def test_planejador_recebe_a_frase_inteira_em_uma_chamada(self):
        chamadas_planejador = [
            ch for ch in self.modelo.chamadas
            if "planejador de intenções" in ch["system"].lower()
        ]
        self.assertEqual(len(chamadas_planejador), 1)
        self.assertTrue(chamadas_planejador[0]["prompt"].endswith(f"PEDIDO: {FRASE}"))

    def test_planeja_pedidos_colados_sem_conjuncao_ou_virgula(self):
        from cromos_alfa.agente.interpretador_entrada import interpretar_entrada
        frase = "Estou estudando Python pode me mandar um código que faça um print"
        modelo = c.ModeloGravador()
        plano = interpretar_entrada(frase, None, modelo)
        self.assertEqual(plano.origem, "planejador_llm")
        self.assertEqual(
            [i.tipo for i in plano.intencoes],
            ["fato_estado", "conteudo_tecnico"],
        )
        self.assertEqual(plano.intencoes[0].passos[0].get("titulo"), "estudo/Python")
        self.assertTrue(plano.intencoes[1].responder)

    def test_plano_guarda_objetivo_e_dependencia_entre_intencoes(self):
        from cromos_alfa.agente.interpretador_entrada import interpretar_entrada
        frase = 'Crie uma nota chamada Teste_CROMOS com o conteúdo "Teste de gravação". Depois leia essa nota.'
        plano = interpretar_entrada(frase, None, c.ModeloGravador())
        self.assertEqual(len(plano.intencoes), 2)
        self.assertTrue(plano.intencoes[0].objetivo)
        self.assertEqual(plano.intencoes[1].depende_de, (0,))

    def test_intencao_salvar_estudo_com_argumentos_extraidos(self):
        salvar = [i for i in self.plano.intencoes if i.passos]
        self.assertEqual(len(salvar), 1)
        passo = salvar[0].passos[0]
        self.assertEqual(passo.get("ferramenta"), "salvar_nota")
        self.assertIn("c++", str(passo.get("titulo", "")).lower())
        self.assertNotIn(" e ", str(passo.get("titulo", "")))
        self.assertTrue(str(passo.get("conteudo", "")).strip())

    def test_intencao_codigo_nao_grava_e_pede_resposta(self):
        codigo = [i for i in self.plano.intencoes if i.responder and not i.passos]
        self.assertEqual(len(codigo), 1)
        self.assertEqual(codigo[0].politica_notas, "nao_salvar")
        self.assertNotIn("estou estudando", codigo[0].texto.lower())

    def test_referencia_essa_nota_aponta_para_a_nota_criada(self):
        from cromos_alfa.agente.interpretador_entrada import interpretar_entrada
        frase = 'Crie uma nota chamada Teste_CROMOS com o conteúdo "Teste de gravação". Depois leia essa nota.'
        plano = interpretar_entrada(frase, None, c.ModeloGravador())
        leitura = [
            passo
            for intencao in plano.intencoes
            for passo in intencao.passos
            if passo.get("ferramenta") == "ler_nota"
        ]
        self.assertEqual(len(leitura), 1)
        self.assertEqual(leitura[0].get("titulo"), "Teste_CROMOS")

    def test_nada_inventado_ou_invalido(self):
        for i in self.plano.intencoes:
            self.assertIn(i.tipo, ("fato_estado", "conteudo_tecnico", "conversa"))
            for p in i.passos:
                self.assertFalse(str(p.get("titulo", "")).startswith("_"))

    def test_saidas_do_llm_sao_json_valido_quando_chamado(self):
        for ch in self.modelo.chamadas:
            txt = ch["saida"].strip()
            if "planejador" in ch["system"].lower() or "seletor" in ch["system"].lower():
                json.loads(txt[txt.find("{"): txt.rfind("}") + 1])


class TesteRegressoesDoLog(unittest.TestCase):
    """Bugs vistos no teste real de 30/12: tipo digitado errado, consulta mal classificada, JSON na resposta final."""

    def _plano_com_llm(self, frase, json_llm):
        from cromos_alfa.agente.interpretador_entrada import interpretar_entrada
        return interpretar_entrada(frase, None, lambda s, p: json_llm)

    def test_tipo_com_erro_de_digitacao_do_llm_nao_derruba_o_plano(self):
        j = json.dumps({"resumo": "x", "intencoes": [{"tipo": "lembrante_tarefa", "texto": "me lembre de lavar meu sapato amanha",
                        "objetivo": "x", "responder": True, "depende_de": [], "passos": []}]})
        plano = self._plano_com_llm("me lembre de lavar meu sapato amanha", j)
        self.assertEqual(plano.origem, "planejador_llm")
        self.assertEqual(plano.intencoes[0].tipo, "lembrete_tarefa")

    def test_pergunta_sobre_lembretes_le_a_nota_mesmo_se_o_llm_errar_o_tipo(self):
        j = json.dumps({"resumo": "x", "intencoes": [{"tipo": "fato_estado", "texto": "voce tem algum lembrete para min?",
                        "objetivo": "x", "responder": True, "depende_de": [], "passos": []}]})
        plano = self._plano_com_llm("voce tem algum lembrete para min?", j)
        i = plano.intencoes[0]
        self.assertEqual(i.tipo, "consulta_memoria")
        self.assertEqual([(p["ferramenta"], p["titulo"]) for p in i.passos], [("ler_nota", "Lembretes")])

    def test_resposta_final_nunca_e_forcada_a_json(self):
        from cromos_alfa.nlp.llm import _eh_chamada_planejador
        payload = '{"pedido_original": "x", "resultados_execucao": [{"ferramenta": "salvar_nota"}]}'
        self.assertFalse(_eh_chamada_planejador("[RESPOSTA_FINAL] Responda em texto", payload))


if __name__ == "__main__":
    unittest.main(verbosity=2)