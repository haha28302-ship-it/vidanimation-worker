"""Batch forced alignment of exact transcripts to WAVs using torchaudio MMS_FA.

Loads the MMS_FA model once and aligns all scenes in a manifest JSON.
Usage: python align_batch.py <manifest_json>
Manifest format: [{"scene_id": 1, "wav": "...", "text": "...", "out_json": "..."}]
"""
import json
import re
import sys
from pathlib import Path

import soundfile as sf
import torch
import torchaudio
import torchaudio.functional as F


def norm_word(w: str) -> str:
    return re.sub(r"[^a-z']", "", w.lower())


def collapse_display_spans(result: list[dict], spans: list[dict]) -> list[dict]:
    if not spans:
        return result
    span_by_start = {int(s["spoken_start"]): s for s in spans}
    collapsed: list[dict] = []
    i = 0
    while i < len(result):
        sp = span_by_start.get(i)
        if sp and int(sp["spoken_end"]) <= len(result):
            end_i = int(sp["spoken_end"])
            chunk = result[i:end_i]
            valid_starts = [w["start"] for w in chunk if w["start"] is not None]
            valid_ends = [w["end"] for w in chunk if w["end"] is not None]
            valid_scores = [w["score"] for w in chunk if w["score"] is not None]
            flags = [w["flag"] for w in chunk if w.get("flag")]
            collapsed.append({
                "text": sp["display"],
                "start": min(valid_starts) if valid_starts else None,
                "end": max(valid_ends) if valid_ends else None,
                "score": round(sum(valid_scores) / len(valid_scores), 3) if valid_scores else None,
                "key": bool(sp.get("key", True)),
                "flag": "low_confidence" if "low_confidence" in flags else (flags[0] if flags else None),
            })
            i = end_i
        else:
            collapsed.append(result[i])
            i += 1
    return collapsed


def align_one(model, dictionary, sample_rate: int, wav_path: str, text: str, out_json: str, display_spans: list[dict] | None = None) -> dict:
    data, sr = sf.read(wav_path, dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    wave_t = torch.from_numpy(data).unsqueeze(0)
    if sr != sample_rate:
        wave_t = torchaudio.functional.resample(wave_t, sr, sample_rate)
    duration = wave_t.shape[1] / sample_rate

    tokens_orig = text.split()
    words = [norm_word(w) for w in tokens_orig]
    valid_idx = [i for i, w in enumerate(words) if w and all(c in dictionary for c in w)]

    result = []
    problems = []

    if not valid_idx:
        for orig in tokens_orig:
            result.append({"text": orig, "start": None, "end": None, "score": None, "flag": "unaligned"})
            problems.append(f"unaligned: {orig}")
        payload = {
            "audio": wav_path,
            "duration": round(duration, 3),
            "aligner": "torchaudio MMS_FA",
            "words": result,
            "problems": problems,
        }
        Path(out_json).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"words": len(result), "problems": len(problems), "duration": round(duration, 3)}

    with torch.inference_mode():
        emission, _ = model(wave_t)
    transcript = [words[i] for i in valid_idx]
    targets = torch.tensor([[dictionary[c] for w in transcript for c in w]], dtype=torch.int32)
    alignment, scores = F.forced_align(emission, targets, blank=0)
    alignment, scores = alignment[0], scores[0].exp()
    spans = F.merge_tokens(alignment, scores)

    ratio = wave_t.shape[1] / emission.shape[1] / sample_rate
    k = 0
    for i, orig in enumerate(tokens_orig):
        entry = {"text": orig, "start": None, "end": None, "score": None, "flag": "unaligned"}
        if i in valid_idx:
            n = len(words[i])
            sp = spans[k : k + n]
            k += n
            entry.update(
                start=round(sp[0].start * ratio, 3),
                end=round(sp[-1].end * ratio, 3),
                score=round(sum(s.score for s in sp) / len(sp), 3),
                flag=None,
            )
        result.append(entry)

    prev = 0.0
    for r in result:
        if r["start"] is None:
            problems.append(f"unaligned: {r['text']}")
            continue
        if not (0 <= r["start"] < r["end"] <= duration + 1e-3) or r["start"] < prev - 1e-3:
            r["flag"] = "invalid"
            problems.append(f"invalid timing: {r['text']}")
        elif r["score"] < 0.3:
            r["flag"] = "low_confidence"
            problems.append(f"low confidence: {r['text']}")
        prev = max(prev, r["end"] or prev)

    result = collapse_display_spans(result, display_spans or [])

    payload = {
        "audio": wav_path,
        "duration": round(duration, 3),
        "aligner": "torchaudio MMS_FA",
        "words": result,
        "problems": problems,
    }
    Path(out_json).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"words": len(result), "problems": len(problems), "duration": round(duration, 3)}


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python align_batch.py <manifest_json>", file=sys.stderr)
        return 2

    manifest_path = Path(sys.argv[1])
    items = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if not items:
        print(json.dumps({"aligned": 0, "results": []}))
        return 0

    bundle = torchaudio.pipelines.MMS_FA
    model = bundle.get_model()
    dictionary = bundle.get_dict()

    results = []
    for item in items:
        stats = align_one(
            model,
            dictionary,
            bundle.sample_rate,
            item["wav"],
            item["text"],
            item["out_json"],
            item.get("display_spans"),
        )
        results.append({"scene_id": item.get("scene_id"), **stats})

    print(json.dumps({"aligned": len(results), "results": results}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
