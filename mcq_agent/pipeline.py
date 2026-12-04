"""The four jobs: prepare a day's batch, re-render it, regenerate one MCQ, publish what's due."""

from __future__ import annotations

import copy
import datetime as dt
import json
import traceback
from pathlib import Path

from . import batch as B
from .caption import alt_texts, build_caption, build_concept_caption, build_reel_caption, concept_alt_texts, post_ref
from .config import ROOT, Config, batch_dir
from .render import Renderer, contact_sheet

CONCEPT = "concept"     # id of the concept note in commands, posted.json and the report
REEL = "reel"           # id of the MCQ reel of the day
EXPLAINER = "explainer" # id of the cartoon explainer reel (takes the reel's slot; the MCQ reel is its backup)
CONCEPT2, EXPLAINER2 = "concept2", "explainer2"     # the day's second note and its video
NEWS = "news"           # the nightly news carousel
PYQ, COUNTDOWN = "pyq", "countdown"     # PYQ of the day (2 slides) and the exam countdown Story
EXTRAS = (CONCEPT, REEL, EXPLAINER, CONCEPT2, EXPLAINER2, NEWS, PYQ, COUNTDOWN)
CONCEPTS, EXPLAINERS = (CONCEPT, CONCEPT2), (EXPLAINER, EXPLAINER2)


def slot_of(key: str) -> str:
    """"2" for the second note/video of the day ("concept2", "explainer2"), else ""."""
    return "2" if key in (CONCEPT2, EXPLAINER2) else ""


def _new_item(cfg: Config, course: dict, date: dt.date) -> dict:
    paper = cfg.paper_for(course, date)
    return {"course_id": course["id"], "paper_code": paper["code"], "paper_name": cfg.paper_title(paper)}


def _sign(cfg: Config, item: dict) -> None:
    """Puts the paper's author on the MCQ (authors.show_on_mcqs); redraws pick up config changes too."""
    if cfg.authors.get("show_on_mcqs"):
        paper = cfg.find_paper(item["course_id"], item.get("paper_code", ""), item.get("paper_name", ""))
        item["author"] = cfg.author_for(paper or {})
    else:
        item.pop("author", None)


def concept_link(course_id: str, date: dt.date) -> dict | None:
    """Yesterday's concept note (either of them), if it was for this course: today's MCQ then tests it."""
    for slot in ("", "2"):
        c = B.load_concept(date - dt.timedelta(days=1), slot)
        if c and c.get("course_id") == course_id and c.get("topic") and not c.get("error"):
            return c
    return None


def _fill_item(cfg: Config, course: dict, date: dt.date, instruction: str = "") -> dict:
    from .generator import write_mcq

    paper = cfg.paper_for(course, date)
    item = _new_item(cfg, course, date)
    link = None if instruction else concept_link(course["id"], date)
    mcq = write_mcq(cfg, course, paper, date, B.recent_items(course["id"], date), instruction, link)
    item.update(mcq)
    if link:
        item["linked_concept"] = link["topic"]
    return item


def _finish(cfg: Config, renderer: Renderer, item: dict, date: dt.date) -> None:
    out = batch_dir(date)
    _sign(cfg, item)
    res = renderer.render_item(item, date, out)
    item["images"] = res["images"]
    item["fit_notes"] = res["fit_notes"]
    item["caption"] = build_caption(cfg, item, date)
    item.pop("story", None)
    if cfg.stories.get("enabled") and cfg.stories.get("mcqs", True):
        name = f"{item['course_id']}_story.jpg"
        try:                                    # a Story is a bonus: never let it stop the MCQ
            if renderer.render_story(item, date, out / name):
                item["story"] = name
        except Exception as exc:  # noqa: BLE001
            print(f"  ! no Story for {item['course_id']}: {exc}")
    item.pop("answer_story", None)
    if cfg.stories.get("mcq_only"):
        from .render import mcq_answer_story
        name = f"{item['course_id']}_answer_story.jpg"
        try:
            mcq_answer_story(out / item["images"]["answer"], out / name, cfg.course(item["course_id"]),
                             item["correct"], cfg.brand.get("handle", "").strip())
            item["answer_story"] = name
        except Exception as exc:  # noqa: BLE001 - the answer slide itself is the fallback
            print(f"  ! no answer Story for {item['course_id']}: {exc}")
    set_hold(item)


def tomorrows_mcq(course_id: str, date: dt.date) -> dict | None:
    """Tomorrow's MCQ for the course, if it is already written (a day prepared ahead)."""
    nxt = B.load_batch(date + dt.timedelta(days=1))
    m = B.find_item(nxt, course_id) if nxt else None
    return m if m and m.get("topic") and not m.get("error") else None


def _concept_paper(cfg: Config, item: dict) -> dict:
    return (cfg.find_paper(item["course_id"], item["paper_code"], item["paper_name"])
            or {"code": item["paper_code"], "name": item["paper_name"]})


def _concept_base(cfg: Config, date: dt.date, slot: str = "") -> dict:
    course = cfg.concept_course(date, slot)
    paper = cfg.concept_paper(date, slot)
    m = tomorrows_mcq(course["id"], date) if cfg.mcqs_post else None   # MCQs off: the writer picks freely
    if cfg.law_focus_paper(course, date):   # law focus: the law paper, whatever tomorrow's MCQ tests
        m = None
    if m:   # tomorrow's MCQ is already written: the note teaches its topic, from its paper
        paper = cfg.find_paper(course["id"], m.get("paper_code", ""), m.get("paper_name", "")) or paper
    base = {"kind": CONCEPT + slot, "course_id": course["id"], "paper_code": paper["code"],
            "paper_name": cfg.paper_title(paper), "author": cfg.author_for(paper)}
    if m:
        base["linked_mcq"] = m["topic"]
    return base


