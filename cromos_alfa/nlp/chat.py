from pathlib import Path
from typing import Optional, Any
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.parse
import webbrowser
import dotenv
import ollama
from rich.console import Console
import time

BASE_DIR = Path(__file__).resolve().parents[2]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from cromos_alfa.nlp.prompt import system_prompt
from native.memory.memory_acoes import acoes_disponiveis
from modules.cromos_bridge import CromosRuntime

dotenv.load_dotenv()
console = Console()

_runtime: Optional[CromosRuntime] = None
_sessao_atual: Optional[str] = None
_ultimo_match_acao: Any = None
_ultimo_evento_id: Optional[int] = None
_ultima_entrada_usuario: str = ""
_runtime_falhou_em: Optional[float] = None
_tentativa_runtime_feita: bool = False
_KW_TAMANHO_MINIMO = 3
_SCORE_DICA_MINIMO = 0.55
_SCORE_SEM_TAG_MINIMO = 0.90

COOLDOWN_RUNTIME_SEG = float(os.getenv("COOLDOWN_RUNTIME_SEG", "60"))
DATA_DIR = BASE_DIR / "data"
CAMINHO_HISTORICO_JSON = BASE_DIR / "historico.json"
CAMINHO_MEMORIA_JSON = DATA_DIR / "memoria.json"
MODELO_OLLAMA = os.getenv("MODELO_OLLAMA", "llama3")
LIMITE_HISTORICO = 16
MAX_ACOES_PROMPT = int(os.getenv("MAX_ACOES_PROMPT", "80"))
_STOPWORDS_PT = {
    "a", "o", "os", "as", "um", "uma", "de", "do", "da", "dos", "das",
    "em", "no", "na", "nos", "nas", "para", "por", "com", "e", "ou",
    "que", "me", "meu", "minha", "abrir", "abre", "rodar", "executar",
}


def _tokenizar_texto(texto: str) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9_à-ú-]+", (texto or "").lower())
        if len(t) >= _KW_TAMANHO_MINIMO and t not in _STOPWORDS_PT
    }

def _extrair_palavras_chave(acao: Any) -> list[str]:
    bruto = getattr(acao, "palavras_chave", None)
    if bruto is None:
        bruto = getattr(acao, "palavra_chave", None)
    if bruto is None:
        return []

    itens: list[str] = []
    if isinstance(bruto, (list, tuple, set)):
        itens = [str(p).strip().lower() for p in bruto if str(p).strip()]
    if isinstance(bruto, str):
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

    #? Remove termos curtos (1-2 letras) e duplicatas preservando ordem
    filtradas: list[str] = []
    vistas: set[str] = set()
    for wk in itens:
        kw_norm = re.sub(r"\s+", " ", kw).strip()
        if len(kw_norm) < _KW_TAMANHO_MINIMO or wk_norm in _STOPWORDS_PT:
            continue
        if kw_norm not in vistas:
            vistas.add(kw_norm)
            filtradas.append(kw_norm)
    return filtradas

