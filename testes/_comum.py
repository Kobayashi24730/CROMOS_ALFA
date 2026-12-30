"""Apoio dos 4 testes (chat, laco, ferramentas, modelo). Nao e um teste.

Por padrao usa um modelo FALSO (rapido, sem Ollama). Para usar o modelo real:
    $env:CROMOS_MODELO_REAL = "1"
Nada do PC e executado de verdade e as notas vao para uma pasta temporaria.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

REAL = os.environ.get("CROMOS_MODELO_REAL") == "1"


class ModeloGravador:
    """Gerador de texto que guarda tudo o que recebeu/devolveu."""

    def __init__(self) -> None:
        self.chamadas: list[dict] = []
        self._base = None

    def __call__(self, system: str, prompt: str) -> str:
        if REAL:
            if self._base is None:
                from cromos_alfa.nlp.llm import criar_gerador_texto
                self._base = criar_gerador_texto(temperature=0.1)
            saida = self._base(system, prompt)
        else:
            saida = _roteiro(system, prompt)
        self.chamadas.append({"system": system, "prompt": prompt, "saida": saida})
        return saida


def _roteiro(system: str, prompt: str) -> str:
    s = system.lower()
    pedido = prompt.split("PEDIDO:")[-1].lower()
    if "seletor" in s:
        if "teste_cromos" in pedido and ("leia" in pedido or "ler" in pedido):
            return '{"ferramenta": "ler_nota", "gatilho": null, "args": {"titulo": "Teste_CROMOS"}}'
        if "teste_cromos" in pedido:
            return ('{"ferramenta": "salvar_nota", "gatilho": null, '
                    '"args": {"titulo": "Teste_CROMOS", "conteudo": "Teste de gravação"}}')
        return '{"ferramenta": null}'
    if "planejador" in s:
        if "teste_cromos" in pedido:
            return json.dumps({"passos": [
                {"descricao": "criar a nota Teste_CROMOS", "titulo": "Teste_CROMOS", "conteudo": "Teste de gravação"},
                {"descricao": "ler a nota Teste_CROMOS", "titulo": "Teste_CROMOS"}]}, ensure_ascii=False)
        return '{"passos": []}'
    return "(resposta livre simulada)"


def registro_de_teste(pasta: Path):
    """Registro padrao com acoes/memoria simuladas e notas na pasta temporaria."""
    from cromos_alfa.agente.notas import specs_notas
    from cromos_alfa.agente.registro_padrao import montar_registro

    acoes = {"ABRIR YOUTUBE": {"gatilho": "ABRIR YOUTUBE", "permitido_user": True,
                               "alvo": "https://youtube.com", "palavras_chave": ["youtube"]}}
    reg = montar_registro(acoes,
                          executar_acao_tipada=lambda g, a, e: {"ok": True, "texto": f"(simulado) {g}"},
                          salvar_memoria_banco=lambda *a, **k: None)
    for spec in specs_notas(pasta=pasta):
        reg.registrar(spec)
    chamadas: list[tuple[str, dict, dict]] = []
    orig = reg.executar

    def executar(*x, **k):
        res = orig(*x, **k)
        nome = k.get("nome") or (x[0] if x else "?")
        args = k.get("args") or (x[1] if len(x) > 1 else {})
        chamadas.append((nome, dict(args or {}), dict(res) if isinstance(res, dict) else {"texto": str(res)}))
        return res

    reg.executar = executar  # type: ignore[method-assign]
    reg.chamadas = chamadas  # type: ignore[attr-defined]
    return reg


def rodar_laco(frase: str, pasta: Path, contexto: list | None = None, on_progresso=None):
    from cromos_alfa.agente.laco import rodar_laco_agente
    from cromos_alfa.agente.notas import titulos_notas

    reg = registro_de_teste(pasta)
    modelo = ModeloGravador()
    out = rodar_laco_agente(
        entrada_usuario=frase, registro=reg, gerar_texto=modelo,
        titulos_notas=titulos_notas(pasta), confirmar=lambda n, a, e: False,
        contexto_recente=contexto or [], delegar_conversa=True,
        on_progresso=on_progresso,
    )
    return out, reg.chamadas, modelo


def pasta_temp():
    return tempfile.TemporaryDirectory()
