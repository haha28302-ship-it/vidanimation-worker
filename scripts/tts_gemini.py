"""Expressive Indonesian storytelling TTS via Google AI Studio Gemini TTS (Free Tier) with 48 kHz broadcast vocal mastering."""

import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import wave

FFMPEG = os.environ.get("FFMPEG_PATH", "ffmpeg")
SR = 48000

VOICE_PRESETS = {
    "negara_gabut": (
        "Bacakan narasi bahasa Indonesia berikut dengan gaya santai, jenaka, akrab, dan ritme cepat "
        "ala pencerita fakta unik media sosial Indonesia. Gunakan penekanan kata yang ekspresif, "
        "jangan terdengar seperti pembaca berita formal:"
    ),
    "qwerivaii": (
        "Bacakan narasi bahasa Indonesia berikut seperti dubbing cerita yang sangat ekspresif dan hidup, "
        "dengan intonasi naik turun yang dramatis sekaligus jenaka, jeda natural, dan artikulasi jelas:"
    ),
    "ferdijamet99": (
        "Bacakan narasi bahasa Indonesia berikut dengan gaya narator misteri dan sejarah yang dramatis, "
        "tempo mantap, berat, dan penekanan emosional pada kata kunci:"
    ),
    "neutral": (
        "Bacakan narasi bahasa Indonesia berikut dengan intonasi alami, hangat, dan artikulasi jelas:"
    ),
}


def load_env_key() -> str:
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if key:
        return key
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            trimmed = line.strip()
            if not trimmed or trimmed.startswith("#") or "=" not in trimmed:
                continue
            k, v = trimmed.split("=", 1)
            if k.strip() == "GEMINI_API_KEY":
                return v.strip().strip('"').strip("'")
    return ""


def master_to_wav(raw_path: Path, out_wav: Path, rate_hz: int | None = None, is_pcm: bool = False) -> None:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    af = (
        "highpass=f=75,"
        "equalizer=f=180:t=q:w=1.2:g=2.0,"
        "equalizer=f=3200:t=q:w=1.5:g=2.5,"
        "equalizer=f=6800:t=q:w=2.0:g=-2.5,"
        "acompressor=threshold=-18dB:ratio=2.8:attack=12:release=140:makeup=2,"
        "alimiter=limit=0.92"
    )
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error"]
    if is_pcm:
        cmd.extend(["-f", "s16le", "-ar", str(rate_hz or 24000), "-ac", "1"])
    cmd.extend(["-i", str(raw_path), "-af", af, "-ac", "1", "-ar", str(SR), "-sample_fmt", "s16", str(out_wav)])
    subprocess.run(cmd, check=True)


def synth_gemini_tts(
    text: str,
    out_wav: Path,
    voice_name: str = "Puck",
    preset: str = "negara_gabut",
    style_prompt: str = "",
    model: str = "gemini-2.5-flash-preview-tts",
) -> None:
    api_key = load_env_key()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY belum diset di .env. Tambahkan GEMINI_API_KEY gratis dari Google AI Studio "
            "atau ekspor audio dari Google AI Studio Speech lalu kirim via scene.voice_path."
        )

    direction = style_prompt.strip() or VOICE_PRESETS.get(preset, VOICE_PRESETS["negara_gabut"])
    prompt_text = f"{direction}\n\n{text.strip()}"

    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {
                        "voiceName": voice_name or "Puck"
                    }
                }
            },
        },
    }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", errors="ignore")[:300]
        raise RuntimeError(f"Gemini TTS HTTP {err.code}: {body}") from err

    inline = None
    for cand in data.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            if "inlineData" in part and part["inlineData"].get("data"):
                inline = part["inlineData"]
                break
        if inline:
            break

    if not inline:
        raise RuntimeError(f"Gemini TTS tidak mengembalikan audio: {json.dumps(data)[:300]}")

    audio_bytes = base64.b64decode(inline["data"])
    mime = (inline.get("mimeType") or "audio/L16;rate=24000").lower()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        if "l16" in mime or "pcm" in mime:
            rate = 24000
            for seg in mime.split(";"):
                seg = seg.strip()
                if seg.startswith("rate="):
                    try:
                        rate = int(seg.split("=", 1)[1])
                    except ValueError:
                        pass
            raw_pcm = tmp / "raw.pcm"
            raw_pcm.write_bytes(audio_bytes)
            master_to_wav(raw_pcm, out_wav, rate_hz=rate, is_pcm=True)
        else:
            ext = ".wav" if "wav" in mime else (".mp3" if "mp3" in mime else ".bin")
            raw_file = tmp / f"raw{ext}"
            raw_file.write_bytes(audio_bytes)
            master_to_wav(raw_file, out_wav, is_pcm=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Google AI Studio Gemini TTS helper for engine-vid")
    parser.add_argument("text", help="Spoken Indonesian text")
    parser.add_argument("out_wav", help="Output 48 kHz mono WAV path")
    parser.add_argument("--voice", default="Puck", help="Gemini prebuilt voice (Puck, Kore, Charon, Zephyr, Fenrir)")
    parser.add_argument("--preset", default="negara_gabut", choices=sorted(VOICE_PRESETS.keys()))
    parser.add_argument("--style-prompt", default="", help="Custom style direction prompt")
    parser.add_argument("--model", default="gemini-2.5-flash-preview-tts")
    args = parser.parse_args()

    synth_gemini_tts(
        text=args.text,
        out_wav=Path(args.out_wav),
        voice_name=args.voice,
        preset=args.preset,
        style_prompt=args.style_prompt,
        model=args.model,
    )
    print(args.out_wav)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"GEMINI_TTS_ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
