from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, Optional

from cromos_alfa.agente.ferramentas import FerramentaSpec, ResultadoFerramenta


def _pasta_notas_padrao() -> Path:
    # Ancorada na raiz do projeto (BASE_DIR/data/notas), nao no cwd do processo.
    try:
        from cromos_alfa.nlp.config import DATA_DIR
        return DATA_DIR / "notas"
    except Exception:
        return Path(__file__).resolve().parents[2] / "data" / "notas"


PASTA_NOTAS_PADRAO = _pasta_notas_padrao()
MAX_CHARS_TITULO = 80
MAX_CHARS_CONTEUDO = 50_000
MAX_LINKS_POR_NOTA = 50

# _pasta_notas NAO vem de args (o planejador nao pode injetar caminho);
# so via wrapper em specs_notas(pasta=...) / parametro _pasta dos handlers.
def _resolver_pasta_notas(pasta: Optional[Path] = None) -> Path:
    base = Path(pasta) if pasta is not None else PASTA_NOTAS_PADRAO
    resolvida = base.resolve()
    resolvida.mkdir(parents=True, exist_ok=True)
    return resolvida


def _normalizar_texto_busca(texto: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (texto or "").lower())
    sem_acentos = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return sem_acentos


def _listar_arquivos_md(base: Path) -> list[Path]:
    arquivos: list[Path] = []
    for arq in sorted(base.rglob("*.md"), key=lambda p: str(p).lower()):
        if not arq.is_file():
            continue
        try:
            resolvido = arq.resolve()
        except OSError:
            continue
        if resolvido.is_relative_to(base):
            arquivos.append(resolvido)
    return arquivos


def buscar_nota_relacionada(
    consulta: str,
    pasta: Optional[Path] = None,
    *,
    min_pontos: int = 2,
) -> Optional[Path]:
    base = _resolver_pasta_notas(pasta)
    consulta_norm = _normalizar_texto_busca(consulta)
    tokens = [t for t in re.findall(r"[a-z0-9]+", consulta_norm) if len(t) >= 3]
    if not tokens:
        return None

    melhor: Optional[Path] = None
    melhor_pontos = 0
    for arq in _listar_arquivos_md(base):
        rel = _normalizar_texto_busca(arq.relative_to(base).as_posix())
        conteudo = _normalizar_texto_busca(_ler_conteudo_nota(arq))
        pontos = sum(2 for tok in tokens if tok in rel) + sum(1 for tok in tokens if tok in conteudo)
        if pontos > melhor_pontos:
            melhor_pontos = pontos
            melhor = arq
    return melhor if melhor_pontos >= min_pontos else None


def sanitizar_titulo_nota(titulo: Any) -> str:
    # Sanitiza o título para impedir path traversal e caracteres inválidos.
    if not isinstance(titulo, str):
        raise ValueError("Título da nota deve ser texto.")

    bruto = titulo.strip()
    if not bruto:
        raise ValueError("Título da nota não pode ser vazio.")

    # Bloqueia separadores explícitos e drive letters antes de normalizar
    if "/" in bruto or "\\" in bruto or ":" in bruto or "\x00" in bruto:
        raise ValueError("Título da nota contém caracteres de caminho proibidos.")

    # Remove extensão .md se o modelo incluir
    if bruto.lower().endswith(".md"):
        bruto = bruto[:-3].strip()

    # Troca espaços/pontuação insegura por hífen, mantendo letras, números, _ e -
    # Preserva caracteres usuais de linguagens/tecnologias: C++, C#, .NET.
    slug = re.sub(r"[^\w\s_+#.-]", "", bruto, flags=re.UNICODE)
    slug = re.sub(r"[-\s]+", "-", slug).strip("._- ")

    if not slug or slug in {".", ".."}:
        raise ValueError("Título da nota inválido após sanitização.")

    return slug[:MAX_CHARS_TITULO]


