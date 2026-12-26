"""Daily നാട്ടിലെ കണക്ക് episode for Decode CA CMA.

  make  — picks the next topic from stories/kanakku/topics.json, Claude writes the episode (scenes, cover,
          caption), a second Claude pass re-does every calculation and checks the concept; one rewrite if it
          finds problems, otherwise the day is skipped. Then renders the video (Gemini voice) and the cover.
  post  — posts today's rendered episode at the scheduled time, with the designed cover. Never twice.

State: stories/kanakku/daily.json  {"days": {date: {"episode", "topic", "status"}}}
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys

from .config import ROOT, Config

BASE = ROOT / "stories" / "kanakku"
STATE = BASE / "daily.json"
_AUTO = False
KINDS = {"coldopen", "hook", "card", "question", "formula", "dots", "bar", "exam", "end"}

WRITE_TOOL = {
    "name": "submit_episode",
    "description": "Submit the finished episode.",
    "input_schema": {
        "type": "object",
        "properties": {
            "slug": {"type": "string", "description": "short ascii id, e.g. tea_shop"},
            "episode": {"type": "object", "description": "The episode JSON exactly in the format of the example"},
            "caption": {"type": "string", "description": "Instagram caption in Malayalam (English terms allowed), "
                                                         "with 5-9 hashtags at the end. No 'ref' line."},
        },
        "required": ["slug", "episode", "caption"],
    },
}

CHECK_TOOL = {
    "name": "submit_review",
    "description": "Submit your review of the episode.",
    "input_schema": {
        "type": "object",
        "properties": {
            "calculations": {"type": "array", "items": {"type": "string"},
                             "description": "Each calculation in the episode as 'expression = result', e.g. '75,000 ÷ 50 = 1,500'"},
            "problems": {"type": "array", "description": "Every problem found. Empty if none.",
                         "items": {"type": "object", "properties": {
                             "issue": {"type": "string"},
                             "serious": {"type": "boolean", "description": "true for a wrong number, a wrong or "
                                         "misleading concept, formula or law, a narration/screen mismatch, a film "
                                         "detail likely untrue, or a step a beginner could not follow. Style, wording "
                                         "and nice-to-haves are false."}},
                             "required": ["issue", "serious"]}},
            "verdict": {"type": "string", "enum": ["ok", "fix"]},
        },
        "required": ["calculations", "problems", "verdict"],
    },
}


def _state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {"days": {}}


def _save(st: dict) -> None:
    STATE.write_text(json.dumps(st, indent=1, ensure_ascii=False))


def _assets() -> list[str]:
    return sorted(p.name for p in (BASE / "assets").glob("*.png"))


def _system() -> str:
    example = (BASE / "shawarma.json").read_text()
    return f"""You write one episode of "നാട്ടിലെ കണക്ക്", a daily ~60 second Instagram reel on the Malayalam channel
Decode CA CMA (@decodecacma). Audience: CA / CMA students in Kerala. Each episode takes a real-life Kerala money
situation and answers it with ONE CA/CMA concept, ending on an Exam card students save.

MALAYALAM FILM EPISODES: when the topic names a famous Malayalam comedy film, build the episode around that
film's business and its characters (name the film and the characters; everyone in Kerala knows them). Use only the
premise given in the topic, never invent other plot details. Say clearly that the numbers are our own illustration
("നമുക്ക് ഒന്ന് കണക്ക് കൂട്ടി നോക്കാം"). Quote at most one famous short dialogue (6 words or fewer), never longer exchanges; never name the
actors, and never try to picture the characters: use emoji objects (🐄 🥛 🚌 🍪 🎭 📷) and generic emoji people.
Light, fond humour about the characters is welcome; keep it respectful.
Avoid ideas other Malayalam commerce channels have already made (e.g. Learn with Lukman's Dasan-Vijayan farm,
pepper farming, bike depreciation, turf break-even): find a fresh angle.

SUBJECTS: costing, FM, taxation and financial accounting only (no business law).

