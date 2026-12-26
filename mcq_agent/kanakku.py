"""നാട്ടിലെ കണക്ക് (Decode CA CMA): a real-life Kerala money question answered with one CA/CMA concept.
Flat cards on a warm paper background; each part of the working pops in on the line that says it; one calm
Malayalam narrator (Gemini); it ends on an "Exam card" with the formulas.

stories/kanakku/<episode>.json:
  {"title", "series", "cast": {"narrator": {...}}, "assets": {name: "file.png"},
   "scenes": [{"kind": "hook"|"card"|"question"|"formula"|"dots"|"bar"|"exam"|"end", ...,
               "lines": [{"who": "narrator", "say": "...", "shown": "subtitle"}]}]}
Items inside a scene carry "at": the line index on which they appear (0 = with the scene).
Output stories/kanakku/out/<episode>.mp4 (+ _cover.jpg). Nothing is posted from here.
"""

from __future__ import annotations

import json
from pathlib import Path
import math
import subprocess

import numpy as np

from . import kadha as K
from .config import ROOT

W, H, FPS, SR = 1080, 1920, 30, 24000
PAPER = (246, 240, 226)
INK = (28, 36, 58)
BLUE = (34, 86, 170)
GREEN = (36, 140, 84)
RED = (200, 56, 56)
GOLD = (240, 186, 60)
CARD = (255, 253, 247)
XF = 0.35


def _ease(k):
    k = max(0.0, min(1.0, k))
    return 1 - (1 - k) ** 3


def _pop(k):
    """0→1 with a small overshoot (for things that pop in)."""
    k = max(0.0, min(1.0, k))
    return 1 + 0.12 * math.sin(k * math.pi) if k < 1 else 1.0


def _paper():
    from PIL import Image, ImageDraw, ImageFilter
    img = Image.new("RGB", (W, H), PAPER)
    rnd = np.random.default_rng(4)
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(900):                                   # faint paper grain
        x, y = rnd.integers(0, W), rnd.integers(0, H)
        d.point((int(x), int(y)), fill=(120, 100, 70, int(rnd.integers(8, 22))))
    for y in range(0, H, 64):                              # very light grid
        d.line([(0, y), (W, y)], fill=(180, 160, 120, 18))
    for x in range(0, W, 64):
        d.line([(x, 0), (x, H)], fill=(180, 160, 120, 18))
    return img.filter(ImageFilter.SMOOTH)


def _card(d, box, fill=CARD, outline=INK, r=28, shadow=True):
    x0, y0, x1, y1 = box
    if shadow:
        d.rounded_rectangle([x0 + 10, y0 + 12, x1 + 10, y1 + 12], r, fill=(28, 36, 58, 60))
    d.rounded_rectangle(box, r, fill=fill, outline=outline, width=5)


def _pill(d, cx, cy, text, size, bg=BLUE, fg=(255, 255, 255), pad=26):
    from PIL import ImageDraw  # noqa: F401
    text = text.replace("→", "›")
    while size > 22 and _tw(d, text, size) + pad * 2 > W - 120:
        size -= 2
    tw = _txt(d, (-10000, -10000), text, size, fg)
    w = tw + pad * 2
    h = int(size * 1.7)
    d.rounded_rectangle([cx - w / 2 + 6, cy - h / 2 + 7, cx + w / 2 + 6, cy + h / 2 + 7], 16, fill=(28, 36, 58, 90))
    d.rounded_rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], 16, fill=bg, outline=INK, width=4)
    _txt(d, (cx, cy + size * 0.36), text, size, fg, anchor="ms")


def _tw(d, text, size):
    from .story_video import _runs
    la, ml = K._font(size), K._ml_font(int(size * 0.95))
    return sum(d.textlength(t, font=ml if m else la) for t, m in _runs(text))


def _txt(d, xy, text, size, fill, anchor="ls", maxw=None):
    """K._text_runs plus right anchors and shrink-to-fit (maxw; centred text defaults to the safe width)."""
    text = text.replace("→", "›").replace("⇒", "›").replace("←", "‹").replace("↑", "").replace("↓", "")
    if maxw is None and anchor.startswith("m"):
        maxw = W - 180
    while maxw and size > 20 and _tw(d, text, size) > maxw:
        size -= 2
    x, y = xy
    if anchor.startswith("r"):
        x -= _tw(d, text, size)
        anchor = "ls"
    return K._text_runs(d, (x, y), text, size, fill, anchor=anchor)


