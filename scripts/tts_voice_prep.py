"""Prepare external human/Gemini Speech audio for engine-vid."""
import argparse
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare external narration audio for engine-vid.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ext = sub.add_parser("prepare-external")
    p_ext.add_argument("in_audio")
    p_ext.add_argument("out_wav")
    p_ext.set_defaults(func=cmd_prepare_external)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