MAKE IT INTERESTING: tell it as a story with the film's characters: what they want, what goes wrong, a funny moment,
then "നമുക്ക് കണക്ക് നോക്കാം". Fond, light humour in the narration (the characters' over-confidence, their plans,
their excuses). Every scene should make the viewer want the next one.

MOST IMPORTANT: the viewer must UNDERSTAND. Teach like a patient teacher to a first-year student who has never heard
the term. Length is not a problem; clarity is.
- Before any number or section, say in plain Malayalam what the idea means, with an everyday Kerala comparison.
- One small step per scene. Never two new ideas in one scene. No jumps: every number is explained the first time.
- After the main result, a "question" scene that says the lesson in one simple sentence (ലളിതമായി പറഞ്ഞാൽ…).
- For law and tax: name the section, explain it in simple words, then apply it to the film situation step by step,
  then the conclusion. For numbers topics: build the numbers slowly.

STRUCTURE:
1. "coldopen": the film moment and the surprising question. May open with ONE famous short dialogue from the film
   (at most 6 words, in quotes) as a meme reference. from/to/unit only when there is a real number twist
   (e.g. 50 -> 84); otherwise leave them out and give "tag": a short answer teaser (e.g. "Contract Act s.19").
2. "hook": the film situation in plain words (who, what happened).
3. "question" scene: what the idea/term means, in simple words.
4-9. step-by-step teaching scenes ("card", "formula", "dots", "bar", "question"), one step each, building to the
   answer. One open loop ("പക്ഷേ ഇവിടെ ഒരു twist ഉണ്ട്…") before the key step.
10. "question": the lesson in one simple sentence.
11. "exam": 4-6 rows: the rule/formula/section and the episode's answer in one green row. Correct as per the
   current ICAI/ICMAI syllabus and current law.
12. "end": one call to action.
Total 16-24 narration lines, about 1,200-1,800 Malayalam characters (~80-110 s). 1-3 lines per scene, each line
under 140 characters. Short on-screen headers (under 30 characters).

LANGUAGE: natural spoken Kerala Malayalam, friendly teacher. Keep CA/CMA terms in English (contribution,
break-even, fixed cost, depreciation, residential status…). In "say" write numbers as Malayalam words (so the
voice reads them well); on screen ("text", "right", "header", titles) use digits with ₹ and Indian commas.
No emoji and no arrow symbols (→ ↑ ↓) in any on-screen text; write 'vs' or words instead. The person gets a Kerala name (vary it: e.g. Shaji, Rasheed, Biju, Sreeja,
Fathima, Thomas, Anil, Lakshmi); never use the name Rahul.

FORMAT: exactly the JSON format of the example below (same keys). Scene kinds and their fields:
- coldopen: title1, title2, image, h, compare_at, and either from, to, unit (numbers) or tag
- hook: title1, title2, hero, tag_small, tag, tag_at
- card: header, items[] each either {{at, image, h, shake?}} or {{at, left, right, style?: good|bad|total, size?,
  count_to? (with "{{n}}" in right)}}; at most 5 items
- formula: header, items[] {{at, y, text, size?, color?, box?, count_to?}}; y between 650 and 1400, 150+ apart
- dots: header, icon, count (<= 96), base?, cols (<= 12), size, col_gap, row_gap, top, at, extra_at, extra_delay,
  label, label_bg, label_at, label_y, items[] (as formula)
- bar: header, caption, total, split, a_label, b_label, a_at, b_at, b_color?, items[] (y about 1220-1380)
- question: text
- exam: title, rows[] {{at, text, color?}}
- end: lines_shown (3 short lines), hero
Every scene has "lines": [{{"who": "narrator", "say": "..."}}]. "at" = index of the line in that scene when the
item appears (0, 1, 2). Colours: green [36,140,84], red [200,60,50], blue [34,86,170].
Also include "cover": {{"line1", "line2", "hero", "from", "to", "unit"}} (thumbnail; line2 is the hook question).