def _counted(it, k, key="text"):
    """'{n}' in the text counts up from count_from to count_to over ~0.9 s."""
    t = it[key]
    if "count_to" in it and "{n}" in t:
        a, b = it.get("count_from", 0), it["count_to"]
        t = t.replace("{n}", _fmt(a + (b - a) * _ease(max(0.0, min(1.0, k / 2)))))
    return t


def _tint(cache, pic, col, amt=0.55):
    from PIL import Image
    key = ("tint", id(pic), col)
    if key not in cache:
        solid = Image.new("RGBA", pic.size, col + (255,))
        t = Image.blend(pic, solid, amt)
        t.putalpha(pic.getchannel("A"))
        cache[key] = t
    return cache[key]


def _shake(lt, t0, amp=12, dur=1.4):
    x = lt - t0
    return amp * math.sin(x * 26) * max(0.0, 1 - x / dur) if x > 0 else 0.0


def _items(img, d, sc, k_at):
    for it in sc.get("items", []):
        k = k_at(it)
        if k <= 0:
            continue
        e = _ease(k)
        y = it["y"]
        if it.get("box"):
            _card(d, [120, y - 110, W - 120, y + 60], fill=tuple(it.get("box_fill", (255, 246, 214))), outline=INK)
        _txt(d, (W / 2, y + 20 * (1 - e)), _counted(it, k), it.get("size", 64), tuple(it.get("color", INK)) + (int(255 * e),), anchor="ms", maxw=W - 300 if it.get("box") else None)


def _emoji_img(e: str):
    """A Noto emoji as RGBA: the sharp 512 px PNG from Google's noto-emoji repo (kept in stories/kanakku/emoji),
    else drawn from the colour emoji font at 109 px."""
    from PIL import Image, ImageDraw, ImageFont
    code = "_".join(f"{ord(ch):x}" for ch in e if ord(ch) != 0xFE0F)
    d = ROOT / "stories" / "kanakku" / "emoji"
    f = d / f"{code}.png"
    if not f.exists():
        try:
            import requests
            r = requests.get(f"https://raw.githubusercontent.com/googlefonts/noto-emoji/main/png/512/emoji_u{code}.png", timeout=30)
            if r.ok and r.content[:4] == b"\x89PNG":
                d.mkdir(parents=True, exist_ok=True)
                f.write_bytes(r.content)
        except Exception:  # noqa: BLE001  (offline: fall back to the font)
            pass
    if f.exists():
        return Image.open(f).convert("RGBA")
    for fp in ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", str(Path.home() / ".fonts/NotoColorEmoji.ttf")):
        if Path(fp).exists():
            font = ImageFont.truetype(fp, 109)
            im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((10, 10), e, font=font, embedded_color=True)
            bb = im.getbbox()
            if bb:
                return im.crop(bb)
    return Image.new("RGBA", (8, 8), (0, 0, 0, 0))


def _load(base, name):
    from PIL import Image
    if isinstance(name, list):          # a group, e.g. ["emoji:🧔🏽", "emoji:☕"]: first one full height, the rest 70%
        ims = [_load(base, n) for n in name]
        hh = max(im.height for im in ims)
        scaled = []
        for i, im in enumerate(ims):
            t = hh if i == 0 else int(hh * 0.7)
            scaled.append(im.resize((max(1, round(im.width * t / im.height)), t), Image.LANCZOS))
        gap = int(hh * 0.06)
        out = Image.new("RGBA", (sum(x.width for x in scaled) + gap * (len(scaled) - 1), hh), (0, 0, 0, 0))
        x = 0
        for im in scaled:
            out.alpha_composite(im, (x, hh - im.height))
            x += im.width + gap
        return out
    if str(name).startswith("emoji:"):
        return _emoji_img(str(name)[6:])
    return Image.open(base / "assets" / name).convert("RGBA")


def _asset(cache, base, name, h, maxw=None):
    from PIL import Image
    key = (json.dumps(name, ensure_ascii=False), h, maxw)
    if key not in cache:
        im = _load(base, name)
        s = h / im.height
        if maxw and im.width * s > maxw:
            s = maxw / im.width
        cache[key] = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    return cache[key]


