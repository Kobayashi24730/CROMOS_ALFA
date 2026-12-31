"""06 TESTE_PROJETOS: pacote de criação de sites (segurança de caminho, VS Code, servidor, gerador)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comum  # noqa: F401,E402

from cromos_alfa.agente.ferramentas import RegistroFerramentas  # noqa: E402
from cromos_alfa.agente.pacotes import carregar_pacotes, projetos  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.base = Path(self._td.name) / "projetos"
        self.gerado = []
        self.reg = RegistroFerramentas()
        self.info = carregar_pacotes(self.reg, ["projetos"], pasta_projetos=self.base,
                                     gerador_codigo=lambda s, p: (self.gerado.append((s, p)) or "```html\n<h1>Oi</h1>\n```"))
        self.popen = mock.Mock(return_value=mock.Mock(poll=lambda: None))
        self.url = mock.Mock()
        self._patches = [mock.patch.object(projetos, "_popen", self.popen),
                         mock.patch.object(projetos, "_abrir_url", self.url),
                         mock.patch.object(projetos, "_which", lambda n: "C:/code.cmd")]
        for p in self._patches:
            p.start()
        projetos._servidores.clear()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._td.cleanup()

    def run_(self, nome, args, **k):
        return self.reg.executar(nome, args, "", confirmar=k.pop("confirmar", lambda *a: True), **k)


class TesteCriacao(Base):
    def test_pacote_carregado_com_riscos_corretos(self):
        self.assertEqual(self.info["carregados"], ["projetos"])
        riscos = {n: self.reg.get_runtime(n).risco for n in self.reg.nomes()}
        self.assertEqual(riscos["arquivo_escrever"], "escrita_sandbox")
        self.assertEqual(riscos["servidor_local"], "executa")
        self.assertEqual(riscos["arquivo_ler"], "leitura")

    def test_criar_site_basico(self):
        out = self.run_("projeto_criar", {"nome": "meu-site"})
        self.assertTrue(out["ok"], out)
        for arq in ("index.html", "style.css", "script.js"):
            self.assertTrue((self.base / "meu-site" / arq).is_file())
        self.assertIn("meu-site", (self.base / "meu-site" / "index.html").read_text(encoding="utf-8"))

    def test_nao_recria_projeto_existente(self):
        self.run_("projeto_criar", {"nome": "a"})
        self.assertFalse(self.run_("projeto_criar", {"nome": "a"})["ok"])

    def test_nomes_perigosos_de_projeto_rejeitados(self):
        for nome in ("../x", "a/b", "a\\b", "C:\\x", ".git", "..", "con", "NUL", "", "x" * 80, "a..b", "-rf"):
            self.assertFalse(self.run_("projeto_criar", {"nome": nome})["ok"], nome)
        self.assertFalse(self.base.exists() and any(self.base.iterdir()))

    def test_listar_projetos_e_arquivos(self):
        self.run_("projeto_criar", {"nome": "s1"})
        self.assertIn("s1", self.run_("projeto_listar", {})["texto"])
        self.assertIn("index.html", self.run_("projeto_listar", {"projeto": "s1"})["texto"])


class TesteArquivos(Base):
    def setUp(self):
        super().setUp()
        self.run_("projeto_criar", {"nome": "s"})

    def test_escrever_e_ler_em_subpasta(self):
        out = self.run_("arquivo_escrever", {"projeto": "s", "caminho": "css/tema.css", "conteudo": "a{b:c}"})
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.run_("arquivo_ler", {"projeto": "s", "caminho": "css/tema.css"})["texto"], "a{b:c}")

    def test_substituir_e_anexar(self):
        self.run_("arquivo_escrever", {"projeto": "s", "caminho": "a.txt", "conteudo": "1"})
        out = self.run_("arquivo_escrever", {"projeto": "s", "caminho": "a.txt", "conteudo": "2", "anexar": True})
        self.assertEqual(out["dados"]["modo"], "anexado")
        self.assertEqual(self.run_("arquivo_ler", {"projeto": "s", "caminho": "a.txt"})["texto"], "12")

    def test_caminhos_que_escapam_sao_rejeitados(self):
        for cam in ("../x.html", "a/../../x.html", "/etc/x.html", "C:/x.html", "..\\x.html", "a\\b.html",
                    "\x00.html", ".git/config.txt", ".env.txt", "con.html", "", "a/./..//x.html"):
            out = self.run_("arquivo_escrever", {"projeto": "s", "caminho": cam, "conteudo": "x"})
            self.assertFalse(out["ok"], repr(cam))
        self.assertFalse(list(self.base.parent.glob("*.html")))
        self.assertFalse(list(self.base.glob("*.html")))

    def test_projeto_fora_da_pasta_e_rejeitado(self):
        out = self.run_("arquivo_escrever", {"projeto": "../s", "caminho": "a.html", "conteudo": "x"})
        self.assertFalse(out["ok"])

    def test_extensoes_executaveis_rejeitadas(self):
        for cam in ("a.exe", "a.bat", "a.cmd", "a.ps1", "a.sh", "a.vbs", "a.dll", "a.lnk", "semextensao", "a.html.exe"):
            self.assertFalse(self.run_("arquivo_escrever", {"projeto": "s", "caminho": cam, "conteudo": "x"})["ok"], cam)

    def test_arquivo_grande_demais_rejeitado(self):
        out = self.run_("arquivo_escrever", {"projeto": "s", "caminho": "g.txt", "conteudo": "x" * 600_000})
        self.assertFalse(out["ok"])

    def test_link_simbolico_rejeitado(self):
        alvo = Path(self._td.name) / "fora"
        alvo.mkdir()
        try:
            (self.base / "s" / "atalho").symlink_to(alvo, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("sem permissão para symlink neste sistema")
        out = self.run_("arquivo_escrever", {"projeto": "s", "caminho": "atalho/x.html", "conteudo": "x"})
        self.assertFalse(out["ok"])
        self.assertFalse((alvo / "x.html").exists())

    def test_faltando_dados_obrigatorios(self):
        out = self.run_("arquivo_escrever", {"projeto": "s", "caminho": "a.html"})
        self.assertFalse(out["ok"])
        self.assertIn("conteudo", out["texto"])


class TesteExecucao(Base):
    def setUp(self):
        super().setUp()
        self.run_("projeto_criar", {"nome": "s"})

    def test_vscode_usa_lista_de_argumentos_sem_shell(self):
        out = self.run_("abrir_no_vscode", {"projeto": "s"})
        self.assertTrue(out["ok"], out)
        args, kw = self.popen.call_args
        self.assertEqual(args[0][0], "C:/code.cmd")
        self.assertEqual(Path(args[0][1]), self.base / "s")
        self.assertIs(kw.get("shell"), False)

    def test_vscode_ausente_da_mensagem_util(self):
        with mock.patch.object(projetos, "_which", lambda n: None):
            out = self.run_("abrir_no_vscode", {"projeto": "s"})
        self.assertFalse(out["ok"])
        self.assertIn("code", out["texto"])

    def test_servidor_exige_confirmacao_e_nao_sobe_se_negado(self):
        out = self.run_("servidor_local", {"projeto": "s"}, confirmar=lambda *a: False)
        self.assertFalse(out["ok"])
        self.popen.assert_not_called()

    def test_servidor_sobe_local_127_e_abre_o_navegador(self):
        out = self.run_("servidor_local", {"projeto": "s", "porta": 8765})
        self.assertTrue(out["ok"], out)
        cmd = self.popen.call_args[0][0]
        self.assertEqual(cmd[1:4], ["-m", "http.server", "8765"])
        self.assertEqual(cmd[cmd.index("--bind") + 1], "127.0.0.1")
        self.assertIs(self.popen.call_args[1].get("shell"), False)
        self.url.assert_called_once_with("http://127.0.0.1:8765/")

    def test_servidor_duplicado_e_parar(self):
        self.run_("servidor_local", {"projeto": "s", "porta": 8766})
        self.assertFalse(self.run_("servidor_local", {"projeto": "s", "porta": 8767})["ok"])
        self.assertTrue(self.run_("servidor_parar", {"projeto": "s"})["ok"])
        self.assertFalse(self.run_("servidor_parar", {"projeto": "s"})["ok"])

    def test_porta_invalida_rejeitada(self):
        for porta in (80, 70000, "abc", -1):
            self.assertFalse(self.run_("servidor_local", {"projeto": "s", "porta": porta})["ok"], porta)
        self.popen.assert_not_called()

    def test_origem_remota_escreve_mas_nao_executa(self):
        self.assertTrue(self.run_("arquivo_escrever", {"projeto": "s", "caminho": "r.html", "conteudo": "x"}, origem="remoto")["ok"])
        self.assertFalse(self.run_("abrir_no_vscode", {"projeto": "s"}, origem="remoto")["ok"])
        self.assertFalse(self.run_("servidor_local", {"projeto": "s"}, origem="remoto")["ok"])
        self.popen.assert_not_called()


class TesteGerarCodigo(Base):
    def setUp(self):
        super().setUp()
        self.run_("projeto_criar", {"nome": "s"})

    def test_gera_remove_cerca_e_grava(self):
        out = self.run_("gerar_codigo", {"projeto": "s", "caminho": "sobre.html", "descricao": "página sobre"})
        self.assertTrue(out["ok"], out)
        self.assertEqual((self.base / "s" / "sobre.html").read_text(encoding="utf-8"), "<h1>Oi</h1>\n")
        self.assertIn("index.html", self.gerado[0][1])

    def test_gerador_que_falha_nao_grava(self):
        reg = RegistroFerramentas()
        carregar_pacotes(reg, ["projetos"], pasta_projetos=self.base, gerador_codigo=lambda s, p: 1 / 0)
        out = reg.executar("gerar_codigo", {"projeto": "s", "caminho": "x.html", "descricao": "d"}, "")
        self.assertFalse(out["ok"])
        self.assertFalse((self.base / "s" / "x.html").exists())

    def test_gerador_vazio_nao_grava(self):
        reg = RegistroFerramentas()
        carregar_pacotes(reg, ["projetos"], pasta_projetos=self.base, gerador_codigo=lambda s, p: "  ")
        self.assertFalse(reg.executar("gerar_codigo", {"projeto": "s", "caminho": "x.html", "descricao": "d"}, "")["ok"])

    def test_caminho_ruim_nem_chama_o_modelo(self):
        out = self.run_("gerar_codigo", {"projeto": "s", "caminho": "../x.html", "descricao": "d"})
        self.assertFalse(out["ok"])
        self.assertEqual(self.gerado, [])


class TesteCarregador(unittest.TestCase):
    def test_pacote_inexistente_ou_nome_malicioso_e_ignorado(self):
        reg = RegistroFerramentas()
        info = carregar_pacotes(reg, ["nao_existe", "../x", "os; import evil"])
        self.assertEqual(info["carregados"], [])
        self.assertEqual(len(info["ignorados"]), 3)

    def test_env_pacotes_vazio_nao_carrega_nada(self):
        from cromos_alfa.agente.pacotes import nomes_configurados
        with mock.patch.dict("os.environ", {"PACOTES": ""}):
            self.assertEqual(nomes_configurados(), [])

    def test_montar_registro_inclui_pacote_e_candidatas(self):
        from cromos_alfa.agente.registro_padrao import montar_registro
        with tempfile.TemporaryDirectory() as td:
            reg = montar_registro({}, executar_acao_tipada=lambda *a, **k: {"ok": True, "texto": "x"},
                                  config_pacotes={"pasta_projetos": Path(td)})
            nomes = [c["ferramenta"] for c in reg.buscar_candidatas("criar uma pagina html no projeto do site")]
            self.assertIn("arquivo_escrever", nomes)
            self.assertEqual(reg.get_runtime("executar_acao").risco, "executa")
            self.assertEqual(reg.get_runtime("salvar_nota").risco, "escrita_sandbox")


if __name__ == "__main__":
    unittest.main(verbosity=2)
