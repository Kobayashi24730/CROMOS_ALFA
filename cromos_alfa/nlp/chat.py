from pathlib import Path
from typing import Optional, Any
import json
import os
import re
import dotenv
import ollama
from rich.console import Console
import sys
from pathlib import Path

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

BASE_DIR = Path(__file__).resolve().parents[2]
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


def _extrair_palavras_chave(acao: Any) -> list[str]:
    bruto = getattr(acao, "palavra_chave", None)
    if bruto is None:
        return []
    if isinstance(bruto, (list, tuple, set)):
        return [str(p).strip().lower() for p in bruto if str(p).strip()]
    if isinstance(bruto, str):
        texto = bruto.strip()
        if not texto:
            return []
        if texto.startswith("["):
            try:
                parced = json.loads(texto)
                if isinstance(parced, list):
                    return [str(p).strip().lower() for p in parsed if str(p).strip()]
            except json.JSONDecodeError:
                pass
        return [p.strip().lower() for p in re.split(r"[,;|]", texto) if p.strip()]
    return []

def _selecionar_acoes_para_prompt(
    texto_usuario: str,
    acoes_mapa: dict[str, Any],
    match_acao: Any,
) -> tuple[list[str], list[str]]:
    texto_lower = texto_usuario.lower()
    tokens = set(re.findall(r"\w+", texto_lower))

    gatilho_cpp = ""
    if match_acao is not None:
        gatilho_cpp = getattr(getattr(match_acao, "acao", None), "gatilho", "").strip().upper()

    casadas: list[str] = []
    if gatilho_cpp and gatilho_cpp in acoes_mapa:
        casadas.append(gatilho_cpp)

    for gatilho in sorted(acoes.mapa.keys()):
        if gatilho in casadas:
            continue
        acao = acoes_mapa[gatilho]
        gatilho_lower = gatilho.lower()
        keywords = _extrair_palavras_chave(acao)

        bate_gatilho = gatilho_lower in texto_lower or gatilho_lower in tokens
        bate_kw = any(kw in texto_lower or kw in tokens for kw in keywords)
        if bate_gatilho or bate_kw:
            casadas.append(gatilho)
    restantes[g for g in sorted(acoes_mapa.keys()) if g not in set(casadas)]
    return casadas, restantes

def obter_runtime() -> Optional[CromosRuntime]:
    global _runtime, _sessao_atual
    if _runtime is not None:
        return _runtime
    try:
        _runtime = CromosRuntime(raiz_projeto=BASE_DIR)
        _sessao_atual = _runtime.iniciar_sessao("Sessao CROMOS")
        return _runtime
    except Exception as e:
        console.print(f"[yellow]⚠️ Runtime C++ indisponível, usando fallback local: {e}[/yellow]")
        _runtime = None
        return None

def _obter_sessao_id() -> Optional[str]:
    rt = obter_runtime()
    return _sessao_atual if rt is not None else None

def _obter_ultimo_evento_id() -> Optional[int]:
    return _ultimo_evento_id

def _carregar_historico() -> list[dict[str, str]]:
    if CAMINHO_HISTORICO_JSON.exists():
        try:
            with CAMINHO_HISTORICO_JSON.open("r", encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
                if isinstance(dados, list):
                    return [
                        item for item in dados if isinstance(item, dict) and item.get("role") in ["user", "assistant"] and isinstance(item.get("content"), str)
                    ]
        except (json.JSONDecodeError, OSError):
            pass
    return []

def _salvar_historico(historico: list[dict[str, str]]) -> None:
    try:
        CAMINHO_HISTORICO_JSON.parent.mkdir(parents=True, exist_ok=True)
        with CAMINHO_HISTORICO_JSON.open("w", encoding="utf-8") as arquivo:
            json.dump(historico, arquivo, ensure_ascii=False, indent=2)
    except OSError:
        pass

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
            if isinstance(item, str) and  item.strip():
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
        for acao in rt.acoes.listar_ativas():
            gatilho = getattr(acao, "gatilho", "").strip().upper()
            if gatilho:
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
) -> list[dict[str, str]]:
    #? Inicializa a memoria logo no começõ.
    mensagens: list[dict[str, str]] = []

    #? try evita a falha na memoria evitando NameError.
    try:
        prompt_texto = system_prompt(memorias)
        if prompt_texto:
            mensagens.append({"role": "system", "content": prompt_texto})
    except Exception as e:
        #? Fallback seguro, se chegar aqui segue sem memoria ou system.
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
            f"Todas as ações cadastradas ({len(acoes_mapa)}): {', '.join(casadas + restantes)}."
        )

        mensagens.append({
            "role": "system",
            "content": (
                " ".join(partes_acoes)
                + dica_match
                + " Se for executar uma ação válida, inclua [AÇÃO: NOME_EXATO]."
            ),
        })

    mensagens.extend(historico[-LIMITE_HISTORICO:])
    mensagens.append({'role': 'user', 'content': texto_usuario})
    return mensagens

