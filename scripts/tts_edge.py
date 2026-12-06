"""Synthesize natural Indonesian WAV using edge-tts and master to 48kHz PCM WAV."""
import asyncio
import os
import subprocess
import sys
import wave
import edge_tts

voice_id, text, out_wav = sys.argv[1], sys.argv[2], sys.argv[3]
rate = sys.argv[4] if len(sys.argv) > 4 else "+0%"
pitch = sys.argv[5] if len(sys.argv) > 5 else "+0Hz"
ffmpeg_bin = os.environ.get("FFMPEG_PATH", "ffmpeg")
tmp_mp3 = out_wav + ".tmp.mp3"

VOCAL_CHAIN = (
    "silenceremove=start_periods=1:start_silence=0.06:start_threshold=-48dB,"
    "areverse,silenceremove=start_periods=1:start_silence=0.10:start_threshold=-48dB,areverse,"
    "highpass=f=75,"
    "equalizer=f=180:t=q:w=1.2:g=2.0,"
    "equalizer=f=3200:t=q:w=1.4:g=2.2,"
    "equalizer=f=7500:t=q:w=1.8:g=-1.2,"
    "acompressor=threshold=-20dB:ratio=2.8:attack=8:release=120:makeup=2,"
    "alimiter=limit=0.95"
)


async def synthesize():
    comm = edge_tts.Communicate(text, voice_id, rate=rate, pitch=pitch)
    await comm.save(tmp_mp3)


asyncio.run(synthesize())

try:
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            tmp_mp3,
            "-af",
            VOCAL_CHAIN,
            "-ac",
            "1",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            out_wav,
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
finally:
    if os.path.exists(tmp_mp3):
        os.remove(tmp_mp3)

with wave.open(out_wav, "rb") as w:
    dur = round(w.getnframes() / w.getframerate(), 3)
    print(f"OK {voice_id} {w.getframerate()}Hz {dur}s -> {out_wav}")
