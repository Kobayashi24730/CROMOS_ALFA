from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")

#? Remove espações estras ou aspas evitando que "int16" vire '"int16"' ou AUDIO_FILE mantenha espaçõs ou aspas.
def _limpar_valor_env(valor: str | None) -> str:
    if valor is None:
        return ""
    texto = valor.strip()
    if len(texto) >= 2 and texto[0] == texto[-1] and texto[0] in ('"', "'"):
        texto = texto[1:-1].strip()
    return texto

def _get_int(nome: str, padrao: int) -> int:
    texto = _limpar_valor_env(os.getenv(nome))
    if not texto:
        return padrao
    try:
        return int(texto)
    except ValueError:
        return padrao

def _get_float(nome: str, padrao: float) -> float:
    texto = _limpar_valor_env(os.getenv(nome))
    if not texto:
        return padrao
    try:
        return float(texto)
    except ValueError:
        return padrao

CHANNELS: int = _get_int("CHANNELS", 1)
RATE: int = _get_int("RATE", 16000)
CHUNK: int = _get_int("CHUNK", 1024)
AUDIO_FILE: str = str(BASE_DIR / (_limpar_valor_env(os.getenv("AUDIO_FILE")) or "temp_recording.wav"))
THRESHOLD: int = _get_int("THRESHOLD", 1500)
SILENCE_LIMIT: float = _get_float("SILENCE_LIMIT", 1.5)
FORMAT: str = (_limpar_valor_env(os.getenv("FORMAT")) or "int16").lower()
WHISPER_MODEL: str = (_limpar_valor_env(os.getenv("WHISPER_MODEL")) or "base")