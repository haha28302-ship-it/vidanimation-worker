"""CC0 Asset Fetcher (Poly Haven HDRIs/Textures + ambientCG PBR) into D:\\AG\\03_Resources\\EngineVid-Assets."""

import argparse
import json
import os
import urllib.request
from pathlib import Path

ASSETS_ROOT = Path(os.environ.get("ENGINE_VID_ASSETS_DIR", r"D:\AG\03_Resources\EngineVid-Assets"))


def fetch_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "engine-vid/4.2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url, dest, timeout=45):
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "engine-vid/4.2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest, "wb") as f:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            f.write(chunk)
    return dest


def cmd_polyhaven_hdri(asset_id, res="1k"):
    files = fetch_json(f"https://api.polyhaven.com/files/{asset_id}")
    hdri_info = files.get("hdri", {}).get(res, {}).get("hdr") or files.get("hdri", {}).get(res, {}).get("exr")
    if not hdri_info or "url" not in hdri_info:
        raise RuntimeError(f"HDRI {asset_id} ({res}) not found on Poly Haven")
    ext = ".hdr" if hdri_info["url"].endswith(".hdr") else ".exr"
    out = ASSETS_ROOT / "hdri" / f"{asset_id}_{res}{ext}"
    download_file(hdri_info["url"], out)
    print(f"DOWNLOADED_HDRI:{out}")


def cmd_polyhaven_texture(asset_id, res="1k"):
    files = fetch_json(f"https://api.polyhaven.com/files/{asset_id}")
    out_dir = ASSETS_ROOT / "textures" / asset_id
    downloaded = []
    for map_name in ("Diffuse", "Rough", "nor_gl"):
        entry = files.get(map_name, {}).get(res, {}).get("jpg") or files.get(map_name, {}).get(res, {}).get("png")
        if entry and "url" in entry:
            ext = Path(entry["url"].split("?")[0]).suffix or ".jpg"
            dest = out_dir / f"{asset_id}_{map_name}{ext}"
            download_file(entry["url"], dest)
            downloaded.append(str(dest))
    print(json.dumps({"asset_id": asset_id, "files": downloaded}, indent=2))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("hdri")
    p1.add_argument("asset_id")
    p1.add_argument("--res", default="1k")

    p2 = sub.add_parser("texture")
    p2.add_argument("asset_id")
    p2.add_argument("--res", default="1k")

    args = ap.parse_args()
    if args.cmd == "hdri":
        cmd_polyhaven_hdri(args.asset_id, args.res)
    elif args.cmd == "texture":
        cmd_polyhaven_texture(args.asset_id, args.res)


if __name__ == "__main__":
    main()
