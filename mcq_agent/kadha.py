"""Decode കഥകൾ: short Malayalam story reels about CA/CMA student life (Decode CA CMA).

A story is stories/<name>/story.json: scenes, each with a picture (img/<id>.jpg, made in Gemini from one
character sheet so the family looks the same), the lines said over it, an optional on-screen caption
("6 മാസം കഴിഞ്ഞ്") and an optional stamp (the result screen: FAIL / PASS). Each character has their own
Gemini voice (all of one character's lines in one take, split at the pauses). The pictures move slowly
(push-in / pull-out / pan), cross-fade, and carry Malayalam subtitles over a soft, slow piano bed.
Output: stories/<name>/out/<name>.mp4 and _cover.jpg. Nothing is posted from here.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from .config import ROOT

W, H, FPS, SR = 1080, 1920, 30, 24000
GAP = 0.35            # between lines
SILENT = 2.6          # a scene with no lines


# ── sound ──
def voices(story: dict) -> dict[tuple[int, int], np.ndarray]:
    """{(scene, line): clip} — each character's lines in one Gemini take, split at the pauses."""
    from . import cartoon_video as V
    from . import gemini_tts as G
    from .qt3d import resample

    ln_say = lambda si, li: story["scenes"][si]["lines"][li]["say"]  # noqa: E731

    cast = story["cast"]
    by_who: dict[str, list[tuple[int, int, str]]] = {}
    for si, sc in enumerate(story["scenes"]):
        for li, ln in enumerate(sc.get("lines", [])):
            by_who.setdefault(ln["who"], []).append((si, li, ln["say"]))
    out = {}
    for who, items in by_who.items():
        says = [s for _, _, s in items]
        v, style = cast[who]["voice"], cast[who]["style"]
        a, rate, _ = G.one_take([s + " <short pause>" for s in says], voice=v, style=style)
        segs = G.split(a, rate, says)
        if len(segs) != len(says) or any(len(x) < 0.35 * rate for x in segs):
            segs = []
            for s in says:
                a1, rate, _ = G.one_take([s], voice=v, style=style)
                segs.append(a1)
        for (si, li, _), seg in zip(items, segs):
            seg = np.asarray(resample(seg, rate, SR) if rate != SR else seg, dtype=np.float32)
            lo, hi = V.voiced_span(seg)                     # no long silences around a line
            seg = seg[max(0, lo - int(0.08 * SR)): hi + int(0.12 * SR)]
            if len(seg) > 9 * SR:                           # a bad split: say this one line alone
                a1, r1, _ = G.one_take([ln_say(si, li)], voice=v, style=style)
                seg = np.asarray(resample(a1, r1, SR) if r1 != SR else a1, dtype=np.float32)
            out[(si, li)] = seg
    return out


def _pluck(f, dur):
    t = np.arange(int(dur * SR)) / SR
    tone = sum(np.sin(2 * np.pi * f * k * t) / (k * k) for k in (1, 2, 3, 4))
    return tone * np.exp(-t * 2.4) * np.minimum(1, t * 80)


def music(total: float) -> np.ndarray:
    """A slow, soft piano-like arpeggio in A minor (Am F C G) — emotional, not sad."""
    beat = 60 / 66
    chords = [[57, 60, 64, 69], [53, 57, 60, 65], [48, 55, 60, 64], [55, 59, 62, 67]]
    pat = [0, 1, 2, 3, 2, 1]
    out = np.zeros(int((total + 3) * SR))
    t, i = 0.0, 0
    while t < total:
        bar = int(t / (beat * 6)) % 4
        n = chords[bar][pat[i % 6]] + 12
        s = int(t * SR)
        seg = _pluck(440 * 2 ** ((n - 69) / 12), 2.4)[: len(out) - s]
        out[s:s + len(seg)] += seg * (0.8 if i % 6 == 0 else 0.5)
        if i % 6 == 0:
            tb = np.arange(int(beat * 6 * SR)) / SR
            b = np.sin(2 * np.pi * 440 * 2 ** ((chords[bar][0] - 81) / 12) * tb) * np.exp(-tb * 0.8)
            seg = b[: len(out) - s]
            out[s:s + len(seg)] += seg * 0.35
        t += beat / 2
        i += 1
    out = out[: int(total * SR)]
    fade = np.minimum(1, np.minimum(np.arange(len(out)) / (1.5 * SR), (len(out) - np.arange(len(out))) / (2 * SR)))
    return out / (abs(out).max() + 1e-9) * fade


# ── pictures ──
def _font(size, bold=True):
    from PIL import ImageFont
    p = ROOT / "assets" / "fonts" / ("Poppins-ExtraBold.ttf" if bold else "Poppins-SemiBold.ttf")
    return ImageFont.truetype(str(p), size)


