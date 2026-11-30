"""Story series reel ("Scams & Stories"): one picture per voice line with a slow camera push, a chapter
banner, a big stat card that pops in (rupee amounts count up), kinetic captions with the spoken word
highlighted, a progress bar, a quiet tune ducked under the voice and a soft whoosh at each new picture.

story.json: {"series": "SCAMS & STORIES", "no": 1, "title": "...", "img_dir": "...",
             "lines": [{"say": "...", "img": "img01.jpg", "chapter": "CHAPTER 1 · THE HIGH",
                        "stat": {"label": "LENT", "value": "₹6,203 cr", "tone": "red|yellow|white"}}]}
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from .config import ROOT

W, H, FPS = 1080, 1920, 30
FONTS = ROOT / "assets" / "fonts"
NAVY, YELLOW, RED, WHITE = (16, 27, 58), (255, 205, 0), (230, 57, 70), (255, 255, 255)
GAP = 0.16          # silence between voice lines
TAIL = 1.2


def _font(name, size):
    from PIL import ImageFont
    return ImageFont.truetype(str(FONTS / name), size)


def _ease(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def _back(x):
    x = min(1.0, max(0.0, x))
    c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def _cover(img_path: Path):
    """The picture cropped clear of the generator's corner mark and scaled to cover the frame, with room to push in."""
    from PIL import Image
    im = Image.open(img_path).convert("RGB")
    w, h = im.size
    im = im.crop((0, 0, int(w * 0.93), int(h * 0.935)))
    s = max(W * 1.12 / im.width, H * 1.12 / im.height)
    return im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)


