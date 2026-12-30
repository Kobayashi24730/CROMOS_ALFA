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

    def test_nao_executa_intencao_dependente_quando_pre_requisito_falha(self):
        from cromos_alfa.agente.interpretador_entrada import IntencaoInterpretada, PlanoInterpretado
        from cromos_alfa.agente.laco import rodar_laco_agente

        with c.pasta_temp() as td:
            reg = c.registro_de_teste(Path(td))
            chamadas = []
            original = reg.executar

            def executar_com_falha(nome, args, entrada_usuario, confirmar=None, requer_confirmacao_override=None):
                chamadas.append(nome)
                if nome == "salvar_nota":
                    return {"ok": False, "texto": "Falha simulada ao salvar."}
                return original(
                    nome, args, entrada_usuario,
                    confirmar=confirmar,
                    requer_confirmacao_override=requer_confirmacao_override,
                )

            reg.executar = executar_com_falha
            plano = PlanoInterpretado(
                texto_original="Salve e depois leia essa nota.",
                intencoes=[
                    IntencaoInterpretada(
                        indice=0, tipo="pedido_nota", texto="salvar a nota estudo/Python",
                        politica_notas="pedido_explicito", ferramentas_permitidas=("salvar_nota",),
                        passos=({"ferramenta": "salvar_nota", "titulo": "estudo/Python", "conteudo": "Guilherme estuda Python."},),
                        responder=False, objetivo="Salvar a nota",
                    ),
                    IntencaoInterpretada(
                        indice=1, tipo="consulta_memoria", texto="ler a nota criada",
                        politica_notas="somente_leitura", ferramentas_permitidas=("ler_nota",),
                        passos=({"ferramenta": "ler_nota", "titulo": "estudo/Python"},),
                        responder=True, objetivo="Consultar a mesma nota", depende_de=(0,),
                    ),
                ],
                origem="teste",
            )
            eventos = []
            modelo = c.ModeloGravador()
            saida = rodar_laco_agente(
                entrada_usuario=plano.texto_original,
                registro=reg,
                gerar_texto=modelo,
                plano_interpretado=plano,
                on_progresso=eventos.append,
                delegar_conversa=False,
            )

        self.assertEqual(chamadas, ["salvar_nota"])
        self.assertIn("etapa_pulada", [e.get("tipo") for e in eventos])
        evento_pulado = next(e for e in eventos if e.get("tipo") == "etapa_pulada")
        self.assertIn("não foi concluída", evento_pulado.get("mensagem", ""))
        self.assertEqual(saida.replans, 1)

    def test_eventos_de_progresso_nao_substituem_a_resposta_final(self):
        eventos = []
        with c.pasta_temp() as td:
            out, chamadas, _ = c.rodar_laco(FRASE, Path(td), on_progresso=eventos.append)

        tipos = [e.get("tipo") for e in eventos]
        self.assertIn("plano_pronto", tipos)
        evento_plano = next(e for e in eventos if e.get("tipo") == "plano_pronto")
        self.assertEqual(evento_plano.get("origem_plano"), "planejador_llm")
        self.assertEqual(
            [i.get("tipo") for i in evento_plano.get("intencoes", [])],
            ["fato_estado", "consulta_memoria"],
        )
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