def _ml_font(size):
    from PIL import ImageFont
    from .story_video import ml_font_path
    p = ml_font_path()
    f = ImageFont.truetype(str(p), size)
    try:                                       # the variable font at its bold weight
        axes = f.get_variation_axes()
        vals = []
        for a in axes:
            nm = a.get("name", b"")
            nm = nm.decode() if isinstance(nm, bytes) else str(nm)
            vals.append(min(a["maximum"], 800) if "eight" in nm.lower() or "wght" in nm.lower() else a["default"])
        f.set_variation_by_axes(vals)
    except Exception:  # noqa: BLE001
        try:
            f.set_variation_by_name("Bold")
        except Exception:  # noqa: BLE001
            pass
    return f


def _text_runs(d, xy, text, size, fill, anchor="ls"):
    """Draw Malayalam + Latin text on one baseline (each run in its own font); returns the width."""
    from .story_video import _runs
    runs = _runs(text)
    la, ml = _font(size), _ml_font(int(size * 0.95))
    w = sum(d.textlength(t, font=ml if m else la) for t, m in runs)
    x, y = xy
    if anchor.startswith("m"):
        x -= w / 2
    for t, m in runs:
        f = ml if m else la
        d.text((x, y), t, font=f, fill=fill, anchor="ls")
        x += d.textlength(t, font=f)
    return w


def _wrap(d, text, size, maxw):
    from .story_video import _runs
    words, lines, cur = text.split(), [], ""
    la, ml = _font(size), _ml_font(int(size * 0.95))
    width = lambda s: sum(d.textlength(t, font=ml if m else la) for t, m in _runs(s))  # noqa: E731
    for w in words:
        if cur and width(cur + " " + w) > maxw:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    return lines + ([cur] if cur else [])


def subtitle(img, who_label: str, color, text: str):
    from PIL import ImageDraw
    d = ImageDraw.Draw(img, "RGBA")
    size = 50
    lines = _wrap(d, text, size, W - 200)
    lh = int(size * 1.45)
    hgt = lh * len(lines) + 70
    y0 = H - 330 - hgt
    d.rounded_rectangle([60, y0, W - 60, y0 + hgt], radius=34, fill=(12, 14, 24, 200))
    _text_runs(d, (100, y0 + 52), who_label, 34, color)
    for k, ln in enumerate(lines):
        _text_runs(d, (W / 2, y0 + 60 + 52 + k * lh), ln, size, (255, 255, 255), anchor="ms")


def caption(img, text: str):
    from PIL import ImageDraw
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle([W / 2 - 330, 230, W / 2 + 330, 340], radius=30, fill=(12, 14, 24, 190))
    _text_runs(d, (W / 2, 305), text, 56, (255, 214, 102), anchor="ms")