def _paste(img, pic, cx, cy, k):
    """Paste centred at (cx, cy) with a pop-in by k (0..1)."""
    from PIL import Image
    if k <= 0:
        return
    s = _pop(k) * (0.6 + 0.4 * _ease(k))
    p = pic.resize((max(1, int(pic.width * s)), max(1, int(pic.height * s))), Image.LANCZOS) if abs(s - 1) > 0.01 else pic
    if k < 1:
        p = p.copy()
        p.putalpha(p.getchannel("A").point(lambda v: int(v * _ease(k * 1.6))))
    img.alpha_composite(p, (int(cx - p.width / 2), int(cy - p.height / 2)))


def _fmt(n):
    """Indian digit grouping: 1600000 -> 16,00,000."""
    s = str(int(round(n)))
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail])


# ── scenes ───────────────────────────────────────────────────
def draw_scene(img, sc, lt, ats, base, cache):
    """Draw scene `sc` at lt seconds into it; ats[i] = when line i starts (seconds into the scene)."""
    from PIL import ImageDraw
    d = ImageDraw.Draw(img, "RGBA")

    def k_at(item, dur=0.45):
        i = item.get("at", 0)
        t0 = ats[i] if i < len(ats) else (ats[-1] if ats else 0)
        return (lt - t0) / dur

    kind = sc["kind"]
    if sc.get("header"):
        _pill(d, W / 2, 330, sc["header"], 46, bg=sc.get("header_bg") and tuple(sc["header_bg"]) or BLUE)

    if kind == "hook":
        k = _ease(lt / 0.6)
        _txt(d, (W / 2, 300 - 40 * (1 - k)), sc["title1"], 74, INK + (int(255 * k),), anchor="ms")
        _txt(d, (W / 2, 400 - 40 * (1 - k)), sc["title2"], 90, RED + (int(255 * k),), anchor="ms")
        hero = _asset(cache, base, sc["hero"], 760, W - 120)
        bob = 6 * math.sin(lt * 2)
        _paste(img, hero, W / 2, 930 + bob, lt / 0.7)
        if sc.get("tag"):
            kk = k_at({"at": sc.get("tag_at", 0)})
            if kk > 0:
                _card(d, [W / 2 - 300, 1300, W / 2 + 300, 1450], fill=CARD)
                _txt(d, (W / 2, 1350), sc["tag_small"], 36, INK, anchor="ms")
                _txt(d, (W / 2, 1422), sc["tag"], 64, INK, anchor="ms")

    elif kind == "coldopen":
        k = _ease(lt / 0.5)
        _txt(d, (W / 2, 330 - 30 * (1 - k)), sc["title1"], 70, INK + (int(255 * k),), anchor="ms")
        _txt(d, (W / 2, 450 - 30 * (1 - k)), sc["title2"], 100, RED + (int(255 * k),), anchor="ms")
        pic = _asset(cache, base, sc["image"], sc.get("h", 320))
        _paste(img, pic, W / 2 + _shake(lt, 0.3, 16, 2.0), 760, lt / 0.5)
        kk = k_at({"at": sc.get("compare_at", 0)})
        if kk > 0 and "from" not in sc and sc.get("tag"):
            _pill(d, W / 2, 1150, sc["tag"], 60, bg=GOLD, fg=INK)
        elif kk > 0 and "from" in sc:
            e = _ease(kk)
            a, b = sc["from"], sc["to"]
            v = a + (b - a) * _ease(max(0.0, min(1.0, (kk - 0.6) / 2)))
            _card(d, [110, 1000, W - 110, 1290], fill=CARD)
            w = _txt(d, (300, 1200), str(a), 120, (150, 156, 170, int(255 * e)), anchor="ms")
            d.line([(300 - w / 2 - 10, 1160), (300 + w / 2 + 10, 1160)], fill=RED + (int(255 * e),), width=10)
            _txt(d, (W - 330, 1200), str(int(round(v))), 150, RED + (int(255 * e),), anchor="ms")
            _txt(d, (W / 2, 1265), sc.get("unit", ""), 40, INK + (int(255 * e),), anchor="ms")

    elif kind == "card":
        x0, x1 = 90, W - 90
        y = sc.get("top", 470)
        for it in sc["items"]:
            k = k_at(it)
            if k <= 0:
                continue
            e = _ease(k)
            if it.get("image"):
                pic = _asset(cache, base, it["image"], it.get("h", 300))
                dx = _shake(lt, ats[it.get("at", 0)] if ats else 0) if it.get("shake") else 0
                _paste(img, pic, it.get("x", W / 2) + dx, y + it.get("h", 300) / 2, k)
                y += it.get("h", 300) + 30
                continue
            hh = it.get("height", 120)
            box = [x0, y + 30 * (1 - e), x1, y + hh + 30 * (1 - e)]
            hl = it.get("style")
            fill = {"total": (232, 242, 255), "good": (226, 246, 234), "bad": (252, 232, 230)}.get(hl, CARD)
            _card(d, box, fill=fill)
            cy = box[1] + hh / 2 + 18
            rw = 0
            if it.get("right"):
                col = {"good": GREEN, "bad": RED, "total": BLUE}.get(hl, INK)
                rw = _txt(d, (x1 - 40, cy), _counted(it, k, "right"), it.get("size", 44) + 6, col + (int(255 * e),), anchor="rs")
            _txt(d, (x0 + 40, cy), it["left"], it.get("size", 44), INK + (int(255 * e),), maxw=x1 - x0 - 110 - rw)
            y += hh + 34

    elif kind == "question":
        k = _ease(lt / 0.5)
        q = sc["text"]
        size = 66
        lines = K._wrap(d, q, size, W - 320)
        while len(lines) * size * 1.5 > 760 and size > 36:      # shrink until it fits the card
            size -= 4
            lines = K._wrap(d, q, size, W - 320)
        lh = int(size * 1.5)
        hgt = len(lines) * lh + 120
        y0 = 560 if hgt > 600 else 620
        _card(d, [110, y0, W - 110, y0 + max(hgt, 560)], fill=CARD)
        ty = y0 + (max(hgt, 560) - len(lines) * lh) / 2 + size
        for i, ln in enumerate(lines):
            _txt(d, (W / 2, ty + i * lh), ln, size, INK + (int(255 * k),), anchor="ms")
        if y0 + max(hgt, 560) < 1250:
            pulse = 1 + 0.08 * math.sin(lt * 5)
            _txt(d, (W / 2, 1420), "?" if "?" in q else "!", int(200 * pulse), GOLD, anchor="ms")

    elif kind == "formula":
        _items(img, d, sc, k_at)

    elif kind == "dots":
        n, cols = sc["count"], sc.get("cols", 4)
        cg, rg = sc.get("col_gap", 40), sc.get("row_gap", 60)
        rows = (n + cols - 1) // cols
        top = sc.get("top", 560)
        size = sc.get("size", 170)
        pic = _asset(cache, base, sc["icon"], size, (W - 160) / cols - cg)
        while top + rows * (pic.height + rg) > 1120 and size > 30:     # keep the grid above the label + subtitles
            size -= 4
            rg = min(rg, 16)
            pic = _asset(cache, base, sc["icon"], size, (W - 160) / cols - cg)
        nb = sc.get("base", n)
        k0 = k_at({"at": sc.get("at", 0)}, dur=1.0)
        k1 = k_at({"at": sc.get("extra_at", 0)}, dur=1.0) - sc.get("extra_delay", 0)
        hot = _tint(cache, pic, tuple(sc.get("extra_color", RED))) if nb < n else pic
        for i in range(n):
            r, c = divmod(i, cols)
            cx = W / 2 + (c - (cols - 1) / 2) * (pic.width + cg)
            cy = top + pic.height / 2 + r * (pic.height + rg)
            if i < nb:
                _paste(img, pic, cx, cy, (k0 * nb - i) * 1.5 if k0 > 0 else 0)
            else:
                j = i - nb
                _paste(img, hot, cx, cy, (k1 * (n - nb) - j) * 1.5 if k1 > 0 else 0)
        y = top + rows * (pic.height + rg) + 50
        if sc.get("label"):
            kk = k_at({"at": sc.get("label_at", 0)})
            if kk > 0:
                _pill(d, W / 2, y, sc["label"], 50, bg=tuple(sc.get("label_bg", GREEN)))
            y += 150
        auto = [dict(it, y=max(it.get("y", 0), y + 60 + 150 * j)) for j, it in enumerate(sc.get("items", []))]
        _items(img, d, dict(sc, items=[it for it in auto if it["y"] <= 1290]), k_at)

    elif kind == "bar":
        total, split = sc["total"], sc["split"]
        x0, x1, y0, y1 = 110, W - 110, 760, 900
        _card(d, [x0, y0, x1, y1], fill=CARD)
        k1 = _ease(k_at({"at": sc.get("a_at", 0)}, dur=1.0))
        k2 = _ease(k_at({"at": sc.get("b_at", 1)}, dur=1.0))
        xs = x0 + (x1 - x0) * split / total
        if k1 > 0:
            d.rounded_rectangle([x0 + 8, y0 + 8, x0 + 8 + (xs - x0 - 8) * k1, y1 - 8], 20, fill=(170, 176, 190))
            _txt(d, ((x0 + xs) / 2, y1 + 80), sc["a_label"], 42, INK + (int(255 * k1),), anchor="ms")
        if k2 > 0:
            bc = tuple(sc.get("b_color", GREEN))
            d.rounded_rectangle([xs, y0 + 8, xs + (x1 - 8 - xs) * k2, y1 - 8], 20, fill=bc)
            _txt(d, ((xs + x1) / 2, y1 + 80), sc["b_label"], 42, bc + (int(255 * k2),), anchor="ms", maxw=x1 - xs)
        _txt(d, (W / 2, y0 - 50), sc["caption"], 48, INK, anchor="ms")
        for it in sc.get("items", []):
            k = k_at(it)
            if k <= 0:
                continue
            e = _ease(k)
            if it.get("box"):
                _card(d, [140, it["y"] - 105, W - 140, it["y"] + 55], fill=(226, 246, 234))
            _txt(d, (W / 2, it["y"] + 20 * (1 - e)), it["text"], it.get("size", 60), tuple(it.get("color", INK)) + (int(255 * e),), anchor="ms")

    elif kind == "exam":
        k = _ease(lt / 0.6)
        x0, y0, x1, y1 = 90, 420 + 60 * (1 - k), W - 90, 1560 + 60 * (1 - k)
        _card(d, [x0, y0, x1, y1], fill=(255, 255, 255))
        for yy in range(int(y0) + 150, int(y1) - 20, 70):
            d.line([(x0 + 30, yy), (x1 - 30, yy)], fill=(170, 200, 235, 140), width=2)
        d.line([(x0 + 90, y0 + 20), (x0 + 90, y1 - 20)], fill=(230, 120, 120, 160), width=3)
        _txt(d, (x0 + 120, y0 + 95), sc["title"], 52, INK, maxw=x1 - x0 - 160)
        y = y0 + 210
        for it in sc["rows"]:
            kk = k_at(it)
            if kk <= 0:
                continue
            e = _ease(kk)
            _txt(d, (x0 + 120, y), it["text"], it.get("size", 40), tuple(it.get("color", INK)) + (int(255 * e),), maxw=x1 - x0 - 160)
            y += it.get("gap", 120)
        if lt > 1.2:
            s = _ease((lt - 1.2) / 0.4)
            _pill(d, x1 - 200, y0 - 10, sc.get("stamp", "SAVE ചെയ്യൂ"), int(40 * (0.7 + 0.3 * s)), bg=GOLD, fg=INK)

    elif kind == "end":
        k = _ease(lt / 0.6)
        for i, ln in enumerate(sc["lines_shown"]):
            _txt(d, (W / 2, 700 + i * 110), ln, 62, INK + (int(255 * k),), anchor="ms")
        if sc.get("hero"):
            _paste(img, _asset(cache, base, sc["hero"], 430, W - 240), W / 2, 1250, lt / 0.6)