def chat_process(texto_usuario: str) -> str:
    global historico, _ultimo_match_acao, _ultimo_evento_id

    texto_limpo = texto_usuario.strip()
    if not texto_limpo:
        return ""

    rt = obter_runtime()
    sessao_id = _obter_sessao_id()
    memorias: list[str] = []
    match_acao = None
    acoes_mapa = _mapa_acoes_db(rt)

    if rt is not None and sessao_id:
        try:
            ctx = rt.processar_entrada(sessao_id=sessao_id, entrada_usuario=texto_limpo)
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
    mensagens_envio = _montar_mensagens(texto_limpo, memorias, acoes_mapa, match_acao)

    try:
        response = ollama.chat(model=MODELO_OLLAMA, messages=mensagens_envio)
        resposta_ia = response['message']['content'].strip()
        historico.append({'role': 'user', 'content': texto_limpo})
        historico.append({'role': 'assistant', 'content': resposta_ia})
        _salvar_historico(historico)


        acao_disparada = (
            match_acao.acao.gatilho
            if match_acao is not None and getattr(match_acao, "permitida_para_role", False)
            else "Nenhuma"
        )
        if rt is not None and sessao_id:
            try:
                _ultimo_evento_id = rt.finalizar_resposta(
                    sessao_id=sessao_id,
                    entrada_usuario=texto_limpo,
                    resposta_ia=resposta_ia,
                    acao_disparada=acao_disparada,
                    sucesso=True,
                )
            except Exception as e:
                console.print(f"[yellow]⚠️ Falha ao finalizar resposta no banco: {e}[/yellow]")

        return resposta_ia
    except Exception as e:
        msg_erro = f"Erro ao connectar {e}"
        if rt is not None and sessao_id:
            try:
                _ultimo_evento_id =  rt.finalizar_resposta(
                    sessao_id=sessao_id,
                    entrada_usuario=texto_limpo,
                    resposta_ia=msg_erro,
                    acao_disparada=match_acao.acao.gatilho if match_acao else "nenhuma",
                    sucesso=False,
                )
            except Exception as e:
                pass
        return msg_erro


def chat_process_sys_acao(texto: str) -> None:
    #? Regrex antes de tudo extrai o nome correto.
    match = re.search(r"\[A[CÇ][AÃ]O:\s*(.+?)\]", texto, re.IGNORECASE)
    nome: Optional[str] = match.group(1).strip().upper() if match else None

    rt = obter_runtime()
    acoes_mapa = _mapa_acoes_db(rt)

    if nome is None and _ultimo_match_acao is not None:
        if getattr(_ultimo_match_acao, "permitida_para_role", False) and getattr(_ultimo_match_acao, "score", 0.0) >= 0.9:
            nome = _ultimo_match_acao.acao.gatilho.strip().upper()
        else:
            return
    elif nome is None:
        return

    acao_db = acoes_mapa.get(nome)
    if acao_db is not None:
        if _ultimo_match_acao is not None and getattr(_ultimo_match_acao.acao, "gatilho", "").upper() == nome:
            if not getattr(_ultimo_match_acao, "permitida_para_role", False):
                console.print(f"[yellow]🔒 Ação '{nome}' bloqueada para a role atual.[/yellow]")
                console.print("-" * 30)
                return

        tipo = getattr(acao_db, "tipo_acao", "")
        alvo = getattr(acao_db, "alvo", "") or getattr(acao_db, "comando", "")
        console.print(f"[bold #4cc2ff]🗄️ Ação do banco:[/bold #4cc2ff] {nome} ({tipo}) -> {alvo}")
        if alvo:
            os.system(alvo)
        return
    
    # Fallback de transição apenas para gatilhos ainda não migrados para a tabela `acoes`
    comando = acoes_disponiveis.get(nome)

    if not comando:
        console.print(f"[yellow]⚠️ Ação '{nome}' reconhecida pela CROMOS mas não mapeada.[/yellow]")
        console.print("-" * 30)
        return        

    console.print(f"[bold #4cc2ff]🪟 Executando:[/bold #4cc2ff] {nome} -> {comando}")
    os.system(comando)