def _make_concept(cfg: Config, renderer: Renderer, date: dt.date, instruction: str = "", topic: str = "",
                  sample: bool = False, slot: str = "") -> dict:
    from .concept import write_concept

    item = _concept_base(cfg, date, slot)
    if sample:
        with open(ROOT / "samples" / "sample_concept.json", encoding="utf-8") as fh:
            samples = json.load(fh)["items"]
        pick = next((x for x in samples if x["course_id"] == item["course_id"]), samples[0])
        item.update(copy.deepcopy(pick))           # the sample's own course and paper, so they match its text
        item["kind"] = CONCEPT + slot
        papers = cfg.course(item["course_id"])["papers"]
        paper = next((x for x in papers if x["code"] == item.get("paper_code")), {"code": "", "name": ""})
        item["author"] = cfg.author_for(paper)
    else:
        course, paper = cfg.course(item["course_id"]), _concept_paper(cfg, item)
        near = B.concepts_near(date, skip=f"concept{slot}.json")   # every course's concepts this month, the day's other note too
        if not topic and not instruction:
            topic = item.get("linked_mcq", "")
            if any(B.same_topic(topic, t) for t in near):
                print(f"  • '{topic}' was already a concept this month; choosing another")
                topic = ""
        recent = B.recent_concepts(course["id"], date) + [t for t in near if t not in B.recent_concepts(course["id"], date)]
        note = write_concept(cfg, course, paper, date, recent, instruction, topic,
                             fit_check=lambda draft: renderer.measure_concept({**item, **draft}, date))
        item.update(note)
    _finish_concept(cfg, renderer, item, date)
    return item


def _finish_concept(cfg: Config, renderer: Renderer, item: dict, date: dt.date) -> None:
    slot = slot_of(item.get("kind") or CONCEPT)
    res = renderer.render_concept(item, date, batch_dir(date))
    item["images"] = res["images"]
    item["fit_notes"] = res["fit_notes"]
    item["fit"] = res["fit"]
    item["caption"] = build_concept_caption(cfg, item, date)
    pdf = batch_dir(date) / f"concept{slot}.pdf"
    if pdf.exists():
        pdf.unlink()                            # the slides changed: the PDF for comment DMs is made again
    if item["images"] and not item.get("error"):
        try:
            from .replies import concept_pdf
            B.save_concept(date, item, slot)
            concept_pdf(date, slot)
        except Exception as exc:  # noqa: BLE001 - the PDF is a bonus
            print(f"  ! no PDF of the concept note: {exc}")
    item.pop("story", None)
    if cfg.stories.get("enabled") and cfg.stories.get("concept", True) and item["images"]:
        try:
            from .render import concept_story
            concept_story(batch_dir(date) / item["images"][0], batch_dir(date) / f"concept{slot}_story.jpg",
                          cfg.course(item["course_id"]), cfg.brand.get("handle", ""))
            item["story"] = f"concept{slot}_story.jpg"
        except Exception as exc:  # noqa: BLE001
            print(f"  ! no Story for the concept note: {exc}")
    set_hold(item)


def _concept_error(cfg: Config, date: dt.date, exc: Exception, slot: str = "") -> dict:
    item = _concept_base(cfg, date, slot)
    item["error"] = str(exc)[:500]
    return item


def auto_hold_reason(item: dict) -> str:
    """A serious problem that should stop an MCQ from posting until you look at it."""
    if item.get("serious"):
        return item.get("serious_reason") or "The checker could not confirm the answer key"
    if any("cut off" in n for n in item.get("fit_notes", [])):
        return "The text is too long and gets cut off on the image"
    return ""


def set_hold(item: dict) -> None:
    if item.get("held_by_you"):
        item["hold"], item["hold_reason"] = True, "You put this on hold"
    else:
        reason = auto_hold_reason(item)
        item["hold"], item["hold_reason"] = bool(reason), reason


def prepare(cfg: Config, date: dt.date, course_ids: list[str] | None = None, sample: bool = False) -> dict:
    """Writes queue/DATE/mcqs.json with both images per course, then the day's concept note
    (queue/DATE/concept.json, 4 images), the MCQ reel (queue/DATE/reel.json + reel.mp4) and the
    cartoon explainer of the concept (queue/DATE/explainer.json + explainer.mp4).
    `course_ids` may include "concept", "reel" and "explainer"; with only those, the MCQs are left as they are."""
    # sample runs always include a concept note and a reel (if switched on), so you can see them before the start date
    concept_due = cfg.concept_due(date) or (sample and bool(cfg.concepts.get("enabled")))
    reel_due = cfg.reel_due(date) or (sample and bool(cfg.reels.get("enabled")))
    want_concept = concept_due and (not course_ids or CONCEPT in course_ids)
    want_reel = reel_due and (not course_ids or REEL in course_ids)
    explainer_due = cfg.explainer_due(date) or (sample and bool(cfg.explainer.get("enabled")))
    want_explainer = explainer_due and (not course_ids or EXPLAINER in course_ids)
    want_concept2 = cfg.concept_due(date, "2") and not sample and (not course_ids or CONCEPT2 in course_ids)
    want_explainer2 = cfg.explainer_due(date, "2") and not sample and (not course_ids or EXPLAINER2 in course_ids)
    ids = [c for c in (course_ids or cfg.mcq_course_ids(date)) if c not in EXTRAS]
    if course_ids and not ids:          # only the concept notes, the reel and/or the explainers
        if not (want_concept or want_reel or want_explainer or want_concept2 or want_explainer2):
            raise SystemExit(f"Nothing to add on {date}: check enabled and start_date under concepts, reels "
                             "and explainer in config.yaml.")
        with Renderer(cfg) as r:
            if want_concept:
                _prepare_concept(cfg, r, date, sample)
            if want_concept2:
                _prepare_concept(cfg, r, date, sample, "2")
            if want_reel:
                _prepare_reel(cfg, r, date)
        if want_explainer:
            _prepare_explainer(cfg, date, sample)
        if want_explainer2:
            _prepare_explainer(cfg, date, slot="2")
        return B.load_batch(date) or {"date": date.isoformat(), "items": []}
    existing = B.load_batch(date) or {"date": date.isoformat(), "items": []}
    batch = {"date": date.isoformat(), "day": cfg.day_number(date), "status": "pending_review",
             "approved": False, "created_at": cfg.now().isoformat(timespec="seconds"),
             "items": [it for it in existing["items"] if it["course_id"] not in ids]}
    samples = {}
    if sample:
        with open(ROOT / "samples" / "sample_batch.json", encoding="utf-8") as fh:
            samples = {it["course_id"]: it for it in json.load(fh)["items"]}

    with Renderer(cfg) as r:
        for cid in ids:
            course = cfg.course(cid)
            try:
                if sample:
                    if cid not in samples:
                        raise RuntimeError(f"no sample MCQ for {cid}")
                    item = copy.deepcopy(samples[cid])
                else:
                    item = _fill_item(cfg, course, date)
                _finish(cfg, r, item, date)
                print(f"  ✓ {course['name']}: {item['topic']} (answer {item['correct']})")
            except Exception as exc:  # keep going; the reviewer can /regen this one
                traceback.print_exc()
                item = _new_item(cfg, course, date)
                item["error"] = str(exc)[:500]
                print(f"  ✗ {course['name']}: {exc}")
            batch["items"].append(item)
        order = {cid: i for i, cid in enumerate(cfg.course_ids())}
        batch["items"].sort(key=lambda it: order.get(it["course_id"], 99))
        B.save_batch(date, batch)
        if want_concept:
            _prepare_concept(cfg, r, date, sample)
        if want_concept2:
            _prepare_concept(cfg, r, date, sample, "2")
        if want_reel:
            _prepare_reel(cfg, r, date)
    if want_explainer:
        _prepare_explainer(cfg, date, sample)
    if want_explainer2:
        _prepare_explainer(cfg, date, slot="2")

    _preview(date, batch)
    return batch