def _segmentos_caminho_nota_seguro(titulo: Any) -> tuple[str, ...]:
    """Aceita subpastas relativas controladas, sem permitir traversal/absolutos."""
    if not isinstance(titulo, str):
        raise ValueError("Título da nota deve ser texto.")
    bruto = titulo.strip().replace("\\", "/")
    if not bruto or "\x00" in bruto or bruto.startswith("/") or re.match(r"^[A-Za-z]:", bruto):
        raise ValueError("Caminho da nota inválido.")
    partes = bruto.split("/")
    if partes and partes[-1].lower().endswith(".md"):
        partes[-1] = partes[-1][:-3]
    if any(not parte.strip() or parte.strip() in {".", ".."} for parte in partes):
        raise ValueError("Caminho da nota contém segmento inválido.")
    return tuple(sanitizar_titulo_nota(parte.strip()) for parte in partes)


def _caminho_nota_seguro(titulo: Any, pasta: Optional[Path] = None) -> tuple[str, Path]:
    base = _resolver_pasta_notas(pasta)
    partes = _segmentos_caminho_nota_seguro(titulo)
    slug = "/".join(partes)
    destino = (base.joinpath(*partes[:-1], f"{partes[-1]}.md")).resolve()

    if not destino.is_relative_to(base):
        raise ValueError("Caminho da nota fora do diretório permitido.")

    return slug, destino


_RE_LINK = re.compile(r"\[\[([^\]\n]{1,120})\]\]")


def extrair_links(conteudo: str) -> list[str]:
    # Extrai links [[Titulo]] (com alias [[Titulo|texto]] -> guarda o titulo).
    links: list[str] = []
    vistos: set[str] = set()
    for bruto in _RE_LINK.findall(conteudo or ""):
        titulo = bruto.split("|", 1)[0].strip()
        if not titulo:
            continue
        try:
            slug = sanitizar_titulo_nota(titulo)
        except ValueError:
            continue
        if slug not in vistos:
            vistos.add(slug)
            links.append(slug)
    return links[:MAX_LINKS_POR_NOTA]


def _ler_conteudo_nota(caminho: Path) -> str:
    try:
        return caminho.read_text(encoding="utf-8")
    except Exception:
        return ""


def backlinks_de(titulo: Any, pasta: Optional[Path] = None) -> list[str]:
    # Notas que linkam para `titulo` via [[titulo]] (grafo reverso).
    try:
        partes = _segmentos_caminho_nota_seguro(titulo)
    except ValueError:
        return []
    alvo = partes[-1]
    alvo_relativo = "/".join(partes)
    base = _resolver_pasta_notas(pasta)
    reversos: list[str] = []
    for arq in _listar_arquivos_md(base):
        relativo = arq.relative_to(base).with_suffix("").as_posix()
        if relativo == alvo_relativo:
            continue
        links = extrair_links(_ler_conteudo_nota(arq))
        if alvo in links or alvo_relativo in links:
            reversos.append(arq.stem)
    return reversos


def _bloco_backlinks(slug: str, pasta: Optional[Path] = None) -> str:
    reversos = backlinks_de(slug, pasta=pasta)
    if not reversos:
        return ""
    itens = "\n".join(f"- [[{r}]]" for r in reversos)
    return f"\n\n---\n**Notas que linkam para ca:**\n{itens}"


def _existe_nota_em_subpastas(slug: str, base: Path) -> bool:
    try:
        _, exata = _caminho_nota_seguro(slug, pasta=base)
        if exata.is_file():
            return True
    except ValueError:
        return False
    alvo = Path(slug.replace("\\", "/")).stem
    return any(arq.stem == alvo for arq in _listar_arquivos_md(base))


def _links_quebrados(links: list[str], pasta: Optional[Path] = None) -> list[str]:
    base = _resolver_pasta_notas(pasta)
    return [link for link in links if not _existe_nota_em_subpastas(link, base)]


def titulos_notas(pasta: Optional[Path] = None) -> list[str]:
    # Lista os títulos (sem .md) disponíveis em data/notas/ e subpastas.
    base = _resolver_pasta_notas(pasta)
    titulos: list[str] = []
    vistos: set[str] = set()

    for arq in _listar_arquivos_md(base):
        if arq.stem not in vistos:
            vistos.add(arq.stem)
            titulos.append(arq.stem)

    return titulos


