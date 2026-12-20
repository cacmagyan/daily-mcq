"""Decode CA CMA (@decodecacma): the day's CA Foundation trap reel again, in Manglish (Malayalam with the
exam words in English), voiced by Gemini's "Charon" in one take and posted on the second account.

queue/DATE/pyq_ml.json (+ pyq_ml.mp4, pyq_ml_cover.jpg). While malayalam.approve_first is on, each reel
waits for "/approve ml" on the day's issue.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from .batch import batch_dir
from .config import ROOT, Config

KIND = "pyq_ml"
TEXT_KEYS = ("small", "big", "sub", "title", "rows")

SYSTEM = """You translate a short Instagram reel script for CA Foundation students from English into
Manglish: the Malayalam that Kerala commerce students actually speak, written in Malayalam script, with
the exam and maths words left in English (Latin letters): question, answer, correct, wrong, trap, step,
shortcut, floor, minute, speed, time, gap, total, start, plus, minus, divided by, times, equals,
percent, demand, supply, price, cost, rate, interest... Proper names stay in Latin letters.

Rules:
- Same meaning, same facts, same numbers. Add nothing, drop nothing.
- Numbers as digits (11, 57, 120). Fractions and operations are spoken in English words in the voice
  lines ("one-third", "40 divided by 120"), because a voice reads them aloud.
- Warm, natural, spoken style of a young Kerala CA teacher. Short sentences. Keep "Wrong!" punchy.
- About the same length as the English line; never much longer.
- Card texts are on-screen labels: short, the same Manglish style; keep formulas, numbers, symbols
  (=, ×, ÷, −, +, /) and **bold** markers exactly; keep anything that is only a formula unchanged.