def _prepare_concept(cfg: Config, r: Renderer, date: dt.date, sample: bool, slot: str = "") -> dict:
    label = "Concept note" + (" 2" if slot else "")
    try:
        item = _make_concept(cfg, r, date, sample=sample, slot=slot)
        print(f"  ✓ {label} ({cfg.course(item['course_id'])['name']}): {item['topic']}")
    except Exception as exc:  # keep going; the reviewer can /regen concept
        traceback.print_exc()
        item = _concept_error(cfg, date, exc, slot)
        print(f"  ✗ {label}: {exc}")
    B.save_concept(date, item, slot)
    return item


def _prepare_reel(cfg: Config, r: Renderer, date: dt.date) -> dict | None:
    """Makes (or remakes) the day's reel from its MCQs. Never touches a reel that is already posted."""
    from .reel import make_reel

    if REEL in B.load_posted(date):
        print("  • The reel is already posted; leaving it as it is")
        return B.load_reel(date)
    old = B.load_reel(date) or {}
    try:
        batch = B.load_batch(date)
        if not batch:
            raise RuntimeError(f"no MCQs for {date}")
        item = make_reel(cfg, r, batch, date)
        print(f"  ✓ Reel ({cfg.course(item['course_id'])['name']}): {item['topic']}")
    except Exception as exc:  # the MCQs still post; the report shows the reel failed
        traceback.print_exc()
        ids = cfg.reel_courses()
        item = {"kind": REEL, "course_id": old.get("course_id") or ids[cfg.reel_course_index(date)], "error": str(exc)[:500]}
        print(f"  ✗ Reel: {exc}")
    if old.get("held_by_you"):
        item["held_by_you"] = True
    set_hold(item)
    B.save_reel(date, item)
    return item


def _prepare_explainer(cfg: Config, date: dt.date, sample: bool = False, instruction: str = "",
                       new_script: bool = False, slot: str = "") -> dict | None:
    """Makes (or remakes) the day's cartoon explainer from its concept note. A script that was written
    but not drawn (e.g. the drawing failed) is drawn again without asking Claude. Never touches an
    explainer that is posted, or a day whose MCQ reel already took the slot."""
    from . import explainer as X

    key = EXPLAINER + slot
    posted = B.load_posted(date)
    if key in posted or (not slot and REEL in posted):
        print(f"  • That reel is already posted; leaving {key} as it is")
        return X.load(date, slot)
    old = X.load(date, slot) or {}
    concept = B.load_concept(date, slot)
    script = None
    try:
        if sample:
            script = X.sample_script(cfg)
            concept = script["concept"]            # the sample shows its own concept
        elif not concept or concept.get("error"):
            raise RuntimeError(f"no concept note for {date}")
        if not sample and not new_script and not instruction and old.get("script") and old.get("concept_topic") == concept.get("topic"):
            script = {**old["script"], **{k: old[k] for k in ("checked", "serious", "serious_reason", "check_notes",
                                                                 "attempts", "reviewer_note") if k in old}}
        if script is None:
            from .cartoon_scenes import TEMPLATES  # noqa: F401  (fails early if the drawing code is broken)
            from .story_video import render  # noqa: F401
            course = cfg.course(concept["course_id"])
            paper = _concept_paper(cfg, concept)
            script = X.write_script(cfg, concept, course, paper, date, instruction)
        item = X.make(cfg, date, concept, script=script, slot=slot)
        print(f"  ✓ Explainer{' 2' if slot else ''} ({cfg.course(item['course_id'])['name']}): {item['topic']} · {item['seconds']:g} s")
    except Exception as exc:  # the MCQ reel posts in its place; the report says why
        traceback.print_exc()
        item = {"kind": key, "course_id": (concept or {}).get("course_id") or old.get("course_id", ""),
                "topic": (concept or {}).get("topic", ""), "concept_topic": (concept or {}).get("topic", ""),
                "error": str(exc)[:500]}
        if script:                      # keep the written script: the next run only draws it again
            item["script"] = {k: script[k] for k in X.SCRIPT_KEYS if k in script}
            for k in ("checked", "serious", "serious_reason", "check_notes", "attempts", "reviewer_note"):
                if k in script:
                    item[k] = script[k]
        print(f"  ✗ Explainer: {exc}")
    if old.get("held_by_you"):
        item["held_by_you"] = True
    set_hold(item)
    X.save(date, item, slot)
    return item


