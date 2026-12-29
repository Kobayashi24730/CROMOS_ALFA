from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from cromos_alfa.agente.ferramentas import (
    ConfirmadorCallback,
    RegistroFerramentas,
    ResultadoFerramenta,
)
from cromos_alfa.agente.mensagens_agente import (
    SYSTEM_REPLANEJADOR,
    SYSTEM_PLANEJADOR,
    SYSTEM_SELETOR,
    montar_prompt_selecao,
    montar_prompt_replanejamento,
    montar_prompt_planejamento,
)

GerarTextoCallback = Callable[[str, str], str]
RegistrarEventoCallback = Callable[[dict[str, Any]], None]


@dataclass
class ResultadoLaco:
    resposta: str
    passos_executados: list[dict[str, Any]] = field(default_factory=list)
    erros_seguidos: int = 0
    abortado_por_erro: bool = False
    replans: int = 0
    selecoes: int = 0
    sem_passos: bool = False  #? True: nada a executar (conversa); o chat responde
    tipo_entrada: Optional[str] = None


def _extrair_json_plano(texto: str) -> list[dict[str, Any]]:
    bruto = (texto or "").strip()
    if not bruto:
        return []

    # Remove cercas ```json ... ``` se o 3B insistir em formatar
    bruto = re.sub(r"^```(?:json)?\s*|\s*```$", "", bruto, flags=re.IGNORECASE | re.DOTALL).strip()

    match = re.search(r"\{.*\}", bruto, flags=re.DOTALL)
    if not match:
        return []

    try:
        dados = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []

    if not isinstance(dados, dict):
        return []

    passos = dados.get("passos")
    if not isinstance(passos, list):
        return []

    return [p for p in passos if isinstance(p, dict)]

def _extrair_json_objeto(texto: str) -> dict[str, Any]:
    bruto = (texto or "").strip()
    if not bruto:
        return {}
    bruto = re.sub(r"^```(?:json)?\s*|\s*```$", "", bruto, flags=re.IGNORECASE | re.DOTALL).strip()
    match = re.search(r"\{.*\}", bruto, flags=re.DOTALL)
    if not match:
        return {}
    try:
        dados = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    return dados if isinstance(dados, dict) else {}

def _descricao_do_passo(passo: dict[str, Any]) -> str:
    #? Etapa 1 gera descricao abstrata; falls back para os campos legados
    #? (gatilho/ferramenta) para nao quebrar planos no formato antigo.
    for chave in ("descricao", "intencao", "acao", "gatilho", "ferramenta"):
        valor = str(passo.get(chave) or "").strip()
        if valor:
            return valor
    return ""

def _pedido_explicito_de_nota(texto: str) -> bool:
    normalizado = (texto or "").lower()
    normalizado = re.sub(r"[^a-z0-9á-ú+#]+", " ", normalizado)
    tem_verbo = re.search(r"\b(?:salva|salvar|anota|anotar|registra|registrar|guarda|guardar|coloca|colocar)\b", normalizado)
    tem_alvo = re.search(r"\b(?:nota|notas|snippet|trecho|estudo|estudando|lembrete)\b", normalizado)
    return bool(tem_verbo and tem_alvo)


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


def _carregar_tipo_entrada(entrada_usuario: str):
    try:
        from cromos_alfa.agente.tipos_entrada import (
            carregar_tipos_padrao,
            classificar_entrada_heuristica,
        )
        tipos = carregar_tipos_padrao()
        if _eh_comando_gerenciar_lembretes(entrada_usuario):
            return next((t for t in tipos if t.chave == "correcao_estado"), None)
        return classificar_entrada_heuristica(entrada_usuario, tipos)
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


def _defaults_por_tipo(entrada_usuario: str) -> dict[str, Any]:
    """Argumentos de fallback para pedidos explícitos processados pelo seletor."""
    tipo = _carregar_tipo_entrada(entrada_usuario)
    if tipo is None:
        return {}
    padroes: dict[str, Any] = {}
    topico, registro = _extrair_estado_factual(entrada_usuario)
    alvo = _titulo_a_partir_do_tipo(tipo, topico)
    if alvo:
        try:
            from cromos_alfa.agente.notas import _caminho_nota_seguro
            alvo, _ = _caminho_nota_seguro(alvo)
            padroes["titulo"] = alvo
        except (ImportError, ValueError):
            pass
    if registro and tipo.chave == "fato_estado":
        padroes["conteudo"] = registro
        padroes["anexar"] = True
    return padroes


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


