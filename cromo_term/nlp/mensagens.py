import json
import re
from typing import Any, Optional
from cromo_term.infrastructure.cpp_bridge import CromoTermRuntime
from cromo_term.nlp import estado
from cromo_term.nlp.config import (
    CAMINHO_HISTORICO_JSON,
    KW_TAMANHO_MINIMO,
    LIMITE_HISTORICO,
    MAX_ACOES_PROMPT,
    SCORE_DICA_MINIMO,
    STOPWORDS_PT,
    console,
)
from cromo_term.nlp.historico import obter_historico_ollama
from cromo_term.nlp.prompt import system_prompt

_PREFIXO_CORTESIA = r"^(?:por\s+favor|pfv|ei|mano|cromos)[,\s]+"
_VERBOS_COMANDO = (
    r"(?:abrir|abre|iniciar|inicia|executar|executa|rodar|roda|"
    r"pesquisar|pesquisa|buscar|busca|procurar|procura|"
    r"fechar|fecha|tocar|toca|mostrar|mostra|ligar|liga|desligar|desliga)"
)
_PADRAO_PERGUNTA = re.compile(
    r"^(?:o\s+que|qual|quais|como|por\s*que|porqu[eê]|quem|onde|quando|"
    r"(?:me\s+)?explica|explique|fala\s+sobre|o\s+que\s+significa|o\s+que\s+[eé])\b",
    re.IGNORECASE,
)
_PADRAO_COMANDO = re.compile(
    rf"(?:{_PREFIXO_CORTESIA})?{_VERBOS_COMANDO}\b",
    re.IGNORECASE,
)


def parece_comando_imperativo(texto: str) -> bool:
    limpo = (texto or "").strip()
    if not limpo or limpo.endswith("?"):
        return False
    if _PADRAO_PERGUNTA.match(limpo):
        return False
    return bool(_PADRAO_COMANDO.match(limpo))


def tokenizar_texto(texto: str) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9_à-ú-]+", (texto or "").lower())
        if len(t) >= KW_TAMANHO_MINIMO and t not in STOPWORDS_PT
    }


def extrair_palavras_chave(acao: Any) -> list[str]:
    bruto = getattr(acao, "palavras_chave", None)
    if bruto is None:
        bruto = getattr(acao, "palavra_chave", None)
    if bruto is None:
        return []

    itens: list[str] = []
    if isinstance(bruto, (list, tuple, set)):
        itens = [str(p).strip().lower() for p in bruto if str(p).strip()]
    elif isinstance(bruto, str):
        texto = bruto.strip()
        if not texto:
            return []
        if texto.startswith("["):
            try:
                parsed = json.loads(texto)
                if isinstance(parsed, list):
                    itens = [str(p).strip().lower() for p in parsed if str(p).strip()]
            except json.JSONDecodeError:
                itens = []
        if not itens:
            itens = [p.strip().lower() for p in re.split(r"[,;|]", texto) if p.strip()]

    filtradas: list[str] = []
    vistas: set[str] = set()
    for kw in itens:
        kw_norm = re.sub(r"\s+", " ", kw).strip()
        if len(kw_norm) < KW_TAMANHO_MINIMO or kw_norm in STOPWORDS_PT:
            continue
        if kw_norm not in vistas:
            vistas.add(kw_norm)
            filtradas.append(kw_norm)
    return filtradas