def rerender(cfg: Config, date: dt.date, course_ids: list[str] | None = None) -> dict:
    """Use after hand-editing mcqs.json: redraws the images and refreshes captions."""
    batch = B.load_batch(date)
    concept = B.load_concept(date) or B.load_concept(date, "2")
    if not batch and not concept:
        raise SystemExit(f"No batch for {date}")
    with Renderer(cfg) as r:
        for item in (batch or {"items": []})["items"]:
            if item.get("error") or (course_ids and item["course_id"] not in course_ids):
                continue
            _finish(cfg, r, item, date)
            print(f"  ✓ re-rendered {item['course_id']}")
        for slot, key in (("", CONCEPT), ("2", CONCEPT2)):
            c = B.load_concept(date, slot)
            if c and not c.get("error") and (not course_ids or key in course_ids):
                _finish_concept(cfg, r, c, date)
                B.save_concept(date, c, slot)
                print(f"  ✓ re-rendered {key}")
        if batch:
            if not course_ids:
                batch["day"] = cfg.day_number(date)    # the images now show this Day number
            B.save_batch(date, batch)
            reel = B.load_reel(date)
            wanted = reel is not None or cfg.reel_due(date)
            if wanted and cfg.reels.get("enabled") and (
                    not course_ids or REEL in course_ids or (reel or {}).get("course_id") in course_ids):
                _prepare_reel(cfg, r, date)        # the reel shows an MCQ, so it is remade from the edited text
    for slot, key in (("", EXPLAINER), ("2", EXPLAINER2)):
        if course_ids and key in course_ids:
            _prepare_explainer(cfg, date, slot=slot)     # draws the saved script again (no new text)
    if batch:
        _preview(date, batch)
    return batch or {"date": date.isoformat(), "items": []}


def _not_posted(date: dt.date, course_id: str) -> None:
    if course_id in B.load_posted(date):
        raise SystemExit(f"{course_id} is already posted on Instagram for {date}; it can't be changed here. "
                         "Edit or delete the post in the Instagram app.")


def regenerate_concept(cfg: Config, date: dt.date, instruction: str = "", slot: str = "") -> dict:
    """/regen concept (or concept2): a new note on the same concept (so tomorrow's MCQ still matches),
    unless your instruction asks for something else."""
    _not_posted(date, CONCEPT + slot)
    old = B.load_concept(date, slot) or {}
    topic = "" if instruction else old.get("topic", "")
    with Renderer(cfg) as r:
        item = _make_concept(cfg, r, date, instruction, topic, slot=slot)
    B.save_concept(date, item, slot)
    print(f"  ✓ new {CONCEPT + slot}: {item['topic']}")
    from . import explainer as X
    ex = X.load(date, slot)
    if ex and ex.get("concept_topic") != item.get("topic") and EXPLAINER + slot not in B.load_posted(date):
        _prepare_explainer(cfg, date, new_script=True, slot=slot)     # the video showed the old concept
    return item


def regenerate_explainer(cfg: Config, date: dt.date, instruction: str = "", slot: str = "") -> dict:
    """/regen explainer (or explainer2): a new script and video from the note."""
    _not_posted(date, EXPLAINER + slot)
    if not slot:
        _not_posted(date, REEL)
    return _prepare_explainer(cfg, date, instruction=instruction, new_script=True, slot=slot) or {}


def regenerate_reel(cfg: Config, date: dt.date) -> dict:
    """/regen reel: remakes the reel from the day's MCQs (no new text is written)."""
    _not_posted(date, REEL)
    with Renderer(cfg) as r:
        item = _prepare_reel(cfg, r, date)
    return item or {}


def make_news(cfg: Config, date: dt.date, instruction: str = "") -> dict:
    """Tonight's news carousel (queue/DATE/news.json + news_1.jpg ...). /regen news makes it again."""
    from . import news as N
    _not_posted(date, NEWS)
    item = N.make(cfg, date, instruction)
    if not item.get("error"):
        with Renderer(cfg) as r:
            res = r.render_news(item, date, batch_dir(date))
        item.update(images=res["images"], fit_notes=res["fit_notes"])
        if res["fit_notes"] and not item.get("hold"):
            item.update(hold=True, hold_reason="a slide's text is cut off")
    N.save(date, item)
    print(f"  {'✗' if item.get('error') else '✓'} news for {date}: "
          + (item.get("error") or "; ".join(s["headline"] for s in item["stories"]))
          + (f" (on hold: {item['hold_reason']})" if item.get("hold") else ""))
    return item


def make_pyq(cfg: Config, date: dt.date, instruction: str = "") -> dict:
    """PYQ of the day (queue/DATE/pyq.json + pyq_q.jpg, pyq_a.jpg). /regen pyq picks another question."""
    from . import pyqday as Q
    _not_posted(date, PYQ)
    old = Q.load(date) or {}
    if cfg.qt_video_on(date):
        return _make_qt(cfg, date, instruction, old)
    item = Q.make(cfg, date, instruction)
    item["tried"] = sorted(set(item.get("tried") or []) | set(old.get("tried") or []))
    if not item.get("error"):
        item["image_prefix"] = PYQ
        _sign(cfg, item)
        with Renderer(cfg) as r:
            res = r.render_item(item, date, batch_dir(date))
        item.update(images=res["images"], fit_notes=res["fit_notes"])
        item["caption"] = Q.caption(cfg, item, date)
        set_hold(item)
    Q.save(date, item)
    print(f"  {'✗' if item.get('error') else '✓'} PYQ for {date}: " + (item.get("error") or f"{item['asked_in']}, {item['topic']}"))
    return item


VIDEO_ONLY = {"video", "video only", "remake video", "same question"}


def post_images(cfg: Config) -> bool:
    """instagram.post_images: false keeps image posts (notes, news, PYQ slides, MCQs) off the feed."""
    return bool(cfg.instagram.get("post_images", True))