PICTURES (image / hero / icon): either a file from this list: {", ".join(_assets())}
or a Noto emoji written as "emoji:☕". A hero may be a list of two, e.g. ["emoji:🧔🏽", "emoji:☕"] (a person
with skin tone 🏽 + their business). Use pictures that fit the story; emoji are the default.

Keep the narrator "cast" exactly as in the example. Write "series": "നാട്ടിലെ കണക്ക് · Decode CA CMA".

EXAMPLE EPISODE:
{example}
"""


def _split_long(scenes: list) -> None:
    """A narration line over 140 characters is split at a sentence end into two lines; later items move with it."""
    for s in scenes:
        i = 0
        while i < len(s.get("lines") or []):
            say = s["lines"][i].get("say", "")
            if len(say) > 140 and len(s["lines"]) < 4:
                cuts = [m.end() for m in re.finditer(r"[.?!।]\s+", say)]
                cut = min(cuts, key=lambda c: abs(c - len(say) / 2)) if cuts else None
                if cut is None:
                    commas = [m.end() for m in re.finditer(r",\s+", say)]
                    cut = min(commas, key=lambda c: abs(c - len(say) / 2)) if commas else None
                if cut:
                    s["lines"][i:i + 1] = [dict(s["lines"][i], say=say[:cut].strip()),
                                           dict(s["lines"][i], say=say[cut:].strip())]
                    for it in s.get("items", []) + s.get("rows", []):
                        if isinstance(it.get("at"), int) and it["at"] > i:
                            it["at"] += 1
                    for key in ("tag_at", "compare_at", "label_at", "extra_at", "a_at", "b_at"):
                        if isinstance(s.get(key), int) and s[key] > i:
                            s[key] += 1
            i += 1


def _validate(ep: dict) -> list[str]:
    errs = []
    scenes = ep.get("scenes") or []
    _split_long(scenes)
    for s in scenes:                      # small slips fixed in place: an item timed to a line that doesn't exist
        last = max(0, len(s.get("lines") or []) - 1)
        for it in s.get("items", []) + s.get("rows", []):
            if isinstance(it.get("at"), int) and it["at"] > last:
                it["at"] = last
        for key in ("tag_at", "compare_at", "label_at", "extra_at", "a_at", "b_at"):
            if isinstance(s.get(key), int) and s[key] > last:
                s[key] = last
    if not 8 <= len(scenes) <= 15:
        errs.append(f"{len(scenes)} scenes; need 9-14")
    if scenes and scenes[0].get("kind") != "coldopen":
        errs.append("first scene must be coldopen")
    if scenes and scenes[-1].get("kind") != "end":
        errs.append("last scene must be end")
    if not any(s.get("kind") == "exam" for s in scenes):
        errs.append("no exam scene")
    assets = set(_assets())

    def pic_ok(p):
        if isinstance(p, list):
            return all(pic_ok(x) for x in p)
        return isinstance(p, str) and (p.startswith("emoji:") and len(p) > 6 or p in assets)

    nlines, chars = 0, 0
    for i, s in enumerate(scenes):
        k = s.get("kind")
        if k not in KINDS:
            errs.append(f"scene {i}: unknown kind {k}")
            continue
        lines = s.get("lines") or []
        if not 1 <= len(lines) <= 4:
            errs.append(f"scene {i}: {len(lines)} lines")
        for ln in lines:
            if ln.get("who") != "narrator" or not ln.get("say"):
                errs.append(f"scene {i}: bad line {ln}")
            chars += len(ln.get("say", ""))
            if len(ln.get("say", "")) > 170:
                errs.append(f"scene {i}: a narration line has {len(ln['say'])} characters; keep each line under 120 "
                            "(split it into two lines)")
        nlines += len(lines)
        for key in ("image", "hero", "icon"):
            if key in s and not pic_ok(s[key]):
                errs.append(f"scene {i}: picture {s[key]!r} not available")
        for it in s.get("items", []) + s.get("rows", []):
            if it.get("at", 0) >= max(1, len(lines)):
                errs.append(f"scene {i}: item 'at' {it.get('at')} but only {len(lines)} lines")
            if "image" in it and not pic_ok(it["image"]):
                errs.append(f"scene {i}: picture {it['image']!r} not available")
        need = {"coldopen": ["title1", "title2", "image"], "hook": ["title1", "title2", "hero"],
                "card": ["items"], "formula": ["items"], "dots": ["icon", "count"], "bar": ["total", "split"],
                "question": ["text"], "exam": ["title", "rows"], "end": ["lines_shown"]}[k]
        for f in need:
            if f not in s:
                errs.append(f"scene {i} ({k}): missing {f}")
        if k == "dots" and (s.get("count", 0) > 96 or s.get("cols", 4) > 12):
            errs.append(f"scene {i} (dots): count is {s.get('count')} and cols {s.get('cols')}; count must be at most 96 "
                        "and cols at most 12 — if the real number is bigger, let each dot stand for 10 or 100 and say so "
                        "in the label")
    if not 14 <= nlines <= 26:
        errs.append(f"{nlines} narration lines; need 16-24")
    if not 1000 <= chars <= 2300:
        errs.append(f"{chars} narration characters; need 1,200-1,800 (about 80-110 seconds)")
    cv = ep.get("cover") or {}
    for f in ("line1", "line2", "hero"):
        if f not in cv:
            errs.append(f"cover: missing {f}")
    if "hero" in cv and not pic_ok(cv["hero"]):
        errs.append("cover hero not available")
    return errs


def _review(cfg, ep: dict, topic: dict) -> dict:
    from .generator import call_checker
    system = ("You review a short educational reel script for CA/CMA students before it is published. "
              "Recompute each calculation in it and list them. Check the concept, formulas and any law against the "
              "current ICAI/ICMAI syllabus and current Indian law. Check that each narration line matches what is on "
              "screen, and that numbers said in Malayalam words equal the digits on screen. Also judge clarity: would a "
              "first-year CA/CMA Foundation student who has never heard the term follow every step? A jump, an "
              "unexplained term or number, or a confusing comparison is SERIOUS. Minor style points are not problems.")
    user = f"Topic: {topic['topic']}\nConcept: {topic['concept']}\nFilm (if any): {topic.get('film', '-')}. Flag any plot detail beyond the topic's premise that you are not sure is true to the film.\n\nEpisode JSON:\n{json.dumps(ep, ensure_ascii=False, indent=1)}"
    return call_checker(cfg, system, user, CHECK_TOOL, max_tokens=4000)


def _write(cfg, topic: dict, feedback: str = "") -> dict:
    from .generator import _call_claude
    user = (f"Today's topic: {topic['topic']}\nConcept to teach: {topic['concept']} ({topic['paper']}).\n"
            + (f"Film: {topic['film']}.\n" if topic.get("film") else "") +
            "Use realistic Kerala numbers that divide cleanly. Make the cold open genuinely surprising.")
    if feedback:
        user += f"\n\nA reviewer found these problems in your last draft; fix all of them:\n{feedback}"
    return _call_claude(cfg.models.get("writer", "claude-sonnet-5-5"), _system(), user, WRITE_TOOL, max_tokens=12000)


def make(date: dt.date) -> int:
    cfg = Config()
    if _AUTO and cfg.now().hour >= 18:          # a late-firing afternoon run prepares tomorrow instead
        date = date + dt.timedelta(days=1)
    st = _state()
    day = st["days"].get(date.isoformat())
    if day and day.get("status") in ("rendered", "posted"):
        print(f"{date}: already {day['status']} ({day['episode']})")
        return 0
    if day and day.get("status") == "held" and day.get("runs", 1) >= 3:
        print(f"{date}: held after {day['runs']} runs: {day.get('why', '')[:300]}")
        return 0
    runs = (day or {}).get("runs", 0) + 1
    used = {d["topic"] for k, d in st["days"].items() if k != date.isoformat()} | {"auto_rickshaw", "shawarma"}
    topics = [t for t in json.loads((BASE / "topics.json").read_text()) if t["id"] not in used]
    if not topics:
        print("topic bank used up: add topics to stories/kanakku/topics.json")
        return 1
    topic = topics[0]
    print(f"{date}: {topic['id']}")
    feedback, ok = "", False
    history: list[str] = []
    format_retries = 2
    attempt = 0
    while attempt < 5:
        attempt += 1
        out = _write(cfg, topic, feedback)
        ep = out["episode"]
        if isinstance(ep, str):
            ep = json.loads(ep)
        ep.setdefault("series", "നാട്ടിലെ കണക്ക് · Decode CA CMA")
        ep["cast"] = json.loads((BASE / "shawarma.json").read_text())["cast"]
        errs = _validate(ep)
        if errs:
            print("  format problems:", errs)
            feedback = "\n".join(errs + history)
            if format_retries > 0:
                format_retries -= 1
                attempt -= 1
            continue
        rv = _review(cfg, ep, topic)
        probs = [p if isinstance(p, dict) else {"issue": str(p), "serious": True} for p in (rv.get("problems") or [])]
        serious = [p["issue"] for p in probs if p.get("serious")]
        print(f"  review: {len(serious)} serious, {len(probs) - len(serious)} minor: {serious}")
        if not serious:
            ok = True
            break
        history += [f"- {x}" for x in serious]
        feedback = "Fix these, and do not bring back any problem listed from earlier drafts:\n" + "\n".join(history)
    if not ok:
        st["days"][date.isoformat()] = {"topic": topic["id"], "status": "held", "why": feedback[:1500], "runs": runs}
        _save(st)
        print("held: problems remain, nothing will be posted today")
        return 0
    slug = re.sub(r"[^a-z0-9_]", "", str(out.get("slug") or topic["id"]).lower()) or topic["id"]
    name = f"d{date:%Y%m%d}_{slug}"
    (BASE / f"{name}.json").write_text(json.dumps(ep, ensure_ascii=False, indent=1))
    ref = f"kanakku-{date:%Y%m%d}-{slug}"
    (BASE / f"{name}.caption.txt").write_text(out["caption"].strip() + f"\n\nref {ref}\n")
    from . import kanakku
    res = kanakku.render(name)
    kanakku.cover(name)
    st["days"][date.isoformat()] = {"episode": name, "topic": topic["id"], "status": "rendered",
                                    "seconds": res.get("seconds")}
    _save(st)
    print(f"rendered {name}: {res}")
    return 0


def post(date: dt.date) -> int:
    cfg = Config()
    if _AUTO and not (17 <= cfg.now().hour <= 22):   # GitHub can fire the 18:00 job hours late: never post after 23:00
        print(f"{cfg.now():%H:%M} IST is outside the posting window (17:00-23:00); not posting")
        return 0
    st = _state()
    day = st["days"].get(date.isoformat())
    if not day or day.get("status") != "rendered":
        print(f"{date}: nothing to post ({day and day.get('status')})")
        return 0
    from . import kanakku
    code = kanakku.post(day["episode"])
    rec = json.loads((BASE / "posted.json").read_text()) if (BASE / "posted.json").exists() else {}
    if day["episode"] in rec:
        day["status"] = "posted"
        day["permalink"] = rec[day["episode"]].get("permalink")
        _save(st)
    return code


if __name__ == "__main__":   # python -m mcq_agent.kanakku_daily make|post [YYYY-MM-DD]
    cfg = Config()
    if not (cfg.raw.get("kanakku") or {}).get("enabled", True):
        print("kanakku.enabled is false in config.yaml")
        sys.exit(0)
    _AUTO = not (len(sys.argv) > 2 and sys.argv[2])     # scheduled run (no date given)
    d = dt.date.fromisoformat(sys.argv[2]) if not _AUTO else cfg.now().date()
    sys.exit(make(d) if sys.argv[1] == "make" else post(d))