def _selecionar_ferramenta(
    registro: RegistroFerramentas,
    passo_abstrato: dict[str, Any],
    entrada_usuario: str,
    gerar_texto: GerarTextoCallback,
    contexto_recente: Optional[list[dict[str, Any]]] = None,
    ferramentas_permitidas: Optional[set[str]] = None,
) -> tuple[Optional[dict[str, Any]], list[dict[str, Any]]]:
    #? Etapas 2+3: busca candidatas pela descricao do passo e deixa o modelo
    #? escolher a melhor SOMENTE entre elas. Retorna (passo_concreto, candidatas).
    descricao = _descricao_do_passo(passo_abstrato)
    candidatas = registro.buscar_candidatas(descricao)
    if ferramentas_permitidas is not None:
        candidatas = [c for c in candidatas if str(c.get("ferramenta") or "") in ferramentas_permitidas]
    if not candidatas:
        return None, candidatas

    prompt = montar_prompt_selecao(passo_abstrato, candidatas, entrada_usuario, contexto_recente)
    try:
        bruto = gerar_texto(SYSTEM_SELETOR, prompt)
    except Exception:
        return None, candidatas
    escolha = _extrair_json_objeto(bruto)

    ferramenta = str(escolha.get("ferramenta") or "").strip()
    if not ferramenta or ferramenta.lower() == "null":
        return None, candidatas

    #? Validacao dura: a escolha precisa estar na lista de candidatas.
    #? Gatilho so conta para candidatas de acao; em ferramentas comuns o campo e ignorado
    #? (o 3B escreveu "anexar ao final" como gatilho de salvar_nota).
    gatilho_escolhido = escolha.get("gatilho")
    gatilho_norm = (
        _normalizar_gatilho(str(gatilho_escolhido)) if gatilho_escolhido else ""
    )
    escolhida: Optional[dict[str, Any]] = None
    for cand in candidatas:
        if ferramenta != str(cand.get("ferramenta") or ""):
            continue
        cand_gatilho = str(cand.get("gatilho") or "")
        if not cand_gatilho:
            escolhida = cand
            break
        if gatilho_norm == _normalizar_gatilho(cand_gatilho):
            escolhida = cand
            break
    if escolhida is None:
        return None, candidatas

    #? Argumentos permitidos = os do catalogo da ferramenta escolhida (nada de "termo" em nota).
    permitidos = {str(k).rstrip("*") for k in (escolhida.get("args") or {})}
    if escolhida.get("gatilho"):
        permitidos.add("termo")  #? acoes do banco sempre aceitam termo (o executor ignora se nao usa)
    concreto: dict[str, Any] = {"ferramenta": ferramenta}
    if escolhida.get("gatilho"):
        concreto["gatilho"] = str(escolhida["gatilho"])  #? nome canonico do catalogo

    def _aceitar(fonte: dict[str, Any]) -> None:
        for k, v in fonte.items():
            if k in permitidos and v not in (None, "") and k not in concreto:
                concreto[k] = v

    _aceitar(passo_abstrato)  #? o que o planejador extraiu tem prioridade
    escolha_args = escolha.get("args") if isinstance(escolha.get("args"), dict) else {}
    _aceitar(escolha_args)
    if permitidos & {"titulo", "conteudo"}:
        _defs = _defaults_por_tipo(entrada_usuario)
        if _defs.get("titulo") and concreto.get("ferramenta") in ("salvar_nota", "editar_nota"):
            concreto["titulo"] = _defs["titulo"]
        _aceitar(_defs)
    # Valida caminhos de notas sem achatar subpastas. O handler repete a
    # validacao no momento da gravacao, como segunda barreira de seguranca.
    if "titulo" in permitidos and isinstance(concreto.get("titulo"), str):
        try:
            from cromos_alfa.agente.notas import _caminho_nota_seguro
            slug, _ = _caminho_nota_seguro(concreto["titulo"])
            concreto["titulo"] = slug
        except (ImportError, ValueError):
            return None, candidatas
    return concreto, candidatas