def qt_series_no(date: dt.date, subject: str = "qt") -> int:
    """The "QT TRAP #N" number for the reel on `date`: one more than that paper's reels before it."""
    before = []
    root = batch_dir(date).parent
    for f in sorted(root.glob("*/pyq.json")):
        try:
            if dt.date.fromisoformat(f.parent.name) >= date:
                continue
            d = json.loads(f.read_text())
        except (ValueError, OSError):
            continue
        if d.get("format") == "qt_video" and not d.get("error") and (d.get("subject") or "qt") == subject:
            before.append(int((d.get("script") or {}).get("series_no") or 0))
    from .pyqday import manual_posts
    for m in manual_posts():
        if (m.get("subject") or "qt") == subject and str(m.get("date", "")) < date.isoformat():
            before.append(int(m.get("series_no") or 0))
    return max([len(before)] + before) + 1


def _make_qt(cfg: Config, date: dt.date, instruction: str, old: dict) -> dict:
    """The QT trap reel in the PYQ slot (queue/DATE/pyq.json + pyq.mp4 + pyq_cover.jpg)."""
    from . import pyqday as Q
    from . import qt_video as V
    from . import qtpuzzle as QT

    if instruction.strip().lower() in VIDEO_ONLY and old.get("script") and not old.get("error"):
        item = dict(old)                     # same question and script, only the video is made again
        item.pop("hold", None), item.pop("hold_reason", None)
    else:
        item = QT.make(cfg, date, instruction)
        item["tried"] = sorted(set(item.get("tried") or []) | set(old.get("tried") or []))
    if not item.get("error"):
        if cfg.pyq.get("sting", True):
            subj = item.get("subject") or "qt"
            item["script"]["series_no"] = (old.get("script") or {}).get("series_no") or qt_series_no(date, subj)
            item["script"].setdefault("series", f"{QT.subject(subj)['short']} TRAP")
        out = batch_dir(date)
        out.mkdir(parents=True, exist_ok=True)
        handle = cfg.brand.get("handle", "").strip()
        try:
            res = None
            if str(cfg.pyq.get("renderer", "3d")) == "3d":
                from . import qt3d
                try:
                    logo = cfg.brand.get("logo") or ""
                    res = qt3d.render(item["script"], out / "pyq.mp4", out / "pyq_cover.jpg", handle=handle,
                                      logo=(ROOT / logo) if logo else Path("/nonexistent"),
                                      voice=str(cfg.pyq.get("azure_voice") or "") or None)
                except Exception as exc:  # noqa: BLE001 - the flat 2D reel is the fallback
                    print(f"  ! 3D QT reel failed, making the 2D one: {str(exc)[:200]}")
            if res is None and item.get("subject") == "tax":
                raise RuntimeError("the 3D renderer failed (the tax series has no 2D version)")
            if res is None:
                res = V.render(item["script"], out / "pyq.mp4", out / "pyq_cover.jpg",
                               voice=str(cfg.pyq.get("voice", "am_michael")), handle=handle)
                res.setdefault("voice", f"{cfg.pyq.get('voice', 'am_michael')} (Kokoro, 2D reel)")
            item.update(video="pyq.mp4", cover="pyq_cover.jpg", seconds=res["seconds"], thumb_ms=res.get("cover_ms"),
                        voice=res.get("voice", ""))
            item["caption"] = QT.caption(cfg, item, date)
            try:
                from . import trapnote
                if trapnote.make(item, date, handle or "@cacmagyan"):
                    item["note"] = "pyq_note.pdf"
            except Exception as exc:  # noqa: BLE001 - the note is a bonus; the reel never waits for it
                print(f"  ! trap note not made: {str(exc)[:160]}")
        except Exception as exc:  # noqa: BLE001 - keep the script; the video can be remade with /regen pyq
            item.update(hold=True, hold_reason=f"the video could not be made: {str(exc)[:160]}")
    Q.save(date, item)
    print(f"  {'✗' if item.get('error') else '✓'} QT trap for {date}: "
          + (item.get("error") or f"{item['topic']} ({item.get('asked_in', 'tax series')}), {item.get('seconds', '?')} s")
          + (f" (on hold: {item['hold_reason']})" if item.get("hold") else ""))
    return item


def make_countdown(cfg: Config, date: dt.date, instruction: str = "") -> dict:
    """The exam countdown Story (queue/DATE/countdown.json + countdown.jpg)."""
    from . import countdown as CD
    _not_posted(date, COUNTDOWN)
    item = CD.make(cfg, date, instruction)
    if not item.get("error"):
        with Renderer(cfg) as r:
            r.render_countdown(item, batch_dir(date) / "countdown.jpg")
        item["images"] = ["countdown.jpg"]
    CD.save(date, item)
    print(f"  {'✗' if item.get('error') else '✓'} countdown for {date}: "
          + (item.get("error") or f"{item['days']} days to {item['exam']}; {item['topic'] or 'no topic'}"))
    return item


def regenerate(cfg: Config, date: dt.date, course_id: str, instruction: str = "") -> dict:
    if course_id == NEWS:
        return make_news(cfg, date, instruction)
    if course_id == PYQ:
        return make_pyq(cfg, date, instruction)
    if course_id == COUNTDOWN:
        return make_countdown(cfg, date, instruction)
    if course_id in CONCEPTS:
        return regenerate_concept(cfg, date, instruction, slot_of(course_id))
    if course_id == REEL:
        return regenerate_reel(cfg, date)
    if course_id in EXPLAINERS:
        return regenerate_explainer(cfg, date, instruction, slot_of(course_id))
    batch = B.load_batch(date)
    if not batch:
        raise SystemExit(f"No batch for {date}")
    _not_posted(date, course_id)
    course = cfg.course(course_id)
    item = _fill_item(cfg, course, date, instruction)
    with Renderer(cfg) as r:
        _finish(cfg, r, item, date)
    batch["items"] = [item if it["course_id"] == course_id else it for it in batch["items"]]
    if not B.find_item(batch, course_id):
        batch["items"].append(item)
    B.save_batch(date, batch)
    _preview(date, batch)
    print(f"  ✓ new MCQ for {course['name']}: {item['topic']} (answer {item['correct']})")
    reel = B.load_reel(date)
    if reel and reel.get("course_id") == course_id and REEL not in B.load_posted(date):
        with Renderer(cfg) as r:              # the reel showed the old MCQ: remake it
            _prepare_reel(cfg, r, date)
    return item


