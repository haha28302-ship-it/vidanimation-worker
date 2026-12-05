"""Synthesize natural Indonesian WAV using edge-tts (e.g., id-ID-GadisNeural) and convert to 24kHz PCM WAV."""
import asyncio
import os
import subprocess
import sys
import wave
import edge_tts

voice_id, text, out_wav = sys.argv[1], sys.argv[2], sys.argv[3]
rate = sys.argv[4] if len(sys.argv) > 4 else "+3%"
pitch = sys.argv[5] if len(sys.argv) > 5 else "-1Hz"
ffmpeg_bin = os.environ.get("FFMPEG_PATH", "ffmpeg")
tmp_mp3 = out_wav + ".tmp.mp3"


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
            "silenceremove=start_periods=1:start_silence=0.06:start_threshold=-48dB,"
            "areverse,silenceremove=start_periods=1:start_silence=0.10:start_threshold=-48dB,areverse",
            "-ac",
            "1",
            "-ar",
            "24000",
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