def stamp(img, text: str, good: bool, k: float):
    """The result screen, popping in: a glowing card with FAIL / PASS."""
    from PIL import ImageDraw
    s = min(1.0, k * 4) * (1.08 - 0.08 * min(1.0, k * 4))
    if s <= 0:
        return
    w, h = int(560 * s), int(250 * s)
    col = (46, 204, 113) if good else (231, 76, 60)
    d = ImageDraw.Draw(img, "RGBA")
    x0, y0 = W // 2 - w // 2, 1200 - h // 2
    d.rounded_rectangle([x0 - 14, y0 - 14, x0 + w + 14, y0 + h + 14], radius=40, fill=col + (70,))
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], radius=32, fill=(250, 250, 252, 245), outline=col + (255,), width=8)
    if s > 0.6:
        d.text((W // 2, y0 + 70 * s), "RESULT", font=_font(int(40 * s)), fill=(90, 90, 110), anchor="mm")
        d.text((W // 2, y0 + 160 * s), text, font=_font(int(110 * s)), fill=col, anchor="mm")


def _motion(base, k: float, mode: str):
    """A slow push-in / pull-out / pan over the scene picture (k = 0..1 through the scene)."""
    from PIL import Image
    bw, bh = base.size
    z = {"in": 1.0 + 0.10 * k, "out": 1.10 - 0.10 * k}.get(mode, 1.06)
    cw, ch = bw / z, bh / z
    cx = bw / 2 + ({"left": 1, "right": -1}.get(mode, 0)) * (bw - cw) / 2 * (1 - 2 * k)
    cy = bh / 2
    box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
    return base.resize((W, H), Image.BICUBIC, box=box)


def _cover_fit(path: Path):
    """The picture filled to 9:16 at 1.1x the frame (room to move), Gemini's corner mark cropped off."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    im = im.crop((0, 0, w, int(h * 0.915)))      # Gemini's sparkle sits near the bottom edge
    w, h = im.size
    tw, th = int(W * 1.1), int(H * 1.1)
    s = max(tw / w, th / h)
    im = im.resize((int(w * s), int(h * s)), Image.LANCZOS)
    l, t = (im.width - tw) // 2, (im.height - th) // 2
    return im.crop((l, t, l + tw, t + th))


def end_card(story: dict, k: float):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), (14, 18, 34))
    d = ImageDraw.Draw(img, "RGBA")
    logo = Image.open(ROOT / "assets/brand/decode/DecodeCACMA_ProfilePicture_800.png").convert("RGBA").resize((300, 300))
    img.paste(logo, (W // 2 - 150, 360), logo)
    _text_runs(d, (W / 2, 800), "Decode കഥകൾ", 76, (255, 214, 102), anchor="ms")
    lines = _wrap(d, story["end_question"], 62, W - 180)
    for i, ln in enumerate(lines):
        _text_runs(d, (W / 2, 1000 + i * 92), ln, 62, (255, 255, 255), anchor="ms")
    _text_runs(d, (W / 2, 1000 + len(lines) * 92 + 60), "Comment ചെയ്യൂ", 52, (180, 200, 255), anchor="ms")
    _text_runs(d, (W / 2, 1700), "@decodecacma", 44, (200, 205, 220), anchor="ms")
    return img


# ── the reel ──
def render(name: str) -> dict:
    from PIL import Image

    base = ROOT / "stories" / name
    story = json.loads((base / "story.json").read_text())
    clips = voices(story)
    cast = story["cast"]
    # the timeline: each scene lasts its lines (or SILENT), plus a little air
    plan, t = [], 0.0
    for si, sc in enumerate(story["scenes"]):
        start, lines = t, []
        t += sc.get("lead", 0.5)
        for li, ln in enumerate(sc.get("lines", [])):
            a = clips[(si, li)]
            lines.append({"t0": t, "t1": t + len(a) / SR, "who": ln["who"], "say": ln.get("shown", ln["say"]), "audio": a})
            t += len(a) / SR + GAP
        if not sc.get("lines"):
            t += sc.get("hold", SILENT)
        t += sc.get("tail", 0.4)
        plan.append({"start": start, "end": t, "sc": sc, "lines": lines,
                     "pic": _cover_fit(base / "img" / f"{sc['img']}.jpg")})
    end0, total = t, t + 3.2
    # sound
    mix = np.zeros(int((total + 1) * SR), dtype=np.float32)
    for p in plan:
        for ln in p["lines"]:
            s = int(ln["t0"] * SR)
            mix[s:s + len(ln["audio"])] += ln["audio"][: len(mix) - s]
    mix = mix[: int(total * SR)]
    m = music(total)[: len(mix)]
    duck = np.ones(len(mix))
    for p in plan:
        for ln in p["lines"]:
            duck[int(ln["t0"] * SR): int(ln["t1"] * SR)] = 0.45
    mix = mix / (abs(mix).max() + 1e-9) * 0.92 + m * 0.16 * duck
    mix = (mix / max(1.0, abs(mix).max()) * 32000).astype(np.int16)
    out = base / "out"
    out.mkdir(exist_ok=True)
    wav = out / "mix.raw"
    wav.write_bytes(mix.tobytes())
    # pictures, piped to ffmpeg
    mp4 = out / f"{name}.mp4"
    ff = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-f", "s16le", "-ar", str(SR), "-ac", "1",
                           "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(mp4)],
                          stdin=subprocess.PIPE)
    modes = ["in", "left", "out", "in", "right", "in", "out", "in"]
    XF = 0.45
    cover = None
    for f in range(int(total * FPS)):
        tt = f / FPS
        if tt >= end0:
            img = end_card(story, (tt - end0) / 3.2)
        else:
            i = max(j for j, p in enumerate(plan) if p["start"] <= tt)
            p = plan[i]
            k = (tt - p["start"]) / max(0.1, p["end"] - p["start"])
            img = _motion(p["pic"], k, p["sc"].get("move", modes[i % len(modes)]))
            if i + 1 < len(plan) and tt > p["end"] - XF:          # cross-fade into the next scene
                q = plan[i + 1]
                img = Image.blend(img, _motion(q["pic"], 0, q["sc"].get("move", modes[(i + 1) % len(modes)])),
                                  (tt - (p["end"] - XF)) / XF)
            elif i + 1 == len(plan) and tt > end0 - XF:
                img = Image.blend(img, end_card(story, 0), (tt - (end0 - XF)) / XF)
            if p["sc"].get("caption"):
                caption(img, p["sc"]["caption"])
            st = p["sc"].get("stamp")
            if st and tt - p["start"] <= st.get("until", 99):
                stamp(img, st["text"], st.get("good", False), max(0.0, (tt - p["start"] - st.get("at", 0.3)) / 1.2))
            for ln in p["lines"]:
                if ln["t0"] - 0.05 <= tt <= ln["t1"] + GAP * 0.8:
                    c = cast[ln["who"]]
                    subtitle(img, c["label"], tuple(c["color"]), ln["say"])
        if cover is None and tt > 1.0:
            cover = img.copy()
        ff.stdin.write(img.convert("RGB").tobytes())
    ff.stdin.close()
    ff.wait()
    wav.unlink(missing_ok=True)
    cover.save(out / f"{name}_cover.jpg", quality=90)
    return {"video": str(mp4.relative_to(ROOT)), "seconds": round(total, 1)}


if __name__ == "__main__":  # python -m mcq_agent.kadha result_night
    import sys
    print(render(sys.argv[1]))