def _kw_bate_entrada(kw: str, texto_lower: str, tokens: set[str]) -> bool:
    if " " in kw:
        return bool(re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", texto_lower))
    return kw in tokens

def _selecionar_acoes_para_prompt(
    texto_usuario: str,
    acoes_mapa: dict[str, Any],
    match_acao: Any,
) -> tuple[list[str], list[str]]:
    texto_lower = (texto_usuario or "").lower()
    tokens = _tokenizar_texto(texto_lower)

    gatilho_cpp = ""
    score_cpp = 0.0
    permitida_cpp = False
    if match_acao is not None:
        gatilho_cpp = getattr(getattr(match_acao, "acao", None), "gatilho", "").strip().upper()
        score_cpp = float(getattr(match_acao, "score", 0.0) or 0.0)
        permitida_cpp = bool(getattr(match_acao, "permitida_para_role", False))

    casadas: list[str] = []
    if gatilho_cpp and gatilho_cpp in acoes_mapa and permitida_cpp and score_cpp >= _SCORE_DICA_MINIMO:
        casadas.append(gatilho_cpp)

    for gatilho in acoes_mapa.items():
        if gatilho in casadas:
            continue
        acao = acoes_mapa[gatilho]
        gatilho_lower = gatilho.lower().replace("_", " ")
        keywords = _extrair_palavras_chave(acao)

        bate_gatilho = len(gatilho_lower) >= _KW_TAMANHO_MINIMO and _kw_bate_entrada(
            gatilho_lower, texto_lower, tokens
        )
        bate_kw = any(_kw_bate_entrada(kw, texto_lower, tokens) for kw in keywords)
        if bate_gatilho or bate_kw:
            casadas.append(gatilho)

    usadas = set(casadas)
    restantes_todas = [g for g in acoes_mapa.keys() if g not in usadas]
    orcamento = max(0, MAX_ACOES_PROMPT - len(casadas))
    return casadas, restantes_todas[:orcamento]

def resetar_runtime(limpar_cooldown: bool = True) -> None:
    global _runtime, _sessao_atual, _runtime_falhou_em, _tentativa_runtime_feita
    _runtime = None
    _sessao_atual = None
    _tentativa_runtime_feita = False
    if limpar_cooldown:
        _runtime_falhou_em = None

def obter_runtime(forcar_tentativa: bool = False) -> Optional[CromosRuntime]: 
    global _runtime, _sessao_atual, _runtime_falhou_em, _tentativa_runtime_feita 

    if _runtime is not None:
        return _runtime

    agora = time.monotonic()
    if not forcar_tentativa and _tentativa_runtime_feita and _runtime_falhou_em is not None:
        if (agora - _runtime_falhou_em) < COOLDOWN_RUNTIME_SEG:
            return None

    _tentativa_runtime_feita = True

    try:
        _runtime = CromosRuntime(raiz_projeto=BASE_DIR)
        _sessao_atual = _runtime.iniciar_sessao("Sessao CROMOS")
        _runtime_falhou_em = None
        return _runtime
    except Exception as e:
        _runtime_falhou_em = agora
        console.print(
            f"[yellow]⚠️ Runtime C++ indisponível, usando fallback local "
            f"(nova tentativa em {int(COOLDOWN_RUNTIME_SEG)}s): {e}[/yellow]"
        )
        _runtime = None
        return None


def _obter_sessao_id(rt: Optional[Any] = None) -> str:
    runtime = rt if rt is not None else obter_runtime()
    return _sessao_atual if runtime is not None else None


def _obter_ultimo_evento_id() -> Optional[int]:
    return _ultimo_evento_id


def _carregar_historico() -> list[dict[str, str]]:
    if CAMINHO_HISTORICO_JSON.exists():
        try:
            with CAMINHO_HISTORICO_JSON.open("r", encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
                if isinstance(dados, list):
                    return [
                        item for item in dados
                        if isinstance(item, dict)
                        and item.get("role") in ["user", "assistant"]
                        and isinstance(item.get("content"), str)
                    ]
        except (json.JSONDecodeError, OSError):
            pass
    return []


def _salvar_historico(historico_atual: list[dict[str, str]]) -> None:
    try:
        CAMINHO_HISTORICO_JSON.parent.mkdir(parents=True, exist_ok=True)
        with CAMINHO_HISTORICO_JSON.open("w", encoding="utf-8") as arquivo:
            json.dump(historico_atual, arquivo, ensure_ascii=False, indent=2)
    except OSError:
        pass

def _normalizar_mensagens_db(rows: Any, limite:int = 20) -> list[dict[str, str]]:
    if not rows:
        return []

    normalizadas: list[dict[str, str]] = []
    for item in rows:
        if isinstance(item, dict):
            role = item.get("role") or item.get("papel") or "user"
            content = item.get("content") or item.get("conteudo") or item.get("texto") or ""
        else:
            role = getattr(item, "role", None) or getattr(item, "papel", "user")
            content = (
                getattr(item, "content", None)
                or getattr(item, "conteudo", None)
                or getattr(item, "texto", "")
            )

        if content:
            normalizadas.append({"role": str(role), "content": str(content)})
    return normalizadas[-limite:] if limite > 0 else normalizadas

def _carregar_historico_json_fallback(caminho_json: Path , limite: int = 20) -> list[dict[str, str]]:
    if not caminho_json.exists():
        return []

    try:
        dados = json.loads(caminho_json.read_text(encoding="utf-8"))
    except Exception:
        return []

    if isinstance(dados, dict):
        dados = dados.get("mensagens", [])
    if not isinstance(dados, list):
        return []
    
    return _normalizar_mensagens_db(dados, limite=limite)


def obter_historico_ollama(
    sessao_id: str,
    runtime: Optional[Any] = None,
    caminho_json_fallback: Optional[Path] = None,
    limite: int = 20,
) -> list[dict[str, str]]:
    rt = runtime if runtime is not None else obter_runtime()

    if rt is not None and getattr(rt, "mensagens", None) is not None and sessao_id:
        try:
            rows = rt.mensagens.listar(sessao_id)
            historico_db = _normalizar_mensagens_db(rows, limite=limite)
            if historico_db:
                return historico_db
        except Exception:
            pass

    if caminho_json_fallback is not None:
        return _carregar_historico_json_fallback(caminho_json_fallback, limite=limite)

    return []

def _buscar_memorias_json_fallback() -> list[str]:
    if not CAMINHO_MEMORIA_JSON.exists():
        return []
    try:
        raw = json.loads(CAMINHO_MEMORIA_JSON.read_text(encoding="utf-8"))
        itens = raw.get("memorias", []) if isinstance(raw, dict) else raw
        if not isinstance(itens, list):
            return []
        fatos: list[str] = []
        for item in itens:
            if isinstance(item, str) and item.strip():
                fatos.append(item.strip())
            elif isinstance(item, dict):
                for chave in ("conteudo", "fato", "memoria", "texto", "valor"):
                    val = item.get(chave)
                    if isinstance(val, str) and val.strip():
                        fatos.append(val.strip())
                        break
        return fatos
    except (OSError, json.JSONDecodeError):
        return []


def _mapa_acoes_db(rt: Optional[CromosRuntime]) -> dict[str, Any]:
    mapa: dict[str, Any] = {}
    if rt is None:
        return mapa
    try:
        listar = getattr(rt.acoes, "listar_ativas", None)
        if not callable(listar):
            return mapa
        for acao in listar():
            gatilho = getattr(acao, "gatilho", "").strip().upper()
            if gatilho and gatilho not in mapa:
                mapa[gatilho] = acao
    except Exception as e:
        console.print(f"[yellow]⚠️ Falha ao listar ações no banco: {e}[/yellow]")
    return mapa


def _buscar_memorias_ativas(rt: Optional[CromosRuntime]) -> list[str]:
    if rt is not None:
        try:
            memorias_db = [
                m.conteudo.strip()
                for m in rt.memorias.listar_ativas()
                if getattr(m, "conteudo", "").strip()
            ]
            if memorias_db:
                return memorias_db[:15]
        except Exception as e:
            console.print(f"[yellow]⚠️ Falha ao ler memórias do banco, usando fallback JSON: {e}[/yellow]")
    return _buscar_memorias_json_fallback()


historico: list[dict[str, str]] = _carregar_historico()


def _montar_mensagens(
    texto_usuario: str,
    memorias: list[str],
    acoes_mapa: dict[str, Any],
    match_acao: Any,
    rt: Optional[CromosRuntime] = None,
    sessao_id: Optional[str] = None,
    ja_salvou_user_no_db: bool = False,
) -> list[dict[str, str]]:
    mensagens: list[dict[str, str]] = []
    try:
        acoes_fonte = acoes_mapa if acoes_mapa else ([] if rt is not None else None)
        prompt_texto = system_prompt(memorias, acoes=acoes_fonte)
        if prompt_texto:
            mensagens.append({"role": "system", "content": prompt_texto})
    except Exception as e:
        console.print(f"[yellow]⚠️ Falha ao gerar system_prompt: {e}[/yellow]")

    if acoes_mapa:
        casadas, restantes = _selecionar_acoes_para_prompt(texto_usuario, acoes_mapa, match_acao)
        dica_match = ""
        if match_acao is not None:
            gat = getattr(getattr(match_acao, "acao", None), "gatilho", "")
            score = getattr(match_acao, "score", 0.0)
            permitida = getattr(match_acao, "permitida_para_role", False)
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
            "content": " ".join(partes_acoes) + dica_match + " Se for executar uma ação válida, inclua [AÇÃO: NOME_EXATO].",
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
            mensagens.append({ "role": "user", "content": texto_usuario })
    else:        
        mensagens.extend(historico[-LIMITE_HISTORICO:])
        mensagens.append({"role": "user", "content": texto_usuario})
    return mensagens


def _alvo_eh_url_de_busca(alvo: str) -> bool:
    alvo_limpo = (alvo or "").strip()
    if not alvo_limpo:
        return False
    if any(tok in alvo_limpo for tok in ("{query}", "{termo}", "{q}", "{search}", "%s")):
        return True
    parsed = urllib.parse.urlparse(alvo_limpo)
    qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    return any(k in qs for k in("q", "query", "search_query", "s"))

def _deve_resolver_busca(gatilho:str, alvo: str) -> bool:
    gatilho_norm = (gatilho or "").strip().upper()
    if gatilho_norm.startswith("PESQUISAR"):
        return True
    return _alvo_eh_url_de_busca(alvo)

def _extrair_termo_busca(texto_ia: str, entrada_usuario: str) -> str:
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


def _resolver_url_busca(alvo: str, termo: str, gatilho: str = "") -> str:
    alvo_limpo = (alvo or "").strip()
    if not _deve_resolver_busca(gatilho, alvo_limpo):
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


def _executar_acao_tipada(tipo_acao: str, alvo: str, texto_ia: str, entrada_usuario: str, gatilho: str = "", ja_confirmado: bool = False) -> None:
    tipo = (tipo_acao or "").strip().lower()
    alvo_limpo = (alvo or "").strip()
    if not alvo_limpo:
        console.print("[yellow]⚠️ Ação sem alvo configurado.[/yellow]")
        return

    if tipo == "abrir_url":
        url = alvo_limpo
        if _deve_resolver_busca(gatilho, alvo_limpo):
            termo = _extrair_termo_busca(texto_ia, entrada_usuario)
            url = _resolver_url_busca(alvo_limpo, termo, gatilho=gatilho)
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"
        console.print(f"[bold #4cc2ff]🌐 Abrindo URL:[/bold #4cc2ff] {url}")
        webbrowser.open(url)
        return

    if tipo == "exec_app":
        console.print(f"[bold #4cc2ff]🪟 Abrindo app:[/bold #4cc2ff] {alvo_limpo}")
        try:
            if os.path.exists(alvo_limpo) and " " not in alvo_limpo:
                os.startfile(alvo_limpo)
            else:
                subprocess.Popen(shlex.split(alvo_limpo, posix=False), shell=False)
        except OSError:
            subprocess.Popen(alvo_limpo, shell=True)
        return

    if tipo == "comando_sistema":
        if re.search(r"\b(shutdown|restart|del|rmdir|format)\b", alvo_limpo, re.IGNORECASE):
            resp = input(f"Confirmar comando '{alvo_limpo}' [s/N]? ").strip().lower()
            if resp not in ("s", "sim"):
                console.print("[yellow]Cancelado.[/yellow]")
                return
        console.print(f"[bold #4cc2ff]⚙️ Comando:[/bold #4cc2ff] {alvo_limpo}")

        alvo_sem_start = re.sub(r"^start\s+(?:/[a-z]+\s+)*", "", alvo_limpo, flags=re.IGNORECASE).strip()

        #? URIs de configuração do Windows (ex.: ms-settings:display) não passam por Popen direto
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", alvo_sem_start):
            try:
                os.startfile(alvo_sem_start)
                return
            except OSError as e:
                console.print(f"[yellow]⚠️ Falha no startfile ('{alvo_sem_start}'), tentando shell: {e}[/yellow]")

        try:
            args = shlex.split(alvo_sem_start, posix=False)
            if not args:
                return 

            #? Arquivos .msc / .cpl / .lnk abrem melhor via startfile ou cmd
            if args[0].lower().endswith((".msc", ".cpl", ".lnk")):
                os.startfile(args[0])
                return
            
            subprocess.Popen(args, shell=False)
            return
        except OSError as e:
            console.print(f"[yellow]⚠️ Popen falhou, tentando fallback shell: {e}[/yellow]")

        try:
            subprocess.Popen(alvo_limpo, shell=True)
        except OSError as e:
            console.print(f"[red]❌ Falha ao executar comando '{alvo_limpo}': {e}[/red]")
        return


def chat_process(texto_usuario: str) -> str:
    global historico, _ultimo_match_acao, _ultimo_evento_id, _ultima_entrada_usuario

    texto_limpo = texto_usuario.strip()
    if not texto_limpo:
        return ""

    _ultima_entrada_usuario = texto_limpo
    rt = obter_runtime()
    sessao_id = _obter_sessao_id()
    memorias: list[str] = []
    match_acao = None
    acoes_mapa = _mapa_acoes_db(rt)
    ja_salvou_user_no_db = False

    if rt is not None and sessao_id:
        try:
            ctx = rt.processar_entrada(sessao_id=sessao_id, entrada_usuario=texto_limpo)
            ja_salvou_user_no_db = True
            memorias = [
                m.conteudo.strip()
                for m in ctx.get("memorias", [])
                if getattr(m, "conteudo", "").strip()
            ][:15]
            if not memorias:
                memorias = _buscar_memorias_json_fallback()
            match_acao = ctx.get("match_acao")
        except Exception as e:
            console.print(f"[yellow]⚠️ Falha em processar_entrada, usando fallback: {e}[/yellow]")
            memorias = _buscar_memorias_ativas(None)
    else:
        memorias = _buscar_memorias_ativas(None)

    _ultimo_match_acao = match_acao
    mensagens_envio = _montar_mensagens(
        texto_limpo,
        memorias,
        acoes_mapa,
        match_acao,
        rt=rt,
        sessao_id=sessao_id,
        ja_salvou_user_no_db=ja_salvou_user_no_db,
    )

    try:
        response = ollama.chat(model=MODELO_OLLAMA, messages=mensagens_envio)
        resposta_ia = response["message"]["content"].strip()
        historico.append({"role": "user", "content": texto_limpo})
        historico.append({"role": "assistant", "content": resposta_ia})

        acao_disparada = (
            match_acao.acao.gatilho
            if match_acao is not None and getattr(match_acao, "permitida_para_role", False)
            else "Nenhuma"
        )

        salvou_no_banco = False
        if rt is not None and sessao_id:
            try:
                _ultimo_evento_id = rt.finalizar_resposta(
                    sessao_id=sessao_id,
                    entrada_usuario=texto_limpo,
                    resposta_ia=resposta_ia,
                    acao_disparada=acao_disparada,
                    sucesso=True,
                )
                salvou_no_banco = True
            except Exception as e:
                console.print(f"[yellow]⚠️ Falha ao finalizar resposta no banco: {e}[/yellow]")

        if not salvou_no_banco:
            _salvar_historico(historico)

        return resposta_ia
    
    except Exception as e:
        msg_erro = f"Erro ao connectar {e}"
        if rt is not None and sessao_id:
            try:
                _ultimo_evento_id = rt.finalizar_resposta(
                    sessao_id=sessao_id,
                    entrada_usuario=texto_limpo,
                    resposta_ia=msg_erro,
                    acao_disparada=match_acao.acao.gatilho if match_acao else "nenhuma",
                    sucesso=False,
                )
            except Exception:
                pass
        return msg_erro


def _confirmar_execucao_acao(
    nome: str,
    alvo: str,
    motivo: str
) -> bool:
    console.print(f"[yellow]⚠️ Confirmação necessária para '{nome}' ({motivo}): {alvo}[/yellow]")
    try:
        resp = input(f"Confirmar execução de '{nome}' [s/N]? ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        console.print("[yellow]Cancelado.[/yellow]")
        return False

    if resp not in ("s", "sim"):
        console.print("[yellow]Cancelado.[/yellow]")
        return False
    return True


def chat_process_sys_acao(texto: str, entrada_usuario: Optional[str] = None) -> None:
    match = re.search(r"\[A[CÇ][AÃ]O:\s*(.+?)\]", texto, re.IGNORECASE)
    nome: Optional[str] = match.group(1).strip().upper() if match else None
    veio_sem_tag = nome is None
    match_sem_tag: Any = None
    rt = obter_runtime()
    entrada = (entrada_usuario or _ultima_entrada_usuario).strip()

    # Se o modelo não emitiu tag, consulta o resolver do C++ diretamente
    if nome is None and rt is not None and entrada:
        resolver = getattr(rt.acoes, "resolver_acao", None)
        if callable(resolver):
            try:
                m_cpp = resolver(entrada)
                if m_cpp is not None and getattr(m_cpp, "permitida_para_role", False) and getattr(m_cpp, "score", 0.0) >= 0.9:
                    nome = m_cpp.acao.gatilho.strip().upper()
                    match_sem_tag = m_cpp
            except Exception:
                pass

    if nome is None and _ultimo_match_acao is not None:
        if getattr(_ultimo_match_acao, "permitida_para_role", False) and getattr(_ultimo_match_acao, "score", 0.0) >= 0.9:
            nome = _ultimo_match_acao.acao.gatilho.strip().upper()
            match_sem_tag = _ultimo_match_acao
        else:
            return
    elif nome is None:
        return

    acoes_mapa = _mapa_acoes_db(rt)
    acao_db = acoes_mapa.get(nome)
    if acao_db is not None:
        if _ultimo_match_acao is not None and getattr(_ultimo_match_acao.acao, "gatilho", "").upper() == nome:
            if not getattr(_ultimo_match_acao, "permitida_para_role", False):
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
            if score_sem_tag is not None:
                motivos.append(f"disparo sem tag, score={score_sem_tag:.2f}")
            else:
                motivos.append("disparo sem tag")
        
        if motivos and not _confirmar_execucao_acao(nome, alvo, ", ".join(motivos)):
            console.print("-" * 30)
            return
        _executar_acao_tipada(tipo, alvo, texto, entrada, gatilho=nome, ja_confirmado=bool(motivos))
        return

    comando = acoes_disponiveis.get(nome)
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

    if motivos_legado and not _confirmar_execucao_acao(nome, comando, ", ".join(motivos_legado)):
        console.print("-" * 30)
        return

    console.print(f"[bold #4cc2ff]🪟 Executando:[/bold #4cc2ff] {nome} -> {comando}")
    tipo_legado = "abrir_url" if comando.startswith(("http://", "https://")) else "comando_sistema"
    _executar_acao_tipada(tipo_legado, comando, texto, entrada, gatilho=nome, ja_confirmado=bool(motivos_legado))