- The Instagram caption: Manglish, keeps the question, its options exactly as given, and the source line;
  ends with an invitation to comment the answer. No hashtags (they are added later). Drop every line
  that mentions another account (e.g. "follow @cacmagyan"): this caption is for a different account."""

TOOL = {
    "name": "manglish_script",
    "description": "The reel script in Manglish, line for line, and the Instagram caption.",
    "input_schema": {
        "type": "object",
        "properties": {
            "lines": {
                "type": "array",
                "description": "One entry per English line, same order.",
                "items": {"type": "object", "properties": {
                    "say": {"type": "string", "description": "The voice line in Manglish"},
                    "texts": {"type": "array", "items": {"type": "string"},
                              "description": "The card texts in Manglish, same order and count as given"}},
                    "required": ["say", "texts"]}},
            "caption": {"type": "string"},
        },
        "required": ["lines", "caption"],
    },
}


def path(date: dt.date) -> Path:
    return batch_dir(date) / f"{KIND}.json"


def load(date: dt.date) -> dict | None:
    p = path(date)
    return json.loads(p.read_text()) if p.exists() else None


def save(date: dt.date, item: dict) -> None:
    batch_dir(date).mkdir(parents=True, exist_ok=True)
    path(date).write_text(json.dumps(item, ensure_ascii=False, indent=1))


def settings(cfg: Config) -> dict:
    return cfg.raw.get("malayalam") or {}


def due(cfg: Config, pyq: dict | None) -> bool:
    s = settings(cfg)
    return bool(s.get("enabled") and pyq and not pyq.get("error") and pyq.get("format") == "qt_video"
                and (pyq.get("subject") or "qt") in (s.get("subjects") or ["qt", "eco"]))


# ── script ──────────────────────────────────────────────────
def _spoken_en(say: str) -> str:
    return re.sub(r"\{([^|}]+)\|([^}]+)\}", r"\2", say)


def _texts(card: dict) -> list[str]:
    out = []
    for k in TEXT_KEYS:
        v = card.get(k)
        if isinstance(v, str) and v.strip():
            out.append(v)
        elif isinstance(v, list):
            out += [x for x in v if isinstance(x, str)]
    return out


def _put_texts(card: dict, texts: list[str]) -> dict:
    card, it = dict(card), iter(texts)
    for k in TEXT_KEYS:
        v = card.get(k)
        if isinstance(v, str) and v.strip():
            card[k] = next(it)
        elif isinstance(v, list):
            card[k] = [next(it) if isinstance(x, str) else x for x in v]
    return card


def _nums(s: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", s.replace(",", "")))


def problems(en: dict, w: dict) -> list[str]:
    out = []
    if len(w.get("lines") or []) != len(en["lines"]):
        return [f"{len(w.get('lines') or [])} lines for {len(en['lines'])}"]
    for i, (a, b) in enumerate(zip(en["lines"], w["lines"])):
        want = _texts(a.get("card") or {})
        if len(b.get("texts") or []) != len(want):
            out.append(f"line {i + 1}: {len(b.get('texts') or [])} card texts for {len(want)}")
            continue
        for x, y in zip(want, b["texts"]):
            if not _nums(x) <= _nums(y):
                out.append(f"line {i + 1}: card '{y}' lost numbers {sorted(_nums(x) - _nums(y))}")
        big = {n for n in _nums(_spoken_en(a["say"])) if len(n) >= 2}
        if not big <= _nums(b["say"]):
            out.append(f"line {i + 1}: voice line lost {sorted(big - _nums(b['say']))}")
        if len(_spoken_en(a["say"]).split()) >= 5 and not re.search(r"[ഀ-ൿ]", b["say"]):   # "Option B." may stay English
            out.append(f"line {i + 1}: no Malayalam in the voice line")
    return out


def translate(cfg: Config, script: dict, caption_en: str) -> dict:
    from .generator import _call_claude

    payload = {"lines": [{"say": _spoken_en(l["say"]), "texts": _texts(l.get("card") or {})} for l in script["lines"]],
               "caption": caption_en.split("\n#")[0].strip()}
    user = "Translate this reel. Return every line, with exactly the card texts given.\n\n" + \
        json.dumps(payload, ensure_ascii=False, indent=1)
    model = cfg.models.get("writer", "claude-sonnet-5-5")
    notes = []
    for _ in range(3):
        w = _call_claude(model, SYSTEM, user + ("\n\nFix: " + "; ".join(notes[-3:]) if notes else ""), TOOL, max_tokens=6000)
        notes = problems(script, w)
        if not notes:
            return w
    raise RuntimeError("the Malayalam script didn't keep the numbers: " + "; ".join(notes[:3]))


def ml_script(script: dict, w: dict, series_no: int) -> dict:
    s = json.loads(json.dumps(script))
    for ln, t in zip(s["lines"], w["lines"]):
        ln["say"] = t["say"].strip()
        if ln.get("card"):
            ln["card"] = _put_texts(ln["card"], t["texts"])
    s["gemini"] = True
    s["series_no"] = series_no
    return s


def series_no(date: dt.date) -> int:
    n = 0
    for d in sorted((ROOT / "queue").glob("20*-*-*")):
        try:
            if dt.date.fromisoformat(d.name) >= date:
                continue
        except ValueError:
            continue
        p = d / f"{KIND}.json"
        if p.exists() and json.loads(p.read_text()).get("video"):
            n += 1
    return n + 1


def caption(cfg: Config, item: dict) -> str:
    s = settings(cfg)
    tags = " ".join(s.get(f"hashtags_{item.get('subject')}") or s.get("hashtags")
                    or ["#CAFoundation", "#Malayalam", "#CAKerala", "#DecodeCACMA"])
    body = "\n".join(l for l in item["caption_ml"].strip().splitlines() if "cacmagyan" not in l.lower())
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    return (f"{body}\n\nFollow {s.get('handle', '@decodecacma')} — ദിവസവും ഒരു പുതിയ trap. "
            f"Full classes: Decode with Rahul.\n\n{tags}\n\nref {KIND}-{item['date'].replace('-', '')[2:]}")


# ── the reel ────────────────────────────────────────────────
def make(cfg: Config, date: dt.date, pyq: dict) -> dict:
    """Translates the day's English trap reel and renders the Malayalam one."""
    from . import qt3d

    s = settings(cfg)
    item = {"kind": KIND, "date": date.isoformat(), "ref": pyq.get("ref", ""), "topic": pyq.get("topic", ""),
            "subject": pyq.get("subject", "qt"), "asked_in": pyq.get("asked_in", ""),
            "approved": not s.get("approve_first", True)}
    try:
        w = translate(cfg, pyq["script"], pyq.get("caption", ""))
        item["caption_ml"] = w["caption"]
        script = ml_script(pyq["script"], w, series_no(date))
        item["script"] = script
        out = batch_dir(date)
        logo = ROOT / s.get("logo", "assets/brand/decode/DecodeCACMA_ProfilePicture_800.png")
        res = qt3d.render(script, out / f"{KIND}.mp4", out / f"{KIND}_cover.jpg",
                          handle=s.get("handle", "@decodecacma"), logo=logo)
        item.update(video=f"{KIND}.mp4", cover=f"{KIND}_cover.jpg", seconds=res["seconds"],
                    thumb_ms=res.get("cover_ms"), voice=res.get("voice", ""))
        item["caption"] = caption(cfg, item)
    except Exception as exc:  # noqa: BLE001 - the English reel is never affected
        item["error"] = str(exc)[:300]
    save(date, item)
    print(f"  {'✗' if item.get('error') else '✓'} Malayalam reel for {date}: "
          + (item.get("error") or f"{item.get('seconds', '?')} s, {item.get('voice', '')}"))
    return item


