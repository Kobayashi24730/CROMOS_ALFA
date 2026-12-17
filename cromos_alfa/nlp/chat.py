from pathlib import Path
from typing import Optional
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

_runtime = Optional[CromosRuntime] = Nones
_sessao_atual = Optional[str] = None

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
CAMINHO_HISTORICO_JSON = BASE_DIR / "historico.json"
CAMINHO_MEMORIA_JSON = DATA_DIR / "memoria.json"
MODELO_OLLAMA = os.getenv("MODELO_OLLAMA", "llama3")
LIMITE_HISTORICO = 16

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
        except Exception:
            pass
        

    return _buscar_memorias_json_fallback()

historico: list[dict[str, str]] = _carregar_historico()


def _montar_mensagens(texto_usuario: str) -> list[dict[str, str]]:
    #? Inicializa a memoria logo no começõ.
    mensagens: list[dict[str, str]] = []
    memorias: list[str] = []

    #? try evita a falha na memoria evitando NameError.
    try:
        memorias = _buscar_memorias_ativas()
        prompt_texto = system_prompt(memorias)
        if prompt_texto:
            mensagens.append({"role": "system", "content": prompt_texto})
    except Exception:
        #? Fallback seguro, se chegar aqui segue sem memoria ou system.
        pass

    mensagens.extend(historico[-LIMITE_HISTORICO:])
    mensagens.append({'role': 'user', 'content': texto_usuario})
    return mensagens



def chat_process(texto_usuario: str) -> str:
    global historico

    texto_limpo = texto_usuario.strip()
    if not texto_limpo:
        return ""
    mensagens_envio = _montar_mensagens(texto_limpo)

    try:
        response = ollama.chat(model="llama3", messages=mensagens_envio)
        resposta_ia = response['message']['content'].strip()
        historico.append({'role': 'user', 'content': texto_limpo})
        historico.append({'role': 'assistant', 'content': resposta_ia})
        _salvar_historico(historico)
        return resposta_ia
    except Exception as e:
        return f"Erro ao connectar {e}"


def chat_process_sys_acao(texto: str) -> None:
    #? Regrex antes de tudo extrai o nome correto.
        match = re.search(r"\[A[CÇ][AÃ]O:\s*(.+?)\]", texto, re.IGNORECASE)
        if not match:
            return
    
        nome = match.group(1).strip().upper()
        console.print(f"[bold #4cc2ff]⚙️ Gatilho detectado:[/bold #4cc2ff] {texto}")
        comando = acoes_disponiveis.get(nome)
    
        if not comando:
            console.print(f"[yellow]⚠️ Ação '{nome}' reconhecida pela CROMOS mas não mapeada.[/yellow]")
            console.print("-" * 30)
            return        
    
        console.print(f"[bold #4cc2ff]🪟 Executando:[/bold #4cc2ff] {nome} -> {comando}")
        os.system(comando)