import array
import os
import wave
from typing import Optional
import pyaudio
import whisper
from rich.console import Console

from cromos_alfa.config.settings import (
    AUDIO_FILE,
    CHANNELS,
    CHUNK,
    FORMAT,
    RATE,
    SILENCE_LIMIT,
    THRESHOLD,
)

MAX_WAIT_FOR_SPEECH = 10.0
_AUDIO_FORMATS = {
    "int16": pyaudio.paInt16,
}
_WHISPER_MODELS: dict[str, object] = {}
_CONSOLE = Console(highlight=False)

def _get_whisper(modelo: str = "base"):
    nome = (modelo or "base").strip()
    if nome not in _WHISPER_MODELS:
        _WHISPER_MODELS[nome] = whisper.load_model(nome)
    return _WHISPER_MODELS[nome]

def _status_voz(
    mensagem: str,
    *,
    estilo: str = "cyan",
    console: Optional[Console] = None,
) -> None:
    alvo = console or _CONSOLE
    alvo.print(f"[{estilo}]{mensagem}[/{estilo}]")

def gravar_audio(arquivo_saida: str = AUDIO_FILE, console: Optional[Console] = None,) -> bool:
    alvo = console or _CONSOLE
    p = pyaudio.PyAudio()
    pa_format = _AUDIO_FORMATS.get(FORMAT, pyaudio.paInt16)
    sample_width = p.get_sample_size(pa_format)
    stream = p.open(format=pa_format, channels=CHANNELS, rate=RATE, input=True, frames_per_buffer=CHUNK)
    _status_voz("🎙️ CROMOS está ouvindo... (Pode falar!)", estilo="bold cyan", console=alvo)
    frames = []
    num_silence_chunks = int(RATE / CHUNK * SILENCE_LIMIT)
    max_wait_chunks = int(RATE / CHUNK * MAX_WAIT_FOR_SPEECH)
    silence_counter = 0
    wait_counter = 0
    teve_fala = False
    ouvindo_voz = False

    try:
        while True:
            data = stream.read(CHUNK, exception_on_overflow=False)
            frames.append(data)
            as_ints = array.array('h', data)
            volume = max((abs(x) for x in as_ints), default=0)
            if volume > THRESHOLD:
                if not ouvindo_voz:
                    _status_voz("🎙️ Voz detectada, capturando...", estilo="green", console=alvo)
                    ouvindo_voz = True
                teve_fala = True
                wait_counter = 0
                silence_counter = 0
            else:
                if ouvindo_voz:
                    silence_counter += 1
                else:
                    wait_counter += 1

            if ouvindo_voz and silence_counter >= num_silence_chunks:
                break
            if not teve_fala and wait_counter >= max_wait_chunks:
                _status_voz("⏱️ Nenhum áudio detectado no tempo limite.", estilo="yellow", console=alvo)
                break
    finally:
        stream.stop_stream()
        stream.close()
        p.terminate()

    if not teve_fala or not frames:
        return False
    
    _status_voz("🛑 CROMOS processando sua fala...", estilo="dim cyan", console=alvo)
    destino = os.path.dirname(os.path.abspath(arquivo_saida))
    if destino:
        os.makedirs(destino, exist_ok=True)
    with wave.open(arquivo_saida, "wb") as wf:   
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(sample_width)
        wf.setframerate(RATE)
        wf.writeframes(b"".join(frames))
    return True

def transcrever_audio(
    arquivo_entrada: str = AUDIO_FILE,
    modelo: str = "base",
    idioma: str = "pt",
) -> str:
    if not os.path.exists(arquivo_entrada):
        return ""

    try:
        model = _get_whisper(modelo)
        result = model.transcribe(arquivo_entrada, language=idioma)
        return str(result.get('text', "")).strip()
    finally:
        if os.path.exists(arquivo_entrada):
            os.remove(arquivo_entrada)
