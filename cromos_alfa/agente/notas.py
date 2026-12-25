from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

from cromos_alfa.agente.ferramentas import FerramentaSpec, ResultadoFerramenta

PASTA_NOTAS_PADRAO = Path("data/notas")
MAX_CHARS_TITULO = 80
MAX_CHARS_CONTEUDO = 50_000

#! hoje ler_nota, salvar_nota e editar_nota aceitam args.get("_pasta_notas"), para testes funciona bem mas para produção e bom garantir que o planejador não consiga injetar _pasta_notas via args(ou só aceitar via functools.partial / wrapper no registro)

def _resolver_pasta_notas(pasta: Optional[Path] = None) -> Path:
    base = Path(pasta) if pasta is not None else PASTA_NOTAS_PADRAO
    resolvida = base.resolve()
    resolvida.mkdir(parents=True, exist_ok=True)
    return resolvida

def sanitizar_titulo_nota(titulo: Any) -> str:
    #? Sanitiza o título para impedir path traversal e caracteres inválidos.
    if not isinstance(titulo, str):
        raise ValueError("Título da nota deve ser texto.")

    bruto = titulo.strip()
    if not bruto:
        raise ValueError("Título da nota não pode ser vazio.")

    #? Bloqueia separadores explícitos e drive letters antes de normalizar
    if "/" in bruto or "\\" in bruto or ":" in bruto or "\x00" in bruto:
        raise ValueError("Título da nota contém caracteres de caminho proibidos.")

    #? Remove extensão .md se o modelo incluir
    if bruto.lower().endswith(".md"):
        bruto = bruto[:-3].strip()

    #? Troca espaços/pontuação insegura por hífen, mantendo letras, números, _ e -
    slug = re.sub(r"[^\w\s-]", "", bruto, flags=re.UNICODE)
    slug = re.sub(r"[-\s]+", "-", slug).strip("._- ")

    if not slug or slug in {".", ".."}:
        raise ValueError("Título da nota inválido após sanitização.")

    return slug[:MAX_CHARS_TITULO]

def _caminho_nota_seguro(titulo: Any, pasta: Optional[Path] = None) -> tuple[str, Path]:
    base = _resolver_pasta_notas(pasta)
    slug = sanitizar_titulo_nota(titulo)
    destino = (base / f"{slug}.md").resolve()

    if not destino.is_relative_to(base):
        raise ValueError("Caminho da nota fora do diretório permitido.")

    return slug, destino

def titulos_notas(pasta: Optional[Path] = None) -> list[str]:
    #? Lista os títulos (sem .md) disponíveis para o planejador do laco.py.
    base = _resolver_pasta_notas(pasta)
    titulos: list[str] = []

    for arq in sorted(base.iterdir(), key=lambda p: p.name.lower()):
        if not arq.is_file() or arq.suffix.lower() != ".md":
            continue
        destino = arq.resolve()
        if not destino.is_relative_to(base):
            continue
        titulos.append(arq.stem)

    return titulos

def ler_nota(args: dict[str, Any], entrada_usuario: str = "") -> ResultadoFerramenta:
    _ = entrada_usuario
    pasta_override = args.get("_pasta_notas")
    titulo_raw = args.get("titulo") or args.get("nome")

    try:
        slug, caminho = _caminho_nota_seguro(titulo_raw, pasta=pasta_override)
    except ValueError as exc:
        return {"ok": False, "texto": f"Título inválido: {exc}"}

    if not caminho.exists() or not caminho.is_file():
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

    return {
        "ok": True,
        "texto": conteudo,
        "dados": {"titulo": slug, "arquivo": str(caminho)},
    }

def salvar_nota(args: dict[str, Any], entrada_usuario: str = "") -> ResultadoFerramenta:
    _ = entrada_usuario
    pasta_override = args.get("_pasta_notas")
    titulo_raw = args.get("titulo") or args.get("nome")
    conteudo = args.get("conteudo")

    if not isinstance(conteudo,  str):
        return {"ok": False, "texto": "Conteúdo da nota deve ser texto."}

    if len(conteudo) > MAX_CHARS_CONTEUDO:
        return {"ok": False, "texto": "Conteúdo da nota excede o limite permitido."}

    try:
        slug, caminho = _caminho_nota_seguro(titulo_raw, pasta=pasta_override)
    except ValueError as exc:
        return {"ok": False, "texto": f"Título inválido: {exc}"}

    modo = "atualizada" if caminho.exists() else "criada"

    try:
        caminho.write_text(conteudo, encoding="utf-8")
    except Exception as exc:
        return {
            "ok": False,
            "texto": f"Erro ao salvar nota '{slug}': {exc}",
            "dados": {"titulo": slug},
        }

    return {
        "ok": True,
        "texto": f"Nota '{slug}' {modo} com sucesso.",
        "dados": {"titulo": slug, "arquivo": str(caminho), "modo": modo},
    }

def editar_nota(args: dict[str, Any], entrada_usuario: str = "") -> ResultadoFerramenta:
    _ = entrada_usuario
    pasta_override = args.get("_pasta_notas")
    titulo_raw = args.get("titulo") or args.get("nome")
    modo = str(args.get("modo") or "substituir").strip().lower()
    substituir_tudo = bool(args.get("substituir_tudo", False))

    try:
        slug, caminho = _caminho_nota_seguro(titulo_raw, pasta=pasta_override)
    except ValueError as exc:
        return {"ok": False, "texto": f"Título inválido: {exc}"}

    if not caminho.exists() or not caminho.is_file():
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

    if modo == "anexar":
        acrescimo = args.get("conteudo")
        if acrescimo is None:
            acrescimo = args.get("trecho_novo")
        if not isinstance(acrescimo, str) or not acrescimo:
            return {"ok": False, "texto": "Informe 'conteudo' para anexar na nota."}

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
        },
    }

def specs_notas() -> tuple[FerramentaSpec, FerramentaSpec, FerramentaSpec]:
    #? Retorna os specs prontos para registrar em RegistroFerramentas.
    spec_ler = FerramentaSpec(
        nome="ler_nota",
        descricao="Lê o conteúdo de uma nota pessoal em Markdown pelo título.",
        parametros={
            "type": "object",
            "properties": {
                "titulo": {"type": "string", "description": "Título da nota em data/notas/"},
            },
            "required": ["titulo"],
        },
        handler=ler_nota,
    )
    spec_salvar = FerramentaSpec(
        nome="salvar_nota",
        descricao="Cria ou substitui por completo uma nota pessoal em Markdown em data/notas/.",
        parametros={
            "type": "object",
            "properties": {
                "titulo": {"type": "string", "description": "Título da nota"},
                "conteudo": {"type": "string", "description": "Texto em Markdown"},
            },
            "required": ["titulo", "conteudo"],
        },
        handler=salvar_nota,
    )
    spec_editar = FerramentaSpec(
        nome="editar_nota",
        descricao="Edita parte de uma nota existente (substituir trecho ou anexar ao final).",
        parametros={
            "type": "object",
            "properties": {
                "titulo": {"type": "string", "description": "Título da nota"},
                "modo": {
                    "type": "string",
                    "enum": ["substituir", "anexar"],
                    "default": "substituir",
                },
                "trecho_antigo": {"type": "string"},
                "trecho_novo": {"type": "string"},
                "conteudo": {"type": "string"},
                "substituir_tudo": {"type": "boolean", "default": False},
            },
            "required": ["titulo"],
        },
        handler=editar_nota,
    )
    return spec_ler, spec_salvar, spec_editar