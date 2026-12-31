"""05 TESTE_RISCO_CANAL: níveis de risco, origem remota, canal de confirmação e auditoria."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comum  # noqa: F401,E402  (ajusta sys.path)

from cromos_alfa.agente import canal as canal_mod  # noqa: E402
from cromos_alfa.agente import risco  # noqa: E402
from cromos_alfa.agente.ferramentas import FerramentaSpec, RegistroFerramentas  # noqa: E402


def _reg(nivel, chamadas, confirma_padrao=False):
    r = RegistroFerramentas()
    r.registrar(FerramentaSpec(
        "ferr", "faz algo", {"type": "object", "properties": {}, "required": []},
        lambda a, e="": (chamadas.append(a) or {"ok": True, "texto": "feito"}),
        requer_confirmacao_padrao=confirma_padrao, risco=nivel))
    return r


class TesteRisco(unittest.TestCase):
    def test_externo_confirma_sempre_mesmo_com_override_falso(self):
        ch = []
        r = _reg("externo", ch)
        out = r.executar("ferr", {}, "", confirmar=lambda *a: False, requer_confirmacao_override=False)
        self.assertFalse(out["ok"])
        self.assertEqual(ch, [])
        out = r.executar("ferr", {}, "", confirmar=lambda *a: True, requer_confirmacao_override=False)
        self.assertTrue(out["ok"])

    def test_externo_sem_confirmador_falha_fechado(self):
        ch = []
        self.assertFalse(_reg("externo", ch).executar("ferr", {}, "")["ok"])
        self.assertEqual(ch, [])

    def test_banco_so_eleva_o_risco_nunca_rebaixa(self):
        r = _reg("executa", [])
        r.aplicar_config_banco([{"nome": "ferr", "risco": "leitura"}])
        self.assertEqual(r.get_runtime("ferr").risco, "executa")
        r.aplicar_config_banco([{"nome": "ferr", "risco": "externo"}])
        self.assertEqual(r.get_runtime("ferr").risco, "externo")

    def test_origem_remota_so_dispara_leitura_e_escrita_sandbox(self):
        for nivel, esperado in (("leitura", True), ("escrita_sandbox", True), ("executa", False), ("externo", False)):
            ch = []
            r = _reg(nivel, ch)
            out = r.executar("ferr", {}, "", confirmar=lambda *a: True, origem="remoto")
            self.assertEqual(out["ok"], esperado, nivel)
            self.assertEqual(bool(ch), esperado, nivel)

    def test_origem_padrao_do_registro_remoto(self):
        r = _reg("executa", [])
        r.origem_padrao = "remoto"
        self.assertFalse(r.executar("ferr", {}, "", confirmar=lambda *a: True)["ok"])

    def test_remoto_tambem_vale_por_gatilho(self):
        from cromos_alfa.agente.ferramentas import GatilhoRegra
        ch = []
        r = _reg("executa", ch)
        r.registrar_gatilho(GatilhoRegra(gatilho="G", ferramenta="ferr"))
        self.assertFalse(r.executar_gatilho("G", {}, "", confirmar=lambda *a: True, origem="remoto")["ok"])
        self.assertEqual(ch, [])

    def test_comportamento_antigo_preservado_para_ferramenta_comum(self):
        ch = []
        r = _reg("leitura", ch)
        self.assertTrue(r.executar("ferr", {}, "")["ok"])  # sem confirmar, como antes

    def test_redigir_args_oculta_segredos_e_corta_texto(self):
        red = risco.redigir_args({"token": "abc", "senha_x": "1", "texto": "x" * 500, "ok": "a"})
        self.assertEqual(red["token"], "***")
        self.assertEqual(red["senha_x"], "***")
        self.assertIn("+300 caracteres", red["texto"])
        self.assertEqual(red["ok"], "a")

    def test_auditor_recebe_evento_com_risco_origem_e_resultado(self):
        eventos = []
        r = _reg("escrita_sandbox", [])
        r.auditor = eventos.append
        r.executar("ferr", {"token": "segredo"}, "")
        r.executar("nao_existe", {}, "")
        self.assertEqual(eventos[0]["ferramenta"], "ferr")
        self.assertEqual(eventos[0]["risco"], "escrita_sandbox")
        self.assertEqual(eventos[0]["origem"], "local")
        self.assertTrue(eventos[0]["ok"])
        self.assertEqual(eventos[0]["args"]["token"], "***")
        self.assertFalse(eventos[1]["ok"])

    def test_auditor_que_quebra_nao_derruba_a_execucao(self):
        r = _reg("leitura", [])
        r.auditor = lambda e: 1 / 0
        self.assertTrue(r.executar("ferr", {}, "")["ok"])

    def test_auditoria_jsonl_grava_linha(self):
        with tempfile.TemporaryDirectory() as td:
            arq = Path(td) / "a.jsonl"
            risco.escrever_auditoria_jsonl({"x": 1}, arq)
            self.assertEqual(arq.read_text(encoding="utf-8").strip(), '{"x": 1}')

    def test_auditor_padrao_e_opt_in(self):
        with mock.patch.dict("os.environ", {"AUDITORIA": "0"}):
            self.assertIsNone(risco.auditor_padrao())
        with mock.patch.dict("os.environ", {"AUDITORIA": "1"}):
            self.assertIsNotNone(risco.auditor_padrao())


class TesteCanal(unittest.TestCase):
    def setUp(self):
        self._anterior = canal_mod.obter_canal()

    def tearDown(self):
        canal_mod.definir_canal(self._anterior)

    def test_confirmar_execucao_acao_usa_o_canal_ativo(self):
        from cromos_alfa.acoes.executor import confirmar_execucao_acao

        class Fake:
            nome, remoto = "fake", False
            def __init__(self): self.perguntas = []
            def perguntar(self, p): self.perguntas.append(p); return True
            def avisar(self, t): pass

        f = Fake()
        canal_mod.definir_canal(f)
        self.assertTrue(confirmar_execucao_acao("ABRIR X", "http://x", "teste"))
        self.assertIn("ABRIR X", f.perguntas[0])

    def test_canal_negar_tudo_falha_fechado(self):
        from cromos_alfa.acoes.executor import confirmar_execucao_acao
        canal_mod.definir_canal(canal_mod.CanalNegarTudo())
        self.assertFalse(confirmar_execucao_acao("A", "b", "c"))

    def test_terminal_so_aceita_s_ou_sim_e_eof_nega(self):
        t = canal_mod.CanalTerminal()
        for resp, esperado in (("s", True), ("sim", True), ("n", False), ("", False), ("talvez", False)):
            with mock.patch("builtins.input", return_value=resp):
                self.assertEqual(t.perguntar("ok?"), esperado, resp)
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertFalse(t.perguntar("ok?"))

    def test_definir_canal_invalido_e_rejeitado(self):
        with self.assertRaises(TypeError):
            canal_mod.definir_canal(object())

    def test_confirmador_do_canal_adapta_para_o_registro(self):
        ch = []
        r = _reg("externo", ch)
        out = r.executar("ferr", {}, "", confirmar=canal_mod.confirmador_do_canal(canal_mod.CanalNegarTudo()))
        self.assertFalse(out["ok"])
        self.assertEqual(ch, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
