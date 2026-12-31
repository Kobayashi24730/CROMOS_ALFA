"""Apoio dos 4 testes (chat, laco, ferramentas, modelo). Nao e um teste.

Por padrao usa um modelo FALSO (rapido, sem Ollama). Para usar o modelo real:
    $env:CROMO_TERM_MODELO_REAL = "1"
Nada do PC e executado de verdade e as notas vao para uma pasta temporaria.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

REAL = os.environ.get("CROMO_TERM_MODELO_REAL") == "1"


class ModeloGravador:
    """Gerador de texto que guarda tudo o que recebeu/devolveu."""

    def __init__(self) -> None:
        self.chamadas: list[dict] = []
        self._base = None

    def __call__(self, system: str, prompt: str) -> str:
        if REAL:
            if self._base is None:
                from cromo_term.nlp.llm import criar_gerador_texto
                self._base = criar_gerador_texto(temperature=0.1)
            saida = self._base(system, prompt)
        else:
            saida = _roteiro(system, prompt)
        self.chamadas.append({"system": system, "prompt": prompt, "saida": saida})
        return saida


def _roteiro(system: str, prompt: str) -> str:
    s = system.lower()
    pedido_bruto = prompt.split("PEDIDO:")[-1].strip()
    pedido = pedido_bruto.lower()
    if "seletor" in s:
        if "teste_cromos" in pedido and ("leia" in pedido or "ler" in pedido):
            return '{"ferramenta": "ler_nota", "gatilho": null, "args": {"titulo": "Teste_CROMOS"}}'
        if "teste_cromos" in pedido:
            return ('{"ferramenta": "salvar_nota", "gatilho": null, '
                    '"args": {"titulo": "Teste_CROMOS", "conteudo": "Teste de gravação"}}')
        return '{"ferramenta": null}'

    if "planejador de intenções" in s:
        intencoes = []
        nota = re.search(
            r'(?:crie|criar|cria|salve|salvar|anote|anotar)\s+(?:uma\s+)?nota\s+'
            r'(?:chamada|com\s+nome|nomeada)\s+([\w+#.-]+)',
            pedido_bruto,
            flags=re.IGNORECASE,
        )
        if nota:
            fim = re.search(r'\bdepois\s+(?:leia|ler|consulte|consulte|abra)\b', pedido_bruto, re.I)
            texto_nota = pedido_bruto[:fim.start()].strip(' .') if fim else pedido_bruto
            intencoes.append({
                "tipo": "pedido_nota", "texto": texto_nota,
                "objetivo": "Criar a nota solicitada", "responder": False,
                "depende_de": [], "passos": [],
            })
            if fim:
                intencoes.append({
                    "tipo": "consulta_memoria", "texto": pedido_bruto[fim.start():].strip(),
                    "objetivo": "Ler a nota recém-criada", "responder": True,
                    "depende_de": [0], "passos": [],
                })
            return json.dumps({"resumo": "Criar e, se pedido, consultar a nota", "intencoes": intencoes}, ensure_ascii=False)

        estudo = re.search(r'\b(?:estou|to|tô)\s+(?:estudando|aprendendo)\s+([a-z0-9+#.-]+)', pedido, re.I)
        if estudo:
            topico = estudo.group(1)
            intencoes.append({
                "tipo": "fato_estado", "texto": f"Estou estudando {topico}",
                "objetivo": "Registrar o estudo atual", "responder": False,
                "depende_de": [], "passos": [],
            })

        consulta = re.search(r'\b(?:depois\s+)?(?:consulte|consulta|leia|ler)\s+(?:essa|esta|a)?\s*nota', pedido)
        if consulta:
            intencoes.append({
                "tipo": "consulta_memoria", "texto": pedido_bruto[consulta.start():].strip(),
                "objetivo": "Consultar a nota mencionada", "responder": True,
                "depende_de": [0] if intencoes else [], "passos": [],
            })

        pede_codigo = any(palavra in pedido for palavra in ("codigo", "código", "exemplo", "lista encadeada", "print"))
        if pede_codigo:
            inicio_tecnico = re.search(
                r"\b(?:quero|queria|pode|poderia|consegue|conseguiria)\s+(?:me\s+)?"
                r"(?:mandar|enviar|mostrar|explicar|passar)?\s*(?:um|uma)?\s*"
                r"(?:c[oó]digo|exemplo|programa|lista)\b|"
                r"\b(?:me\s+)?(?:mande|mostre|envie|explique)\s+(?:um|uma)?\s*"
                r"(?:c[oó]digo|exemplo|programa|lista)\b",
                pedido_bruto,
                flags=re.IGNORECASE,
            )
            texto_tecnico = pedido_bruto[inicio_tecnico.start():].strip() if inicio_tecnico else pedido_bruto
            intencoes.append({
                "tipo": "conteudo_tecnico", "texto": texto_tecnico,
                "objetivo": "Produzir o código ou explicação solicitado", "responder": True,
                "depende_de": [], "passos": [],
            })

        if not intencoes:
            intencoes.append({
                "tipo": "conversa", "texto": pedido_bruto,
                "objetivo": "Responder à mensagem", "responder": True,
                "depende_de": [], "passos": [],
            })
        return json.dumps({"resumo": "Plano simulado para testes", "intencoes": intencoes}, ensure_ascii=False)

    if "planejador legado" in s:
        return '{"passos": []}'
    return "(resposta livre simulada)"


def registro_de_teste(pasta: Path):
    """Registro padrao com acoes/memoria simuladas e notas na pasta temporaria."""
    from cromo_term.agente.notas import specs_notas
    from cromo_term.agente.registro_padrao import montar_registro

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
    from cromo_term.agente.laco import rodar_laco_agente
    from cromo_term.agente.notas import titulos_notas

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
