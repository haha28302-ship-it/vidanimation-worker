"""Prepare external human/Gemini Speech audio or optional local expressive neural TTS."""
import argparse
import importlib.util
import os
from pathlib import Path
import subprocess
import wave

FFMPEG = os.environ.get("FFMPEG_PATH", "ffmpeg")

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


def cmd_prepare_external(args: argparse.Namespace) -> int:
    in_audio = Path(args.in_audio)
    out_wav = Path(args.out_wav)
    if not in_audio.exists():
        raise FileNotFoundError(f"External voice file not found: {in_audio}")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(in_audio),
        "-af", VOCAL_CHAIN,
        "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le",
        str(out_wav),
    ]
    res = subprocess.run(cmd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg external voice prep failed with exit code {res.returncode}")
    with wave.open(str(out_wav), "rb") as w:
        dur = round(w.getnframes() / w.getframerate(), 3)
        print(f"OK external {w.getframerate()}Hz {dur}s -> {out_wav}")
    return 0


def cmd_synth_local(args: argparse.Namespace) -> int:
    engine = args.engine.strip().lower()
    out_wav = Path(args.out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    mod_map = {"kokoro": "kokoro", "f5_tts": "f5_tts", "chatterbox": "chatterbox"}
    pkg = mod_map.get(engine, engine)
    if importlib.util.find_spec(pkg) is None:
        raise RuntimeError(
            f"Optional local neural TTS engine '{engine}' is not installed in .venv. "
            f"Install '{pkg}' in D:\\AG\\01_Projects\\engine-vid\\.venv or pass sc.voice_path / edge_tts."
        )
    raise RuntimeError(f"Local neural TTS engine '{engine}' hook requires model weights configuration.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare external narration audio or run optional local neural TTS.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ext = sub.add_parser("prepare-external")
    p_ext.add_argument("in_audio")
    p_ext.add_argument("out_wav")
    p_ext.set_defaults(func=cmd_prepare_external)

    p_loc = sub.add_parser("synth-local")
    p_loc.add_argument("engine")
    p_loc.add_argument("text")
    p_loc.add_argument("out_wav")
    p_loc.add_argument("--ref-voice", default=None)
    p_loc.set_defaults(func=cmd_synth_local)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