def _resolver_caminho_existente_ou_padrao(
    titulo_raw: Any,
    pasta: Optional[Path] = None,
    *,
    consulta_fallback: str = "",
) -> tuple[str, Path, bool]:
    slug, caminho = _caminho_nota_seguro(titulo_raw, pasta=pasta)
    if caminho.exists() and caminho.is_file():
        return slug, caminho, True

    # Uma referência com subpasta é um caminho exato. Não procurar outra nota
    # por semelhança nesse caso, sobretudo em operações de edição.
    if "/" in str(titulo_raw or "") or "\\" in str(titulo_raw or ""):
        return slug, caminho, False

    base = _resolver_pasta_notas(pasta)
    candidato = buscar_nota_relacionada(consulta_fallback or slug, pasta=base)
    if candidato is not None and candidato.is_file():
        return candidato.stem, candidato, True

    return slug, caminho, False


def _ler_pasta_de_notas(titulo_raw: Any, pasta: Optional[Path] = None) -> Optional[ResultadoFerramenta]:
    base = _resolver_pasta_notas(pasta)
    if str(titulo_raw or "").strip().lower() in {"__todas__", "todas", "todas as notas"}:
        pasta_alvo = base
        nome_pasta = "todas as notas"
    else:
        try:
            partes = _segmentos_caminho_nota_seguro(titulo_raw)
        except ValueError:
            return None
        pasta_alvo = (base.joinpath(*partes)).resolve()
        nome_pasta = "/".join(partes)
    if not pasta_alvo.is_relative_to(base) or not pasta_alvo.is_dir():
        return None
    arquivos = _listar_arquivos_md(pasta_alvo)
    if not arquivos:
        return {"ok": False, "texto": f"Ainda não há notas em '{nome_pasta}'."}
    blocos: list[str] = []
    for arq in arquivos:
        rel = arq.relative_to(base).with_suffix("").as_posix()
        blocos.append(f"## [[{arq.stem}]] ({rel})\n{_ler_conteudo_nota(arq).strip()}")
    texto = "\n\n---\n\n".join(blocos)
    return {
        "ok": True,
        "texto": texto[:MAX_CHARS_CONTEUDO],
        "dados": {"pasta": nome_pasta, "quantidade": len(arquivos), "arquivos": [str(a) for a in arquivos]},
    }


def contexto_notas_relevantes(
    consulta: str, *, max_notas: int = 4, max_chars: int = 6000,
    pasta: Optional[Path] = None,
) -> str:
    """Recupera pequenos trechos Markdown para contextualizar conversas comuns."""
    base = _resolver_pasta_notas(pasta)
    normalizada = _normalizar_texto_busca(consulta)
    tokens = [t for t in re.findall(r"[a-z0-9+#]+", normalizada) if len(t) >= 3]
    if not tokens:
        return ""

    candidatos: list[tuple[int, Path, str]] = []
    consulta_lower = normalizada.lower()
    for arq in _listar_arquivos_md(base):
        rel = arq.relative_to(base).with_suffix("").as_posix()
        conteudo = _ler_conteudo_nota(arq)
        busca_rel = _normalizar_texto_busca(rel)
        busca_conteudo = _normalizar_texto_busca(conteudo)
        pontos = sum(3 for tok in set(tokens) if tok in busca_rel)
        pontos += sum(1 for tok in set(tokens) if tok in busca_conteudo)
        if "estud" in consulta_lower and rel.lower().startswith("estudo/"):
            pontos += 6
        if any(t in consulta_lower for t in ("amanha", "lembrete", "lembrar")) and "lembrete" in rel.lower():
            pontos += 6
        if pontos > 0:
            candidatos.append((pontos, arq, conteudo))

    candidatos.sort(key=lambda item: (-item[0], str(item[1]).lower()))
    blocos: list[str] = []
    usados = 0
    for _, arq, conteudo in candidatos[:max_notas]:
        rel = arq.relative_to(base).as_posix()
        bloco = f"NOTA: {rel}\n{conteudo.strip()}"
        restante = max_chars - usados
        if restante <= 0:
            break
        blocos.append(bloco[:restante])
        usados += min(len(bloco), restante)
    if not blocos:
        return ""
    return "CONTEXTO RECUPERADO DAS NOTAS MARKDOWN (data/notas):\n" + "\n\n---\n\n".join(blocos)