def _frame_base(story):
    from PIL import ImageDraw
    img = _paper().convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    _pill(d, W / 2, 130, story.get("series", "നാട്ടിലെ കണക്ക്"), 38, bg=INK)
    _txt(d, (W / 2, H - 70), "@decodecacma", 34, (28, 36, 58, 150), anchor="ms")
    return img


def _subtitle(img, text, k):
    from PIL import ImageDraw
    d = ImageDraw.Draw(img, "RGBA")
    size = 46
    lines = K._wrap(d, text, size, W - 240)
    lh = int(size * 1.45)
    h = lh * len(lines) + 40
    y0 = H - 190 - h
    d.rounded_rectangle([90, y0, W - 90, y0 + h], 26, fill=(28, 36, 58, int(225 * k)))
    for i, ln in enumerate(lines):
        _txt(d, (W / 2, y0 + 20 + (i + 1) * lh - 14), ln, size, (255, 255, 255, int(255 * k)), anchor="ms")


def render(episode: str) -> dict:
    from PIL import Image
    base = ROOT / "stories" / "kanakku"
    story = json.loads((base / f"{episode}.json").read_text())
    clips = K.voices(story)
    plan, t = [], 0.0
    for si, sc in enumerate(story["scenes"]):
        start = t
        t += sc.get("lead", 0.4)
        lines = []
        for li, ln in enumerate(sc.get("lines", [])):
            a = clips[(si, li)]
            lines.append({"t0": t, "t1": t + len(a) / SR, "say": ln.get("shown", ln["say"]), "audio": a})
            t += len(a) / SR + sc.get("gap", 0.3)
        t += sc.get("hold", 0.6)
        plan.append({"start": start, "end": t, "sc": sc, "lines": lines})
    total = t

    n = int(total * SR)
    voice = np.zeros(n + SR, dtype=np.float32)
    duck = np.ones(n + SR, dtype=np.float32)
    for p in plan:
        for ln in p["lines"]:
            s = int(ln["t0"] * SR)
            voice[s:s + len(ln["audio"])] += ln["audio"][: len(voice) - s]
            duck[s:int(ln["t1"] * SR)] = 0.45
    voice, duck = voice[:n], duck[:n]
    mix = voice / (abs(voice).max() + 1e-9) * 0.9 + K.music(total)[:n] * 0.10 * duck
    mix = (mix / max(1.0, abs(mix).max()) * 32000).astype(np.int16)
    out = base / "out"
    out.mkdir(parents=True, exist_ok=True)
    raw = out / f"{episode}.raw"
    raw.write_bytes(mix.tobytes())

    frame0 = _frame_base(story)
    cache: dict = {}

    def scene_img(i, tt):
        p = plan[i]
        img = frame0.copy()
        ats = [ln["t0"] - p["start"] for ln in p["lines"]]
        draw_scene(img, p["sc"], tt - p["start"], ats, base, cache)
        for ln in p["lines"]:
            if ln["t0"] - 0.05 <= tt <= ln["t1"] + 0.25:
                _subtitle(img, ln["say"], max(0.0, min(1.0, (tt - ln["t0"] + 0.05) / 0.15, (ln["t1"] + 0.25 - tt) / 0.15)))
        return img

    mp4 = out / f"{episode}.mp4"
    ff = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", str(raw),
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(mp4)],
                          stdin=subprocess.PIPE)
    cover = None
    first_next: dict = {}
    print(f"drawing {int(total * FPS)} frames", flush=True)
    for f in range(int(total * FPS)):
        tt = f / FPS
        i = max(j for j, p in enumerate(plan) if p["start"] <= tt)
        img = scene_img(i, tt)
        e = plan[i]["end"]
        if tt > e - XF and i + 1 < len(plan):
            if i + 1 not in first_next:
                first_next[i + 1] = scene_img(i + 1, plan[i + 1]["start"])
            img = Image.blend(img, first_next[i + 1], (tt - (e - XF)) / XF)
        if cover is None and tt > 1.0:
            cover = img.copy()
        ff.stdin.write(img.convert("RGB").tobytes())
    ff.stdin.close()
    ff.wait()
    raw.unlink(missing_ok=True)
    cover_img = cover
    cover_img.convert("RGB").save(out / f"{episode}_cover.jpg", quality=90)
    if story.get("cover"):
        globals()["cover"](episode)
    return {"video": str(mp4.relative_to(ROOT)), "seconds": round(total, 1)}