def post_time(cfg: Config) -> str:
    return str(settings(cfg).get("post_time", "19:00"))


def publish(cfg: Config, date: dt.date, at: dt.time, dry_run: bool = False) -> int:
    """Posts the day's Malayalam reel on the Decode CA CMA account once it is approved and its time has come."""
    import os
    from .batch import load_posted, save_posted
    from .hosting import video_urls
    from .instagram import Instagram

    item = load(date)
    posted = load_posted(date)
    if not item or item.get("error") or not item.get("video") or KIND in posted:
        return 0
    if (item.get("subject") or "qt") not in (settings(cfg).get("subjects") or ["qt", "eco"]):
        return 0                                       # that paper's reels were stopped after it was made
    if at < dt.time.fromisoformat(post_time(cfg)):
        return 0
    if not item.get("approved"):
        print(f"Malayalam reel for {date} is waiting for /approve ml")
        return 0
    if dry_run:
        print(f"[dry run] would post {KIND} on {settings(cfg).get('handle')}\n---\n{item['caption']}\n---")
        return 0
    token = "".join(os.environ.get("IG_ACCESS_TOKEN_DECODE", "").split())
    if not token:
        print("  ! Malayalam reel not posted: the IG_ACCESS_TOKEN_DECODE secret is missing")
        return 1
    ig = Instagram(host=cfg.instagram.get("graph_host", "graph.instagram.com"),
                   version=cfg.instagram.get("api_version", "v26.0"), token=token,
                   user_id=str(settings(cfg).get("ig_user_id", "")))
    opts = {"share_to_feed": True, "trial": None, "audio_name": "Trap decoded · Decode CA CMA"}
    if item.get("thumb_ms"):
        opts["thumb_offset"] = int(item["thumb_ms"])
    try:
        ref = f"{KIND}-{item['date'].replace('-', '')[2:]}"
        already = ig.find_by_ref(ref)
        if already:
            result = {"media_id": already["id"], "permalink": already.get("permalink", ""), "note": "found existing post"}
        else:
            result = ig.post_reel(video_urls(batch_dir(date) / item["video"], cfg.instagram), item["caption"],
                                  **opts)
        result["posted_at"] = cfg.now().isoformat(timespec="seconds")
        result["account"] = settings(cfg).get("handle")
        posted[KIND] = result
        save_posted(date, posted)
        print(f"  ✓ posted {KIND}: {result.get('permalink')}")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"  ✗ {KIND} failed: {str(exc)[:300]}")
        return 1
