from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cromos_alfa.agente.ferramentas import FerramentaSpec, GatilhoRegra, RegistroFerramentas
from cromos_alfa.agente.laco import rodar_laco_agente
from cromos_alfa.agente.notas import backlinks_de, contexto_notas_relevantes, specs_notas
from cromos_alfa.agente.tipos_entrada import carregar_tipos_padrao, classificar_entrada_heuristica
import cromos_alfa.agente.notas as notas_mod


class ConhecimentoPersistenteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name) / "notas"
        self.pasta.mkdir(parents=True)
        self.patch = patch.object(notas_mod, "PASTA_NOTAS_PADRAO", self.pasta)
        self.patch.start()
        self.registro = RegistroFerramentas()
        for spec in specs_notas(pasta=self.pasta):
            self.registro.registrar(spec)
        self.chamadas_llm: list[tuple[str, str]] = []

    def tearDown(self) -> None:
        self.patch.stop()
        self.tmp.cleanup()

    def _llm(self, system: str, prompt: str) -> str:
        self.chamadas_llm.append((system, prompt))
        raise AssertionError("LLM não deve ser chamado para intenções roteadas pelo JSON")

    def test_classificador_usa_exemplos_e_prioridade(self) -> None:
        tipos = carregar_tipos_padrao()
        self.assertEqual(classificar_entrada_heuristica("estou estudando c++ agora", tipos).chave, "fato_estado")
        self.assertEqual(classificar_entrada_heuristica("o que eu tô estudando?", tipos).chave, "consulta_memoria")
        self.assertEqual(classificar_entrada_heuristica("parei de estudar c++", tipos).chave, "correcao_estado")
        self.assertEqual(classificar_entrada_heuristica("como funciona um ponteiro em c++?", tipos).chave, "conteudo_tecnico")

    def test_estudos_criam_subpastas_e_relacionam_notas(self) -> None:
        primeira = rodar_laco_agente("estou estudando c++ agora", self.registro, self._llm)
        segunda = rodar_laco_agente("também estou estudando Python agora", self.registro, self._llm)

        cplusplus = self.pasta / "estudo" / "C++.md"
        python = self.pasta / "estudo" / "Python.md"
        self.assertTrue(cplusplus.is_file())
        self.assertTrue(python.is_file())
        self.assertIn("Guilherme está estudando C++.", cplusplus.read_text(encoding="utf-8"))
        self.assertIn("[[C++]]", python.read_text(encoding="utf-8"))
        self.assertIn("Python", backlinks_de("estudo/C++", pasta=self.pasta))
        self.assertEqual(primeira.tipo_entrada, "fato_estado")
        self.assertEqual(segunda.tipo_entrada, "fato_estado")

    def test_fato_de_projeto_do_json_tambem_vira_nota(self) -> None:
        resultado = rodar_laco_agente("estou montando o saas em laravel", self.registro, self._llm)
        caminho = self.pasta / "estudo" / "SaaS-em-Laravel.md"
        self.assertTrue(caminho.is_file())
        self.assertEqual(resultado.tipo_entrada, "fato_estado")
        self.assertIn("Guilherme está montando o SaaS em Laravel.", caminho.read_text(encoding="utf-8"))

    def test_repetir_fato_nao_duplica_registro(self) -> None:
        rodar_laco_agente("estou estudando c++ agora", self.registro, self._llm)
        rodar_laco_agente("estou estudando c++ agora", self.registro, self._llm)
        conteudo = (self.pasta / "estudo" / "C++.md").read_text(encoding="utf-8")
        self.assertEqual(conteudo.count("Guilherme está estudando C++."), 1)

    def test_lembrete_vai_para_lembretes_e_limpa_cortesia(self) -> None:
        resultado = rodar_laco_agente(
            "amanhã eu tenho que lavar meu sapato me lebra viu.", self.registro, self._llm
        )
        conteudo = (self.pasta / "Lembretes.md").read_text(encoding="utf-8")
        self.assertEqual(resultado.tipo_entrada, "lembrete_tarefa")
        self.assertIn("lavar meu sapato", conteudo)
        self.assertIn("amanhã", conteudo)
        self.assertNotIn("me lebra", conteudo)

    def test_consulta_ler_pasta_de_estudos(self) -> None:
        rodar_laco_agente("estou estudando c++ agora", self.registro, self._llm)
        rodar_laco_agente("também estou estudando Python agora", self.registro, self._llm)
        consulta = rodar_laco_agente("o que eu tô estudando?", self.registro, self._llm)
        self.assertEqual(consulta.tipo_entrada, "consulta_memoria")
        self.assertIn("C++", consulta.resposta)
        self.assertIn("Python", consulta.resposta)

    def test_correcao_atualiza_nota_de_estudo(self) -> None:
        rodar_laco_agente("estou estudando c++ agora", self.registro, self._llm)
        resultado = rodar_laco_agente("parei de estudar c++", self.registro, self._llm)
        conteudo = (self.pasta / "estudo" / "C++.md").read_text(encoding="utf-8")
        self.assertEqual(resultado.tipo_entrada, "correcao_estado")
        self.assertIn("não está mais estudando C++", conteudo)

    def test_conclusao_marca_lembrete_existente_como_feito(self) -> None:
        rodar_laco_agente("me lembre de lavar meu sapato amanhã", self.registro, self._llm)
        resultado = rodar_laco_agente("já lavei o sapato", self.registro, self._llm)
        conteudo = (self.pasta / "Lembretes.md").read_text(encoding="utf-8")
        self.assertEqual(resultado.tipo_entrada, "correcao_estado")
        self.assertIn("- [x]", conteudo)
        self.assertNotIn("- [ ]", conteudo)

    def test_contexto_recupera_notas_para_conversa_normal(self) -> None:
        rodar_laco_agente("estou estudando c++ agora", self.registro, self._llm)
        contexto = contexto_notas_relevantes("me explica melhor C++", pasta=self.pasta)
        self.assertIn("NOTA: estudo/C++.md", contexto)
        self.assertIn("Guilherme está estudando C++.", contexto)

    def test_preferencia_e_salva_em_gostos(self) -> None:
        resultado = rodar_laco_agente("não curto café doce", self.registro, self._llm)
        conteudo = (self.pasta / "Gostos.md").read_text(encoding="utf-8")
        self.assertEqual(resultado.tipo_entrada, "preferencia_gosto")
        self.assertIn("Guilherme não gosta de café doce.", conteudo)

    def test_acao_externa_nao_pode_escolher_ferramenta_de_nota(self) -> None:
        executadas: list[str] = []
        registro = RegistroFerramentas()
        registro.registrar(FerramentaSpec(
            nome="executar_acao",
            descricao="Executa ações locais cadastradas.",
            parametros={
                "type": "object",
                "properties": {"gatilho": {"type": "string"}},
                "required": ["gatilho"],
            },
            handler=lambda args, entrada: (executadas.append(args["gatilho"]) or {"ok": True, "texto": "Ação executada."}),
        ))
        for spec in specs_notas(pasta=self.pasta):
            registro.registrar(spec)
        registro.registrar_gatilho(GatilhoRegra(
            gatilho="ABRIR YOUTUBE", ferramenta="executar_acao",
            argumentos_padrao={"gatilho": "ABRIR YOUTUBE"}, descricao="abrir youtube"
        ))
        chamadas = 0
        def llm(system: str, prompt: str) -> str:
            nonlocal chamadas
            chamadas += 1
            if chamadas == 1:
                return '{"passos": [{"descricao": "abrir o YouTube"}]}'
            return '{"ferramenta": "executar_acao", "gatilho": "ABRIR YOUTUBE", "args": {}}'
        resultado = rodar_laco_agente("abre o youtube", registro, llm)
        self.assertEqual(resultado.tipo_entrada, "acao_externa")
        self.assertEqual(executadas, ["ABRIR YOUTUBE"])
        self.assertEqual([p["ferramenta"] for p in resultado.passos_executados], ["executar_acao"])

    def test_plano_concreto_nao_contorna_ferramentas_permitidas(self) -> None:
        chamadas = 0
        def llm(system: str, prompt: str) -> str:
            nonlocal chamadas
            chamadas += 1
            if chamadas == 1:
                return '{"passos": [{"ferramenta": "salvar_nota", "titulo": "inesperada", "conteudo": "nao salvar"}]}'
            return "Não executei uma ferramenta incompatível com a intenção."
        resultado = rodar_laco_agente("abre o youtube", self.registro, llm)
        self.assertEqual(resultado.tipo_entrada, "acao_externa")
        self.assertEqual(resultado.passos_executados, [])
        self.assertFalse((self.pasta / "inesperada.md").exists())

    def test_path_traversal_e_bloqueado(self) -> None:
        resultado = self.registro.executar(
            "salvar_nota",
            {"titulo": "../fora", "conteudo": "não deve gravar"},
            entrada_usuario="",
        )
        self.assertFalse(resultado["ok"])
        self.assertFalse((Path(self.tmp.name) / "fora.md").exists())

    def test_intencoes_de_nota_nao_chamam_llm(self) -> None:
        rodar_laco_agente("estou estudando c++ agora", self.registro, self._llm)
        rodar_laco_agente("me lembre de lavar meu sapato amanhã", self.registro, self._llm)
        rodar_laco_agente("o que eu tô estudando?", self.registro, self._llm)
        self.assertEqual(self.chamadas_llm, [])


if __name__ == "__main__":
    unittest.main()
