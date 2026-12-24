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

DATA_DIR = BASE_DIR / "data"
CAMINHO_HISTORICO_JSON = BASE_DIR / "historico.json"
CAMINHO_MEMORIA_JSON = DATA_DIR / "memoria.json"

MODELO_OLLAMA = os.getenv("MODELO_OLLAMA", "llama3")
COOLDOWN_RUNTIME_SEG = float(os.getenv("COOLDOWN_RUNTIME_SEG", "60"))
LIMITE_HISTORICO = 16
MAX_ACOES_PROMPT = int(os.getenv("MAX_ACOES_PROMPT", "80"))

KW_TAMANHO_MINIMO = 3
SCORE_DICA_MINIMO = 0.55
SCORE_SEM_TAG_MINIMO = 0.90

STOPWORDS_PT = {
    "a", "o", "os", "as", "um", "uma", "de", "do", "da", "dos", "das",
    "em", "no", "na", "nos", "nas", "para", "por", "com", "e", "ou",
    "que", "me", "meu", "minha", "abrir", "abre", "rodar", "executar",
}
