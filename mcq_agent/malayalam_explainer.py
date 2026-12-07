"""Decode CA CMA (@decodecacma): the day's classroom explainers again, in Manglish.

The English explainer's scene is reused line for line: Claude translates what the three characters say
into Manglish (Malayalam with the exam words in English), the chalkboard stays in English (terms and
formulas), and each character gets their own Gemini voice: every character's lines in one take, so each
voice keeps one tone, then split at the pauses. Posted on the second account, no approval needed while
malayalam.approve_first is off. If anything fails, only this video is skipped.

Files: queue/DATE/explainer_ml.json (+ .mp4, _cover.jpg); explainer2_ml.* for the second video.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from .batch import batch_dir
from .config import ROOT, Config

VOICES = {"teacher": "Sulafat", "girl": "Leda", "boy": "Puck"}
STYLES = {
    "teacher": ("A warm, confident young woman teacher from Kerala explaining a CA/CMA concept to two students "
                "in a classroom, recorded for an Instagram reel. Natural Kerala Malayalam the way students talk; "
                "English exam words said naturally with an Indian English accent. Clear and friendly, a little "
                "slower on numbers and formulas, a short natural pause between lines."),
    "girl": ("A curious, bright college girl from Kerala asking her teacher doubts in class. Natural, quick, "
             "youthful Kerala Malayalam with English exam words; a short natural pause between lines."),
    "boy": ("A lively, slightly confused college boy from Kerala asking his teacher doubts in class. Natural, "
            "casual Kerala Malayalam with English exam words; a short natural pause between lines."),
}
FOLLOW_ML = "ദിവസവും ഒരു concept, simple ആയി. Follow ചെയ്യൂ Decode CA CMA!"

SYSTEM = """You translate the dialogue of a short classroom cartoon reel for Indian CA and CMA students from
English into Manglish: the Malayalam that Kerala commerce students actually speak, written in Malayalam
script, with the accounting, tax, law and maths words left in English (Latin letters): book value, market
value, net worth, share, capital, asset, liability, depreciation, section, deduction, cost, profit, ratio,
formula, percent, divided by, plus, minus... Proper names stay in Latin letters. The students call the
teacher "Ma'am".