def cover(episode: str) -> Path:
    """The reel's thumbnail: 1080x1920, everything that matters inside the middle 1080x1350 (the profile grid)."""
    from PIL import ImageDraw
    base = ROOT / "stories" / "kanakku"
    story = json.loads((base / f"{episode}.json").read_text())
    cv = story["cover"]
    img = _paper().convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    _pill(d, W / 2, 360, story.get("series", "നാട്ടിലെ കണക്ക്"), 40, bg=INK)
    _txt(d, (W / 2, 520), cv["line1"], 84, INK, anchor="ms", maxw=W - 120)
    _txt(d, (W / 2, 640), cv["line2"], 104, RED, anchor="ms", maxw=W - 100)
    cache: dict = {}
    has_cmp = "from" in cv and "to" in cv
    hero = _asset(cache, base, cv["hero"], 560 if has_cmp else 760, W - 160)
    _paste(img, hero, W / 2, 700 + hero.height / 2 + 20, 1.0)
    if has_cmp:
        y0 = 1310
        _card(d, [100, y0, W - 100, y0 + 300], fill=CARD)
        w = _txt(d, (300, y0 + 200), str(cv["from"]), 140, (150, 156, 170), anchor="ms")
        d.line([(300 - w / 2 - 12, y0 + 152), (300 + w / 2 + 12, y0 + 152)], fill=RED, width=12)
        _txt(d, (W / 2, y0 + 190), ">", 90, INK, anchor="ms")
        _txt(d, (W - 300, y0 + 210), str(cv["to"]), 180, RED, anchor="ms")
        _txt(d, (W / 2, y0 + 275), cv.get("unit", ""), 42, INK, anchor="ms")
    elif cv.get("tag"):
        _pill(d, W / 2, 1500, cv["tag"], 64, bg=GOLD, fg=INK)
    out = base / "out" / f"{episode}_thumb.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out, quality=92)
    return out