def ler_nota(
    args: dict[str, Any], entrada_usuario: str = "", _pasta: Optional[Path] = None
) -> ResultadoFerramenta:
    pasta_override = _pasta
    titulo_raw = args.get("titulo") or args.get("nome")

    # Consultar uma pasta (ex.: "estudo") retorna todas as notas Markdown
    # daquela seção, permitindo perguntas como "o que estou estudando?".
    pasta_resultado = _ler_pasta_de_notas(titulo_raw, pasta=pasta_override)
    if pasta_resultado is not None:
        return pasta_resultado

    try:
        slug, caminho, encontrou = _resolver_caminho_existente_ou_padrao(
            titulo_raw,
            pasta=pasta_override,
            consulta_fallback=f"{titulo_raw or ''} {entrada_usuario}".strip(),
        )
    except ValueError as exc:
        return {"ok": False, "texto": f"Título inválido: {exc}"}

    if not encontrou:
        return {
            "ok": False,
            "texto": f"Nota '{slug}' não encontrada.",
            "dados": {"titulo": slug},
        }

    try:
        conteudo = caminho.read_text(encoding="utf-8")
    except Exception as exc:
        return {
            "ok": False,
            "texto": f"Erro ao ler nota '{slug}': {exc}",
            "dados": {"titulo": slug},
        }

    links = extrair_links(conteudo)
    reversos = backlinks_de(slug, pasta=pasta_override)
    texto = conteudo + _bloco_backlinks(slug, pasta=pasta_override)
    return {
        "ok": True,
        "texto": texto,
        "dados": {
            "titulo": slug,
            "arquivo": str(caminho),
            "links": links,
            "links_quebrados": _links_quebrados(links, pasta=pasta_override),
            "backlinks": reversos,
        },
    }


def salvar_nota(
    args: dict[str, Any], entrada_usuario: str = "", _pasta: Optional[Path] = None
) -> ResultadoFerramenta:
    _ = entrada_usuario
    pasta_override = _pasta
    titulo_raw = args.get("titulo") or args.get("nome")
    conteudo = args.get("conteudo")

    if not isinstance(conteudo, str):
        return {"ok": False, "texto": "Conteúdo da nota deve ser texto."}

    if len(conteudo) > MAX_CHARS_CONTEUDO:
        return {"ok": False, "texto": "Conteúdo da nota excede o limite permitido."}

    try:
        slug, caminho = _caminho_nota_seguro(titulo_raw, pasta=pasta_override)
    except ValueError as exc:
        return {"ok": False, "texto": f"Título inválido: {exc}"}

    existia = caminho.exists()
    anexar = args.get("anexar") in (True, "true", "True", "sim", 1)
    modo = ("anexada" if anexar else "atualizada") if existia else "criada"

    try:
        if anexar and existia:
            atual = caminho.read_text(encoding="utf-8")
            if conteudo.strip() and conteudo.strip() in atual:
                return {
                    "ok": True,
                    "texto": f"A informação já estava registrada na nota '{slug}'; não dupliquei.",
                    "dados": {"titulo": slug, "arquivo": str(caminho), "modo": "sem_duplicacao"},
                }
            sep = "" if (not atual or atual.endswith("\n")) else "\n"
            novo_texto = f"{atual}{sep}{conteudo}"
            if len(novo_texto) > MAX_CHARS_CONTEUDO:
                return {"ok": False, "texto": "Conteúdo final excede o limite permitido."}
            caminho.write_text(novo_texto, encoding="utf-8")
        else:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_text(conteudo, encoding="utf-8")
    except Exception as exc:
        return {
            "ok": False,
            "texto": f"Erro ao salvar nota '{slug}': {exc}",
            "dados": {"titulo": slug},
        }

    links = extrair_links(conteudo)
    return {
        "ok": True,
        "texto": f"Nota '{slug}' {modo} com sucesso.",
        "dados": {
            "titulo": slug,
            "arquivo": str(caminho),
            "modo": modo,
            "links": links,
            "links_quebrados": _links_quebrados(links, pasta=pasta_override),
            "backlinks": backlinks_de(slug, pasta=pasta_override),
        },
    }


