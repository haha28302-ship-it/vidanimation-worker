"""Indonesian number, currency, percentage, and decimal normalizer for TTS + subtitle alignment.

Converts numeric tokens into natural spoken Indonesian while preserving a span map
so align_batch.py can collapse spoken words back into clean display tokens (e.g., "1667", "50%", "Rp50.000").
"""
import json
import re
import sys

UNITS = ["", "satu", "dua", "tiga", "empat", "lima", "enam", "tujuh", "delapan", "sembilan"]


def _under_thousand(n: int) -> list[str]:
    words: list[str] = []
    if n >= 100:
        h = n // 100
        words.append("seratus" if h == 1 else f"{UNITS[h]} ratus")
        n %= 100
    if n >= 20:
        t = n // 10
        words.append(f"{UNITS[t]} puluh")
        n %= 10
    elif n >= 10:
        if n == 10:
            words.append("sepuluh")
        elif n == 11:
            words.append("sebelas")
        else:
            words.append(f"{UNITS[n - 10]} belas")
        n = 0
    if n > 0:
        words.append(UNITS[n])
    return words


def int_to_indonesian(n: int) -> list[str]:
    if n == 0:
        return ["nol"]
    if n < 0:
        return ["minus"] + int_to_indonesian(-n)

    parts: list[str] = []
    scales = [
        (1_000_000_000, "miliar"),
        (1_000_000, "juta"),
        (1_000, "ribu"),
    ]
    for div, label in scales:
        if n >= div:
            q = n // div
            n %= div
            if div == 1_000 and q == 1:
                parts.append("seribu")
            else:
                parts.extend(_under_thousand(q))
                parts.append(label)
    if n > 0:
        parts.extend(_under_thousand(n))
    return " ".join(parts).split()


def decimal_to_indonesian(num_str: str) -> list[str]:
    # Handles Indonesian decimal comma e.g. "21,6"
    whole_s, frac_s = num_str.split(",", 1)
    whole_n = int(whole_s.replace(".", "")) if whole_s else 0
    words = int_to_indonesian(whole_n) + ["koma"]
    for ch in frac_s:
        if ch.isdigit():
            words.extend(int_to_indonesian(int(ch)))
    return words


# Matches optional Rp prefix, integer with optional dot thousands, optional decimal comma, optional %, and trailing punctuation
TOKEN_RE = re.compile(
    r"^(?P<rp>Rp\s*)?(?P<num>\d{1,3}(?:\.\d{3})+|\d+)(?P<dec>,\d+)?(?P<pct>%)?(?P<punct>[.,?!;:]*)$",
    re.IGNORECASE,
)


def normalize_for_tts(text: str) -> dict:
    # First merge "Rp 50.000" into "Rp50.000" so it is treated as one display token
    merged = re.sub(r"\bRp\s+(\d)", r"Rp\1", text.strip(), flags=re.IGNORECASE)
    raw_tokens = merged.split()

    spoken_words: list[str] = []
    spans: list[dict] = []

    for tok in raw_tokens:
        m = TOKEN_RE.match(tok)
        if not m:
            spoken_words.append(tok)
            continue

        has_rp = bool(m.group("rp"))
        num_s = m.group("num")
        dec_s = m.group("dec") or ""
        has_pct = bool(m.group("pct"))
        punct = m.group("punct") or ""

        # If it is a plain word with no digits, keep as-is
        if not num_s:
            spoken_words.append(tok)
            continue

        if dec_s:
            words = decimal_to_indonesian(num_s.replace(".", "") + dec_s)
        else:
            words = int_to_indonesian(int(num_s.replace(".", "")))

        if has_rp:
            words.append("rupiah")
        if has_pct:
            words.append("persen")

        start_idx = len(spoken_words)
        # Attach trailing punctuation to the last spoken word for natural TTS prosody
        if punct and words:
            words_with_punct = words[:-1] + [words[-1] + punct]
        else:
            words_with_punct = words
        spoken_words.extend(words_with_punct)
        end_idx = len(spoken_words)  # exclusive

        display = tok
        spans.append({
            "spoken_start": start_idx,
            "spoken_end": end_idx,
            "display": display,
            "key": True,
        })

    return {
        "original_text": text,
        "spoken_text": " ".join(spoken_words),
        "spans": spans,
    }


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python text_normalizer.py <text | --json-file path>", file=sys.stderr)
        return 2
    if sys.argv[1] == "--json-file":
        items = json.loads(open(sys.argv[2], "r", encoding="utf-8-sig").read())
        out = [normalize_for_tts(t) for t in items]
        print(json.dumps(out, ensure_ascii=False))
        return 0
    text = " ".join(sys.argv[1:])
    print(json.dumps(normalize_for_tts(text), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
