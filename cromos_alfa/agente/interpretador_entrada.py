# intent Engine
# Transforma linguagem natual em instruções  para o restante do sistema.

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from cromos_alfa.agente.tipos_entrada import carregar_tipos_padrao, classificar_entrada_heuristica


def _pedido_explicito_de_nota(texto: str) -> bool:
    normalizado = (texto or "").lower()
    normalizado = re.sub(r"[^a-z0-9á-ú+#]+", " ", normalizado)
    tem_verbo = re.search(
        r"\b(?:cria|crie|criar|salva|salvar|anota|anotar|registra|registrar|"
        r"guarda|guardar|coloca|colocar|escreve|escrever)\b",
        normalizado,
    )
    tem_alvo = re.search(r"\b(?:nota|notas|snippet|trecho|estudo|estudando|lembrete)\b", normalizado)
    return bool(tem_verbo and tem_alvo)


def _extrair_nota_explicita(texto: str) -> Optional[dict[str, Any]]:
    """Extrai título e conteúdo de comandos explícitos para criar uma nota.

    Evita depender do LLM para transformar um pedido estruturado em argumentos
    obrigatórios do handler. O título continua sujeito à validação de caminho
    feita por notas.py.
    """
    bruto = (texto or "").strip()
    m = re.search(
        r"\b(?:crie|criar|cria|salve|salvar|anote|anotar)\s+(?:uma\s+)?nota\s+"
        r"(?:chamada|com\s+nome|nomeada)\s+([\w+#.-]+)"
        r"(?:\s+com\s+(?:o\s+)?conte[uú]do\s+"
        r"(?:\"([^\"]*)\"|'([^']*)'|“([^”]*)”|‘([^’]*)’))?",
        bruto,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not m:
        return None
    titulo = m.group(1).strip(" .,!?:;")
    conteudo = next((g for g in m.groups()[1:] if g is not None), "").strip()
    if not titulo or not conteudo:
        return None
    return {
        "ferramenta": "salvar_nota",
        "titulo": titulo,
        "conteudo": conteudo,
        "anexar": False,
    }


def _normalizar_comando_lembrete(texto: str) -> str:
    import unicodedata
    valor = unicodedata.normalize("NFKD", (texto or "").lower())
    valor = "".join(ch for ch in valor if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", valor).strip()


def _eh_comando_gerenciar_lembretes(texto: str) -> bool:
    normal = _normalizar_comando_lembrete(texto)
    menciona = any(x in normal for x in ("lembrete", "lembretes", "lembrar o guilherme", "[]"))
    verbo = re.search(
        r"\b(?:apague|apagar|delete|deletar|limpe|limpar|edite|editar|ajuste|ajustar|"
        r"altere|alterar|troque|trocar|substitua|substituir|remova|remover|tire|tirar|"
        r"deixe|deixar|mantenha|manter|coloque|colocar)\b",
        normal,
    )
    return bool(menciona and verbo)


def _extrair_lembrete_personalizado(texto: str) -> str:
    """Extrai o texto exato que o usuário quer manter no arquivo de lembretes."""
    normal = (texto or "").strip()
    padroes = (
        r"\bso(?:mente)?\s+deixe\s+(.+)$",
        r"\bdeixe\s+(?:apenas|somente)\s+(.+)$",
        r"\b(?:coloque|coloca|escreva|escreve|mantenha|mantenha|substitua|troque)\s+(.+)$",
        r"\b(?:ajuste|ajusta|edite|edita|altere|altera)\s+(?:ele|o lembrete|os lembretes)?\s*(?:para|por|como)\s+(.+)$",
    )
    trecho = ""
    for padrao in padroes:
        m = re.search(padrao, normal, flags=re.IGNORECASE)
        if m:
            trecho = m.group(1).strip()
            break
    if not trecho:
        return ""

    # Retira notas metalinguísticas, checkbox e pontuação duplicada; não
    # inventa prazo, usuário ou verbo que não estejam no texto solicitado.
    trecho = re.sub(r"\s*\(\s*sem prazo definido\s*\)\s*", " ", trecho, flags=re.IGNORECASE)
    trecho = re.sub(r"^\s*[-*]?\s*\[\s*[xX]?\s*\]\s*", "", trecho)
    trecho = trecho.strip(" \t\r\n\"'“”")
    trecho = re.sub(r"\s+", " ", trecho).strip(" .,!;:")
    if not trecho:
        return ""
    trecho = re.sub(r"\bo\s+guilherme\b", "o Guilherme", trecho, flags=re.IGNORECASE)
    trecho = trecho[0].upper() + trecho[1:]
    if trecho[-1] not in ".!?":
        trecho += "."
    return trecho


def _alvo_personalizado_no_contexto(contexto_recente: Optional[list[dict[str, Any]]]) -> str:
    for mensagem in reversed(list(contexto_recente or [])):
        if mensagem.get("role") != "user":
            continue
        alvo = _extrair_lembrete_personalizado(str(mensagem.get("content") or ""))
        if alvo:
            return alvo
    return ""


def _plano_gerenciar_lembretes(
    entrada_usuario: str,
    contexto_recente: Optional[list[dict[str, Any]]] = None,
) -> list[dict[str, Any]]:
    from cromos_alfa.agente.notas import PASTA_NOTAS_PADRAO

    normal = _normalizar_comando_lembrete(entrada_usuario)
    alvo = _extrair_lembrete_personalizado(entrada_usuario)
    if not alvo and (
        any(v in normal for v in ("faca isso", "fassa isso", "faz isso", "pode limpar", "edite o lembrete", "edite os lembretes"))
        or ("isso" in normal and any(v in normal for v in ("limpar", "limpe", "apagar", "apague", "edite", "editar")))
    ):
        alvo = _alvo_personalizado_no_contexto(contexto_recente)

    # "apague os lembretes" sem outro texto-alvo significa limpar a nota.
    # "apague tudo ... e só deixe X" significa substituir pelo item X.
    quer_limpar = bool(re.search(r"\b(?:apague|apagar|delete|deletar|limpe|limpar)\b", normal))
    caminho = PASTA_NOTAS_PADRAO / "Lembretes.md"

    if alvo:
        return [{"ferramenta": "editar_nota", "titulo": "Lembretes", "modo": "substituir_tudo", "conteudo": f"- {alvo}\n"}]

    if quer_limpar:
        return [{"ferramenta": "editar_nota", "titulo": "Lembretes", "modo": "substituir_tudo", "conteudo": ""}]

    # Pedido específico para retirar os marcadores [] existentes, mantendo
    # o texto dos lembretes. Salvar como lista simples, sem checkbox.
    if "[]" in (entrada_usuario or "") or "checkbox" in normal:
        conteudo = caminho.read_text(encoding="utf-8") if caminho.is_file() else ""
        conteudo = re.sub(r"^(\s*[-*]\s*)\[\s*[xX]?\s*\]\s*", r"\1", conteudo, flags=re.MULTILINE)
        return [{"ferramenta": "editar_nota", "titulo": "Lembretes", "modo": "substituir_tudo", "conteudo": conteudo}]

    return []


def _carregar_tipo_entrada(entrada_usuario: str, tipos: Optional[list[Any]] = None):
    try:
        tipos_disponiveis = tipos if tipos is not None else carregar_tipos_padrao()
        if _eh_comando_gerenciar_lembretes(entrada_usuario):
            return next((t for t in tipos_disponiveis if t.chave == "correcao_estado"), None)
        return classificar_entrada_heuristica(entrada_usuario, tipos_disponiveis)
    except Exception:
        return None


def _formatar_topico(topico: str) -> str:
    limpo = re.sub(r"\s+", " ", (topico or "").strip())
    conhecidos = {
        "c++": "C++", "c#": "C#", "python": "Python", "javascript": "JavaScript",
        "typescript": "TypeScript", "golang": "Go", "laravel": "Laravel",
        "php": "PHP", "java": "Java", "rust": "Rust", "docker": "Docker",
        "ollama": "Ollama", "postgresql": "PostgreSQL", "sql": "SQL",
    }
    return conhecidos.get(limpo.lower(), limpo[:1].upper() + limpo[1:])


def _limpar_topico_extraido(trecho: str) -> str:
    trecho = re.split(
        r"\b(?:agora|hoje|tamb[eé]m|atualmente|viu|n[eé])\b",
        trecho or "",
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    return trecho.strip(" \t.,;:!?\"'")[:80]


def _extrair_topico_estudo(texto: str) -> str:
    bruto = (texto or "").strip()
    padroes = (
        r"\b(?:estou|to|tô)\s+(?:estudando|aprendendo)\s+(.+)$",
        r"\b(?:estudo de|cursando)\s+(.+)$",
    )
    for padrao in padroes:
        m = re.search(padrao, bruto, flags=re.IGNORECASE)
        if m:
            return _limpar_topico_extraido(m.group(1))
    return ""


def _extrair_estado_factual(texto: str) -> tuple[str, str]:
    """Retorna (assunto, registro em terceira pessoa) para fatos do JSON."""
    topico = _extrair_topico_estudo(texto)
    if topico:
        topico = _formatar_topico(topico)
        return topico, f"Guilherme está estudando {topico}."

    bruto = (texto or "").strip()
    padroes = (
        (r"\b(?:estou|to|tô)\s+(montando|desenvolvendo|construindo|criando)\s+(.+)$", "projeto"),
        (r"\btrabalho com\s+(.+)$", "trabalho"),
        (r"\btrabalhando com\s+(.+)$", "trabalho"),
    )
    for padrao, categoria in padroes:
        m = re.search(padrao, bruto, flags=re.IGNORECASE)
        if not m:
            continue
        if categoria == "projeto":
            verbo, trecho = m.group(1).lower(), _limpar_topico_extraido(m.group(2))
            artigo = ""
            for candidato in ("o ", "a ", "um ", "uma "):
                if trecho.lower().startswith(candidato):
                    artigo, trecho = candidato, trecho[len(candidato):]
                    break
            assunto = _formatar_topico_composto(trecho)
            titulo = assunto
            frase = f"Guilherme está {verbo} {artigo}{assunto}."
            return titulo, frase
        trecho = _limpar_topico_extraido(m.group(1))
        assunto = _formatar_topico_composto(trecho)
        return assunto, f"Guilherme trabalha com {assunto}."
    return "", ""


def _formatar_topico_composto(texto: str) -> str:
    mapa = {
        "saas": "SaaS", "c++": "C++", "c#": "C#", "python": "Python",
        "javascript": "JavaScript", "typescript": "TypeScript", "laravel": "Laravel",
        "php": "PHP", "java": "Java", "rust": "Rust", "docker": "Docker",
        "ollama": "Ollama", "postgresql": "PostgreSQL", "sql": "SQL",
    }
    palavras = []
    for palavra in re.split(r"(\s+)", texto.strip()):
        if not palavra or palavra.isspace():
            palavras.append(palavra)
        else:
            palavras.append(mapa.get(palavra.lower(), palavra))
    return "".join(palavras)


def _extrair_acao_lembrete(texto: str) -> tuple[str, str]:
    bruto = (texto or "").strip()
    prazo = ""

    # Datas explícitas e horários são capturados juntos para não perder precisão.
    data_hora = re.search(
        r"\b(?:dia\s*)?(\d{1,2}/\d{1,2}/\d{2,4})"
        r"(?:\s*(?:às|as)\s*(\d{1,2}:\d{2})(?:\s*(?:horas?)?)?(?:\s*(da\s+manhã|da\s+tarde|da\s+noite))?)?",
        bruto, flags=re.IGNORECASE,
    )
    if data_hora:
        prazo = f"dia {data_hora.group(1)}"
        if data_hora.group(2):
            prazo += f" às {data_hora.group(2)}"
        if data_hora.group(3):
            prazo += f" {data_hora.group(3).lower()}"
    else:
        relativo = re.search(r"\b(amanh[ãa]|hoje|todo dia|diariamente)\b", bruto, flags=re.IGNORECASE)
        prazo = relativo.group(1).lower() if relativo else ""
        if prazo == "amanha":
            prazo = "amanhã"

    padroes = (
        r"\b(?:consegue|pode|poderia)\s+me\s+lembrar\s+de\s+(.+)$",
        r"\b(?:me lembre|me lembra|me lembrar|lembrar|lembre-me|lembra-me)\s+(?:de|que)\s+(.+)$",
        r"\b(?:tenho que|preciso\s+(?:de\s+)?|devo)\s+(.+)$",
        r"\b(?:n[aã]o esquecer de|n[aã]o posso esquecer de)\s+(.+)$",
    )
    acao = ""
    for padrao in padroes:
        m = re.search(padrao, bruto, flags=re.IGNORECASE)
        if m:
            acao = m.group(1)
            break
    if not acao:
        acao = bruto

    acao = re.sub(r"\b(?:dia\s*)?\d{1,2}/\d{1,2}/\d{2,4}\b", "", acao, flags=re.IGNORECASE)
    acao = re.sub(r"\b\d{1,2}:\d{2}\b", "", acao)
    acao = re.sub(r"\b(amanh[ãa]|hoje|todo dia|diariamente)\b", "", acao, flags=re.IGNORECASE)
    acao = re.sub(r"^\s*(?:eu\s+)?", "", acao)
    acao = re.sub(
        r"\s+(?:e\s+)?(?:me lembra(?:\s+viu)?|me lebra(?:\s+viu)?|me lembre|lembra(?:\s+viu)?|viu|por favor|pfv)[.!?]*\s*$",
        "", acao, flags=re.IGNORECASE,
    )
    acao = re.sub(r"\s+", " ", acao).strip(" .,!?:;")
    if acao:
        acao = acao[0].lower() + acao[1:]
    return acao, prazo


def _extrair_preferencia(texto: str) -> str:
    bruto = (texto or "").strip()
    regras = (
        (r"^\s*(?:eu\s+)?gosto\s+de\s+(.+)$", "gosta de "),
        (r"^\s*(?:eu\s+)?prefiro\s+(.+)$", "prefere "),
        (r"^\s*(?:eu\s+)?n[aã]o\s+curto\s+(.+)$", "não gosta de "),
        (r"^\s*(?:eu\s+)?odeio\s+(.+)$", "não gosta de "),
        (r"^\s*(?:eu\s+)?evito\s+(.+)$", "evita "),
    )
    for padrao, prefixo in regras:
        m = re.search(padrao, bruto, flags=re.IGNORECASE)
        if m:
            return prefixo + m.group(1).strip(" .!?")
    return bruto.strip(" .!?")


def _titulo_a_partir_do_tipo(tipo: Any, topico: str = "") -> str:
    alvo = (getattr(tipo, "nota_alvo", None) or "").strip()
    if not alvo or alvo.lower() in ("auto", "-"):
        return ""
    alvo = alvo.replace("{topico}", topico).replace("{assunto}", topico)
    return re.sub(r"\.md$", "", alvo.strip(), flags=re.IGNORECASE)


def _plano_deterministico_por_tipo(
    tipo: Any, entrada_usuario: str,
    contexto_recente: Optional[list[dict[str, Any]]] = None,
) -> list[dict[str, Any]] | None:
    """Gera passos fechados para intenções de notas; None mantém o planejador LLM."""
    chave = getattr(tipo, "chave", "")
    usuario = "Guilherme"

    if chave == "fato_estado":
        topico, registro = _extrair_estado_factual(entrada_usuario)
        if not topico or not registro:
            return []
        titulo = _titulo_a_partir_do_tipo(tipo, topico) or f"estudo/{topico}"
        from cromos_alfa.agente.notas import (
            PASTA_NOTAS_PADRAO, titulos_notas, _caminho_nota_seguro,
        )
        pasta_estudos = PASTA_NOTAS_PADRAO / "estudo"
        existentes = titulos_notas(pasta=pasta_estudos)
        stem_atual = Path(titulo).name.lower()
        relacionadas = [n for n in existentes if n.lower() != stem_atual]
        try:
            _, caminho_atual = _caminho_nota_seguro(titulo)
            nota_ja_existe = caminho_atual.is_file()
            conteudo_atual = caminho_atual.read_text(encoding="utf-8") if nota_ja_existe else ""
        except (ValueError, OSError):
            nota_ja_existe = False
            conteudo_atual = ""

        # Monta somente informacoes novas. Assim, repetir uma declaracao nao
        # duplica a linha nem volta a anexar links que ja estao na nota.
        novos_blocos: list[str] = []
        if not nota_ja_existe:
            novos_blocos.append(f"# {topico}\n\n{registro}\n")
        elif registro not in conteudo_atual:
            novos_blocos.append(registro + "\n")

        relacionadas_novas = [n for n in relacionadas if f"[[{n}]]" not in conteudo_atual]
        if relacionadas_novas:
            secao = "## Assuntos relacionados"
            if secao not in conteudo_atual:
                novos_blocos.append(secao + "\n")
            novos_blocos.append("\n".join(f"- [[{nome}]]" for nome in relacionadas_novas[:20]) + "\n")

        conteudo = "\n".join(bloco.rstrip() for bloco in novos_blocos if bloco.strip())
        if not conteudo:
            conteudo = registro + "\n"  # salvar_nota detecta o bloco já existente sem duplicar
        return [{"ferramenta": "salvar_nota", "titulo": titulo, "conteudo": conteudo, "anexar": True}]

    if chave == "lembrete_tarefa":
        acao, prazo = _extrair_acao_lembrete(entrada_usuario)
        if not acao:
            return []
        titulo = _titulo_a_partir_do_tipo(tipo) or "Lembretes"
        modelo = getattr(tipo, "estilo_registro", "") or "Lembrar {usuario} de {acao} ({prazo})."
        try:
            linha = modelo.format(usuario=usuario, acao=acao, prazo=prazo)
        except (KeyError, ValueError):
            linha = f"Lembrar {usuario} de {acao}."
        if not prazo:
            linha = re.sub(r"\s*\(\s*\)\s*", " ", linha)
        linha = re.sub(r"\s+", " ", linha).strip()
        return [{"ferramenta": "editar_nota", "titulo": titulo, "modo": "anexar", "conteudo": f"- {linha}\n"}]

    if chave == "preferencia_gosto":
        preferencia = _extrair_preferencia(entrada_usuario)
        if not preferencia:
            return []
        titulo = _titulo_a_partir_do_tipo(tipo) or "Gostos"
        modelo = getattr(tipo, "estilo_registro", "") or "{usuario} {preferencia}."
        try:
            linha = modelo.format(usuario=usuario, preferencia=preferencia)
        except (KeyError, ValueError):
            linha = f"{usuario} {preferencia}."
        return [{"ferramenta": "editar_nota", "titulo": titulo, "modo": "anexar", "conteudo": f"- {linha}\n"}]

    if chave == "correcao_estado":
        if _eh_comando_gerenciar_lembretes(entrada_usuario):
            return _plano_gerenciar_lembretes(entrada_usuario, contexto_recente)

        texto_norm = entrada_usuario.lower()
        topico = _extrair_topico_estudo(entrada_usuario)
        if not topico:
            m = re.search(
                r"\b(?:parei de estudar|terminei de estudar|mudei de)\s+(.+)$",
                entrada_usuario, flags=re.IGNORECASE,
            )
            if m:
                topico = _limpar_topico_extraido(m.group(1))
        if topico and any(v in texto_norm for v in ("parei de estudar", "terminei de estudar", "mudei de")):
            topico = _formatar_topico(topico)
            titulo = f"estudo/{topico}"
            frase_antiga = f"Guilherme está estudando {topico}."
            frase_nova = f"Guilherme não está mais estudando {topico}."
            try:
                from cromos_alfa.agente.notas import _caminho_nota_seguro
                _, caminho = _caminho_nota_seguro(titulo)
                conteudo_atual = caminho.read_text(encoding="utf-8") if caminho.is_file() else ""
            except (ImportError, OSError, ValueError):
                conteudo_atual = ""
            linha_existente = next(
                (linha for linha in conteudo_atual.splitlines() if frase_antiga in linha),
                "",
            )
            if linha_existente:
                return [{
                    "ferramenta": "editar_nota", "titulo": titulo, "modo": "substituir",
                    "trecho_antigo": linha_existente,
                    "trecho_novo": linha_existente.replace(frase_antiga, frase_nova),
                }]
            return [{
                "ferramenta": "editar_nota", "titulo": titulo, "modo": "anexar",
                "conteudo": f"\n## Status\n{frase_nova}\n",
            }]

        if any(v in texto_norm for v in ("já lavei", "ja lavei", "cancelei", "concluí", "conclui", "terminei")):
            titulo = "Lembretes"
            m = re.search(
                r"\b(?:já lavei|ja lavei|cancelei|concluí|conclui|terminei)\s+(.+)$",
                entrada_usuario, flags=re.IGNORECASE,
            )
            acao = _limpar_topico_extraido(m.group(1)) if m else entrada_usuario.strip(" .!?")
            try:
                from cromos_alfa.agente.notas import PASTA_NOTAS_PADRAO
                caminho = PASTA_NOTAS_PADRAO / "Lembretes.md"
                conteudo_atual = caminho.read_text(encoding="utf-8") if caminho.is_file() else ""
            except (ImportError, OSError):
                conteudo_atual = ""
            palavras_acao = [
                palavra for palavra in re.findall(r"[a-z0-9]+", acao.lower())
                if palavra not in {"o", "a", "os", "as", "um", "uma", "meu", "minha", "meus", "minhas", "de", "do", "da", "dos", "das"}
            ]
            linha_pendente = ""
            for linha in conteudo_atual.splitlines():
                if "- [ ]" not in linha and "- " not in linha:
                    continue
                linha_norm = linha.lower()
                if palavras_acao and all(palavra in linha_norm for palavra in palavras_acao):
                    linha_pendente = linha
                    break
            if linha_pendente:
                linha_concluida = re.sub(r"^\s*[-*]\s*\[\s*[xX]?\s*\]\s*", "- ", linha_pendente)
                if "concluído" not in linha_concluida.lower():
                    linha_concluida += " — concluído."
                return [{
                    "ferramenta": "editar_nota", "titulo": titulo, "modo": "substituir",
                    "trecho_antigo": linha_pendente, "trecho_novo": linha_concluida,
                }]
            return [{
                "ferramenta": "editar_nota", "titulo": titulo, "modo": "anexar",
                "conteudo": f"- Concluído: {acao}.\n",
            }]
        return []

    if chave == "consulta_memoria":
        texto_norm = entrada_usuario.lower()
        if any(v in texto_norm for v in ("estud", "cursando", "aprendendo")):
            titulo = "estudo"
        elif any(v in texto_norm for v in ("amanh", "lembrete", "tenho algo pra", "tenho algo para")):
            titulo = "Lembretes"
        elif "gosto" in texto_norm or "prefiro" in texto_norm:
            titulo = "Gostos"
        else:
            titulo = "__todas__"
        return [{"ferramenta": "ler_nota", "titulo": titulo}]

    return None



@dataclass(frozen=True)
class IntencaoInterpretada:
    """Uma intenção atômica identificada na mensagem original."""
    indice: int
    tipo: str
    texto: str
    politica_notas: str
    ferramentas_permitidas: tuple[str, ...]
    passos: tuple[dict[str, Any], ...] = ()
    responder: bool = False


@dataclass
class PlanoInterpretado:
    """Contrato único entre interpretação e módulos executores."""
    texto_original: str
    intencoes: list[IntencaoInterpretada] = field(default_factory=list)

    @property
    def tipos_entrada(self) -> list[str]:
        return list(dict.fromkeys(i.tipo for i in self.intencoes if i.tipo != "conversa"))

    @property
    def tipo_entrada(self) -> str | None:
        return next((i.tipo for i in self.intencoes if i.tipo != "conversa"), None)

    @property
    def requer_resposta(self) -> bool:
        # Uma consulta isolada pode ser respondida diretamente pelo conteúdo da
        # nota. Em uma mensagem com várias intenções, passa pelo LLM para compor
        # a resposta junto com as demais solicitações.
        if any(i.responder and i.tipo != "consulta_memoria" for i in self.intencoes):
            return True
        return (
            len(self.intencoes) > 1
            and any(i.tipo == "consulta_memoria" for i in self.intencoes)
        )

    @property
    def tem_passos(self) -> bool:
        return any(i.passos for i in self.intencoes)

    @property
    def deve_usar_agente(self) -> bool:
        tipos_com_operacao = {
            "fato_estado", "lembrete_tarefa", "preferencia_gosto",
            "correcao_estado", "consulta_memoria", "acao_externa", "pedido_nota",
        }
        return self.tem_passos or any(i.tipo in tipos_com_operacao for i in self.intencoes)

    def passos_para_execucao(self) -> list[dict[str, Any]]:
        fila: list[dict[str, Any]] = []
        for intencao in self.intencoes:
            meta = {
                "indice": intencao.indice,
                "tipo": intencao.tipo,
                "texto": intencao.texto,
                "politica_notas": intencao.politica_notas,
                "ferramentas_permitidas": list(intencao.ferramentas_permitidas),
                "responder": intencao.responder,
            }
            for passo in intencao.passos:
                fila.append({**dict(passo), "__meta_intencao": meta})
        return fila


def _segmentar_mensagem(texto: str) -> list[str]:
    """Separa pedidos independentes sem quebrar listas e expressões C++/C#.

    Vírgulas só separam intenções quando a próxima parte começa com uma nova
    solicitação/declaração reconhecível. Vírgulas de enumeração permanecem no
    mesmo trecho para não transformar "C++, Python e Rust" em comandos soltos.
    """
    bruto = (texto or "").strip()
    if not bruto:
        return []

    partes: list[str] = []
    inicio_intencao = (
        r"(?:depois\s+(?:consulte|consulta|leia|ler|abra|consulte essa nota|leia essa nota)|"
        r"me\s+(?:retorne|mostre|gere|forneca|forneça|explique|diga|mande|ensine|"
        r"lembre|lembra|lembre-me)|"
        r"(?:retorne|mostre|gere|explique|crie)\s+(?:um|uma|o|a)?\s*(?:codigo|código|exemplo|lista)|"
        r"quero\s+(?:um|uma)\s+(?:codigo|código|exemplo)|"
        r"preciso\s+de\s+(?:um|uma)\s+(?:codigo|código|exemplo)|"
        r"(?:voce|você)\s+(?:consegue|pode|poderia)\s+me\s+(?:lembrar|ajudar|mostrar|retornar|mandar|enviar|passar|fornecer)|"
        r"(?:pode|poderia)\s+me\s+(?:lembrar|mostrar|retornar|explicar|mandar|enviar|passar|fornecer)|"
        r"(?:tamb[eé]m\s+)?(?:eu\s+)?(?:estou|to|tô)\s+(?:estudando|aprendendo|montando|desenvolvendo)|"
        r"tamb[eé]m\s+(?:prefiro|gosto|trabalho|quero|preciso)|"
        r"(?:abra|abre|pesquise|pesquisa|toque|toca|apague|apagar|limpe|limpar|"
        r"edite|editar|ajuste|ajustar|altere|alterar|troque|trocar|substitua|"
        r"substituir|remova|remover|tire|tirar|deixe|deixar|mantenha|manter)\b|"
        r"(?:faca|faça|fassa)\s+o\s+seguinte)"
    )

    # Quebra estrutural: ponto final, ponto e vírgula e quebra de linha.
    estruturais = re.split(r"[;\n]+|(?<=[.!?])\s+(?=[A-Za-zÀ-ÿ])", bruto)
    for trecho in estruturais:
        trecho = trecho.strip()
        if not trecho:
            continue
        # Quebra de vírgula apenas se vier uma nova intenção depois dela.
        partes_com_virgula = re.split(
            rf",\s*(?={inicio_intencao})", trecho, flags=re.IGNORECASE
        )
        for parte in partes_com_virgula:
            # "Então" também pode introduzir um segundo pedido independente:
            # "estou estudando C++ então poderia me mandar um exemplo?"
            parte = re.sub(
                r"\s+ent(?:a|ã)o\s+(?=(?:voce|você)\s+)?(?=(?:pode|poderia)\s+me\s+(?:mandar|enviar|passar|fornecer|mostrar|explicar))",
                " e ", parte, flags=re.IGNORECASE,
            )
            # A conjunção "e" também separa pedidos autônomos, mas não enumerações.
            subpartes = re.split(
                rf"\s+e\s+(?={inicio_intencao})", parte, flags=re.IGNORECASE
            )
            partes.extend(
                p.strip(" \t.,!?;:")
                for p in subpartes
                if p.strip(" \t.,!?;:")
            )

    return partes or [bruto]


def _extrair_passos_llm(
    texto: str,
    contexto_recente: Optional[list[dict[str, Any]]],
    gerar_texto: Optional[Callable[[str, str], str]],
) -> list[dict[str, Any]]:
    """Usa o planejador apenas para intenções que precisam de interpretação livre."""
    if gerar_texto is None:
        return []
    from cromos_alfa.agente.mensagens_agente import SYSTEM_PLANEJADOR, montar_prompt_planejamento
    prompt = montar_prompt_planejamento(texto, contexto_recente)
    try:
        resposta = gerar_texto(SYSTEM_PLANEJADOR, prompt)
    except Exception:
        return []
    bruto = (resposta or "").strip()
    bruto = re.sub(r"^```(?:json)?\s*|\s*```$", "", bruto, flags=re.IGNORECASE | re.DOTALL).strip()
    match = re.search(r"\{.*\}", bruto, flags=re.DOTALL)
    if not match:
        return []
    try:
        dados = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    passos = dados.get("passos") if isinstance(dados, dict) else None
    return [p for p in passos if isinstance(p, dict)] if isinstance(passos, list) else []


def _eh_fragmento_cortesia(texto: str) -> bool:
    normal = _normalizar_comando_lembrete(texto)
    normal = re.sub(r"[^a-z0-9+# ]+", " ", normal)
    normal = re.sub(r"\s+", " ", normal).strip()
    return normal in {
        "oi", "ola", "ola cromos", "oi cromos", "bom dia", "boa tarde",
        "boa noite", "faca o seguinte", "fassa o seguinte", "faz o seguinte",
        "por favor", "pfv", "agora",
    }


def interpretar_entrada(
    texto: str,
    contexto_recente: Optional[list[dict[str, Any]]] = None,
    gerar_texto: Optional[Callable[[str, str], str]] = None,
) -> PlanoInterpretado:
    """Único ponto que classifica a mensagem e determina todas as operações.

    Os executores recebem apenas passos concretos/abstratos acompanhados das
    permissões da intenção. Nenhum consumidor deve classificar novamente o texto.
    """
    intencoes: list[IntencaoInterpretada] = []
    tipos = carregar_tipos_padrao()
    segmentos = _segmentar_mensagem(texto)
    segmentos_substantivos = [s for s in segmentos if not _eh_fragmento_cortesia(s)]
    if segmentos_substantivos:
        segmentos = segmentos_substantivos

    ultima_nota_referida = ""
    for indice, segmento in enumerate(segmentos):
        tipo = _carregar_tipo_entrada(segmento, tipos)
        pedido_nota = _pedido_explicito_de_nota(segmento)

        if pedido_nota and (tipo is None or getattr(tipo, "chave", "") == "conteudo_tecnico"):
            nota_explicita = _extrair_nota_explicita(segmento)
            passos = [nota_explicita] if nota_explicita else _extrair_passos_llm(
                segmento, contexto_recente, gerar_texto
            )
            for passo in passos:
                ferramenta_passo = str(passo.get("ferramenta") or "")
                titulo_passo = str(passo.get("titulo") or "").strip()
                if ferramenta_passo in {"salvar_nota", "editar_nota"} and titulo_passo:
                    ultima_nota_referida = titulo_passo
            intencoes.append(IntencaoInterpretada(
                indice=indice,
                tipo="pedido_nota",
                texto=segmento,
                politica_notas="pedido_explicito",
                ferramentas_permitidas=("ler_nota", "salvar_nota", "editar_nota"),
                passos=tuple(passos),
                responder=False,
            ))
            continue

        if tipo is None:
            intencoes.append(IntencaoInterpretada(
                indice=indice,
                tipo="conversa",
                texto=segmento,
                politica_notas="nao_aplicavel",
                ferramentas_permitidas=(),
                passos=(),
                responder=True,
            ))
            continue

        chave = tipo.chave
        ferramentas = tuple(tipo.ferramentas_sugeridas)
        if chave == "conteudo_tecnico":
            # Conteúdo técnico é uma solicitação de resposta, não uma operação
            # automática de gravação. O conhecimento já classificado fica separado.
            passos = []
            responder = True
        elif chave == "acao_externa":
            passos = _extrair_passos_llm(segmento, contexto_recente, gerar_texto)
            ferramentas = ("executar_acao",)
            responder = False
        else:
            plano = _plano_deterministico_por_tipo(tipo, segmento, contexto_recente)
            passos = list(plano or [])
            if chave == "consulta_memoria" and ultima_nota_referida:
                normal_segmento = _normalizar_comando_lembrete(segmento)
                if any(frase in normal_segmento for frase in ("essa nota", "esta nota", "a nota criada")):
                    passos = [
                        {**dict(p), "titulo": ultima_nota_referida}
                        for p in passos
                    ]
            # Uma consulta isolada é respondida diretamente pelo resultado da nota;
            # se vier junto de outra intenção, o Intent Engine pedirá composição final.
            responder = chave == "consulta_memoria"

        # Registra a última nota criada/atualizada para resolver referências
        # anafóricas em intenções seguintes, como "depois consulte essa nota".
        for passo in passos:
            ferramenta_passo = str(passo.get("ferramenta") or "")
            titulo_passo = str(passo.get("titulo") or "").strip()
            if ferramenta_passo in {"salvar_nota", "editar_nota"} and titulo_passo:
                ultima_nota_referida = titulo_passo

        intencoes.append(IntencaoInterpretada(
            indice=indice,
            tipo=chave,
            texto=segmento,
            politica_notas=tipo.politica_notas,
            ferramentas_permitidas=ferramentas,
            passos=tuple(passos),
            responder=responder,
        ))

    return PlanoInterpretado(texto_original=texto, intencoes=intencoes)
