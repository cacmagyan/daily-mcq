"""Gemini text-to-speech (free AI Studio key, GEMINI_API_KEY): the whole script in one take, so the voice
keeps one tone, then split back into lines at its pauses so the captions and cards stay in step.

Used for the Malayalam (Manglish) reels of Decode CA CMA. Voice "Charon", chosen 29 Nov 2026.
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import time
import wave

import requests

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")      # the lite model has its own free quota
STYLE_ML = ("A popular young CA teacher from Kerala recording an Instagram reel for CA Foundation students. "
            "Natural Kerala Malayalam, the way students talk; English words (question, answer, floor, minute, "
            "speed, step, trap, shortcut, plus, minus, divided by) said naturally with an Indian English accent. "
            "Warm, friendly, confident, like explaining to a friend; an attention-grabbing hook; surprised and "
            "dramatic on the 'Wrong!' line; calm and clear on the steps, a little slower on numbers; a short "
            "natural pause between lines; upbeat, inviting ending.")


class GeminiTTSError(RuntimeError):
    pass


def ready() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def _find_audio(o):
    if isinstance(o, dict):
        if o.get("type") == "audio" and isinstance(o.get("data"), str):
            return o["data"]
        for v in o.values():
            a = _find_audio(v)
            if a:
                return a
    elif isinstance(o, list):
        for v in o:
            a = _find_audio(v)
            if a:
                return a
    return None


def _decode(raw: bytes):
    """WAV (with a RIFF header) or bare 16-bit PCM at 24 kHz -> (float32 samples, rate)."""
    import numpy as np

    if raw[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw)) as w:
            rate, ch = w.getframerate(), w.getnchannels()
            a = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
        if ch > 1:
            a = a.reshape(-1, ch).mean(axis=1)
        return a, rate
    return np.frombuffer(raw, "<i2").astype(np.float32) / 32768, 24000


def one_take(lines: list[str], voice: str = "Charon", style: str = STYLE_ML):
    """All lines in one request (one per paragraph). Returns (samples, rate, model used).
    Takes are kept in $TTS_CACHE (if set), so a re-render reuses the same voices instead of asking again."""
    import hashlib
    import numpy as np
    cache = os.environ.get("TTS_CACHE", "")
    f = None
    if cache:
        h = hashlib.sha1(json.dumps([lines, voice, style], ensure_ascii=False).encode()).hexdigest()[:16]
        f = os.path.join(cache, f"{h}.npz")
        if os.path.exists(f):
            z = np.load(f)
            print(f"voice: cached take ({voice}, {len(lines)} lines)", flush=True)
            return z["a"].astype(np.float32), int(z["rate"]), "cache"
    t0 = time.time()
    a, rate, model = _one_take(lines, voice, style)
    print(f"voice: {voice}, {len(lines)} lines, {time.time() - t0:.0f}s", flush=True)
    if f:
        os.makedirs(cache, exist_ok=True)
        np.savez_compressed(f, a=(np.asarray(a) * 32767).astype(np.int16).astype(np.float32) / 32767, rate=rate)
    return a, rate, model


def _one_take(lines: list[str], voice: str, style: str):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise GeminiTTSError("GEMINI_API_KEY is not set")
    text = "\n".join(l.strip() for l in lines)
    problems = []
    for model in MODELS:
        body = {"model": model,
                "input": [{"type": "user_input", "content": [{"type": "text", "text": text,
                           "annotations": [{"type": "speech_metadata", "style": style}]}]}],
                "response_format": {"type": "audio"},
                "generation_config": {"speech_config": [{"voice": voice}]}}
        for attempt in range(2):
            try:
                r = requests.post(URL, headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                                  data=json.dumps(body), timeout=120)
            except requests.RequestException as exc:
                problems.append(f"{model}: network {str(exc)[:120]}")
                time.sleep(5)
                continue
            if r.ok:
                b64 = _find_audio(r.json())
                if b64:
                    a, rate = _decode(base64.b64decode(b64))
                    return a, rate, model
                problems.append(f"{model}: no audio in the reply")
                break
            problems.append(f"{model}: HTTP {r.status_code} {r.text[:160].replace(key, '***')}")
            if r.status_code not in (429, 500, 503):
                break
            time.sleep(8)
    raise GeminiTTSError("; ".join(problems))


def _weight(text: str) -> float:
    return max(4.0, len(re.sub(r"\s+", "", text)))


def split(audio, rate: int, lines: list[str]) -> list:
    """Cuts one take into one clip per line: each boundary goes to the pause nearest to where the line
    lengths say it should fall, preferring longer pauses."""
    import numpy as np

    n = len(lines)
    if n == 1:
        return [audio]
    win = int(0.02 * rate)
    frames = len(audio) // win
    env = np.sqrt((audio[: frames * win].reshape(frames, win) ** 2).mean(axis=1))
    thr = max(0.006, 0.08 * float(np.percentile(env, 95)))
    quiet = env < thr
    voiced = np.where(~quiet)[0]
    lo, hi = (int(voiced[0]), int(voiced[-1])) if len(voiced) else (0, frames)
    pauses, start = [], None
    for i in range(lo, hi + 1):
        if quiet[i] and start is None:
            start = i
        elif not quiet[i] and start is not None:
            if i - start >= 6:                                       # 120 ms or more
                pauses.append(((start + i) / 2, i - start))
            start = None
    w = [_weight(l) for l in lines]
    tot = sum(w)
    cuts, prev, cum = [], lo, 0.0
    for k in range(n - 1):
        cum += w[k]
        exp = lo + (hi - lo) * cum / tot
        left = n - 1 - k                                             # boundaries still to place, this one included
        cands = [(m, ln) for m, ln in pauses if m > prev + 15 and m < hi - 15 * (left - 1)]
        if cands:
            span = (hi - lo) / n
            m = min(cands, key=lambda c: abs(c[0] - exp) / span - 0.04 * min(c[1], 40))[0]
        else:
            m = exp
        cuts.append(int(m))
        prev = m
    edges = [lo] + cuts + [hi + 1]
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        seg = audio[max(0, a * win - int(0.03 * rate)): min(len(audio), b * win + int(0.05 * rate))]
        out.append(seg)
    return out
