"""Forced alignment of exact transcript to WAV using torchaudio MMS_FA (candidate).
Outputs word timestamps JSON. Flags words that fail validation; never fabricates times."""
import json, re, sys, wave
import torch, torchaudio
import torchaudio.functional as F

wav_path, text, out_json = sys.argv[1], sys.argv[2], sys.argv[3]

bundle = torchaudio.pipelines.MMS_FA
model = bundle.get_model()
labels = bundle.get_labels()
dictionary = bundle.get_dict()

import soundfile as sf
data, sr = sf.read(wav_path, dtype="float32")
if data.ndim > 1:
    data = data.mean(axis=1)
wave_t = torch.from_numpy(data).unsqueeze(0)
if sr != bundle.sample_rate:
    wave_t = torchaudio.functional.resample(wave_t, sr, bundle.sample_rate)
duration = wave_t.shape[1] / bundle.sample_rate

tokens_orig = text.split()
def norm(w):
    w = re.sub(r"[^a-z']", "", w.lower())
    return w
words = [norm(w) for w in tokens_orig]
valid_idx = [i for i, w in enumerate(words) if w and all(c in dictionary for c in w)]

with torch.inference_mode():
    emission, _ = model(wave_t)
transcript = [words[i] for i in valid_idx]
targets = torch.tensor([[dictionary[c] for w in transcript for c in w]], dtype=torch.int32)
alignment, scores = F.forced_align(emission, targets, blank=0)
alignment, scores = alignment[0], scores[0].exp()
spans = F.merge_tokens(alignment, scores)

ratio = wave_t.shape[1] / emission.shape[1] / bundle.sample_rate
result, k = [], 0
for i, orig in enumerate(tokens_orig):
    entry = {"text": orig, "start": None, "end": None, "score": None, "flag": "unaligned"}
    if i in valid_idx:
        n = len(words[i])
        sp = spans[k:k + n]; k += n
        entry.update(start=round(sp[0].start * ratio, 3), end=round(sp[-1].end * ratio, 3),
                     score=round(sum(s.score for s in sp) / len(sp), 3), flag=None)
    result.append(entry)

# validation
prev = 0.0; problems = []
for r in result:
    if r["start"] is None:
        problems.append(f"unaligned: {r['text']}"); continue
    if not (0 <= r["start"] < r["end"] <= duration + 1e-3) or r["start"] < prev - 1e-3:
        r["flag"] = "invalid"; problems.append(f"invalid timing: {r['text']}")
    elif r["score"] < 0.3:
        r["flag"] = "low_confidence"; problems.append(f"low confidence: {r['text']}")
    prev = max(prev, r["end"] or prev)

json.dump({"audio": wav_path, "duration": round(duration, 3), "aligner": "torchaudio MMS_FA",
           "words": result, "problems": problems}, open(out_json, "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)
print("words", len(result), "problems", len(problems), "duration", round(duration, 2))
for r in result: print(r)