def editar_nota(
    args: dict[str, Any], entrada_usuario: str = "", _pasta: Optional[Path] = None
) -> ResultadoFerramenta:
    pasta_override = _pasta
    titulo_raw = args.get("titulo") or args.get("nome")
    modo = str(args.get("modo") or "substituir").strip().lower()
    substituir_tudo = bool(args.get("substituir_tudo", False))

    try:
        slug, caminho, encontrou = _resolver_caminho_existente_ou_padrao(
            titulo_raw,
            pasta=pasta_override,
            consulta_fallback=f"{titulo_raw or ''} {entrada_usuario}".strip(),
        )
    except ValueError as exc:
        return {"ok": False, "texto": f"Título inválido: {exc}"}

    if not encontrou:
        # Upsert explícito: editar com anexar/substituir_tudo também pode
        # inicializar uma nota ausente. Isso evita exigir criação manual.
        if modo in {"anexar", "substituir_tudo"}:
            novo = args.get("conteudo")
            if novo is None and modo == "anexar":
                novo = args.get("trecho_novo")
            if not isinstance(novo, str):
                return {"ok": False, "texto": "Informe 'conteudo' como texto para criar a nota."}
            if len(novo) > MAX_CHARS_CONTEUDO:
                return {"ok": False, "texto": "Conteúdo da nota excede o limite permitido."}
            try:
                caminho.parent.mkdir(parents=True, exist_ok=True)
                caminho.write_text(novo, encoding="utf-8")
            except Exception as exc:
                return {"ok": False, "texto": f"Erro ao criar nota '{slug}': {exc}"}
            return {
                "ok": True,
                "texto": f"Nota '{slug}' criada com sucesso.",
                "dados": {
                    "titulo": slug, "arquivo": str(caminho), "modo": "criada",
                    "links": extrair_links(novo),
                    "backlinks": backlinks_de(slug, pasta=pasta_override),
                },
            }
        return {
            "ok": False,
            "texto": f"Nota '{slug}' não encontrada para editar.",
            "dados": {"titulo": slug},
        }

    try:
        atual = caminho.read_text(encoding="utf-8")
    except Exception as exc:
        return {
            "ok": False,
            "texto": f"Erro ao ler nota '{slug}': {exc}",
            "dados": {"titulo": slug},
        }

    if modo == "substituir_tudo":
        novo_texto = args.get("conteudo")
        if not isinstance(novo_texto, str):
            return {"ok": False, "texto": "Informe 'conteudo' para substituir toda a nota."}
        ocorrencias = 1
    elif modo == "anexar":
        acrescimo = args.get("conteudo")
        if acrescimo is None:
            acrescimo = args.get("trecho_novo")
        if not isinstance(acrescimo, str) or not acrescimo:
            return {"ok": False, "texto": "Informe 'conteudo' para anexar na nota."}

        if acrescimo.strip() in atual:
            return {
                "ok": True,
                "texto": f"A informação já estava registrada na nota '{slug}'; não dupliquei.",
                "dados": {"titulo": slug, "arquivo": str(caminho), "modo": "sem_duplicacao"},
            }
        separador = "" if (not atual or atual.endswith("\n")) else "\n"
        novo_texto = f"{atual}{separador}{acrescimo}"
        ocorrencias = 1
    elif modo == "substituir":
        trecho_antigo = args.get("trecho_antigo")
        trecho_novo = args.get("trecho_novo")
        if not isinstance(trecho_antigo, str) or not trecho_antigo:
            return {"ok": False, "texto": "Informe 'trecho_antigo' para editar a nota."}
        if not isinstance(trecho_novo, str):
            return {"ok": False, "texto": "Informe 'trecho_novo' como texto."}

        ocorrencias = atual.count(trecho_antigo)
        if ocorrencias == 0:
            return {
                "ok": False,
                "texto": f"Trecho não encontrado na nota '{slug}'.",
                "dados": {"titulo": slug},
            }
        if ocorrencias > 1 and not substituir_tudo:
            return {
                "ok": False,
                "texto": (
                    f"Trecho aparece {ocorrencias}x em '{slug}'; "
                    "defina 'substituir_tudo=true' ou envie um trecho mais específico."
                ),
                "dados": {"titulo": slug, "ocorrencias": ocorrencias},
            }

        contagem = -1 if substituir_tudo else 1
        novo_texto = atual.replace(trecho_antigo, trecho_novo, contagem)
    else:
        return {"ok": False, "texto": f"Modo de edição inválido: '{modo}'."}

    if len(novo_texto) > MAX_CHARS_CONTEUDO:
        return {"ok": False, "texto": "Conteúdo final excede o limite permitido."}

    try:
        caminho.write_text(novo_texto, encoding="utf-8")
    except Exception as exc:
        return {
            "ok": False,
            "texto": f"Erro ao salvar edição em '{slug}': {exc}",
            "dados": {"titulo": slug},
        }

    return {
        "ok": True,
        "texto": f"Nota '{slug}' editada ({modo}).",
        "dados": {
            "titulo": slug,
            "arquivo": str(caminho),
            "modo": modo,
            "ocorrencias": ocorrencias,
            "links": extrair_links(novo_texto),
            "backlinks": backlinks_de(slug, pasta=pasta_override),
        },
    }


