"""Generate instrumental BGM tracks using Gemini Lyria 3.5."""

import argparse
import base64
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google import genai

from env_loader import has_gemini_key, load_project_env

DEFAULT_MODEL = "lyria-3.5"

PRESET_PROMPTS = {
    "upbeat-explainer": (
        "Instrumental modern upbeat lo-fi electronic and light plucks, 114 BPM, clean minimal groove, "
        "no vocals, friendly educational explainer background music with steady rhythm."
    ),
    "cinematic-minimal": (
        "Instrumental modern cinematic minimal score, warm felt piano, subtle pulse, airy synth pads, "
        "emotional storytelling background music, no vocals."
    ),
    "tech-modern": (
        "Instrumental crisp futuristic tech ambient, subtle arpeggiated synths, clean soft percussion, "
        "focused documentary background music, no vocals."
    ),
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate BGM audio via Lyria 3.5.")
    parser.add_argument("prompt", nargs="?", help="Text prompt for music generation")
    parser.add_argument(
        "--preset",
        choices=list(PRESET_PROMPTS.keys()),
        help="Use a built-in structured music prompt",
    )
    parser.add_argument("--out", "-o", required=True, help="Output audio path (e.g. bgm.mp3)")
    parser.add_argument("--model", default=None, help=f"Model ID (default: {DEFAULT_MODEL})")
    args = parser.parse_args()

    load_project_env()
    if not has_gemini_key():
        print("Error: GEMINI_API_KEY is not set in .env.", file=sys.stderr)
        return 1

    prompt_text = PRESET_PROMPTS[args.preset] if args.preset else (args.prompt or "").strip()
    if not prompt_text:
        parser.error("Provide a prompt or --preset.")

    model_id = args.model or os.environ.get("GEMINI_MUSIC_MODEL", DEFAULT_MODEL)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    client = genai.Client()
    interaction = client.interactions.create(
        model=model_id,
        input=prompt_text,
    )

    generated = getattr(interaction, "output_audio", None)
    if not generated or not getattr(generated, "data", None):
        print("Error: No audio returned by Lyria API.", file=sys.stderr)
        return 1

    out_path.write_bytes(base64.b64decode(generated.data))
    print(str(out_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
