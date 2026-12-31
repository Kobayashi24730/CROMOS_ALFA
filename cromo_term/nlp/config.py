from pathlib import Path
import os
import sys
import dotenv
from rich.console import Console

BASE_DIR = Path(__file__).resolve().parents[2]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

dotenv.load_dotenv()

console = Console()

OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").strip()
MODELO_OLLAMA: str = os.getenv("MODELO_OLLAMA", "llama3.2:3b").strip()
OLLAMA_KEEP_ALIVE: str = os.getenv("OLLAMA_KEEP_ALIVE", "10m").strip()
OLLAMA_NUM_CTX: int = int(os.getenv("OLLAMA_NUM_CTX", "4096"))
OLLAMA_TIMEOUT: float = float(os.getenv("OLLAMA_TIMEOUT", "60.0"))

DATA_DIR = BASE_DIR / "data"
CAMINHO_HISTORICO_JSON = BASE_DIR / "historico.json"
CAMINHO_MEMORIA_JSON = DATA_DIR / "memoria.json"

COOLDOWN_RUNTIME_SEG = float(os.getenv("COOLDOWN_RUNTIME_SEG", "60"))
LIMITE_HISTORICO = 16
MAX_ACOES_PROMPT = int(os.getenv("MAX_ACOES_PROMPT", "80"))

KW_TAMANHO_MINIMO = 3
SCORE_DICA_MINIMO = 0.55
SCORE_SEM_TAG_MINIMO = 0.85

STOPWORDS_PT = {
    "a", "o", "os", "as", "um", "uma", "de", "do", "da", "dos", "das",
    "em", "no", "na", "nos", "nas", "para", "por", "com", "e", "ou",
    "que", "me", "meu", "minha", "abrir", "abre", "rodar", "executar",
}