Rules:
- Same meaning, same facts, same numbers. Add nothing, drop nothing.
- Numbers as digits, with ₹ and % kept (₹10, 25%). Formulas spoken in English words ("net worth divided
  by equity shares").
- Each line stays the speaker's: the students ask and react casually, the teacher explains warmly.
- Short spoken sentences, about the same length as the English line; never much longer.
- Say it the way a friend explains it at a tea shop: everyday spoken Malayalam (അപ്പോ, അല്ലേ, ശരിക്കും), never
  formal, written or Sanskrit-heavy words (avoid words like പ്രതിനിധാനം, നിയമപരമായി, സംബന്ധിച്ച്). If a plain
  English word is what students actually say (cancel, owner, loss, deal), keep it in English.
- Where a line lists "keep" words, those exact English words must appear in your line (the chalkboard
  drawing appears when they are said)."""

TOOL = {
    "name": "manglish_dialogue",
    "description": "The reel's lines in Manglish, line for line.",
    "input_schema": {
        "type": "object",
        "properties": {"lines": {"type": "array", "description": "One string per English line, same order.",
                                 "items": {"type": "string"}}},
        "required": ["lines"],
    },
}


def kind(slot: str = "") -> str:
    return f"explainer{slot}_ml"


def path(date: dt.date, slot: str = "") -> Path:
    return batch_dir(date) / f"{kind(slot)}.json"


def load(date: dt.date, slot: str = "") -> dict | None:
    p = path(date, slot)
    return json.loads(p.read_text()) if p.exists() else None


def save(date: dt.date, slot: str, item: dict) -> None:
    batch_dir(date).mkdir(parents=True, exist_ok=True)
    path(date, slot).write_text(json.dumps(item, ensure_ascii=False, indent=1))


def settings(cfg: Config) -> dict:
    return (cfg.raw.get("malayalam") or {}).get("explainers") or {}


def due(cfg: Config, ex: dict | None, date: dt.date) -> bool:
    s = settings(cfg)
    ml = cfg.raw.get("malayalam") or {}
    start = s.get("start_date")
    return bool(ml.get("enabled") and s.get("enabled") and ex and not ex.get("error") and not ex.get("hold")
                and (ex.get("script") or {}).get("lines")
                and (not start or date >= dt.date.fromisoformat(str(start))))


def post_time(cfg: Config, slot: str = "") -> str:
    s = settings(cfg)
    return str(s.get("second_post_time" if slot else "post_time") or ("09:00" if slot else "20:00"))


# ── script ──────────────────────────────────────────────────
def _spoken(say: str) -> str:
    return re.sub(r"\{([^|}]+)\|([^}]+)\}", r"\1", say).replace("==", "").replace("!!", "")


def _keep(ln: dict) -> list[str]:
    b = ln.get("board") or {}
    return [str(b[k]) for k in ("right_on", "to_on") if b.get(k)]


def _nums(s: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", s.replace(",", "")))


def problems(en_lines: list[dict], ml: list[str]) -> list[str]:
    out = []
    if len(ml) != len(en_lines):
        return [f"{len(ml)} lines for {len(en_lines)}"]
    for i, (a, b) in enumerate(zip(en_lines, ml)):
        if a.get("shot") == "follow":
            continue
        big = {n for n in _nums(_spoken(a["say"])) if len(n) >= 2}
        if not big <= _nums(b):
            out.append(f"line {i + 1}: lost the numbers {sorted(big - _nums(b))}")
        if len(_spoken(a["say"]).split()) >= 5 and not re.search(r"[ഀ-ൿ]", b):
            out.append(f"line {i + 1}: no Malayalam")
    return out


def translate(cfg: Config, script: dict) -> list[str]:
    from .generator import _call_claude

    lines = script["lines"]
    payload = [{"who": ln["who"], "say": _spoken(ln["say"]), **({"keep": _keep(ln)} if _keep(ln) else {})}
               for ln in lines]
    user = ("Translate this classroom dialogue, one line per line. The last line is the follow line; "
            "translate it too (it will be replaced).\n\n" + json.dumps(payload, ensure_ascii=False, indent=1))
    model = cfg.models.get("writer", "claude-sonnet-5-5")
    notes: list[str] = []
    for _ in range(3):
        w = _call_claude(model, SYSTEM, user + ("\n\nFix: " + "; ".join(notes[:4]) if notes else ""), TOOL,
                         max_tokens=6000)
        ml = [str(x).strip() for x in (w.get("lines") or [])]
        notes = problems(lines, ml)
        if not notes:
            return ml
    raise RuntimeError("the Malayalam lines didn't keep the numbers: " + "; ".join(notes[:3]))


def ml_script(script: dict, ml: list[str]) -> dict:
    s = json.loads(json.dumps(script))
    for ln, say in zip(s["lines"], ml):
        ln["say"] = " ".join(say.split())
        b = ln.get("board")
        if b:
            from .cartoon_scenes import _words
            words = _words(ln["say"])
            for k in ("right_on", "to_on"):
                if b.get(k) and str(b[k]).lower().strip(".,!?") not in words:
                    b.pop(k)                       # the drawing then appears at its usual moment
    if s["lines"] and s["lines"][-1].get("shot") == "follow":
        s["lines"][-1].update(who="teacher", say=FOLLOW_ML)
        s["lines"][-1].pop("board", None)
    return s


def voices(script: dict) -> tuple[list, str]:
    """One clip per line (24 kHz): each character's lines in one Gemini take, split at its pauses."""
    from . import gemini_tts as G
    from .qt3d import resample

    lines = script["lines"]
    clips: list = [None] * len(lines)
    used, model_used = [], ""
    for who in dict.fromkeys(ln["who"] for ln in lines):
        idx = [i for i, ln in enumerate(lines) if ln["who"] == who]
        says = [lines[i]["say"] for i in idx]
        a, rate, model = G.one_take([x + " <short pause>" for x in says], voice=VOICES[who], style=STYLES[who])
        segs = G.split(a, rate, says)
        if len(segs) != len(says) or any(len(x) < 0.4 * rate for x in segs):
            segs = []                              # a bad split: this character's lines one take each
            for x in says:
                a1, rate, model = G.one_take([x], voice=VOICES[who], style=STYLES[who])
                segs.append(a1)
        for i, seg in zip(idx, segs):
            clips[i] = resample(seg, rate, 24000) if rate != 24000 else seg
        used.append(f"{who}: {VOICES[who]}")
        model_used = model
    return clips, ", ".join(used) + f" ({model_used})"


def caption(cfg: Config, item: dict, en_caption: str) -> str:
    ml = cfg.raw.get("malayalam") or {}
    s = settings(cfg)
    script = item.get("script") or {}
    title = script.get("title") or item.get("topic", "")
    first = (en_caption or "").splitlines()[0] if en_caption else f"🎬 {title}"
    paper = f"{item.get('paper_code', '')}: {item.get('paper_name', '')}".strip(": ")
    tags = " ".join(s.get("hashtags") or ["#CMAMalayalam", "#CAMalayalam", "#Malayalam", "#CAKerala", "#DecodeCACMA"])
    hook = item.get("hook_ml") or ""
    return "\n".join(x for x in [
        first.replace("🎬 ", "🎬 Malayalam · ", 1), "", hook, "" if hook else None,
        "Concept simple ആയി, Malayalam-ൽ. Revision-നു വേണ്ടി Save 🔖 ചെയ്യൂ.", paper, "",
        f"Follow {ml.get('handle', '@decodecacma')} — ദിവസവും ഒരു concept. Full classes: Decode with Rahul.", "",
        tags, "", f"ref {item['kind']}-{item['date'].replace('-', '')[2:]}"] if x is not None)[:2200]


# ── the reel ────────────────────────────────────────────────
def make(cfg: Config, date: dt.date, slot: str = "") -> dict:
    """Translates the day's English explainer (slot "" or "2") and renders the Malayalam one."""
    from . import explainer as X
    from . import story_video

    ml = cfg.raw.get("malayalam") or {}
    ex = X.load(date, slot) or {}
    item = {"kind": kind(slot), "date": date.isoformat(), "course_id": ex.get("course_id", ""),
            "paper_code": ex.get("paper_code", ""), "paper_name": ex.get("paper_name", ""),
            "topic": ex.get("topic", ""), "concept_topic": ex.get("concept_topic", ""),
            "approved": not ml.get("approve_first", True)}
    try:
        lines = translate(cfg, ex["script"])
        script = ml_script(ex["script"], lines)
        problems_ = story_video.check(script)
        if problems_:
            raise RuntimeError("; ".join(problems_[:3]))
        clips, voice = voices(script)
        out = batch_dir(date)
        logo = ROOT / ml.get("logo", "assets/brand/decode/DecodeCACMA_ProfilePicture_800.png")
        res = story_video.render(script, out / f"{kind(slot)}.mp4", out / f"{kind(slot)}_cover.jpg",
                                 tag=X.tag_for(cfg, ex), handle=ml.get("handle", "@decodecacma"), logo=logo,
                                 cta="", with_music=bool(cfg.explainer.get("music", True)),
                                 crf=int(cfg.explainer.get("crf", 28)), voice_clips=clips, lang="ml")
        item.update(script={k: script[k] for k in X.SCRIPT_KEYS if k in script}, video=f"{kind(slot)}.mp4",
                    cover=f"{kind(slot)}_cover.jpg", seconds=res["seconds"], thumb_ms=res["thumb_ms"], voice=voice)
        item["caption"] = caption(cfg, item, ex.get("caption", ""))
    except Exception as exc:  # noqa: BLE001 - the English explainer is never affected
        item["error"] = str(exc)[:300]
    save(date, slot, item)
    print(f"  {'✗' if item.get('error') else '✓'} Malayalam explainer{slot} for {date}: "
          + (item.get("error") or f"{item.get('seconds', 0):.0f} s, {item.get('voice', '')}"))
    return item


def make_due(cfg: Config, date: dt.date) -> None:
    from . import explainer as X

    for slot in ("", "2"):
        ex, old = X.load(date, slot), load(date, slot)
        if not due(cfg, ex, date):
            continue
        if old and not old.get("error") and old.get("concept_topic") == ex.get("concept_topic"):
            continue
        make(cfg, date, slot)


def publish(cfg: Config, date: dt.date, at: dt.time, dry_run: bool = False) -> int:
    """Posts the day's Malayalam explainers on Decode CA CMA once their time has come."""
    import os
    from .batch import load_posted, save_posted
    from .hosting import video_urls
    from .instagram import Instagram

    ml = cfg.raw.get("malayalam") or {}
    code = 0
    for slot in ("2", ""):
        item, posted, k = load(date, slot), load_posted(date), kind(slot)
        if not item or item.get("error") or not item.get("video") or k in posted:
            continue
        if at < dt.time.fromisoformat(post_time(cfg, slot)):
            continue
        if not item.get("approved"):
            print(f"Malayalam explainer{slot} for {date} is waiting for approval")
            continue
        if dry_run:
            print(f"[dry run] would post {k} on {ml.get('handle')}\n---\n{item['caption']}\n---")
            continue
        token = "".join(os.environ.get("IG_ACCESS_TOKEN_DECODE", "").split())
        if not token:
            print(f"  ! {k} not posted: the IG_ACCESS_TOKEN_DECODE secret is missing")
            return 1
        ig = Instagram(host=cfg.instagram.get("graph_host", "graph.instagram.com"),
                       version=cfg.instagram.get("api_version", "v26.0"), token=token,
                       user_id=str(ml.get("ig_user_id", "")))
        opts = {"share_to_feed": True, "trial": None, "audio_name": "Concept decoded · Decode CA CMA"}
        if item.get("thumb_ms"):
            opts["thumb_offset"] = int(item["thumb_ms"])
        try:
            m = re.search(r"ref (\S+)\s*$", item.get("caption", ""))
            ref = m.group(1) if m else f"{k}-{item['date'].replace('-', '')[2:]}"   # a remake has its own ref
            already = ig.find_by_ref(ref)
            if already:
                result = {"media_id": already["id"], "permalink": already.get("permalink", ""), "note": "found existing post"}
            else:
                result = ig.post_reel(video_urls(batch_dir(date) / item["video"], cfg.instagram), item["caption"], **opts)
            result["posted_at"] = cfg.now().isoformat(timespec="seconds")
            result["account"] = ml.get("handle")
            posted[k] = result
            save_posted(date, posted)
            print(f"  ✓ posted {k}: {result.get('permalink')}")
        except Exception as exc:  # noqa: BLE001
            print(f"  ✗ {k} failed: {str(exc)[:300]}")
            code = 1
    return code