def kw_bate_entrada(kw: str, texto_lower: str, tokens: set[str]) -> bool:
    if " " in kw:
        return bool(re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", texto_lower))
    return kw in tokens


def selecionar_acoes_para_prompt(
    texto_usuario: str,
    acoes_mapa: dict[str, Any],
    match_acao: Any,
    permitir_dica_cpp: bool = True,
) -> tuple[list[str], list[str]]:
    texto_lower = (texto_usuario or "").lower()
    tokens = tokenizar_texto(texto_lower)

    gatilho_cpp = ""
    score_cpp = 0.0
    permitida_cpp = False
    if match_acao is not None:
        gatilho_cpp = getattr(getattr(match_acao, "acao", None), "gatilho", "").strip().upper()
        score_cpp = float(getattr(match_acao, "score", 0.0) or 0.0)
        permitida_cpp = bool(getattr(match_acao, "permitida_para_role", False))

    casadas: list[str] = []
    if (
        permitir_dica_cpp
        and gatilho_cpp
        and gatilho_cpp in acoes_mapa
        and permitida_cpp
        and score_cpp >= SCORE_DICA_MINIMO
    ):
        casadas.append(gatilho_cpp)

    for gatilho, acao in acoes_mapa.items():
        if gatilho in casadas:
            continue
        gatilho_lower = gatilho.lower().replace("_", " ")
        keywords = extrair_palavras_chave(acao)

        bate_gatilho = len(gatilho_lower) >= KW_TAMANHO_MINIMO and kw_bate_entrada(
            gatilho_lower, texto_lower, tokens
        )
        bate_kw = any(kw_bate_entrada(kw, texto_lower, tokens) for kw in keywords)
        if bate_gatilho or bate_kw:
            casadas.append(gatilho)

    usadas = set(casadas)
    restantes_todas = [g for g in acoes_mapa.keys() if g not in usadas]
    orcamento = max(0, MAX_ACOES_PROMPT - len(casadas))
    return casadas, restantes_todas[:orcamento]


def montar_mensagens(
    texto_usuario: str,
    memorias: list[str],
    acoes_mapa: dict[str, Any],
    match_acao: Any,
    rt: Optional[CromoTermRuntime] = None,
    sessao_id: Optional[str] = None,
    ja_salvou_user_no_db: bool = False,
) -> list[dict[str, str]]:
    mensagens: list[dict[str, str]] = []
    eh_comando = parece_comando_imperativo(texto_usuario)

    try:
        acoes_fonte = acoes_mapa if (acoes_mapa and eh_comando) else ([] if rt is not None else None)
        prompt_texto = system_prompt(memorias, acoes=acoes_fonte)
        if prompt_texto:
            mensagens.append({"role": "system", "content": prompt_texto})
    except Exception as e:
        console.print(f"[yellow]⚠️ Falha ao gerar system_prompt: {e}[/yellow]")

    if acoes_mapa:
        if eh_comando:
            casadas, restantes = selecionar_acoes_para_prompt(
                texto_usuario, acoes_mapa, match_acao, permitir_dica_cpp=True
            )
            dica_match = ""
            if match_acao is not None:
                gat = getattr(getattr(match_acao, "acao", None), "gatilho", "")
                score = float(getattr(match_acao, "score", 0.0) or 0.0)
                permitida = bool(getattr(match_acao, "permitida_para_role", False))
                if permitida and score >= SCORE_DICA_MINIMO:
                    dica_match = (
                        f" Candidato do C++ para esta entrada: {gat} "
                        f"(score={score:.2f}, permitida={permitida})."
                    )

            partes_acoes: list[str] = []
            if casadas:
                partes_acoes.append(f"Compatíveis com a entrada: {', '.join(casadas)}.")
            partes_acoes.append(
                f"Ações cadastradas ({len(acoes_mapa)}): {', '.join(casadas + restantes)}."
            )
            mensagens.append({
                "role": "system",
                "content": " ".join(partes_acoes)
                + dica_match
                + " Se for executar uma ação válida, inclua [AÇÃO: NOME_EXATO].",
            })
        else:
            mensagens.append({
                "role": "system",
                "content": (
                    "A entrada do usuário é uma pergunta ou conversa geral, não um comando explícito. "
                    "Responda normalmente sem incluir tags [AÇÃO: ...]."
                ),
            })

    hist_db = obter_historico_ollama(
        sessao_id=sessao_id or "",
        runtime=rt,
        caminho_json_fallback=CAMINHO_HISTORICO_JSON,
        limite=LIMITE_HISTORICO,
    )
    if hist_db:
        mensagens.extend(hist_db)
        ultima = mensagens[-1]
        ja_tem_turno_atual = (
            ja_salvou_user_no_db and ultima["role"] == "user" and ultima["content"] == texto_usuario
        )
        if not ja_tem_turno_atual:
            mensagens.append({"role": "user", "content": texto_usuario})
    else:
        mensagens.extend(estado.historico_sessao[-LIMITE_HISTORICO:])
        mensagens.append({"role": "user", "content": texto_usuario})
    return mensagens