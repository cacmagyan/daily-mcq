"""Decode കഥകൾ, animated: a calm narrator tells a short serial story (Part 1, 2, 3...) over animated
cartoon scenes. The cast are cut-out character poses (stories/<series>/cast/<who>_<pose>.png, drawn
from one character sheet each, in the explainer students' style) placed on painted backgrounds
(stories/<series>/src/bg_<name>.png). They breathe, blink, bob while they speak, slide in, and change
pose with a quick dissolve; the camera drifts slowly; a desk or wall can sit in front of them. Some
scenes are close-up inserts drawn here (a result page with a FAIL stamp, a phone with a friend's status).

stories/<series>/<part>.json:
  {"title": "...", "part": 1, "next": "Part 2-ന് ഫോളോ ചെയ്യൂ", "end_question": "...",
   "cast": {who: {"label", "color", "voice", "style"}},           # "narrator" is one of them
   "scenes": [{"bg": "desk", "fg_line": 888, "move": "in", "caption": "...", "ambience": "night",
               "actors": [{"id": "arjun", "pose": "arjun_tired", "x": 560, "bottom": 1560, "h": 900,
                           "enter": 0.0}],
               "lines": [{"who": "narrator", "say": "...", "pose": {"arjun": "arjun_cry"}}],
               "insert": {"kind": "result" | "phone", ...}, "hold": 2.0}]}
Coordinates are on the 1166 x 2074 canvas (the frame is its middle at zoom 1). Output:
stories/<series>/out/<part>.mp4 and _cover.jpg. Nothing is posted from here.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import numpy as np

from . import kadha as K
from .config import ROOT

W, H, FPS, SR = 1080, 1920, 30, 24000
CW, CH = 1166, 2074
GAP = 0.45
XF = 0.5


# ── pictures ──
def _bg(path: Path):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    im = im.crop((0, 0, w, int(h * 0.91)))                  # Gemini's sparkle sits in the bottom corner
    s = max(CW / im.width, CH / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    l, t = (im.width - CW) // 2, (im.height - CH) // 2
    return im.crop((l, t, l + CW, t + CH)), s, l, t


class Cast:
    def __init__(self, folder: Path):
        self.folder = folder
        self.meta = json.loads((folder / "cast.json").read_text())
        self.cache = {}

    def get(self, pose: str, h: int):
        """(picture, closed-eyes picture or None) scaled to height h."""
        from PIL import Image, ImageDraw, ImageFilter
        key = (pose, h)
        if key in self.cache:
            return self.cache[key]
        im = Image.open(self.folder / f"{pose}.png").convert("RGBA")
        im.putalpha(im.getchannel("A").filter(ImageFilter.MinFilter(5)).filter(ImageFilter.GaussianBlur(0.8)))
        s = h / im.height
        pic = im.resize((round(im.width * s), h), Image.LANCZOS)
        shut = None
        eyes = self.meta.get(pose, {}).get("eyes") or []
        if len(eyes) == 2:
            shut = pic.copy()
            d = ImageDraw.Draw(shut)
            a = np.asarray(pic)
            for x0, y0, x1, y1 in eyes:
                x0, y0, x1, y1 = (v * s for v in (x0, y0, x1, y1))
                ew, eh = x1 - x0, y1 - y0
                cx = (x0 + x1) / 2
                sy = min(a.shape[0] - 1, int(y1 + eh * 0.45))
                skin = tuple(int(v) for v in a[sy, int(cx), :3])
                d.ellipse([x0 - ew * 0.2, y0 - eh * 0.25, x1 + ew * 0.2, y1 + eh * 0.2], fill=skin + (255,))
                d.arc([x0 - ew * 0.05, y0 + eh * 0.05, x1 + ew * 0.05, y1 + eh * 0.35], 200, 340,
                      fill=(58, 36, 26, 255), width=max(3, int(eh * 0.12)))
            shut = shut.filter(ImageFilter.SMOOTH) if False else shut
        self.cache[key] = (pic, shut)
        return pic, shut


def _glow(img, x, y, r, col, a):
    from PIL import Image, ImageDraw, ImageFilter
    lay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(lay).ellipse([x - r, y - r, x + r, y + r], fill=col + (int(a),))
    lay = lay.filter(ImageFilter.GaussianBlur(r * 0.45))
    img.alpha_composite(lay)


def _motes(img, box, t, n=14, seed=3):
    from PIL import ImageDraw
    rnd = np.random.default_rng(seed)
    d = ImageDraw.Draw(img, "RGBA")
    x0, y0, x1, y1 = box
    for i in range(n):
        px, py, sp, ph = rnd.random(), rnd.random(), 0.02 + 0.03 * rnd.random(), rnd.random() * 6.28
        x = x0 + (px + 0.03 * math.sin(t * 0.7 + ph)) % 1 * (x1 - x0)
        y = y0 + (py - sp * t) % 1 * (y1 - y0)
        a = int(90 + 80 * math.sin(t * 1.3 + ph))
        r = 2 + (i % 3)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 236, 180, max(0, a)))


def _camera(canvas, k: float, mode: str):
    from PIL import Image
    z = {"in": 1.0 + 0.07 * k, "out": 1.07 - 0.07 * k, "still": 1.02}.get(mode, 1.0 + 0.05 * k)
    cw, ch = W / z, H / z
    cx = CW / 2 + {"left": 30, "right": -30}.get(mode, 0) * (1 - 2 * k)
    cy = CH / 2 + {"up": 40}.get(mode, 0) * (1 - 2 * k)
    return canvas.resize((W, H), Image.BICUBIC, box=(cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2))


_SHADE = []


def _shade():
    from PIL import Image
    if not _SHADE:
        a = np.zeros((H, 1), dtype=np.float32)
        y = np.arange(H)
        a[:, 0] = np.clip((y - 1300) / 520, 0, 1) ** 1.4 * 235
        lay = Image.new("RGBA", (W, H), (6, 8, 16, 0))
        lay.putalpha(Image.fromarray(a.astype(np.uint8)).resize((W, H)))
        _SHADE.append(lay)
    return _SHADE[0]


# ── close-up inserts ──
def _insert_result(t: float, ins: dict):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (10, 14, 28, 255))
    _glow(img, W // 2, 900, 620, (70, 120, 220), 90)
    d = ImageDraw.Draw(img, "RGBA")
    z = 1 + 0.04 * min(1, t / 4)
    sx, sy, sw, sh = W / 2 - 450 * z, 520 - 40 * z, 900 * z, 640 * z
    d.rounded_rectangle([sx - 26, sy - 26, sx + sw + 26, sy + sh + 26], 34, fill=(34, 36, 44))
    d.rounded_rectangle([sx, sy, sx + sw, sy + sh], 14, fill=(244, 246, 250))
    d.rectangle([sx, sy, sx + sw, sy + 90 * z], fill=(30, 70, 140))
    f = K._font
    d.text((sx + 36 * z, sy + 45 * z), ins.get("header", "Examination Result"), font=f(int(38 * z)), fill="white", anchor="lm")
    rows = ins.get("rows", [])
    for i, (a, b) in enumerate(rows):
        y = sy + (150 + i * 74) * z
        d.text((sx + 50 * z, y), a, font=f(int(34 * z), False), fill=(90, 96, 112), anchor="lm")
        d.text((sx + sw - 50 * z, y), b, font=f(int(36 * z)), fill=(30, 34, 46), anchor="rm")
    # the stamp
    at = ins.get("at", 1.6)
    if t > at:
        k = min(1.0, (t - at) / 0.35)
        s = 1.5 - 0.5 * k
        col = (220, 50, 50) if not ins.get("good") else (40, 170, 90)
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        txt = ins.get("stamp", "FAIL")
        bw, bh = 520 * s, 200 * s
        cx, cy = W / 2 + 120, sy + sh - 150 * z
        ld.rounded_rectangle([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], 26, outline=col + (int(255 * k),), width=int(14 * s))
        ld.text((cx, cy), txt, font=f(int(140 * s)), fill=col + (int(255 * k),), anchor="mm")
        lay = lay.rotate(-12, center=(cx, cy), resample=Image.BICUBIC)
        img.alpha_composite(lay)
    # laptop base
    d.polygon([(sx - 120, sy + sh + 40), (sx + sw + 120, sy + sh + 40), (sx + sw + 200, sy + sh + 130), (sx - 200, sy + sh + 130)], fill=(52, 54, 64))
    return img


def _insert_phone(t: float, ins: dict):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (12, 14, 26, 255))
    _glow(img, W // 2, 1000, 560, (120, 90, 200), 80)
    d = ImageDraw.Draw(img, "RGBA")
    rise = 60 * max(0.0, 1 - t / 0.6) ** 2
    px, py, pw, ph = W / 2 - 300, 330 + rise, 600, 1180
    d.rounded_rectangle([px, py, px + pw, py + ph], 70, fill=(20, 20, 24))
    d.rounded_rectangle([px + 18, py + 18, px + pw - 18, py + ph - 18], 56, fill=(28, 96, 82))
    sx, sy = px + 18, py + 18
    sw = pw - 36
    # the status progress bar
    p = min(1.0, t / max(1.0, ins.get("dur", 5)))
    d.rounded_rectangle([sx + 30, sy + 40, sx + sw - 30, sy + 48], 4, fill=(255, 255, 255, 90))
    d.rounded_rectangle([sx + 30, sy + 40, sx + 30 + (sw - 60) * p, sy + 48], 4, fill=(255, 255, 255, 240))
    d.ellipse([sx + 30, sy + 80, sx + 110, sy + 160], fill=(255, 200, 80))
    f = K._font
    d.text((sx + 70, sy + 120), ins.get("initial", "R"), font=f(44), fill=(60, 40, 10), anchor="mm")
    d.text((sx + 130, sy + 105), ins.get("name", "Rahul"), font=f(40), fill="white", anchor="lm")
    d.text((sx + 130, sy + 145), ins.get("when", "just now"), font=f(28, False), fill=(220, 240, 235), anchor="lm")
    rnd = np.random.default_rng(5)
    for i in range(40):                                   # confetti falling
        x = sx + 40 + rnd.random() * (sw - 80)
        y = sy + 220 + ((rnd.random() * 700 + t * (120 + 80 * rnd.random())) % 760)
        c = [(255, 90, 90), (255, 210, 60), (120, 200, 255), (160, 255, 140)][i % 4]
        d.rectangle([x, y, x + 12, y + 20], fill=c + (230,))
    pop = min(1.0, t / 0.5)
    big = ins.get("big", "PASSED!")
    d.text((sx + sw / 2, sy + 540), big, font=f(int(96 * (0.8 + 0.2 * pop))), fill=(255, 255, 255), anchor="mm")
    d.text((sx + sw / 2, sy + 650), ins.get("small", "CA Inter cleared"), font=f(44, False), fill=(230, 255, 245), anchor="mm")
    return img


def _insert_oldsheet(t: float, ins: dict):
    """An old, yellowed marksheet: the rows appear one by one."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (18, 14, 10, 255))
    _glow(img, W // 2, 900, 640, (255, 190, 110), 80)
    d = ImageDraw.Draw(img, "RGBA")
    z = 1 + 0.03 * min(1, t / 5)
    x0, y0, w, h = W / 2 - 400 * z, 380, 800 * z, 1020 * z
    d.polygon([(x0, y0 + 10), (x0 + w - 12, y0), (x0 + w, y0 + h - 8), (x0 + 8, y0 + h)], fill=(232, 214, 168))
    from PIL import ImageFilter
    st = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st)
    rnd = np.random.default_rng(2)
    for _ in range(10):                                     # faint age stains
        cx, cy, r = x0 + 60 + rnd.random() * (w - 120), y0 + 60 + rnd.random() * (h - 120), 30 + rnd.random() * 70
        sd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(170, 135, 70, 28))
    img.alpha_composite(st.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img, "RGBA")
    f = K._font
    ink = (70, 50, 30)
    d.text((W / 2, y0 + 90), ins.get("head", "UNIVERSITY OF KERALA"), font=f(40), fill=ink, anchor="mm")
    d.text((W / 2, y0 + 150), ins.get("sub", "B.Com Degree Examination"), font=f(32, False), fill=ink, anchor="mm")
    d.line([(x0 + 60, y0 + 200), (x0 + w - 60, y0 + 200)], fill=ink, width=3)
    d.text((x0 + 70, y0 + 260), ins.get("name", "Name: RAJAN K"), font=f(34, False), fill=ink, anchor="lm")
    for i, (when, res, good) in enumerate(ins.get("rows", [])):
        at = 0.6 + i * ins.get("step", 1.6)
        if t < at:
            continue
        k = min(1.0, (t - at) / 0.4)
        y = y0 + 400 + i * 170
        d.text((x0 + 70, y), when, font=f(40, False), fill=ink + (int(255 * k),), anchor="lm")
        col = (40, 140, 70) if good else (190, 40, 40)
        d.rounded_rectangle([x0 + w - 360, y - 50, x0 + w - 70, y + 50], 14, outline=col + (int(255 * k),), width=6)
        d.text((x0 + w - 215, y), res, font=f(48), fill=col + (int(255 * k),), anchor="mm")
    return img