def _passo_concreto_permitido(
    registro: RegistroFerramentas,
    passo: dict[str, Any],
    *,
    tipo_chave: str | None,
    tipo_entrada: Any,
    pedido_explicito_nota: bool,
) -> bool:
    """Impede que um plano concreto contorne a lista de ferramentas permitidas."""
    ferramenta = str(passo.get("ferramenta") or "").strip()
    gatilho = str(passo.get("gatilho") or "").strip()

    if tipo_chave == "acao_externa":
        if ferramenta == "executar_acao":
            return True
        mapa = {_normalizar_gatilho(g): g for g in registro.gatilhos_ativos()}
        candidato = gatilho or ferramenta
        return bool(candidato and _resolver_gatilho_candidato(_normalizar_gatilho(candidato), mapa))

    if pedido_explicito_nota:
        return ferramenta in {"ler_nota", "salvar_nota", "editar_nota"}

    if tipo_entrada is not None:
        permitidas = set(getattr(tipo_entrada, "ferramentas_sugeridas", ()) or ())
        if permitidas:
            return ferramenta in permitidas

    return True


def _tem_passo_executavel(plano: list[dict[str, Any]]) -> bool:
    return bool(plano)

def _passo_ja_concreto(passo: dict[str, Any]) -> bool:
    #? Compatibilidade: plano antigo ja traz ferramenta+gatilho explicitos
    #? e a ferramenta existe no registro -> executa direto, sem selecao.
    return bool(str(passo.get("ferramenta") or "").strip())

def _emitir_evento(
    registrar_evento: Optional[RegistrarEventoCallback],
    evento: dict[str, Any],
) -> None:
    if registrar_evento is None:
        return
    try:
        registrar_evento(evento)
    except Exception:
        #? Falha de telemetria/banco não deve abortar a resposta ao usuário
        pass

def _normalizar_gatilho(nome: str) -> str:
    return re.sub(r"\s+", " ", nome.replace("_", " ")).strip().upper()

def _eh_erro_de_confirmacao(texto_res: str) -> bool:
    t = (texto_res or "").lower()
    return "confirma" in t and ("cancelad" in t or "necess" in t)

def _filtrar_passos_replan(
    passos: list[dict[str, Any]],
    gatilhos_vistos: set[tuple[str, str]],
    tentativas_restantes: int,
) -> list[dict[str, Any]]:
    #? O replan só pode trazer passos NOVOS (gatilho+termo não executado),
    #? senão o modelo entra em loop repetindo o passo que falhou.
    uteis: list[dict[str, Any]] = []
    for passo in passos:
        cand = _normalizar_gatilho(str(passo.get("gatilho") or passo.get("ferramenta") or ""))
        termo = str(passo.get("termo") or passo.get("query") or passo.get("busca") or "").strip().lower()
        if cand and (cand, termo) in gatilhos_vistos:
            continue
        uteis.append(passo)
    return uteis[: max(0, tentativas_restantes)]

def _resolver_gatilho_candidato(
    candidato_norm: str,
    mapa_gatilhos: dict[str, str],
) -> Optional[str]:
    #? Correspondência exata primeiro (comportamento atual).
    if candidato_norm in mapa_gatilhos:
        return mapa_gatilhos[candidato_norm]

    cand = candidato_norm.split()
    if not cand:
        return None

    #? Tolerância por prefixo de tokens para variações típicas do planejador
    #? (ex.: "PESQUISAR_NO_YOUTUBE_COM_TERMO" -> "PESQUISAR_NO_YOUTUBE").
    #? Só vale relação de prefixo; gatilho inventado sem prefixo conhecido
    #? (ex.: "ABRIR_YOUTUBE_RESULTADO") continua inválido.
    melhor: Optional[str] = None
    melhor_len = 0
    for norm, raw in mapa_gatilhos.items():
        known = norm.split()
        if len(cand) > len(known) and cand[:len(known)] == known:
            if len(known) > melhor_len:
                melhor, melhor_len = raw, len(known)
        elif len(known) > len(cand) >= 2 and known[:len(cand)] == cand:
            if len(cand) > melhor_len:
                melhor, melhor_len = raw, len(cand)
    return melhor

