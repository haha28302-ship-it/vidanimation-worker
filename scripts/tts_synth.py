"""Synthesize Indonesian WAV from text using Piper TTS."""
import sys, wave
from piper import PiperVoice

model_path, text, out_wav = sys.argv[1], sys.argv[2], sys.argv[3]
voice = PiperVoice.load(model_path)
with wave.open(out_wav, "wb") as w:
    voice.synthesize_wav(text, w)
with wave.open(out_wav, "rb") as w:
    dur = round(w.getnframes() / w.getframerate(), 3)
    print(f"OK {w.getframerate()}Hz {dur}s -> {out_wav}")
