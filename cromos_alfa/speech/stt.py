import array
import os
import wave
import pyaudio
import whisper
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
    "int8": pyaudio.paInt8,
    "float32": pyaudio.paFloat32, 
}

def gravar_audio():
    p = pyaudio.PyAudio()
    pa_format = _AUDIO_FORMATS.get(FORMAT, pyaudio.paInt16)
    sample_width = p.get_sample_Size(pa_format)
    stream = p.open(format=pa_format, channels=CHANNELS, rate=RATE, input=True, frames_per_buffer=CHUNK)
    print(f"🎙️ CROMOS está ouvindo... (Pode falar!)")
    frames = []
    num_silence_chunks = int(RATE / CHUNK * SILENCE_LIMIT)
    max_wait_chunks = int(RATE / CHUNK * MAX_WAIT_FOR_SPEECH)
    silence_counter = 0
    wait_counter = 0
    teve_fala = 0
    ouvindo_voz = False

    try:
        while True:
            data = stream.read(CHUNK, exception_on_overflow=False)
            frames.append(data)
            as_ints = array.array('h', data)
            volume = max((abs(x) for x in as_ints), default=0)
            if volume > THRESHOLD:
                if not ouvindo_voz:
                    print("🎙️ CROMOS está ouvindo...")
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
                print("⏱️ Nenhum áudio detectado no tempo limite.")
                break
    finally:
        stream.stop_stream()
        stream.close()
        p.terminate()

    if not teve_fala or not frames:
        return
    print("🛑 CROMOS processando sua fala...")
    with wave.open(AUDIO_FILE, "wb") as wf:   
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(sample_width)
        wf.setframerate(RATE)
        wf.writeframes(b"".join(frames))

def transcrever_audio():
    if not os.path.exists(AUDIO_FILE):
        return ""

    try:
        model = whisper.load_model("base")
        result = model.transcribe(AUDIO_FILE, language="pt")
        return result['text'].strip()
    finally:
        if os.path.exists(AUDIO_FILE):
            os.remove(AUDIO_FILE)