def _target(date: dt.date, course_id: str):
    """(item, save) for an MCQ or the concept note."""
    if course_id in CONCEPTS:
        slot = slot_of(course_id)
        item = B.load_concept(date, slot)
        if not item:
            raise SystemExit(f"No {course_id} note for {date}")
        return item, lambda: B.save_concept(date, item, slot)
    if course_id == REEL:
        item = B.load_reel(date)
        if not item:
            raise SystemExit(f"No reel for {date}")
        return item, lambda: B.save_reel(date, item)
    if course_id in EXPLAINERS:
        from . import explainer as X
        slot = slot_of(course_id)
        item = X.load(date, slot)
        if not item:
            raise SystemExit(f"No {course_id} for {date}")
        return item, lambda: X.save(date, item, slot)
    if course_id in (PYQ, COUNTDOWN):
        from . import countdown as CD
        from . import pyqday as Q
        mod = Q if course_id == PYQ else CD
        item = mod.load(date)
        if not item:
            raise SystemExit(f"No {course_id} for {date}; comment /regen {course_id} to make it")
        return item, lambda: mod.save(date, item)
    if course_id == NEWS:
        from . import news as N
        item = N.load(date)
        if not item:
            raise SystemExit(f"No news for {date} yet; it is made at about 9 PM (or comment /regen news)")
        return item, lambda: N.save(date, item)
    batch = B.load_batch(date)
    item = B.find_item(batch or {"items": []}, course_id)
    if not item:
        raise SystemExit(f"No {course_id} MCQ for {date}")
    return item, lambda: B.save_batch(date, batch)


def release(date: dt.date, course_id: str) -> str:
    """/approve: post a held MCQ (or the concept note) as it is."""
    item, save = _target(date, course_id)
    what = {CONCEPT: "concept note", CONCEPT2: "second concept note", REEL: "reel", EXPLAINER: "explainer",
            EXPLAINER2: "second explainer", NEWS: "news", PYQ: "PYQ", COUNTDOWN: "countdown"}.get(course_id, "MCQ")
    if item.get("error"):
        raise SystemExit(f"{course_id} has no {what} to approve (it failed to generate); use /regen {course_id}")
    item["serious"], item["held_by_you"] = False, False
    item["fit_notes"] = [n for n in item.get("fit_notes", []) if "cut off" not in n]
    set_hold(item)
    save()
    return f"{course_id} approved for {date}; it posts at its time (or at the next run if that has passed)"


def hold(date: dt.date, course_id: str) -> str:
    """/hold: stop an MCQ (or the concept note) from posting."""
    item, save = _target(date, course_id)
    _not_posted(date, course_id)
    item["held_by_you"] = True
    set_hold(item)
    save()
    return f"{course_id} on hold for {date}; it won't post until you comment /approve {course_id} or /regen {course_id}"


def approve(date: dt.date) -> None:
    batch = B.load_batch(date)
    if not batch:
        raise SystemExit(f"No batch for {date}")
    batch["approved"] = True
    batch["status"] = "approved"
    B.save_batch(date, batch)
    print(f"Approved {date}.")


def _preview(date: dt.date, batch: dict) -> None:
    ready = [it for it in batch["items"] if it.get("images")]
    if ready:
        contact_sheet(batch_dir(date), ready, batch_dir(date) / "preview.jpg")


# ── publishing ──────────────────────────────────────────────────────────────

def _key(item: dict) -> str:
    return item["kind"] if item.get("kind") in EXTRAS else item["course_id"]


def _slot(cfg: Config, item: dict) -> dt.time:
    if item.get("post_time"):                     # a one-off time set on the item (e.g. "post this now")
        return dt.time.fromisoformat(item["post_time"])
    kind = item.get("kind")
    if kind in CONCEPTS:
        return dt.time.fromisoformat(cfg.concept_time(slot_of(kind)))
    if kind == REEL:
        return dt.time.fromisoformat(cfg.reel_time())
    if kind in EXPLAINERS:
        return dt.time.fromisoformat(cfg.explainer_time(slot_of(kind)))
    if kind == NEWS:
        return dt.time.fromisoformat(cfg.news_time())
    if kind == PYQ:
        return dt.time.fromisoformat(cfg.pyq_time())
    if kind == COUNTDOWN:
        return dt.time.fromisoformat(cfg.countdown_time())
    return dt.time.fromisoformat(cfg.course(item["course_id"])["post_time"])


def _post_parts(cfg: Config, item: dict, date: dt.date) -> tuple[list, list, str]:
    """Image paths, alt texts and caption for one post."""
    if item.get("kind") in CONCEPTS:
        return ([batch_dir(date) / n for n in item["images"]], concept_alt_texts(item),
                item.get("caption") or build_concept_caption(cfg, item, date))
    if item.get("kind") == PYQ:
        from . import pyqday as Q
        alts = alt_texts(item)
        return ([batch_dir(date) / item["images"]["question"], batch_dir(date) / item["images"]["answer"]],
                [alts["question"], alts["answer"]], item.get("caption") or Q.caption(cfg, item, date))
    if item.get("kind") == COUNTDOWN:
        return [batch_dir(date) / item["images"][0]], [], ""
    if item.get("kind") == NEWS:
        from . import news as N
        return [batch_dir(date) / n for n in item["images"]], N.alt_texts(item), item.get("caption") or N.caption(cfg, item, date)
    alts = alt_texts(item)
    return ([batch_dir(date) / item["images"]["question"], batch_dir(date) / item["images"]["answer"]],
            [alts["question"], alts["answer"]], item.get("caption") or build_caption(cfg, item, date))


