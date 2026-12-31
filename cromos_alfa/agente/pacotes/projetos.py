"""Pacote 'projetos': criar sites/projetos de código com segurança.

Tudo acontece dentro de PASTA_PROJETOS (padrão: data/projetos). O modelo nunca recebe
shell livre: só estas ferramentas, com nomes/caminhos validados em código.
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any, Callable, Optional

from cromos_alfa.agente.ferramentas import FerramentaSpec, ResultadoFerramenta

EXTENSOES_PERMITIDAS = {
    ".html", ".htm", ".css", ".scss", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".vue",
    ".json", ".md", ".txt", ".svg", ".xml", ".csv", ".py",
}
TAMANHO_MAX_ARQUIVO = 500_000
LEITURA_MAX = 200_000
MAX_ARQUIVOS_PROJETO = 300
_RESERVADOS_WINDOWS = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
_NOME_PROJETO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,59}$")
_SEGMENTO_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._ -]{0,79}$")

MODELOS = {
    "vazio": {},
    "site_basico": {
        "index.html": (
            "<!DOCTYPE html>\n<html lang=\"pt-BR\">\n<head>\n  <meta charset=\"UTF-8\">\n"
            "  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "  <title>{nome}</title>\n  <link rel=\"stylesheet\" href=\"style.css\">\n</head>\n<body>\n"
            "  <main>\n    <h1>{nome}</h1>\n    <p>Site criado pelo CROMOS_ALFA.</p>\n  </main>\n"
            "  <script src=\"script.js\"></script>\n</body>\n</html>\n"
        ),
        "style.css": "body { font-family: system-ui, sans-serif; margin: 0; padding: 2rem; }\nmain { max-width: 60rem; margin: 0 auto; }\n",
        "script.js": "console.log('{nome} carregado');\n",
    },
}

#? Ganchos substituíveis nos testes (nenhum processo real é aberto lá).
_popen: Callable[..., Any] = subprocess.Popen
_abrir_url: Callable[[str], Any] = webbrowser.open
_which: Callable[[str], Optional[str]] = shutil.which
_servidores: dict[str, Any] = {}


def pasta_projetos_padrao() -> Path:
    env = os.getenv("PASTA_PROJETOS")
    if env:
        return Path(env).expanduser()
    return Path(__file__).resolve().parents[3] / "data" / "projetos"


class ErroProjeto(ValueError):
    """ValueError com código estável para o laço decidir a recuperação (ver recuperacao.py)."""

    def __init__(self, mensagem: str, codigo: str = "", dados: Optional[dict[str, Any]] = None) -> None:
        super().__init__(mensagem)
        self.codigo = codigo
        self.dados = dados or {}


def _erro(texto: str, exc: Optional[BaseException] = None, codigo: str = "", **dados: Any) -> ResultadoFerramenta:
    if isinstance(exc, ErroProjeto):
        codigo, dados = exc.codigo or codigo, {**exc.dados, **dados}
    res: ResultadoFerramenta = {"ok": False, "texto": texto}
    if codigo or dados:
        res["dados"] = {"codigo": codigo, **dados}
    return res


def validar_nome_projeto(nome: Any) -> str:
    bruto = str(nome or "").strip().replace(" ", "-")
    if not _NOME_PROJETO_RE.match(bruto) or ".." in bruto or bruto.endswith("."):
        raise ErroProjeto(f"Nome de projeto inválido: {str(nome)[:40]!r} (use letras, números, - _ .)", "nome_invalido")
    if bruto.lower() in _RESERVADOS_WINDOWS:
        raise ErroProjeto(f"Nome reservado pelo sistema: {bruto}", "nome_invalido")
    return bruto


def _pasta_do_projeto(base: Path, projeto: Any, *, deve_existir: bool = True) -> Path:
    nome = validar_nome_projeto(projeto)
    pasta = (base / nome)
    if deve_existir and not pasta.is_dir():
        existentes = sorted(p.name for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
        raise ErroProjeto(f"Projeto '{nome}' não existe.", "projeto_inexistente", {"existentes": existentes})
    return pasta


def caminho_seguro(base: Path, projeto: Any, caminho: Any, *, extensoes: bool = True) -> Path:
    """Resolve `caminho` dentro do projeto ou levanta ValueError. Nunca sai da pasta do projeto."""
    pasta = _pasta_do_projeto(base, projeto)
    texto = str(caminho or "").strip()
    if not texto or "\x00" in texto or "\\" in texto or ":" in texto or texto.startswith("/"):
        raise ValueError(f"Caminho inválido: {texto[:60]!r}")
    segmentos = [s for s in texto.split("/") if s not in ("", ".")]
    if not segmentos or len(segmentos) > 6:
        raise ValueError(f"Caminho inválido: {texto[:60]!r}")
    for seg in segmentos:
        if seg == ".." or not _SEGMENTO_RE.match(seg) or seg.endswith((".", " ")):
            raise ValueError(f"Segmento de caminho inválido: {seg!r}")
        if seg.split(".")[0].lower() in _RESERVADOS_WINDOWS:
            raise ValueError(f"Nome reservado pelo sistema: {seg}")
    alvo = pasta.joinpath(*segmentos)
    if extensoes and alvo.suffix.lower() not in EXTENSOES_PERMITIDAS:
        raise ValueError(f"Extensão não permitida: {alvo.suffix or '(nenhuma)'}")
    raiz = pasta.resolve()
    atual = pasta
    for seg in segmentos:  # nenhum componente pode ser link simbólico
        atual = atual / seg
        if atual.is_symlink():
            raise ValueError("Links simbólicos não são permitidos no projeto.")
    resolvido = alvo.resolve()
    if resolvido != raiz and raiz not in resolvido.parents:
        raise ValueError("Caminho fora da pasta do projeto.")
    return alvo


def _contar_arquivos(pasta: Path) -> int:
    return sum(1 for p in pasta.rglob("*") if p.is_file())


def _limpar_cerca_de_codigo(texto: str) -> str:
    t = (texto or "").strip()
    m = re.match(r"^```[A-Za-z0-9+#-]*\n(.*?)\n?```\s*$", t, flags=re.S)
    return (m.group(1) if m else t).rstrip() + "\n"


def specs(
    pasta_projetos: Optional[Path] = None,
    gerador_codigo: Optional[Callable[[str, str], str]] = None,
    **_ignorado: Any,
) -> list[FerramentaSpec]:
    base = Path(pasta_projetos) if pasta_projetos else pasta_projetos_padrao()

    def projeto_criar(args: dict[str, Any], _e: str = "") -> ResultadoFerramenta:
        try:
            nome = validar_nome_projeto(args.get("nome"))
        except ValueError as exc:
            return _erro(str(exc), exc)
        modelo = str(args.get("modelo") or "site_basico").strip().lower()
        if modelo not in MODELOS:
            return _erro(f"Modelo desconhecido: {modelo}. Disponíveis: {', '.join(MODELOS)}.")
        pasta = base / nome
        if pasta.exists():
            return _erro(f"O projeto '{nome}' já existe.", codigo="ja_existe", projeto=nome)
        pasta.mkdir(parents=True, exist_ok=False)
        criados = []
        for arq, conteudo in MODELOS[modelo].items():
            (pasta / arq).write_text(conteudo.replace("{nome}", nome), encoding="utf-8")
            criados.append(arq)
        return {"ok": True, "texto": f"Projeto '{nome}' criado ({modelo}). Arquivos: {', '.join(criados) or 'nenhum'}.",
                "dados": {"projeto": nome, "pasta": str(pasta), "arquivos": criados}}

    def projeto_listar(args: dict[str, Any], _e: str = "") -> ResultadoFerramenta:
        projeto = args.get("projeto")
        if not projeto:
            nomes = sorted(p.name for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
            return {"ok": True, "texto": "Projetos: " + (", ".join(nomes) or "nenhum ainda."), "dados": {"projetos": nomes}}
        try:
            pasta = _pasta_do_projeto(base, projeto)
        except ValueError as exc:
            return _erro(str(exc), exc)
        arquivos = sorted(p.relative_to(pasta).as_posix() for p in pasta.rglob("*")
                          if p.is_file() and not p.is_symlink())[:200]
        return {"ok": True, "texto": f"Arquivos de '{pasta.name}': " + (", ".join(arquivos) or "nenhum."),
                "dados": {"projeto": pasta.name, "arquivos": arquivos}}

    def arquivo_ler(args: dict[str, Any], _e: str = "") -> ResultadoFerramenta:
        try:
            alvo = caminho_seguro(base, args.get("projeto"), args.get("caminho"))
        except ValueError as exc:
            return _erro(str(exc), exc)
        if not alvo.is_file():
            return _erro(f"Arquivo não encontrado: {args.get('caminho')}")
        texto = alvo.read_text(encoding="utf-8", errors="replace")
        cortado = len(texto) > LEITURA_MAX
        return {"ok": True, "texto": texto[:LEITURA_MAX], "dados": {"truncado": cortado}}

    def arquivo_escrever(args: dict[str, Any], _e: str = "") -> ResultadoFerramenta:
        conteudo = args.get("conteudo")
        if not isinstance(conteudo, str):
            return _erro("Faltam dados: conteudo (texto).")
        if len(conteudo.encode("utf-8")) > TAMANHO_MAX_ARQUIVO:
            return _erro(f"Arquivo grande demais (máx. {TAMANHO_MAX_ARQUIVO // 1000} KB).")
        try:
            alvo = caminho_seguro(base, args.get("projeto"), args.get("caminho"))
        except ValueError as exc:
            return _erro(str(exc), exc)
        existia = alvo.exists()
        if not existia and _contar_arquivos(_pasta_do_projeto(base, args.get("projeto"))) >= MAX_ARQUIVOS_PROJETO:
            return _erro("Limite de arquivos do projeto atingido.")
        alvo.parent.mkdir(parents=True, exist_ok=True)
        if bool(args.get("anexar")) and existia:
            with alvo.open("a", encoding="utf-8") as f:
                f.write(conteudo)
            modo = "anexado"
        else:
            alvo.write_text(conteudo, encoding="utf-8")
            modo = "substituído" if existia else "criado"
        return {"ok": True, "texto": f"Arquivo '{args.get('caminho')}' {modo} no projeto '{alvo.relative_to(base).parts[0]}'.",
                "dados": {"arquivo": str(alvo), "modo": modo}}

    def abrir_no_vscode(args: dict[str, Any], _e: str = "") -> ResultadoFerramenta:
        try:
            pasta = _pasta_do_projeto(base, args.get("projeto"))
        except ValueError as exc:
            return _erro(str(exc), exc)
        exe = _which("code")
        if not exe:
            return _erro("O comando 'code' não foi encontrado. No VS Code: Ctrl+Shift+P > 'Shell Command: Install code command in PATH'.")
        try:
            _popen([exe, str(pasta)], shell=False)
        except OSError as exc:
            return _erro(f"Falha ao abrir o VS Code: {exc}")
        return {"ok": True, "texto": f"VS Code aberto em '{pasta.name}'.", "dados": {"pasta": str(pasta)}}

    def _porta_livre(preferida: Optional[int]) -> int:
        candidatas = [preferida] if preferida else list(range(8000, 8011))
        for porta in candidatas:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                if s.connect_ex(("127.0.0.1", porta)) != 0:
                    return porta
        raise ErroProjeto("Nenhuma porta livre encontrada (8000-8010)." if not preferida else f"Porta {preferida} ocupada.",
                          "porta_ocupada")

    def servidor_local(args: dict[str, Any], _e: str = "") -> ResultadoFerramenta:
        try:
            pasta = _pasta_do_projeto(base, args.get("projeto"))
            porta_arg = args.get("porta")
            porta = int(porta_arg) if porta_arg not in (None, "") else None
            if porta is not None and not 1024 <= porta <= 65535:
                raise ErroProjeto("Porta deve estar entre 1024 e 65535.", "porta_invalida")
            if pasta.name in _servidores and _servidores[pasta.name]["proc"].poll() is None:
                return _erro(f"Já existe um servidor para '{pasta.name}' em {_servidores[pasta.name]['url']}.",
                             codigo="servidor_ja_ativo")
            porta = _porta_livre(porta)
        except (ValueError, TypeError) as exc:
            return _erro(str(exc), exc)
        cmd = [sys.executable, "-m", "http.server", str(porta), "--bind", "127.0.0.1", "--directory", str(pasta)]
        try:
            proc = _popen(cmd, shell=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            return _erro(f"Falha ao iniciar o servidor: {exc}")
        url = f"http://127.0.0.1:{porta}/"
        _servidores[pasta.name] = {"proc": proc, "url": url}
        if args.get("abrir", True) is not False:
            _abrir_url(url)
        return {"ok": True, "texto": f"Servidor de '{pasta.name}' em {url}", "dados": {"url": url, "porta": porta}}

    def servidor_parar(args: dict[str, Any], _e: str = "") -> ResultadoFerramenta:
        try:
            nome = validar_nome_projeto(args.get("projeto"))
        except ValueError as exc:
            return _erro(str(exc), exc)
        info = _servidores.pop(nome, None)
        if info is None:
            return _erro(f"Não há servidor ativo para '{nome}'.")
        try:
            info["proc"].terminate()
        except OSError:
            pass
        return {"ok": True, "texto": f"Servidor de '{nome}' encerrado."}

    def gerar_codigo(args: dict[str, Any], _e: str = "") -> ResultadoFerramenta:
        descricao = str(args.get("descricao") or "").strip()
        if not descricao:
            return _erro("Faltam dados: descricao.")
        try:
            alvo = caminho_seguro(base, args.get("projeto"), args.get("caminho"))
        except ValueError as exc:
            return _erro(str(exc), exc)
        pasta = _pasta_do_projeto(base, args.get("projeto"))
        arquivos = sorted(p.relative_to(pasta).as_posix() for p in pasta.rglob("*") if p.is_file())[:40]
        contexto = ""
        index = pasta / "index.html"
        if index.is_file() and alvo.name != "index.html":
            contexto = "\n\nindex.html atual (mantenha ids/classes compatíveis):\n" + index.read_text(encoding="utf-8", errors="replace")[:6000]
        system = ("Você escreve código. Responda SOMENTE com o conteúdo completo do arquivo pedido, "
                  "sem explicações e sem cercas de markdown.")
        prompt = (f"Arquivo: {args.get('caminho')}\nArquivos do projeto: {', '.join(arquivos) or 'nenhum'}\n"
                  f"Pedido: {descricao}{contexto}")
        gerar = gerador_codigo
        if gerar is None:
            try:
                from cromos_alfa.nlp.config import MODELO_OLLAMA
                from cromos_alfa.nlp.llm import criar_gerador_texto
                gerar = criar_gerador_texto(modelo=os.getenv("MODELO_CODIGO") or MODELO_OLLAMA,
                                            forcar_json_planejador=False)
            except Exception as exc:  # noqa: BLE001
                return _erro(f"Modelo de código indisponível: {exc}")
        try:
            codigo = _limpar_cerca_de_codigo(gerar(system, prompt))
        except Exception as exc:  # noqa: BLE001
            return _erro(f"Falha ao gerar o código: {exc}")
        if len(codigo.strip()) < 5:
            return _erro("O modelo devolveu um arquivo vazio.")
        return arquivo_escrever({"projeto": args.get("projeto"), "caminho": args.get("caminho"), "conteudo": codigo}, _e)

    def _p(**props: Any) -> dict[str, Any]:
        obrig = [k for k, v in props.items() if v.pop("obrigatorio", False)]
        return {"type": "object", "properties": props, "required": obrig}

    proj = {"type": "string", "description": "Nome do projeto (pasta do site)", "obrigatorio": True}
    cam = {"type": "string", "description": "Caminho relativo no projeto, ex.: index.html ou css/style.css", "obrigatorio": True}
    return [
        FerramentaSpec("projeto_criar", "Cria um projeto/site novo (pasta com index.html, style.css, script.js) para programar páginas web e sites.",
                       _p(nome={"type": "string", "description": "Nome do projeto", "obrigatorio": True},
                          modelo={"type": "string", "description": "site_basico ou vazio"}),
                       projeto_criar, risco="escrita_sandbox"),
        FerramentaSpec("projeto_listar", "Lista os projetos de sites ou os arquivos de um projeto.",
                       _p(projeto={"type": "string", "description": "Projeto (vazio = lista os projetos)"}),
                       projeto_listar, risco="leitura"),
        FerramentaSpec("arquivo_ler", "Lê um arquivo de código (html, css, js...) de um projeto de site.",
                       _p(projeto=dict(proj), caminho=dict(cam)), arquivo_ler, risco="leitura"),
        FerramentaSpec("arquivo_escrever", "Cria ou altera um arquivo de código (html, css, js...) de um projeto de site com o conteúdo informado.",
                       _p(projeto=dict(proj), caminho=dict(cam),
                          conteudo={"type": "string", "description": "Conteúdo completo do arquivo", "obrigatorio": True},
                          anexar={"type": "boolean", "description": "true = acrescentar ao fim"}),
                       arquivo_escrever, risco="escrita_sandbox"),
        FerramentaSpec("gerar_codigo", "Gera com o modelo de código o conteúdo de um arquivo (página html, estilo css, script js) e salva no projeto do site.",
                       _p(projeto=dict(proj), caminho=dict(cam),
                          descricao={"type": "string", "description": "O que o arquivo deve ter/fazer", "obrigatorio": True}),
                       gerar_codigo, risco="escrita_sandbox"),
        FerramentaSpec("abrir_no_vscode", "Abre a pasta de um projeto de site no editor VS Code.",
                       _p(projeto=dict(proj)), abrir_no_vscode, risco="executa"),
        FerramentaSpec("servidor_local", "Inicia um servidor local para ver o site no navegador (localhost).",
                       _p(projeto=dict(proj), porta={"type": "integer", "description": "Porta (opcional, 1024-65535)"}),
                       servidor_local, requer_confirmacao_padrao=True, risco="executa"),
        FerramentaSpec("servidor_parar", "Encerra o servidor local de um projeto de site.",
                       _p(projeto=dict(proj)), servidor_parar, risco="executa"),
    ]