def _executar_passo(
    registro: RegistroFerramentas,
    passo: dict[str, Any],
    entrada_usuario: str,
    confirmar: Optional[ConfirmadorCallback],
) -> tuple[str, dict[str, Any], ResultadoFerramenta]:
    ferramenta = str(passo.get("ferramenta", "")).strip()
    gatilho = str(passo.get("gatilho", "")).strip()
    gatilhos_raw = registro.gatilhos_ativos()
    mapa_gatilhos = {_normalizar_gatilho(g): g for g in gatilhos_raw}

    args = {
        k: v
        for k, v in passo.items()
        if k != "ferramenta"
        and v is not None
        and (v != "" or (k == "conteudo" and passo.get("modo") == "substituir_tudo"))
    }

    #? Caso 1: passo via gatilho explícito
    if gatilho:
        gatilho_norm = _normalizar_gatilho(gatilho)
        gatilho_resolvido = _resolver_gatilho_candidato(gatilho_norm, mapa_gatilhos)
        if gatilho_resolvido is None:
            return (
                "passo_invalido", args,
                {"ok": False, "texto": (
                        f"Gatilho não autorizado ou inexistente: "
                        f"{gatilho}"
                    ),
                },
            )

        args_gatilho = {
            k: v for k, v in args.items()
            if k != "gatilho"
        }

        res = registro.executar_gatilho(
            gatilho=gatilho_resolvido,
            args=args_gatilho,
            entrada_usuario=entrada_usuario,
            confirmar=confirmar,
        )

        args_log = {
            "gatilho": gatilho_resolvido,
            **args_gatilho
        }

        return "executar_acao", args_log, res

    #? Caso 2: modelo colocou o nome do gatilho no campo `ferramenta`
    ferramenta_norm = _normalizar_gatilho(ferramenta)
    gatilho_via_ferramenta = (
        _resolver_gatilho_candidato(ferramenta_norm, mapa_gatilhos) if not gatilho else None
    )
    if gatilho_via_ferramenta is not None:
        gatilho_resolvido = gatilho_via_ferramenta
        res = registro.executar_gatilho(
            gatilho=gatilho_resolvido,
            args=args,
            entrada_usuario=entrada_usuario,
            confirmar=confirmar,
        )
        args_log = {"gatilho": gatilho_resolvido, **args}
        return "executar_acao", args_log, res

    if not ferramenta:
        return (
            "passo_invalido",
            args,
            {"ok": False, "texto": "Passo sem 'ferramenta' ou 'gatilho' válido."},
        )

    res = registro.executar(
        nome=ferramenta,
        args=args,
        entrada_usuario=entrada_usuario,
        confirmar=confirmar,
    )
    return ferramenta, args, res


def criar_registrador_evento_final(
    rt: Any,
    *,
    on_evento_final: Optional[Callable[[dict[str, Any], Any], None]] = None,
) -> Callable[[dict[str, Any]], None]:
    #? Grava apenas o evento 'resposta_final' via rt.finalizar_resposta.
    def registrar_evento(evento: dict[str, Any]) -> None:
        if not isinstance(evento, dict):
            return
        if evento.get("ferramenta") != "resposta_final":
            return
        entrada = str(evento.get("entrada_usuario") or "")
        resposta = str(evento.get("resposta_ia") or "")
        acao_raw = evento.get("acao_disparada")
        acao = "" if acao_raw is None else str(acao_raw)
        sucesso = bool(evento.get("sucesso", False))

        retorno_rt = rt.finalizar_resposta(entrada, resposta, acao, sucesso)
        if on_evento_final is not None:
            on_evento_final(evento, retorno_rt)

    return registrar_evento

def _montar_resposta_deterministica(
    contexto_modelo: list[dict[str, Any]],
    abortado_por_erro: bool,
) -> Optional[str]:
    #? Resposta montada so com o texto dos resultados (nunca devolve JSON ao usuario).
    if not contexto_modelo:
        return None
    oks = [str(i.get("texto") or "").strip() for i in contexto_modelo if i.get("ok")]
    falhas = [str(i.get("texto") or "").strip() for i in contexto_modelo if not i.get("ok")]
    oks = [t for t in oks if t]
    falhas = [t for t in falhas if t]
    # repete-se o mesmo erro em cada tentativa: mostra uma vez
    falhas = list(dict.fromkeys(falhas))

    partes: list[str] = list(oks)
    if falhas:
        faltam = [t for t in falhas if t.startswith("Faltam dados")]
        if faltam:
            partes.append("Não deu para fazer: " + " ".join(faltam)
                          + " Me diga o que falta e eu tento de novo.")
        else:
            partes.append("Não consegui concluir: " + " ".join(falhas))
    return "\n".join(partes) if partes else None


