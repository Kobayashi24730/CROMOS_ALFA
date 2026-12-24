import re
import urllib.parse


def alvo_eh_url_de_busca(alvo: str) -> bool:
    alvo_limpo = (alvo or "").strip()
    if not alvo_limpo:
        return False
    if any(tok in alvo_limpo for tok in ("{query}", "{termo}", "{q}", "{search}", "%s")):
        return True
    parsed = urllib.parse.urlparse(alvo_limpo)
    qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    return any(k in qs for k in ("q", "query", "search_query", "s"))


def deve_resolver_busca(gatilho: str, alvo: str) -> bool:
    gatilho_norm = (gatilho or "").strip().upper()
    if gatilho_norm.startswith("PESQUISAR"):
        return True
    return alvo_eh_url_de_busca(alvo)


def extrair_termo_busca(texto_ia: str, entrada_usuario: str) -> str:
    m_arg = re.search(r"\[A[CÇ][AÃ]O:\s*[^\]|:]+\s*[|:]\s*(.+?)\]", texto_ia, re.IGNORECASE)
    if m_arg and m_arg.group(1).strip():
        return m_arg.group(1).strip()

    texto = (entrada_usuario or "").strip()
    if not texto:
        return ""

    padroes = [
        r"(?:pesquisar|buscar|procurar)\s+(?:por\s+|no\s+google\s+|no\s+youtube\s+)?(.+)$",
        r"(?:no\s+google|no\s+youtube)\s+(?:por\s+)?(.+)$",
    ]
    for padrao in padroes:
        m = re.search(padrao, texto, re.IGNORECASE)
        if m and m.group(1).strip():
            return m.group(1).strip(" .!?")
    return ""


def resolver_url_busca(alvo: str, termo: str, gatilho: str = "") -> str:
    alvo_limpo = (alvo or "").strip()
    if not deve_resolver_busca(gatilho, alvo_limpo):
        return alvo_limpo

    termo_limpo = termo.strip()
    if not termo_limpo:
        return alvo_limpo

    encoded = urllib.parse.quote_plus(termo_limpo)
    for token in ("{query}", "{termo}", "{q}", "{search}", "%s"):
        if token in alvo_limpo:
            return alvo_limpo.replace(token, encoded)

    parsed = urllib.parse.urlparse(alvo_limpo)
    qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    host = parsed.netloc.lower()

    if "google." in host:
        if "/search" not in parsed.path:
            return f"https://www.google.com/search?q={encoded}"
        qs["q"] = [termo_limpo]
        return parsed._replace(query=urllib.parse.urlencode(qs, doseq=True)).geturl()

    if "youtube.com" in host or "youtu.be" in host:
        if "/results" not in parsed.path:
            return f"https://www.youtube.com/results?search_query={encoded}"
        qs["search_query"] = [termo_limpo]
        return parsed._replace(query=urllib.parse.urlencode(qs, doseq=True)).geturl()

    for chave in ("q", "query", "search_query", "s"):
        if chave in qs and not qs[chave][0]:
            qs[chave] = [termo_limpo]
            return parsed._replace(query=urllib.parse.urlencode(qs, doseq=True)).geturl()

    return alvo_limpo