def _shade():
    import numpy as np
    from PIL import Image
    y = np.linspace(0, 1, H)[:, None]
    a = np.clip(np.maximum((0.22 - y) / 0.22 * 0.75, (y - 0.55) / 0.45 * 0.92), 0, 1)
    arr = np.zeros((H, W, 4), np.uint8)
    arr[..., 3] = (np.repeat(a, W, axis=1) * 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _count_text(value: str, k: float) -> str:
    m = re.search(r"(\d[\d,]*)", value)
    if not m or k >= 1:
        return value
    n = int(m.group(1).replace(",", ""))
    cur = int(n * _ease(k))
    s = f"{cur:,}" if "," in m.group(1) else str(cur)
    if "," in m.group(1):                       # Indian grouping for 4-5 digit crore figures
        s = f"{cur:,}"
    return value[: m.start()] + s + value[m.end():]


def _rounded(draw, box, r, fill, outline=None, width=0):
    draw.rounded_rectangle(box, r, fill=fill, outline=outline, width=width)


def build_timeline(story: dict, voiced: list) -> list:
    t, out = 0.35, []
    for ln, (audio, dur, words) in zip(story["lines"], voiced):
        out.append({"line": ln, "audio": audio, "t0": t, "t1": t + dur,
                    "words": [(re.sub(r"[,.:;!?\"“”]+$", "", w), t + s, t + e) for w, s, e in words]})
        t += dur + GAP
    return out


def render(story_path: Path, out: Path, cover: Path, silent: bool = False, peek: list | None = None) -> dict:
    import numpy as np
    from PIL import Image, ImageDraw

    from . import qt3d
    from .cartoon_video import music

    story = json.loads(Path(story_path).read_text())
    img_dir = Path(story_path).parent / story.get("img_dir", "img")
    voiced, voice_used = qt3d.voice_lines({"lines": [{"say": l["say"]} for l in story["lines"]]}, silent=silent)
    tl = build_timeline(story, voiced)
    total = tl[-1]["t1"] + TAIL
    nfr = int(total * FPS)

    # backgrounds and stills
    covers = {}
    for seg in tl:
        name = seg["line"]["img"]
        if name not in covers:
            covers[name] = _cover(img_dir / name)
    shade = _shade()
    f_cap = _font("Poppins-ExtraBold.ttf", 78)
    f_stat = _font("Poppins-ExtraBold.ttf", 96)
    f_lab = _font("Poppins-Bold.ttf", 40)
    f_ch = _font("Poppins-ExtraBold.ttf", 46)
    f_tag = _font("Poppins-SemiBold.ttf", 30)

    # a picture keeps pushing in across consecutive lines that share it
    runs, prev = [], None
    for i, seg in enumerate(tl):
        if seg["line"]["img"] != prev:
            runs.append([seg["line"]["img"], seg["t0"] - (0.35 if i == 0 else GAP), seg["t1"]])
        else:
            runs[-1][2] = seg["t1"]
        prev = seg["line"]["img"]
    runs[-1][2] = total
    chapters = [(seg["t0"], seg["line"]["chapter"]) for seg in tl if seg["line"].get("chapter")]

    def bg(t):
        k = next(i for i, r in enumerate(runs) if t < r[2] or i == len(runs) - 1)
        name, a, b = runs[k]
        p = (t - a) / max(0.1, b - a)
        im = covers[name]
        z = 1.0 + 0.09 * p * (1 if k % 2 == 0 else -1) + (0.09 if k % 2 else 0)   # alternate push in / pull out
        cw, chh = int(im.width / 1.12 / z * 1.0), int(im.height / 1.12 / z)
        cx = (im.width - cw) * (0.5 + 0.08 * (p - 0.5) * (1 if k % 3 else -1))
        cy = (im.height - chh) * 0.45
        frame = im.crop((int(cx), int(cy), int(cx) + cw, int(cy) + chh)).resize((W, H), Image.BILINEAR)
        # quick flash-cut into a new picture
        if k > 0 and t - a < 0.18:
            prev_im = bg_cache.get(k - 1)
            if prev_im is not None:
                frame = Image.blend(prev_im, frame, (t - a) / 0.18)
        if b - t < 0.2:
            bg_cache[k] = frame
        return frame

    bg_cache = {}

    def caption(d, t, seg):
        ws = seg["words"]
        if not ws or t > seg["t1"] + GAP:
            return
        # phrases of up to 3 words, broken at punctuation in the voice line
        groups, cur = [], []
        raw = [w for w, _, _ in ws]
        for i, w in enumerate(ws):
            cur.append(i)
            orig = seg["line"]["say"]
            if len(cur) == 3 or i == len(ws) - 1:
                groups.append(cur)
                cur = []
        gi = next((g for g in groups if t < ws[g[-1]][2] + 0.05), groups[-1])
        cur_i = max((i for i in gi if ws[i][1] <= t), default=gi[0])
        words = [raw[i] for i in gi]
        fc = f_cap
        widths = [d.textlength(w.upper(), font=fc) for w in words]
        sp = 22
        if sum(widths) + sp * (len(words) - 1) > 960:
            fc = _font("Poppins-ExtraBold.ttf", int(78 * 960 / (sum(widths) + sp * (len(words) - 1))))
            widths = [d.textlength(w.upper(), font=fc) for w in words]
        x = (W - (sum(widths) + sp * (len(words) - 1))) / 2
        y = 1500
        for i, w, wd in zip(gi, words, widths):
            on = i == cur_i
            if on:
                _rounded(d, (x - 14, y - 6, x + wd + 14, y + 96), 18, YELLOW)
            d.text((x, y), w.upper(), font=fc, fill=NAVY if on else WHITE,
                   stroke_width=0 if on else 6, stroke_fill=(0, 0, 0))
            x += wd + sp

    def stat_card(base, t, seg):
        st = seg["line"].get("stat")
        if not st:
            return
        k = (t - seg["t0"] - 0.12) / 0.35
        if k <= 0:
            return
        s = _back(k)
        value = _count_text(st["value"], (t - seg["t0"] - 0.12) / 0.9)
        tone = {"red": RED, "yellow": YELLOW, "white": WHITE}.get(st.get("tone", "yellow"), YELLOW)
        card = Image.new("RGBA", (980, 320), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        lab = st.get("label", "")
        vw = cd.textlength(value, font=f_stat)
        fs = f_stat if vw < 900 else _font("Poppins-ExtraBold.ttf", int(96 * 900 / vw))
        vw = cd.textlength(value, font=fs)
        lw = cd.textlength(lab, font=f_lab) if lab else 0
        bw = int(max(vw, lw) + 80)
        x0 = (980 - bw) // 2
        _rounded(cd, (x0, 40 if lab else 70, x0 + bw, 280), 34, NAVY + (238,), outline=tone, width=6)
        if lab:
            tw = lw + 44
            _rounded(cd, ((980 - tw) // 2, 14, (980 + tw) // 2, 76), 26, tone)
            cd.text(((980 - lw) // 2, 18), lab, font=f_lab, fill=NAVY if tone != RED else WHITE)
        cd.text(((980 - vw) // 2, 120 if lab else 125), value, font=fs, fill=tone if tone != WHITE else WHITE)
        if s < 0.999:
            card = card.resize((max(1, int(980 * s)), max(1, int(320 * s))), Image.BILINEAR)
        alpha = min(1, k * 2)
        if alpha < 1:
            card.putalpha(card.getchannel("A").point(lambda v: int(v * alpha)))
        base.alpha_composite(card, ((W - card.width) // 2, 1100 + (320 - card.height) // 2))

    def chrome(base, d, t):
        # progress bar
        d.rectangle((0, 0, W, 10), fill=(255, 255, 255, 60))
        d.rectangle((0, 0, int(W * t / total), 10), fill=YELLOW)
        # series tag
        tag = f"{story['series']} · #{story['no']}"
        tw = d.textlength(tag, font=f_tag)
        _rounded(d, (40, 48, 40 + tw + 40, 104), 28, NAVY + (225,), outline=YELLOW, width=3)
        d.text((60, 55), tag, font=f_tag, fill=YELLOW)
        d.text((W - 40 - d.textlength("@cacmagyan", font=f_tag), 58), "@cacmagyan", font=f_tag, fill=WHITE,
               stroke_width=3, stroke_fill=(0, 0, 0))
        # chapter banner: big when it starts, then a small label under the tag
        cur = [c for c in chapters if c[0] <= t + 0.05]
        if cur:
            t0, ch = cur[-1]
            k = (t - t0 + 0.05) / 0.4
            big = t - t0 < 1.6
            if big:
                x = int(-W + W * _ease(k))
                cw = d.textlength(ch, font=f_ch)
                _rounded(d, (x + 40, 140, x + 40 + cw + 60, 232), 20, YELLOW)
                d.text((x + 70, 152), ch, font=f_ch, fill=NAVY)
            else:
                cw = d.textlength(ch, font=f_tag)
                _rounded(d, (40, 122, 40 + cw + 40, 172), 22, YELLOW + (235,))
                d.text((60, 126), ch, font=f_tag, fill=NAVY)

    def seg_at(t):
        s = tl[0]
        for seg in tl:
            if seg["t0"] - 0.02 <= t:
                s = seg
        return s

    if peek:
        for t in peek:
            base = bg(t).convert("RGBA"); base.alpha_composite(shade); seg = seg_at(t)
            stat_card(base, t, seg); d = ImageDraw.Draw(base); chrome(base, d, t); caption(d, t, seg)
            base.convert("RGB").save(out.parent / f"peek_{t:05.1f}.jpg", quality=88)
        return {"timeline": [(round(s["t0"], 1), s["line"]["img"]) for s in tl], "total": total}
    tmp = out.with_suffix(".tmp.mp4")
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                           "-crf", "19", "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE)
    cover_t = tl[min(2, len(tl) - 1)]["t0"] + 0.9
    for i in range(nfr):
        t = i / FPS
        base = bg(t).convert("RGBA")
        base.alpha_composite(shade)
        seg = seg_at(t)
        stat_card(base, t, seg)
        d = ImageDraw.Draw(base)
        chrome(base, d, t)
        caption(d, t, seg)
        rgb = base.convert("RGB")
        if abs(t - cover_t) < 0.5 / FPS:
            rgb.save(cover, quality=92)
        ff.stdin.write(rgb.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg video failed")

    # sound
    SR = qt3d.SR
    n = int(total * SR) + SR
    vo = np.zeros(n, np.float32)
    voiced_mask = np.zeros(n, np.float32)
    for seg in tl:
        if seg["audio"] is not None:
            s = int(seg["t0"] * SR)
            a = seg["audio"][: n - s]
            vo[s: s + len(a)] += a
            voiced_mask[s: s + len(a)] = 1
    if vo.max() > 0:
        vo *= 0.89 / (np.abs(vo).max() + 1e-9)
    from .cartoon_video import SR as MSR
    mus = qt3d.resample(music(total + 1).astype(np.float32), MSR, SR)[:n]
    mus = np.pad(mus, (0, n - len(mus)))
    duck = np.convolve(voiced_mask, np.ones(19200) / 19200, mode="same")
    mix = vo + mus * (0.11 - 0.07 * duck)
    sfx = qt3d.sfx_bank()
    wh = sfx.get("whoosh")
    if wh is not None:
        for r in runs[1:]:
            s = int(max(0, r[1] - 0.15) * SR)
            seg_ = wh[: n - s] * 0.07
            mix[s: s + len(seg_)] += seg_
    fade = int(TAIL * SR)
    end = int(total * SR)
    mix[end - fade: end] *= np.linspace(1, 0, fade)
    mix = np.clip(mix[:end], -1, 1)
    wav = out.with_suffix(".wav")
    import wave
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((mix * 32767).astype("<i2").tobytes())
    fin = out.with_suffix(".fin.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(fin)],
                   check=True)
    fin.rename(out)
    tmp.unlink(); wav.unlink()
    return {"seconds": round(total, 1), "voice": voice_used, "frames": nfr}


if __name__ == "__main__":
    import sys
    p = Path(sys.argv[1])
    print(render(p, p.parent / "story.mp4", p.parent / "story_cover.jpg", silent="--silent" in sys.argv))