def rodar_laco_agente(
    entrada_usuario: str,
    registro: RegistroFerramentas,
    gerar_texto: GerarTextoCallback,
    registrar_evento: Optional[RegistrarEventoCallback] = None,
    sessao_id: Optional[str] = None,
    titulos_notas: Optional[list[str]] = None,
    confirmar: Optional[ConfirmadorCallback] = None,
    max_rodadas: int = 3,
    max_erros_seguidos: int = 3,
    max_replans: int = 2,
    limite_candidatas: int = 8,
    contexto_recente: Optional[list[dict[str, Any]]] = None,
    delegar_conversa: bool = False,
) -> ResultadoLaco:
    #? contexto_recente: ultimas mensagens ({"role","content"}) p/ resolver "isso", "o que eu falei".
    #? delegar_conversa=True: sem nenhuma acao a executar devolve sem_passos=True e
    #? resposta vazia, para o chat responder com a persona (em vez de eu responder aqui).
    _ = titulos_notas  #? titulos nao entram mais no prompt inicial; a busca
    #? de candidatas por descricao cobre notas quando o passo menciona nota.
    _ = limite_candidatas

    # A mensagem original e classificada ANTES do LLM. Para fatos, lembretes,
    # preferencias, correcoes e consultas, o tipo define a operacao; o planejador
    # nao pode trocar uma declaracao por pesquisa/acao externa.
    tipo_entrada = _carregar_tipo_entrada(entrada_usuario)
    tipo_chave = getattr(tipo_entrada, "chave", None)
    plano_tipado = _plano_deterministico_por_tipo(tipo_entrada, entrada_usuario, contexto_recente) if tipo_entrada else None
    if tipo_chave == "conteudo_tecnico" and not _pedido_explicito_de_nota(entrada_usuario):
        plano_tipado = []

    if plano_tipado is not None:
        plano = plano_tipado[:max_rodadas]
    else:
        prompt_plano = montar_prompt_planejamento(
            entrada_usuario=entrada_usuario,
            contexto_recente=contexto_recente,
        )
        bruto_plano = gerar_texto(SYSTEM_PLANEJADOR, prompt_plano)
        plano = _extrair_json_plano(bruto_plano)[:max_rodadas]

    if delegar_conversa and not _tem_passo_executavel(plano):
        return ResultadoLaco(resposta="", sem_passos=True, tipo_entrada=tipo_chave)

    historico_passos: list[dict[str, Any]] = []
    contexto_modelo: list[dict[str, Any]] = []
    erros_seguidos = 0
    abortado_por_erro = False
    gatilhos_vistos: set[tuple[str, str]] = set()
    notas_gravadas: set[str] = set()
    pesquisa_ja_executada = False
    replans = 0
    selecoes = 0
    fila: list[dict[str, Any]] = list(plano)
    rodada = 0

    while fila:
        passo_abstrato = fila.pop(0)
        rodada += 1

        #? Etapas 2+3: buscar candidatas e o modelo escolhe a melhor.
        #? (Plano legado ja concreto e aceito direto por compatibilidade.)
        passo = passo_abstrato
        pedido_nota_explicito = _pedido_explicito_de_nota(entrada_usuario)
        if _passo_ja_concreto(passo_abstrato):
            if not _passo_concreto_permitido(
                registro, passo_abstrato,
                tipo_chave=tipo_chave,
                tipo_entrada=tipo_entrada,
                pedido_explicito_nota=pedido_nota_explicito,
            ):
                continue
        else:
            permitidas = None
            if tipo_entrada is not None and tipo_chave == "acao_externa":
                permitidas = {"executar_acao"}
            elif pedido_nota_explicito:
                permitidas = {"ler_nota", "salvar_nota", "editar_nota"}
            elif tipo_entrada is not None and tipo_chave not in ("conteudo_tecnico",):
                permitidas = set(getattr(tipo_entrada, "ferramentas_sugeridas", ()) or ())
            elif tipo_chave == "conteudo_tecnico":
                permitidas = {"ler_nota"}
            concreto, candidatas = _selecionar_ferramenta(
                registro, passo_abstrato, entrada_usuario, gerar_texto,
                contexto_recente, ferramentas_permitidas=permitidas,
            )
            if concreto is None:
                #? Nenhuma ferramenta para este passo: nao executa nada,
                #? nao conta erro (o turno final responde sem acao).
                continue
            selecoes += 1
            passo = concreto

        #? O 3B costuma gerar 2-3 passos para o mesmo pedido de nota ("criar", "anexar",
        #? "salvar"). Depois de gravar uma nota neste turno, nao grava de novo na mesma.
        titulo_nota = ""
        if str(passo.get("ferramenta") or "") in ("salvar_nota", "editar_nota"):
            titulo_nota = re.sub(
                r"\.md$", "", str(passo.get("titulo") or "").strip(), flags=re.IGNORECASE
            ).replace(" ", "-").lower()
            if titulo_nota and titulo_nota in notas_gravadas:
                continue

        gatilho_candidato = _normalizar_gatilho(
            str(passo.get("gatilho") or passo.get("ferramenta") or "")
        )
        termo_candidato = str(
            passo.get("termo") or passo.get("query") or passo.get("busca") or ""
        ).strip()

        termo_norm = "" if termo_candidato.lower() in ("{termo}", "termo", "none", "null") else termo_candidato.lower()
        #? Bloqueia chamadas de pesquisa sem termo explícito no passo (evita search_query= vazio)
        eh_pesquisa = any(p in gatilho_candidato for p in ("PESQUIS", "BUSC", "PROCUR"))
        if eh_pesquisa:
            if pesquisa_ja_executada and not termo_norm:
                continue
            if not termo_norm and historico_passos:
                continue

        #? Evita repetir exatamente o mesmo gatilho + termo no mesmo turno
        #? Assinatura = todos os argumentos (antes so o termo: 3 notas diferentes com o
        #? mesmo "termo" eram descartadas como repeticao).
        assinatura = termo_norm or json.dumps(
            {k: v for k, v in passo.items() if k not in ("ferramenta", "gatilho")},
            sort_keys=True, ensure_ascii=False, default=str,
        )
        chave_dedup = (gatilho_candidato, assinatura)
        if gatilho_candidato and chave_dedup in gatilhos_vistos:
            continue
        if gatilho_candidato:
            gatilhos_vistos.add(chave_dedup)

        ferramenta, args_log, res = _executar_passo(
            registro=registro,
            passo=passo,
            entrada_usuario=entrada_usuario,
            confirmar=confirmar,
        )

        ok = bool(res.get("ok", False))
        if ok and eh_pesquisa:
            pesquisa_ja_executada = True
        if ok and titulo_nota:
            notas_gravadas.add(titulo_nota)
        texto_res = str(res.get("texto", ""))
        #? Passo inválido DEPOIS de um sucesso neste turno é cadeia inventada
        #? pelo planejador (ex.: "abrir resultado", "clicar vídeo"). O pedido
        #? já foi cumprido: encerra sem contar erro e sem envenenar a resposta
        #? final com um "passo_invalido" que o usuário não pediu.
        if ferramenta == "passo_invalido" and any(
            bool((p.get("resultado") or {}).get("ok")) for p in historico_passos
        ):
            break

        registro_passo = {
            "rodada": rodada,
            "ferramenta": ferramenta,
            "args": args_log,
            "resultado": dict(res),
        }
        historico_passos.append(registro_passo)
        contexto_modelo.append(
            {
                "rodada": rodada,
                "ferramenta": ferramenta,
                "ok": ok,
                "texto": texto_res,
            }
        )

        _emitir_evento(
            registrar_evento,
            {
                "sessao_id": sessao_id,
                "entrada_usuario": entrada_usuario,
                "acao_disparada": args_log.get("gatilho"),
                "ferramenta": ferramenta,
                "argumentos_json": args_log,
                "resultado_json": dict(res),
                "sucesso": ok,
            },
        )

        if ok:
            erros_seguidos = 0
        else:
            erros_seguidos += 1
            # Se o turno ja teve sucesso, a falha e de passo complementar
            # inventado pelo planejador: nao replaneja nem deixa o erro
            # antigo envenenar a resposta final.
            ja_houve_sucesso = any(
                bool((p.get("resultado") or {}).get("ok")) for p in historico_passos[:-1]
            )
            if ja_houve_sucesso:
                contexto_modelo.pop()
                if erros_seguidos >= max_erros_seguidos:
                    abortado_por_erro = True
                break
            #? Devolve o erro ao modelo para ele corrigir o passo (replan).
            #? Sem correção possível ou sem tentativas: mantém a trava atual
            #? de abortar após max_erros_seguidos erros seguidos.
            if (
                replans < max_replans
                and erros_seguidos < max_erros_seguidos
                and not _eh_erro_de_confirmacao(texto_res)
                and not texto_res.startswith("Faltam dados")
                and plano_tipado is None
            ):
                replans += 1
                #? Correcao tambem e destrinchamento abstrato (sem lista):
                #? os passos novos passam pela mesma busca+selecao.
                prompt_replan = montar_prompt_replanejamento(
                    entrada_usuario=entrada_usuario,
                    historico_passos=historico_passos,
                    erro_atual={
                        "rodada": rodada,
                        "ferramenta": ferramenta,
                        "args": args_log,
                        "ok": False,
                        "texto": texto_res,
                    },
                    tentativas_restantes=max_replans - replans + 1,
                )
                try:
                    bruto_replan = gerar_texto(SYSTEM_REPLANEJADOR, prompt_replan)
                    novos = _filtrar_passos_replan(
                        _extrair_json_plano(bruto_replan),
                        gatilhos_vistos,
                        tentativas_restantes=max_replans - replans + 1
                    )
                except Exception:
                    novos = []
                if novos:
                    #? Correção tem prioridade sobre o restante do plano antigo.
                    fila = novos + fila
                    continue
            if erros_seguidos >= max_erros_seguidos:
                abortado_por_erro = True
                break

    if delegar_conversa and not historico_passos:
        return ResultadoLaco(resposta="", sem_passos=True, selecoes=selecoes)

    resposta_det = _montar_resposta_deterministica(
        contexto_modelo=contexto_modelo,
        abortado_por_erro=abortado_por_erro,
    )
    if resposta_det is not None:
        resposta = resposta_det
    else:
        system_final = (
            "Você é o CROMOS_ALFA, um assistente pessoal local. "
            "Responda em português de forma direta e objetiva. "
            "Se ferramentas foram executadas, informe o que deu certo ou falhou com base nos resultados. "
            "Se nenhuma ferramenta foi necessária, responda à pergunta diretamente."
        )
        payload_final = json.dumps(
            {
                "pedido": entrada_usuario,
                "abortado_por_erro": abortado_por_erro,
                "replans": replans,
                "selecoes": selecoes,
                "resultados": contexto_modelo,
            },
            ensure_ascii=False,
        )
        resposta = gerar_texto(system_final, payload_final).strip()

    ultimo_gatilho = (
        historico_passos[-1]["args"].get("gatilho")
        if historico_passos
        else None
    )

    _emitir_evento(
        registrar_evento,
        {
            "sessao_id": sessao_id,
            "entrada_usuario": entrada_usuario,
            "resposta_ia": resposta,
            "acao_disparada": ultimo_gatilho,
            "ferramenta": "resposta_final",
            "argumentos_json": None,
            "resultado_json": {
                "total_passos": len(historico_passos),
                "abortado_por_erro": abortado_por_erro,
                "replans": replans,
                "selecoes": selecoes,
                "passos": historico_passos,
            },
            "sucesso": (
                all(bool((p.get("resultado") or {}).get("ok")) for p in historico_passos)
                and not abortado_por_erro
            ),
        }
    )
    
    return ResultadoLaco(
        resposta=resposta,
        passos_executados=historico_passos,
        erros_seguidos=erros_seguidos,
        abortado_por_erro=abortado_por_erro,
        replans=replans,
        selecoes=selecoes,
        tipo_entrada=tipo_chave,
    )