def specs_notas(
    pasta: Optional[Path] = None,
) -> tuple[FerramentaSpec, FerramentaSpec, FerramentaSpec]:
    # Retorna os specs prontos para registrar em RegistroFerramentas.
    # `pasta` (testes) e fixada via wrapper aqui, nunca via args do modelo.

    def _com_pasta(fn):
        if pasta is None:
            return fn

        def _wrapped(args: dict[str, Any], entrada_usuario: str = "") -> ResultadoFerramenta:
            return fn(args, entrada_usuario, _pasta=pasta)

        return _wrapped

    spec_ler = FerramentaSpec(
        nome="ler_nota",
        descricao=(
            "Le uma nota em Markdown pelo titulo; devolve o conteudo com os "
            "links [[Titulo]] e a secao de backlinks (notas que linkam para ela)."
        ),
        parametros={
            "type": "object",
            "properties": {
                "titulo": {"type": "string", "description": "Título da nota em data/notas/"},
            },
            "required": ["titulo"],
        },
        handler=_com_pasta(ler_nota),
    )
    spec_salvar = FerramentaSpec(
        nome="salvar_nota",
        descricao=(
            "Cria ou substitui uma nota em Markdown em data/notas/. Serve para anotar, guardar, registrar ou lembrar algo. "
            "Para ligar notas, inclua links [[Titulo da Outra Nota]] no conteudo."
        ),
        parametros={
            "type": "object",
            "properties": {
                "titulo": {"type": "string", "description": "Titulo da nota"},
                "conteudo": {
                    "type": "string",
                    "description": "Texto em Markdown; use [[Titulo]] para ligar a outras notas",
                },
                "anexar": {
                    "type": "boolean",
                    "description": "true = acrescentar ao fim da nota se ela ja existir (lembretes, listas)",
                },
            },
            "required": ["titulo", "conteudo"],
        },
        handler=_com_pasta(salvar_nota),
    )
    spec_editar = FerramentaSpec(
        nome="editar_nota",
        descricao="Edita uma nota Markdown: substitui um trecho, anexa conteúdo ou substitui o conteúdo inteiro.",
        parametros={
            "type": "object",
            "properties": {
                "titulo": {"type": "string", "description": "Titulo da nota"},
                "modo": {
                    "type": "string",
                    "enum": ["substituir", "anexar", "substituir_tudo"],
                    "default": "substituir",
                },
                "trecho_antigo": {"type": "string"},
                "trecho_novo": {"type": "string"},
                "conteudo": {"type": "string"},
                "substituir_tudo": {"type": "boolean", "default": False},
            },
            "required": ["titulo"],
        },
        handler=_com_pasta(editar_nota),
    )
    return spec_ler, spec_salvar, spec_editar