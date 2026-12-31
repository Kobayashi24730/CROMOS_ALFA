"""01 TESTE_CHAT: varias intencoes na mesma mensagem.
Entrada: Estou estudando C++ e quero um exemplo de lista encadeada.
Esperado: salvar o estudo E apresentar o codigo C++ na mesma resposta."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comum as c  # noqa: E402

FRASE = "Estou estudando C++ e quero um exemplo de lista encadeada."


class TesteChat(unittest.TestCase):
    def test_estudo_salvo_e_codigo_pedido_na_mesma_mensagem(self):
        from cromo_term.agente.interpretador_entrada import interpretar_entrada
        plano = interpretar_entrada(FRASE, None, c.ModeloGravador())
        salvar = [i for i in plano.intencoes if i.passos]
        responder = [i for i in plano.intencoes if i.responder and not i.passos]
        self.assertEqual(len(salvar), 1, f"intencoes={[i.tipo for i in plano.intencoes]}")
        self.assertEqual(len(responder), 1, "falta a intencao de gerar o codigo")
        self.assertTrue(plano.requer_resposta, "o plano nao pede resposta composta (codigo)")

    def test_frase_original_separa_estudo_do_pedido_de_codigo(self):
        from cromo_term.agente.interpretador_entrada import interpretar_entrada
        frase = (
            "Ei eu estou estudando C++ então poderia me mandar um código "
            "em C++ que imprima uma resposta na tela."
        )
        plano = interpretar_entrada(frase, None, c.ModeloGravador())
        self.assertEqual(
            [i.tipo for i in plano.intencoes],
            ["fato_estado", "conteudo_tecnico"],
        )
        passo = plano.intencoes[0].passos[0]
        self.assertEqual(passo.get("titulo"), "estudo/C++")
        self.assertTrue(plano.intencoes[1].responder)

    def test_sinal_finaliza_status_sem_confundir_etapa_com_resposta(self):
        from io import StringIO
        from rich.console import Console
        from cromo_term.presentation.response import ProgressoResposta
        from cromo_term.agente.protocolo_resposta import criar_evento_final

        console_teste = Console(file=StringIO(), force_terminal=False, width=100)
        progresso = ProgressoResposta(console=console_teste)
        with progresso:
            progresso.processar_evento({
                "tipo": "etapa_concluida",
                "mensagem": "Nota criada.",
                "sucesso": True,
            })
            self.assertFalse(progresso.finalizado)
            evento_final = criar_evento_final("Resposta completa.")
            self.assertEqual(evento_final.get("tipo"), "final")
            self.assertEqual(evento_final.get("categoria"), "final")
            self.assertTrue(evento_final.get("finalizado"))
            progresso.processar_evento(evento_final)
            self.assertTrue(progresso.finalizado)
            self.assertFalse(progresso._ativo)

    def test_modulo_resposta_mostra_o_plano_antes_das_operacoes(self):
        from io import StringIO
        from rich.console import Console
        from cromo_term.presentation.response import ProgressoResposta

        buffer = StringIO()
        console_teste = Console(file=buffer, force_terminal=False, width=100)
        with ProgressoResposta(console=console_teste) as progresso:
            progresso.processar_evento({
                "tipo": "plano_pronto",
                "mensagem": "Registrar estudo e fornecer código.",
                "origem_plano": "planejador_llm",
                "intencoes": [
                    {"indice": 0, "tipo": "fato_estado", "objetivo": "Registrar estudo", "operacoes": ["Salvar estudo/Python"]},
                    {"indice": 1, "tipo": "conteudo_tecnico", "objetivo": "Gerar exemplo em Python", "operacoes": []},
                ],
            })
        exibido = buffer.getvalue()
        self.assertIn("Plano do CROMOS", exibido)
        self.assertIn("Registrar estudo", exibido)
        self.assertIn("Gerar exemplo em Python", exibido)

    def test_modulo_resposta_exibe_etapa_sem_encerrar_a_sessao(self):
        from io import StringIO
        from rich.console import Console
        from cromo_term.presentation.response import ProgressoResposta, entregar_resposta

        buffer = StringIO()
        console_teste = Console(file=buffer, force_terminal=False, width=100)
        with ProgressoResposta(console=console_teste) as progresso:
            progresso.processar_evento({
                "tipo": "etapa_concluida",
                "mensagem": "Pasta criada com sucesso.",
                "sucesso": True,
            })
            progresso.processar_evento({
                "tipo": "preparando_resposta",
                "mensagem": "Preparando resposta final.",
            })

        entregar_resposta(
            "A pasta foi criada. Também concluí as outras etapas solicitadas.",
            console=console_teste,
            usar_painel=False,
        )
        exibido = buffer.getvalue()
        self.assertIn("Pasta criada com sucesso.", exibido)
        self.assertIn("A pasta foi criada.", exibido)

    def test_laco_salva_o_estudo_e_nao_engole_o_pedido_de_codigo(self):
        with c.pasta_temp() as td:
            out, chamadas, modelo = c.rodar_laco(FRASE, Path(td))
            self.assertIn("salvar_nota", [n for n, _, _ in chamadas])
            self.assertTrue(list(Path(td).rglob("C++*.md")) or list(Path(td).rglob("*.md")), "nenhuma nota criada")
            self.assertFalse(out.sem_passos and not chamadas)
            self.assertFalse((out.resposta or "").strip().startswith("{"), "resposta nao pode ser JSON")
            finais = [ch for ch in modelo.chamadas if "intencoes_identificadas" in ch["prompt"]]
            self.assertTrue(finais, "o laco não encaminhou as intenções para a resposta final")
            import json
            payload = json.loads(finais[-1]["prompt"])
            tipos = [i["tipo"] for i in payload["intencoes_identificadas"]]
            self.assertIn("fato_estado", tipos)
            self.assertIn("conteudo_tecnico", tipos)

    @unittest.skipUnless(c.REAL, "precisa do modelo real: $env:CROMO_TERM_MODELO_REAL='1'")
    def test_resposta_final_tem_codigo_cpp_e_confirma_gravacao(self):
        with c.pasta_temp() as td:
            out, _, _ = c.rodar_laco(FRASE, Path(td))
            r = out.resposta or ""
            self.assertTrue(any(k in r for k in ("struct", "class", "Node", "#include")), r[:200])
            confirmacoes = ("salv", "anot", "registr", "gravad", "criad")
            self.assertTrue(any(p in r.lower() for p in confirmacoes), r[:200])


if __name__ == "__main__":
    unittest.main(verbosity=2)
