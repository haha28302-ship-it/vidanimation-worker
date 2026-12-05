"""Generate 2D illustration assets and keyframes via Gemini Nano Banana 2.1."""

import argparse
import base64
import io
import logging
import mimetypes
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google import genai
from PIL import Image

from env_loader import has_gemini_key, load_project_env

DEFAULT_MODEL = "gemini-nano-banana-2.1"


def encode_image_block(image_path: Path) -> dict:
    mime_type, _ = mimetypes.guess_type(str(image_path))
    if not mime_type:
        mime_type = "image/png"
    raw = image_path.read_bytes()
    return {
        "type": "image",
        "data": base64.b64encode(raw).decode("utf-8"),
        "mime_type": mime_type,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate 2D animation keyframes and assets with gemini-nano-banana-2.1."
    )
    parser.add_argument("prompt", help="Visual prompt describing the scene or asset")
    parser.add_argument("--out", "-o", required=True, help="Output image file path (.png or .jpg)")
    parser.add_argument("--aspect-ratio", default="9:16", help="Aspect ratio (e.g. 9:16, 16:9, 1:1)")
    parser.add_argument("--size", default="2K", choices=["1K", "2K", "4K"], help="Output image size")
    parser.add_argument(
        "--ref",
        action="append",
        default=[],
        help="Reference image path (repeatable, up to 14 images)",
    )
    parser.add_argument("--model", default=None, help=f"Model ID (default: {DEFAULT_MODEL})")
    parser.add_argument(
        "--style-anchor",
        default="",
        help="Optional style prompt prefix to prepend to the main prompt",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=120.0,
        help="HTTP request timeout in seconds (default: 120)",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=0,
        help="Max retries on transient errors (default: 0 for fail-fast visibility)",
    )
    args = parser.parse_args()

    load_project_env()
    if not has_gemini_key():
        print("Error: GEMINI_API_KEY is not set in .env.", file=sys.stderr)
        return 1

    if len(args.ref) > 14:
        print("Error: Maximum 14 reference images supported.", file=sys.stderr)
        return 2

    model_id = args.model or os.environ.get("GEMINI_IMAGE_MODEL", DEFAULT_MODEL)
    prompt_text = args.prompt.strip()
    if args.style_anchor.strip():
        prompt_text = f"{args.style_anchor.strip()} {prompt_text}"

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    input_blocks: list = [{"type": "text", "text": prompt_text}]
    for ref_str in args.ref:
        ref_path = Path(ref_str)
        if not ref_path.exists():
            print(f"Error: Reference image not found: {ref_path}", file=sys.stderr)
            return 2
        input_blocks.append(encode_image_block(ref_path))

    logging.basicConfig(
        level=logging.INFO,
        format="[%(levelname)s] %(name)s: %(message)s",
    )
    logging.getLogger("httpx2").setLevel(logging.INFO)

    client = genai.Client(
        http_options={
            "timeout": int(args.timeout * 1000),
            "retry_options": {"attempts": max(1, args.max_retries + 1)},
        }
    )
    if args.max_retries == 0 and hasattr(client.interactions, "sdk_configuration"):
        try:
            from google.genai._gaos import utils as gaos_utils

            client.interactions.sdk_configuration.retry_config = gaos_utils.RetryConfig(
                "none", gaos_utils.BackoffStrategy(0, 0, 1, 0), False, max_retries=0
            )
        except Exception as cfg_exc:
            print(f"[WARN] Could not override GAOS retry_config: {cfg_exc}", flush=True)

    print(
        f"[1/3] Calling {model_id} (aspect={args.aspect_ratio}, size={args.size}, timeout={args.timeout}s, max_retries={args.max_retries})...",
        flush=True,
    )
    t0 = time.perf_counter()
    try:
        interaction = client.interactions.create(
            model=model_id,
            input=input_blocks if len(input_blocks) > 1 else prompt_text,
            response_format={
                "type": "image",
                "mime_type": "image/jpeg",
                "aspect_ratio": args.aspect_ratio,
                "image_size": args.size,
            },
            timeout=args.timeout,
        )
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        err_msg = str(exc)
        api_key = os.environ.get("GEMINI_API_KEY", "")
        if api_key:
            err_msg = err_msg.replace(api_key, "[REDACTED_KEY]")
        print(
            f"Error after {elapsed:.1f}s: {type(exc).__name__}: {err_msg}",
            file=sys.stderr,
            flush=True,
        )
        return 1

    elapsed = time.perf_counter() - t0
    print(f"[2/3] Response received in {elapsed:.1f}s, decoding image...", flush=True)
    generated = getattr(interaction, "output_image", None)
    if not generated or not getattr(generated, "data", None):
        print("Error: No image returned by Gemini API.", file=sys.stderr, flush=True)
        return 1

    raw_bytes = base64.b64decode(generated.data)
    if out_path.suffix.lower() == ".png":
        img = Image.open(io.BytesIO(raw_bytes))
        img.save(out_path, format="PNG")
    else:
        out_path.write_bytes(raw_bytes)
    print(f"[3/3] Saved: {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