def _insert_text(t: float, ins: dict):
    """Dark screen with a line or two of text fading in, one after another."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (8, 10, 20, 255))
    _glow(img, W // 2, 960, 520, (255, 200, 90), 50 + 20 * math.sin(t * 1.5))
    d = ImageDraw.Draw(img, "RGBA")
    y = 820
    for i, (txt, size, col, at) in enumerate(ins["texts"]):
        if t < at:
            continue
        k = min(1.0, (t - at) / 0.7)
        for ln in K._wrap(d, txt, size, W - 200):
            K._text_runs(d, (W / 2, y + 20 * (1 - k)), ln, size, tuple(col) + (int(255 * k),), anchor="ms")
            y += int(size * 1.5)
        y += 40
    return img


INSERTS = {"result": _insert_result, "phone": _insert_phone, "oldsheet": _insert_oldsheet, "text": _insert_text}


# ── text on top ──
def _title(img, text):
    from PIL import ImageDraw
    d = ImageDraw.Draw(img, "RGBA")
    K._text_runs(d, (W / 2 + 3, 173), text, 58, (0, 0, 0, 150), anchor="ms")
    K._text_runs(d, (W / 2, 170), text, 58, (255, 214, 102), anchor="ms")


def _subtitle(img, label, color, text, k):
    from PIL import ImageDraw
    d = ImageDraw.Draw(img, "RGBA")
    size = 50
    lines = K._wrap(d, text, size, W - 220)
    lh = int(size * 1.5)
    top = 70 if label else 30
    hgt = lh * len(lines) + top + 20
    y0 = H - 250 - hgt
    a = int(195 * k)
    d.rounded_rectangle([70, y0, W - 70, y0 + hgt], radius=34, fill=(10, 12, 22, a))
    if label:
        K._text_runs(d, (110, y0 + 52), label, 34, tuple(color) + (int(255 * k),))
    for i, ln in enumerate(lines):
        K._text_runs(d, (W / 2, y0 + top + 42 + i * lh), ln, size, (255, 255, 255, int(255 * k)), anchor="ms")


def _caption(img, text, k):
    from PIL import ImageDraw
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle([W / 2 - 340, 250, W / 2 + 340, 350], radius=30, fill=(12, 14, 24, int(170 * k)))
    K._text_runs(d, (W / 2, 318), text, 48, (255, 255, 255, int(255 * k)), anchor="ms")


def end_card(story: dict):
    from PIL import ImageDraw
    img = K.end_card({"end_question": story["end_question"]}, 0)
    d = ImageDraw.Draw(img, "RGBA")
    if story.get("next"):
        d.rounded_rectangle([W / 2 - 380, 1430, W / 2 + 380, 1540], radius=40, fill=(255, 214, 102))
        K._text_runs(d, (W / 2, 1505), story["next"], 50, (20, 20, 30), anchor="ms")
    return img.convert("RGBA")


# ── sound extras ──
def _crickets(total):
    t = np.arange(int(total * SR)) / SR
    out = np.zeros_like(t)
    rnd = np.random.default_rng(1)
    for _ in range(int(total / 1.3)):
        s = rnd.random() * total
        for k in range(3):
            st = int((s + k * 0.06) * SR)
            n = int(0.035 * SR)
            seg = np.sin(2 * np.pi * 4300 * np.arange(n) / SR) * np.hanning(n)
            out[st:st + n] += seg[: max(0, len(out) - st)]
    return out


def _ding(at, total):
    out = np.zeros(int(total * SR))
    for f, d0 in ((1318.5, 0), (1760, 0.12)):
        s = int((at + d0) * SR)
        n = int(0.6 * SR)
        tt = np.arange(n) / SR
        seg = np.sin(2 * np.pi * f * tt) * np.exp(-tt * 7)
        out[s:s + n] += seg[: max(0, len(out) - s)]
    return out


def _thud(at, total):
    out = np.zeros(int(total * SR))
    s = int(at * SR)
    n = int(0.5 * SR)
    tt = np.arange(n) / SR
    seg = np.sin(2 * np.pi * (70 - 30 * tt) * tt) * np.exp(-tt * 9)
    out[s:s + n] += seg[: max(0, len(out) - s)]
    return out


def _env(audio):
    win = SR // FPS
    n = len(audio) // win
    e = np.sqrt((audio[: n * win].reshape(n, win) ** 2).mean(1))
    return e / (e.max() + 1e-9)


# ── the reel ──
def render(series: str, part: str, preview: list | None = None) -> dict:
    """preview = [(scene, seconds into it), ...]: no voices, just those frames saved as PNGs."""
    from PIL import Image

    base = ROOT / "stories" / series
    story = json.loads((base / f"{part}.json").read_text())
    cast = Cast(base / "cast")
    if preview:
        clips = {(si, li): np.zeros(int(SR * (0.6 + 0.075 * len(ln['say']))), dtype=np.float32)
                 for si, sc in enumerate(story['scenes']) for li, ln in enumerate(sc.get('lines', []))}
    else:
        clips = K.voices(story)
    title = story["title"]

    plan, t = [], 0.0
    for si, sc in enumerate(story["scenes"]):
        start, lines = t, []
        t += sc.get("lead", 0.6)
        for li, ln in enumerate(sc.get("lines", [])):
            a = clips[(si, li)]
            lines.append({"t0": t, "t1": t + len(a) / SR, "who": ln["who"], "say": ln.get("shown", ln["say"]),
                          "audio": a, "env": _env(a), "pose": ln.get("pose", {})})
            t += len(a) / SR + sc.get("gap", GAP)
        t += sc.get("hold", 0.0 if lines else 2.5)
        t += sc.get("tail", 0.5)
        p = {"start": start, "end": t, "sc": sc, "lines": lines}
        for a in sc.get("actors", []):                          # an actor can walk in on a given line
            if "enter_line" in a and a["enter_line"] < len(lines):
                a["enter"] = lines[a["enter_line"]]["t0"] - start - 0.2
        if sc.get("bg"):
            p["bg"], s, l, tp = _bg(base / "src" / f"bg_{sc['bg']}.png")
            if sc.get("fg_line") or sc.get("fg_boxes"):          # what stands in front of the cast
                fg = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
                boxes = [[0, sc["fg_line"], 99999, 99999]] if sc.get("fg_line") else []
                for bx in boxes + sc.get("fg_boxes", []):
                    x0, y0 = max(0, round(bx[0] * s - l)), max(0, round(bx[1] * s - tp))
                    x1, y1 = min(CW, round(bx[2] * s - l)), min(CH, round(bx[3] * s - tp))
                    if x1 > x0 and y1 > y0:
                        fg.paste(p["bg"].crop((x0, y0, x1, y1)), (x0, y0))
                p["fg"], p["fg_y"] = fg, 0
            p["bg"] = p["bg"].convert("RGBA")
        plan.append(p)
    end0 = t
    total = end0 + 3.6

    # sound: voices, soft piano, night crickets, the phone ding / stamp thud
    mix = np.zeros(int((total + 1) * SR), dtype=np.float32)
    duck = np.ones(len(mix))
    fx = np.zeros(len(mix))
    for p in plan:
        for ln in p["lines"]:
            s = int(ln["t0"] * SR)
            mix[s:s + len(ln["audio"])] += ln["audio"][: len(mix) - s]
            duck[int(ln["t0"] * SR): int(ln["t1"] * SR)] = 0.5
        ins = p["sc"].get("insert")
        if ins and ins["kind"] == "phone":
            fx[: int(total * SR)] += 0.35 * _ding(p["start"] + 0.15, total)
        if ins and ins["kind"] == "result":
            fx[: int(total * SR)] += 0.6 * _thud(p["start"] + ins.get("at", 1.6), total)
        if p["sc"].get("ambience") == "night":
            a, b = int(p["start"] * SR), int(p["end"] * SR)
            cr = _crickets((b - a) / SR + 0.1)[: b - a]
            fx[a:a + len(cr)] += 0.025 * cr
    n = int(total * SR)
    mix, duck, fx = mix[:n], duck[:n], fx[:n]
    m = K.music(total)[:n]
    mix = mix / (abs(mix).max() + 1e-9) * 0.9 + m * 0.13 * duck + fx
    mix = (mix / max(1.0, abs(mix).max()) * 32000).astype(np.int16)
    out = base / "out"
    out.mkdir(exist_ok=True)
    raw = out / f"{part}.raw"
    raw.write_bytes(mix.tobytes())

    def actor_pose(p, a, tt):
        pose, since = a["pose"], p["start"]
        prev = None
        for ln in p["lines"]:
            if a["id"] in ln["pose"] and ln["t0"] - 0.15 <= tt:
                prev, pose, since = pose, ln["pose"][a["id"]], ln["t0"] - 0.15
        return pose, prev, tt - since

    def scene_frame(i, tt):
        p = plan[i]
        sc = p["sc"]
        lt = tt - p["start"]
        k = lt / max(0.1, p["end"] - p["start"])
        if sc.get("insert"):
            img = INSERTS[sc["insert"]["kind"]](lt, sc["insert"])
        else:
            canvas = p["bg"].copy()
            for g in sc.get("glows", []):
                _glow(canvas, g[0], g[1], g[2], tuple(g[3]), g[4] * (0.85 + 0.15 * math.sin(tt * 2.1 + g[0])))
            for j, a in enumerate(sc.get("actors", [])):
                if lt < a.get("enter", 0):
                    continue
                pose, prev, since = actor_pose(p, a, tt)
                pic, shut = cast.get(pose, a["h"])
                ph = j * 1.7
                y = a["bottom"] - pic.height + 4 * math.sin(tt * 1.8 + ph)
                x = a["x"] - pic.width / 2 + 2.5 * math.sin(tt * 0.9 + ph)
                for ln in p["lines"]:                          # bob with the voice
                    if ln["who"] == a["id"] and ln["t0"] <= tt <= ln["t1"]:
                        fi = min(len(ln["env"]) - 1, int((tt - ln["t0"]) * FPS))
                        y -= 9 * ln["env"][fi]
                ea = min(1.0, (lt - a.get("enter", 0)) / 0.45)
                y += 50 * (1 - ea) ** 2
                blink = shut is not None and ((tt + ph) % 3.7) < 0.13
                use = shut if blink else pic
                if ea < 1:
                    use = use.copy()
                    use.putalpha(use.getchannel("A").point(lambda v: int(v * ea)))
                if prev and since < 0.3:                       # dissolve from the last pose
                    old, _ = cast.get(prev, a["h"])
                    oa = old.copy()
                    oa.putalpha(oa.getchannel("A").point(lambda v: int(v * (1 - since / 0.3))))
                    canvas.alpha_composite(oa, (int(a["x"] - old.width / 2), int(a["bottom"] - old.height)))
                    use = use.copy()
                    use.putalpha(use.getchannel("A").point(lambda v: int(v * since / 0.3)))
                canvas.alpha_composite(use, (int(x), int(y)))
            if "fg" in p:
                canvas.alpha_composite(p["fg"], (0, p["fg_y"]))
            if sc.get("motes"):
                _motes(canvas, sc["motes"], tt)
            img = _camera(canvas, k, sc.get("move", "in"))
            img.alpha_composite(_shade())                          # the cast fade into the dark at the bottom
        if sc.get("caption"):
            _caption(img, sc["caption"], min(1.0, lt / 0.5))
        for ln in p["lines"]:
            if ln["t0"] - 0.1 <= tt <= ln["t1"] + 0.35:
                c = story["cast"][ln["who"]]
                kk = min(1.0, (tt - ln["t0"] + 0.1) / 0.2, (ln["t1"] + 0.35 - tt) / 0.2)
                _subtitle(img, "" if ln["who"] == "narrator" else c["label"], c["color"], ln["say"], max(0.0, kk))
        return img

    if preview:
        outs = []
        for si, lt in preview:
            img = scene_frame(si, plan[si]["start"] + lt)
            _title(img, title)
            pth = out / f"_preview_{si}_{lt}.png"
            img.convert("RGB").save(pth)
            outs.append(str(pth))
        end_card(story).convert("RGB").save(out / "_preview_end.png")
        raw.unlink(missing_ok=True)
        return {"frames": outs}
    mp4 = out / f"{part}.mp4"
    ff = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-f", "s16le", "-ar", str(SR), "-ac", "1",
                           "-i", str(raw), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(mp4)],
                          stdin=subprocess.PIPE)
    endc = end_card(story)
    cover = None
    for f in range(int(total * FPS)):
        tt = f / FPS
        if tt >= end0:
            img = endc.copy()
        else:
            i = max(j for j, p in enumerate(plan) if p["start"] <= tt)
            img = scene_frame(i, tt)
            nxt = plan[i]["end"]
            if tt > nxt - XF:
                other = scene_frame(i + 1, plan[i + 1]["start"]) if i + 1 < len(plan) else endc
                img = Image.blend(img.convert("RGBA"), other.convert("RGBA"), (tt - (nxt - XF)) / XF)
            _title(img, title)
        if cover is None and tt > 1.2:
            cover = img.copy()
        ff.stdin.write(img.convert("RGB").tobytes())
    ff.stdin.close()
    ff.wait()
    raw.unlink(missing_ok=True)
    cover.convert("RGB").save(out / f"{part}_cover.jpg", quality=90)
    return {"video": str(mp4.relative_to(ROOT)), "seconds": round(total, 1)}


if __name__ == "__main__":  # python -m mcq_agent.kadha_anim arjun part1
    import sys
    spec = json.loads((ROOT / "stories" / sys.argv[1] / f"{sys.argv[2]}.json").read_text())
    if "segments" in spec:                                  # made from AI video clips
        from . import kadha_cut
        print(kadha_cut.render(sys.argv[1], sys.argv[2]))
    else:
        print(render(sys.argv[1], sys.argv[2]))
