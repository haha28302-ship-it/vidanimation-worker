"""Wrapper around the official Gemini Omni 1.2 Flash video generator."""

import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from env_loader import has_gemini_key, load_project_env

OFFICIAL_VIDEO_SCRIPT = Path(
    r"C:\Users\MFadhil\.gemini\config\plugins\gemini-api\skills\gemini-omni-flash-api\scripts\video\generate_video.py"
)


def main() -> int:
    load_project_env()
    if not has_gemini_key():
        print("Error: GEMINI_API_KEY is not set in .env.", file=sys.stderr)
        return 1

    if not OFFICIAL_VIDEO_SCRIPT.exists():
        print(f"Error: Official script not found: {OFFICIAL_VIDEO_SCRIPT}", file=sys.stderr)
        return 1

    cmd = [sys.executable, str(OFFICIAL_VIDEO_SCRIPT), *sys.argv[1:]]
    result = subprocess.run(
        cmd,
        env=os.environ.copy(),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