def publish_due(cfg: Config, date: dt.date | None = None, at: dt.time | None = None,
                dry_run: bool = False, strict: bool = False, limit: int | None = None) -> int:
    """Posts every approved MCQ whose time has come and that isn't posted yet. Returns an exit code."""
    from .hosting import urls_for, video_urls
    from .instagram import Instagram

    now = cfg.now()
    date = date or now.date()
    at = at or now.time()
    limit = limit or int(cfg.instagram.get("max_posts_per_run", 2))

    batch = B.load_batch(date)
    concept = B.load_concept(date)
    concept2 = B.load_concept(date, "2") if cfg.concept_due(date, "2") else None
    approved = batch and (cfg.review_mode in ("github_pr", "auto") or batch.get("approved"))
    if not approved:
        why = {"github_pr": "no batch on the main branch (the review PR isn't merged)",
               "auto": "no batch was prepared for this day"}.get(
            cfg.review_mode, "the batch isn't approved yet (run the approve command)")
        print(f"No MCQ batch for {date}: {why}. Only the day's other videos and Stories can post.")
        if strict:
            return 1
        batch = {"items": []}                # the trap/tax reel, explainers and countdown don't need the MCQ batch

    from .reel import problem as reel_problem

    posted = B.load_posted(date)
    reel = B.load_reel(date) if cfg.reels.get("enabled") and batch["items"] else None
    if reel and not reel.get("error") and not reel.get("hold") and REEL not in posted:
        why = reel_problem(reel, batch)
        if why:                                  # follows its MCQ: held or changed means no post
            reel = {**reel, "hold": True, "hold_reason": why}
    explainer = _explainer_for_slot(cfg, date, concept, posted)
    if explainer is not None:
        reel = None                      # one reel a day: the explainer, with the MCQ reel as its backup
    explainer2 = _explainer_for_slot(cfg, date, concept2, posted, "2") if concept2 else None
    todays = set(cfg.mcq_course_ids(date))          # e.g. only the CA courses today
    mcqs = [it for it in batch["items"] if it["course_id"] in todays or it["course_id"] in posted] if cfg.mcqs_post else []
    from . import news as N
    news = N.load(date) if cfg.news_due(date) else None
    from . import countdown as CD
    from . import pyqday as Q
    pyq = Q.load(date) if cfg.pyq_due(date) else None
    countdown = CD.load(date) if cfg.countdown_due(date) else None
    items = (mcqs + [c for c in (concept, concept2) if c] + ([reel] if reel else [])
             + [e for e in (explainer, explainer2) if e] + [x for x in (news, pyq, countdown) if x])
    if not post_images(cfg):             # videos only on the feed; the countdown is a Story
        items = [it for it in items if it.get("video") or it.get("kind") == COUNTDOWN]
    due = [it for it in items
           if _key(it) not in posted and not it.get("error") and not it.get("hold")
           and (it.get("images") or it.get("video")) and _slot(cfg, it) <= at]
    due.sort(key=lambda it: _slot(cfg, it))
    skipped = [_key(it) for it in items if it.get("error")]
    if skipped:
        print(f"Skipping, nothing was written: {', '.join(skipped)}")
    held = [f"{_key(it)} ({it.get('hold_reason', '')})" for it in items
            if it.get("hold") and _key(it) not in posted]
    if held:
        print(f"On hold, not posting: {'; '.join(held)}")
    if not due:
        print(f"Nothing due at {at.strftime('%H:%M')} on {date}.")
        waiting = [it for it in items if _story_file(cfg, it) and _key(it) in posted and f"{_key(it)}:story" not in posted]
        if waiting and not dry_run:                # a Story that failed earlier gets another try
            _post_stories(cfg, Instagram.from_env(cfg.instagram), date, items, posted)
        return 0

    last_slot = max(_slot(cfg, it) for it in items)
    if at >= last_slot:
        limit = len(due)          # final run of the day: post everything still waiting
    ig = None if dry_run else Instagram.from_env(cfg.instagram)
    failures = 0
    for item in due[:limit]:
        cid = _key(item)
        is_reel = item.get("kind") in (REEL, *EXPLAINERS) or (item.get("kind") == PYQ and bool(item.get("video")))
        if item.get("kind") == PYQ and item.get("video"):        # the QT trap reel
            from . import qtpuzzle as QT
            video = batch_dir(date) / item["video"]
            paths, alts = [video], []
            caption = item.get("caption") or QT.caption(cfg, item, date)
        elif item.get("kind") in EXPLAINERS:
            from . import explainer as X
            video = batch_dir(date) / item["video"]
            paths, alts = [video], []
            caption = item.get("caption") or X.caption(cfg, item, date)
        elif is_reel:
            video = batch_dir(date) / item["video"]
            paths, alts = [video], []
            caption = item.get("caption") or build_reel_caption(cfg, item, B.find_item(batch, item["course_id"]), date)
        else:
            paths, alts, caption = _post_parts(cfg, item, date)
        ref = post_ref(cid, date)
        if dry_run:
            print(f"[dry run] would post {cid}: {[p.name for p in paths]}\n---\n{caption}\n---")
            continue
        try:
            already = ig.find_by_ref(ref)
            if already:
                result = {"media_id": already["id"], "permalink": already.get("permalink", ""), "note": "found existing post"}
            elif is_reel:
                result = ig.post_reel(video_urls(video, cfg.instagram), caption, **reel_options(cfg, item))
            elif _mcq_story_only(cfg, item):                     # question Story, then the answer Story
                result = _post_mcq_stories(cfg, ig, item, date)
            elif item.get("kind") == COUNTDOWN:                  # a Story on its own, not a feed post
                urls, host = urls_for(paths, cfg.instagram)
                result = ig.post_story(urls[0])
                result["image_host"] = host
            else:
                urls, host = urls_for(paths, cfg.instagram)
                result = ig.post_carousel(urls, caption, alts)
                result["image_host"] = host
            result["posted_at"] = cfg.now().isoformat(timespec="seconds")
            posted[cid] = result
            B.save_posted(date, posted)        # save after every post so a crash never double-posts
            print(f"  ✓ posted {cid}: {result.get('permalink')}")
        except Exception as exc:
            failures += 1
            traceback.print_exc()
            print(f"  ✗ {cid} failed: {exc}")
    left = len(due) - min(len(due), limit)
    if left:
        print(f"{left} more due; the next run will post them.")
    if not dry_run:
        _post_stories(cfg, ig, date, items, posted)
    return 1 if failures else 0


def _mcq_story_only(cfg: Config, item: dict) -> bool:
    """MCQs go to Stories only (stories.mcq_only): no feed post."""
    return bool(cfg.stories.get("mcq_only")) and item.get("kind") not in EXTRAS


