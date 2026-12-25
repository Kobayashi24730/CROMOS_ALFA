import re
from typing import Any, Optional
from cromos_alfa.acoes.executor import confirmar_execucao_acao, executar_acao_tipada
from cromos_alfa.acoes.legado import obter_comando_legado
from cromos_alfa.nlp import estado
from cromos_alfa.nlp.config import SCORE_SEM_TAG_MINIMO, console
from cromos_alfa.nlp.runtime import mapa_acoes_db, obter_runtime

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


def _parece_comando_imperativo(entrada: str) -> bool:
    texto = (entrada or "").strip()
    if not texto or texto.endswith("?"):
        return False
    if _PADRAO_PERGUNTA.match(texto):
        return False
    return bool(_PADRAO_COMANDO.match(texto))


def chat_process_sys_acao(texto: str, entrada_usuario: Optional[str] = None) -> None:
    match = re.search(r"\[A[CÇ][AÃ]O:\s*(.+?)\]", texto, re.IGNORECASE)
    nome: Optional[str] = match.group(1).strip().upper() if match else None
    veio_sem_tag = nome is None
    match_sem_tag: Any = None
    rt = obter_runtime()
    entrada = (entrada_usuario or estado.ultima_entrada_usuario).strip()

    # Sem tag explícita: só tenta fallback se a entrada parecer comando imperativo
    if nome is None and not _parece_comando_imperativo(entrada):
        return

    limiar_sem_tag = max(SCORE_SEM_TAG_MINIMO, 0.90)

    if nome is None and rt is not None and entrada:
        resolver = getattr(rt.acoes, "resolver_acao", None)
        if callable(resolver):
            try:
                m_cpp = resolver(entrada)
                if (
                    m_cpp is not None
                    and getattr(m_cpp, "permitida_para_role", False)
                    and float(getattr(m_cpp, "score", 0.0) or 0.0) >= limiar_sem_tag
                ):
                    nome = m_cpp.acao.gatilho.strip().upper()
                    match_sem_tag = m_cpp
            except Exception:
                pass

    if nome is None and estado.ultimo_match_acao is not None:
        if (
            getattr(estado.ultimo_match_acao, "permitida_para_role", False)
            and float(getattr(estado.ultimo_match_acao, "score", 0.0) or 0.0) >= limiar_sem_tag
        ):
            nome = estado.ultimo_match_acao.acao.gatilho.strip().upper()
            match_sem_tag = estado.ultimo_match_acao
        else:
            return
    elif nome is None:
        return

    acoes_mapa = mapa_acoes_db(rt)
    acao_db = acoes_mapa.get(nome)
    if acao_db is not None:
        if (
            estado.ultimo_match_acao is not None
            and getattr(estado.ultimo_match_acao.acao, "gatilho", "").upper() == nome
            and not getattr(estado.ultimo_match_acao, "permitida_para_role", False)
        ):
            console.print(f"[yellow]🔒 Ação '{nome}' bloqueada para a role atual.[/yellow]")
            console.print("-" * 30)
            return

        tipo = getattr(acao_db, "tipo_acao", "")
        alvo = getattr(acao_db, "alvo", "") or getattr(acao_db, "comando", "")
        requer_conf_db = bool(getattr(acao_db, "requer_confirmacao", False))

        motivos: list[str] = []
        if requer_conf_db:
            motivos.append("requer_confirmacao no banco")
        if veio_sem_tag:
            score_sem_tag = getattr(match_sem_tag, "score", None)
            motivos.append(
                f"disparo sem tag, score={score_sem_tag:.2f}"
                if score_sem_tag is not None
                else "disparo sem tag"
            )

        if motivos and not confirmar_execucao_acao(nome, alvo, ", ".join(motivos)):
            console.print("-" * 30)
            return
        executar_acao_tipada(tipo, alvo, texto, entrada, gatilho=nome, ja_confirmado=bool(motivos))
        return

    comando = obter_comando_legado(nome)
    if not comando:
        console.print(f"[yellow]⚠️ Ação '{nome}' reconhecida pela CROMOS mas não mapeada.[/yellow]")
        console.print("-" * 30)
        return

    motivos_legado: list[str] = []
    if veio_sem_tag:
        score_sem_tag = getattr(match_sem_tag, "score", None)
        motivos_legado.append(
            f"disparo sem tag, score={score_sem_tag:.2f}"
            if score_sem_tag is not None
            else "disparo sem tag"
        )

    if motivos_legado and not confirmar_execucao_acao(nome, comando, ", ".join(motivos_legado)):
        console.print("-" * 30)
        return

    console.print(f"[bold #4cc2ff]🪟 Executando:[/bold #4cc2ff] {nome} -> {comando}")
    tipo_legado = "abrir_url" if comando.startswith(("http://", "https://")) else "comando_sistema"
    executar_acao_tipada(tipo_legado, comando, texto, entrada, gatilho=nome, ja_confirmado=bool(motivos_legado))