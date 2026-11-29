"""CMA Inter / Final 6-attempt trend analysis carousel (1080x1350 slides) from data/icmai/trend.json.

Per paper: (1) the question-by-question grid, each cell the topic + marks, tinted by syllabus module;
(2) the insight slide: marks per module across the six attempts, topics asked again and again, and
what to prepare first for the next attempt. Plus a cover and a closing slide. Collab look: CA CMA Gyan x
Decode CA CMA.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "assets" / "fonts"
W, H = 1080, 1350
NAVY, NAVY2, YELLOW, ORANGE, CREAM, INK, MUTED, WHITE = (14, 24, 52), (24, 38, 78), (255, 205, 0), (247, 148, 29), (250, 247, 239), (22, 28, 44), (110, 118, 135), (255, 255, 255)
TERMS = ["Dec23", "Jun24", "Dec24", "Jun25", "Dec25", "Jun26"]
TERM_LABEL = {"Dec23": "Dec 23", "Jun24": "Jun 24", "Dec24": "Dec 24", "Jun25": "Jun 25", "Dec25": "Dec 25", "Jun26": "Jun 26"}
PALETTE = [(255, 228, 160), (190, 226, 255), (200, 240, 205), (255, 205, 210), (225, 210, 255), (255, 222, 190),
           (205, 238, 238), (240, 240, 190), (230, 225, 215), (215, 230, 250), (250, 215, 240), (220, 245, 220)]


def F(name: str, size: int):
    return ImageFont.truetype(str(FONTS / name), size)


def wrap(d, text, font, width, max_lines=3):
    words, lines, line = str(text).split(), [], ""
    for w in words:
        t = (line + " " + w).strip()
        if d.textlength(t, font=font) <= width:
            line = t
        else:
            if line:
                lines.append(line)
            line = w
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and d.textlength(lines[-1] + "…", font=font) > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "…"
    return lines


def qkey(q: str):
    m = re.match(r"\s*(\d+)\s*\(?([a-z]?)\)?\s*\(?([ivx]*)\)?", str(q).lower())
    if not m:
        return (99, "", "")
    return (int(m.group(1)), m.group(2), m.group(3))


def main_q(q: str) -> str:
    """'2(a)(ii)' -> '2(a)'; '1' -> '1'."""
    n, s, _ = qkey(q)
    return f"{n}({s})" if s else f"{n}"


def norm_topic(t: str) -> str:
    """A loose key so 'Ind AS 33 EPS' and 'Ind AS 33 basic EPS' count as one topic."""
    t = re.sub(r"[^a-z0-9 ]", " ", str(t).lower())
    stop = {"of", "and", "the", "a", "an", "in", "on", "for", "to", "under", "with", "per", "by", "its", "from",
            "calculation", "computation", "meaning", "features", "advantages", "concept", "basic", "provisions"}
    w = [x for x in t.split() if x not in stop]
    if not w:
        return ""
    if w[0] in ("ind", "as", "sa", "section", "schedule", "cas", "gst") and len(w) >= 2:
        return " ".join(w[:3] if w[0] == "ind" else w[:2])
    return " ".join(w[:2])


def chrome(d, im, title_small: str, title: str, page: str, logos):
    d.rectangle((0, 0, W, 150), fill=NAVY)
    d.text((44, 26), title_small, font=F("Poppins-SemiBold.ttf", 26), fill=YELLOW)
    fs = 40
    while fs > 26 and d.textlength(title, font=F("Poppins-ExtraBold.ttf", fs)) > W - 230:
        fs -= 2
    d.text((44, 66), title, font=F("Poppins-ExtraBold.ttf", fs), fill=WHITE)
    d.rounded_rectangle((W - 150, 30, W - 40, 80), 25, fill=YELLOW)
    tw = d.textlength(page, font=F("Poppins-Bold.ttf", 26))
    d.text((W - 95 - tw / 2, 38), page, font=F("Poppins-Bold.ttf", 26), fill=NAVY)
    # footer: collab
    d.rectangle((0, H - 86, W, H), fill=NAVY)
    x = 40
    for lg, handle in logos:
        if lg is not None:
            t = lg.copy()
            t.thumbnail((58, 58))
            im.paste(t, (int(x), H - 72), t if t.mode == "RGBA" else None)
            x += 68
        d.text((x, H - 62), handle, font=F("Poppins-SemiBold.ttf", 26), fill=WHITE)
        x += d.textlength(handle, font=F("Poppins-SemiBold.ttf", 26)) + 26
        if lg is not None and handle != logos[-1][1]:
            d.text((x - 16, H - 62), "×", font=F("Poppins-SemiBold.ttf", 26), fill=YELLOW)
            x += 22
    d.text((W - 40 - d.textlength("Save 🔖 for revision", font=F("Inter-Medium.otf", 22)), H - 58),
           "Save for revision", font=F("Inter-Medium.otf", 22), fill=YELLOW)


def grid_slide(paper, name, level, data, mods, page, logos):
    im = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(im)
    chrome(d, im, f"CMA {level} · PAPER {paper} · LAST 6 ATTEMPTS", name, page, logos)
    modcol = {str(m["no"]): PALETTE[i % len(PALETTE)] for i, m in enumerate(mods)}
    # rows: main question numbers across attempts (choices merged into one cell)
    cells = defaultdict(dict)
    qs = set()
    for t in TERMS:
        rows = (data.get(t) or {}).get("rows") or []
        for r in rows:
            mq = main_q(r.get("q", ""))
            if r.get("kind") == "mcq" or qkey(r.get("q", ""))[0] == 1:
                mq = "1"
            qs.add(mq)
            c = cells[mq].setdefault(t, {"topics": [], "marks": 0, "module": r.get("module"), "choice": False, "n": 0, "mods": Counter()})
            tp = r.get("topic", "")
            if tp and tp not in c["topics"]:
                c["topics"].append(tp)
            c["marks"] += float(r.get("marks") or 0)
            c["n"] += 1
            c["mods"][str(r.get("module"))] += 1
    qs = sorted(qs, key=qkey)
    top, left, qw = 168, 30, 74
    cw = (W - 2 * left - qw) // 6
    # header
    d.rectangle((left, top, W - left, top + 44), fill=NAVY2)
    d.text((left + 12, top + 9), "Q", font=F("Poppins-Bold.ttf", 22), fill=YELLOW)
    for i, t in enumerate(TERMS):
        x = left + qw + i * cw
        lab = TERM_LABEL[t]
        d.text((x + cw / 2 - d.textlength(lab, font=F("Poppins-Bold.ttf", 22)) / 2, top + 9), lab, font=F("Poppins-Bold.ttf", 22), fill=WHITE)
    leg_rows = (len(mods) + 3) // 4
    avail = H - 86 - (top + 44) - 16 - leg_rows * 24
    rh = max(40, min(96, avail // max(1, len(qs))))
    fsz = 15 if rh < 70 else 17
    y = top + 44
    for q in qs:
        d.rectangle((left, y, left + qw, y + rh), fill=(236, 232, 220), outline=(210, 205, 190))
        d.text((left + 10, y + rh / 2 - 12), q, font=F("Poppins-Bold.ttf", 21), fill=NAVY)
        for i, t in enumerate(TERMS):
            x = left + qw + i * cw
            c = cells[q].get(t)
            fill = modcol.get(str(c["module"]), (240, 240, 240)) if c else (245, 243, 236)
            d.rectangle((x, y, x + cw, y + rh), fill=fill, outline=(210, 205, 190))
            if not c:
                continue
            if q == "1":
                txt = f"{c['n']} MCQs · mostly " + ", ".join(f"M{m}" for m, _ in c["mods"].most_common(3))
                fill = (236, 232, 220)
                d.rectangle((x, y, x + cw, y + rh), fill=fill, outline=(210, 205, 190))
            else:
                txt = " / ".join(c["topics"][:2])
            lines = wrap(d, txt, F("Inter-SemiBold.otf", fsz), cw - 10, max(1, (rh - 17) // (fsz + 2)))
            for k, ln in enumerate(lines):
                d.text((x + 5, y + 3 + k * (fsz + 2)), ln, font=F("Inter-SemiBold.otf", fsz), fill=INK)
            mk = f"{c['marks']:g} m"
            d.text((x + cw - 5 - d.textlength(mk, font=F("Inter-Bold.otf", 13)), y + rh - 16), mk, font=F("Inter-Bold.otf", 13), fill=MUTED)
        y += rh
    # legend: four per row
    y += 8
    colw = (W - 2 * left) // 4
    for i, m in enumerate(mods):
        x = left + (i % 4) * colw
        yy = y + (i // 4) * 24
        lab = f"M{m['no']} {m['name']}"
        f = F("Inter-Medium.otf", 15)
        while d.textlength(lab, font=f) > colw - 30 and len(lab) > 6:
            lab = lab[:-2]
        if lab != f"M{m['no']} {m['name']}":
            lab = lab.rstrip() + "…"
        d.rectangle((x, yy + 3, x + 16, yy + 19), fill=modcol[str(m["no"])], outline=(180, 175, 160))
        d.text((x + 22, yy + 1), lab, font=f, fill=INK)
    return im


def insights(data, mods):
    marks = Counter()
    seen = defaultdict(set)
    label = {}
    total = 0
    for t in TERMS:
        for r in (data.get(t) or {}).get("rows") or []:
            mk = float(r.get("marks") or 0)
            marks[str(r.get("module"))] += mk
            total += mk
            k = norm_topic(r.get("topic", ""))
            if k and r.get("kind") != "mcq":
                seen[k].add(t)
                label.setdefault(k, Counter())[r.get("topic", "").strip()] += 1
    names = {str(m["no"]): m["name"] for m in mods}
    share = [(names.get(k, f"Module {k}"), k, v / total * 100) for k, v in marks.most_common() if total and k in names]
    repeats = sorted(((label[k].most_common(1)[0][0], len(v)) for k, v in seen.items() if len(v) >= 3), key=lambda x: -x[1])
    return share, repeats


def insight_slide(paper, name, level, data, mods, page, logos):
    im = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(im)
    chrome(d, im, f"CMA {level} · PAPER {paper} · WHAT THE TREND SAYS", name, page, logos)
    share, repeats = insights(data, mods)
    y = 176
    d.text((44, y), "Share of marks asked, by module (6 attempts)", font=F("Poppins-Bold.ttf", 30), fill=NAVY)
    y += 50
    mx = max([s for _, _, s in share] or [1])
    wt = {str(m["no"]): m.get("weight", "") for m in mods}
    try:                                               # only per-module weights (they add up to about 100%)
        tot = sum(float(str(v).strip("%")) for v in wt.values() if v)
        if not 90 <= tot <= 110 or len(set(wt.values())) <= 1:
            wt = {}
    except ValueError:
        wt = {}
    rows_n = min(len(share), 10)
    step = 66 if rows_n <= 8 else 56
    for nm, no, s in share[:rows_n]:
        lab = f"M{no} · {nm}"
        lab = lab if len(lab) <= 44 else lab[:43] + "…"
        d.text((44, y), lab, font=F("Inter-SemiBold.otf", 22), fill=INK)
        if wt.get(no):
            sw = f"syllabus {wt[no]}"
            d.text((W - 44 - d.textlength(sw, font=F("Inter-Medium.otf", 19)), y + 2), sw, font=F("Inter-Medium.otf", 19), fill=MUTED)
        bw = int((W - 88 - 120) * s / mx)
        d.rounded_rectangle((44, y + 32, 44 + max(bw, 8), y + 52), 10, fill=ORANGE if s == mx else NAVY2)
        d.text((52 + max(bw, 8), y + 26), f"{s:.0f}%", font=F("Poppins-Bold.ttf", 24), fill=NAVY)
        y += step
    y += 10
    d.text((44, y), "Asked again and again (out of 6 attempts)", font=F("Poppins-Bold.ttf", 30), fill=NAVY)
    y += 48
    if len(repeats) < 2:
        for ln in wrap(d, "Topics change every attempt here: no single topic came 3+ times. Cover the top modules above fully.", F("Inter-Medium.otf", 25), W - 88, 3):
            d.text((44, y), ln, font=F("Inter-Medium.otf", 25), fill=MUTED)
            y += 36
        y += 10
    for tp, n in repeats[:7]:
        if y > H - 160:
            break
        d.rounded_rectangle((44, y, 140, y + 36), 18, fill=YELLOW if n >= 5 else (255, 232, 150))
        d.text((58, y + 3), f"{n}/6", font=F("Poppins-Bold.ttf", 24), fill=NAVY)
        for k, ln in enumerate(wrap(d, tp, F("Inter-SemiBold.otf", 25), W - 210, 1)):
            d.text((158, y + 3), ln, font=F("Inter-SemiBold.otf", 25), fill=INK)
        y += 48
    return im


def cover(level, papers, logos, page):
    im = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(im)
    d.text((60, 120), f"CMA {level.upper()}", font=F("Poppins-ExtraBold.ttf", 96), fill=YELLOW)
    d.text((60, 240), "6-attempt trend analysis", font=F("Poppins-ExtraBold.ttf", 58), fill=WHITE)
    d.text((60, 320), "Dec 2023 to Jun 2026 · question by question", font=F("Poppins-SemiBold.ttf", 34), fill=(200, 210, 235))
    y = 430
    for p, n in papers:
        d.rounded_rectangle((60, y, W - 60, y + 74), 18, fill=NAVY2)
        d.text((86, y + 16), f"Paper {p}", font=F("Poppins-Bold.ttf", 30), fill=YELLOW)
        d.text((270, y + 18), n if len(n) < 42 else n[:41] + "…", font=F("Inter-SemiBold.otf", 28), fill=WHITE)
        y += 88
    d.text((60, y + 14), "Every question · its chapter · its marks · what repeats", font=F("Inter-Medium.otf", 28), fill=(200, 210, 235))
    d.text((60, y + 58), "From ICMAI's official question papers.", font=F("Inter-Medium.otf", 26), fill=(160, 170, 195))
    # footer collab
    x = 60
    for lg, handle in logos:
        t = lg.copy()
        t.thumbnail((84, 84))
        im.paste(t, (int(x), H - 130), t if t.mode == "RGBA" else None)
        d.text((x + 96, H - 108), handle, font=F("Poppins-SemiBold.ttf", 30), fill=WHITE)
        x += 96 + d.textlength(handle, font=F("Poppins-SemiBold.ttf", 30)) + 50
    d.text((W - 160, 60), page, font=F("Poppins-Bold.ttf", 26), fill=YELLOW)
    return im


def closing(level, logos, page):
    im = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(im)
    d.text((60, 200), "Use this before", font=F("Poppins-ExtraBold.ttf", 64), fill=WHITE)
    d.text((60, 280), "every revision", font=F("Poppins-ExtraBold.ttf", 64), fill=YELLOW)
    y = 420
    for t in ["Save it: every paper's pattern, one slide each",
              "Send it to your study group",
              "Comment your paper number: we'll make its full PDF next",
              "Follow both for a new exam trap every day"]:
        d.ellipse((60, y + 14, 76, y + 30), fill=YELLOW)
        for ln in wrap(d, t, F("Inter-SemiBold.otf", 34), W - 160, 2):
            d.text((90, y), ln, font=F("Inter-SemiBold.otf", 34), fill=WHITE)
            y += 46
        y += 30
    x = 60
    for lg, handle in logos:
        t = lg.copy()
        t.thumbnail((96, 96))
        im.paste(t, (int(x), H - 170), t if t.mode == "RGBA" else None)
        d.text((x + 110, H - 140), handle, font=F("Poppins-Bold.ttf", 34), fill=WHITE)
        x += 110 + d.textlength(handle, font=F("Poppins-Bold.ttf", 34)) + 50
    d.text((60, H - 60), "Full classes: Decode with Rahul", font=F("Inter-Medium.otf", 26), fill=(180, 190, 215))
    d.text((W - 160, 60), page, font=F("Poppins-Bold.ttf", 26), fill=YELLOW)
    return im


def build(level: str, papers: list[str], out_dir: Path) -> list[Path]:
    T = json.loads((ROOT / "data/icmai/trend.json").read_text())
    logos = [(Image.open(ROOT / "assets/brand/logo.png").convert("RGBA") if (ROOT / "assets/brand/logo.png").exists() else None, "@cacmagyan"),
             (Image.open(ROOT / "assets/brand/decode/DecodeCACMA_ProfilePicture_800.png").convert("RGBA"), "@decodecacma")]
    names = [(p, T["papers"][p]) for p in papers]
    n = 2 + 2 * len(papers)
    slides = [cover(level, names, logos, f"1/{n}")]
    k = 2
    for p, nm in names:
        mods = T["modules"].get(p) or []
        data = T["trend"].get(p) or {}
        slides.append(grid_slide(p, nm, level.upper(), data, mods, f"{k}/{n}", logos)); k += 1
        slides.append(insight_slide(p, nm, level.upper(), data, mods, f"{k}/{n}", logos)); k += 1
    slides.append(closing(level, logos, f"{k}/{n}"))
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, s in enumerate(slides, 1):
        p = out_dir / f"{level.lower()}_{i:02d}.jpg"
        s.save(p, quality=92)
        paths.append(p)
    return paths