def _post_mcq_stories(cfg: Config, ig, item: dict, date: dt.date) -> dict:
    """The MCQ as two Stories: the question, then the answer. Falls back to the feed slides when a
    Story image is missing (for example, a day prepared before mcq_only was turned on)."""
    from .hosting import urls_for

    out = batch_dir(date)
    q = out / (item.get("story") or item["images"]["question"])
    a = out / (item.get("answer_story") or item["images"]["answer"])
    (qurl, aurl), host = urls_for([q if q.exists() else out / item["images"]["question"],
                                   a if a.exists() else out / item["images"]["answer"]], cfg.instagram)
    first = ig.post_story(qurl)
    try:
        second = ig.post_story(aurl)
    except Exception as exc:  # noqa: BLE001 - the question is up; say so but don't post it twice
        print(f"  ! answer Story for {item['course_id']} not posted: {str(exc)[:200]}")
        second = {}
    return {"media_id": first["media_id"], "answer_media_id": second.get("media_id", ""),
            "story": True, "image_host": host}


def _story_file(cfg: Config, item: dict) -> tuple[str, bool] | None:
    """(file name, is_video) of the Story that follows a post, if Stories are on for its kind."""
    if not cfg.stories.get("enabled"):
        return None
    if _mcq_story_only(cfg, item):
        return None                                    # the MCQ already went out as Stories
    kind = item.get("kind")
    if kind in (NEWS, PYQ, COUNTDOWN):
        return None                                    # no extra Story for these
    if kind in (REEL, *EXPLAINERS):
        return (item["video"], True) if cfg.stories.get("reel", True) and item.get("video") else None
    want = cfg.stories.get("concept", True) if kind in CONCEPTS else cfg.stories.get("mcqs", True)
    return (item["story"], False) if want and item.get("story") else None


def _post_stories(cfg: Config, ig, date: dt.date, items: list[dict], posted: dict) -> None:
    """After a post goes out, its Story follows (in the same run, or a later one if that failed).
    Stories are extras: a failure is logged and never fails the run. Too late (stories.within_hours
    after the post) means no Story."""
    from .hosting import urls_for, video_urls

    hours = float(cfg.stories.get("within_hours", 6))
    for item in items:
        key = _key(item)
        skey = f"{key}:story"
        story = _story_file(cfg, item)
        if not story or key not in posted or skey in posted:
            continue
        try:
            when = dt.datetime.fromisoformat(posted[key].get("posted_at", ""))
        except ValueError:
            when = cfg.now()
        if (cfg.now() - when).total_seconds() > hours * 3600:
            continue
        path = batch_dir(date) / story[0]
        if not path.exists():
            continue
        try:
            url = video_urls(path, cfg.instagram)[0] if story[1] else urls_for([path], cfg.instagram)[0][0]
            res = ig.post_story(url, video=story[1])
            posted[skey] = {**res, "posted_at": cfg.now().isoformat(timespec="seconds")}
            B.save_posted(date, posted)
            print(f"  ✓ Story for {key}")
        except Exception as exc:  # noqa: BLE001
            print(f"  ! Story for {key} not posted (tries again next run): {str(exc)[:200]}")


def reel_options(cfg: Config, item: dict | None = None) -> dict:
    """Instagram settings for the reel: a normal reel (feed + Reels tab) or a Trial Reel."""
    trial = cfg.reels.get("trial")
    opts = {"share_to_feed": not trial, "trial": "SS_PERFORMANCE" if trial else None,
            "audio_name": str(cfg.reels.get("audio_name") or "").strip()}
    if item and item.get("kind") == PYQ and item.get("video"):
        opts["audio_name"] = "QT trap · CA CMA Gyan"
        if item.get("thumb_ms"):
            opts["thumb_offset"] = int(item["thumb_ms"])
    if item and item.get("kind") in EXPLAINERS:
        opts["audio_name"] = str(cfg.explainer.get("audio_name") or "Concept explained · CA CMA Gyan").strip()
        if item.get("thumb_ms"):
            opts["thumb_offset"] = int(item["thumb_ms"])        # the cover: the hook with its stamp
    return opts


def _explainer_for_slot(cfg: Config, date: dt.date, concept: dict | None, posted: dict,
                        slot: str = "") -> dict | None:
    """The day's explainer (or second explainer) if it can post (made, not held, video present, and
    for the evening one, the MCQ reel not posted already). None = it doesn't post (the evening slot
    then falls back to the MCQ reel, if that is switched on)."""
    from . import explainer as X

    if not cfg.explainer.get("enabled") or (not slot and REEL in posted):
        return None
    ex = X.load(date, slot)
    if not ex:
        return None
    if EXPLAINER + slot in posted:
        return ex
    if ex.get("error") or ex.get("hold") or not ex.get("video") or not (batch_dir(date) / ex["video"]).exists():
        return None
    why = X.problem(ex, concept)
    return None if why else ex


def reel_demo(cfg: Config, out_dir: Path, date: dt.date | None = None) -> list[dict]:
    """Demo reels from samples/sample_reel.json, one per presenter (with the voice if a voice key is
    set). Saved as <out_dir>/reel-<name>.mp4; nothing is posted."""
    from .reel import build

    date = date or cfg.today()
    with open(ROOT / "samples" / "sample_reel.json", encoding="utf-8") as fh:
        samples = json.load(fh)["items"]
    made = []
    with Renderer(cfg) as r:
        for src in samples:
            src = copy.deepcopy(src)
            _sign(cfg, src)
            name = (cfg.reels.get("presenters") or {}).get(src.get("author"), src["course_id"])
            item = build(cfg, r, src, date, out_dir, video=f"reel-{name}.mp4", cover=f"reel-{name}.jpg")
            if item is None:
                print(f"  ✗ {name}: the sample text doesn't fit a reel")
                continue
            voice = item.get("voice") or item.get("voice_note") or "no voice"
            print(f"  ✓ {out_dir / item['video']} ({sum(item['seconds'].values()):g} s, {voice})")
            made.append(item)
    return made