def post(episode: str) -> int:
    """Posts stories/kanakku/out/<episode>.mp4 on Decode with the designed cover and <episode>.caption.txt.
    Never twice: posted.json, and the caption's last line 'ref ...' is looked for among recent posts."""
    import os
    import re
    from .config import Config
    from .hosting import HostingError, public_url, urls_for, video_urls
    from .instagram import Instagram
    cfg = Config()
    base = ROOT / "stories" / "kanakku"
    caption = (base / f"{episode}.caption.txt").read_text().strip()
    rec = base / "posted.json"
    posted = json.loads(rec.read_text()) if rec.exists() else {}
    if episode in posted:
        print(f"already posted: {posted[episode].get('permalink')}")
        return 0
    ml = cfg.raw.get("malayalam") or {}
    token = "".join(os.environ.get("IG_ACCESS_TOKEN_DECODE", "").split())
    if not token:
        print("IG_ACCESS_TOKEN_DECODE is missing")
        return 1
    ig = Instagram(host=cfg.instagram.get("graph_host", "graph.instagram.com"),
                   version=cfg.instagram.get("api_version", "v26.0"), token=token, user_id=str(ml.get("ig_user_id", "")))
    ref = re.search(r"ref (\S+)\s*$", caption).group(1)
    already = ig.find_by_ref(ref)
    if already:
        result = {"media_id": already["id"], "permalink": already.get("permalink", ""), "note": "found existing post"}
    else:
        cover_url = ""
        thumb = base / "out" / f"{episode}_thumb.jpg"
        try:
            if thumb.exists():                       # committed with the video: served from the public repo
                cover_url = urls_for([thumb], cfg.instagram)[0][0]
            else:
                cover_url = public_url("cloudinary", cover(episode), cfg.instagram)
        except (HostingError, KeyError, OSError) as exc:
            print(f"no designed cover ({exc}); using a frame")
        print(f"cover: {cover_url or 'frame at 2.5 s'}")
        result = ig.post_reel(video_urls(base / "out" / f"{episode}.mp4", cfg.instagram), caption, share_to_feed=True,
                              trial=None, audio_name="നാട്ടിലെ കണക്ക് · Decode CA CMA", thumb_offset=2500,
                              cover_url=cover_url)
    result["posted_at"] = cfg.now().isoformat(timespec="seconds")
    posted[episode] = result
    rec.write_text(json.dumps(posted, indent=1, ensure_ascii=False))
    print(f"posted: {result.get('permalink')}")
    return 0


if __name__ == "__main__":  # python -m mcq_agent.kanakku auto_rickshaw | cover <ep> | post <ep>
    import sys
    if sys.argv[1] == "cover":
        print(cover(sys.argv[2]))
    elif sys.argv[1] == "post":
        sys.exit(post(sys.argv[2]))
    else:
        print(render(sys.argv[1]))
