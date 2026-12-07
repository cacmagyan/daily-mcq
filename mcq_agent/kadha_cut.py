"""Decode കഥ from AI video clips: joins short clips (made in Google Flow, no speech in them) with drawn
close-up inserts (result page, phone status, old marksheet, ending text), and lays one calm Gemini
narrator (plus a few character lines) over it, with Malayalam subtitles, the title at the top, soft
piano, the clips' own quiet ambient sound and an end card.

stories/<series>/<cut>.json:
  {"title", "end_question", "cast": {...},
   "segments": [{"clip": "c1.mp4", "from": 0, "to": 8, "speed": 1.0} | {"insert": {...}, "dur": 4},
                each with optional "lines": [{"who", "say", "at": seconds into the segment}]]}
Clips live in stories/<series>/clips/. Output: stories/<series>/out/<cut>.mp4 (+ _cover.jpg).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from . import kadha as K
from . import kadha_anim as A
from .config import ROOT

W, H, FPS, SR = 1080, 1920, 30, 24000
XF = 0.35


def _clip_frames(path: Path, t0: float, t1: float, speed: float):
    """The clip's frames between t0 and t1 (clip time), at 30 fps, 1080x1920, slowed by `speed`."""
    from PIL import Image
    n = int(round((t1 - t0) * speed * FPS))
    vf = (f"trim={t0}:{t1},setpts=(PTS-STARTPTS)*{speed},fps={FPS},"
          f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}")
    p = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-vf", vf, "-f", "rawvideo",
                        "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    raw = p.stdout
    frames = [Image.frombytes("RGB", (W, H), raw[i * W * H * 3:(i + 1) * W * H * 3]) for i in range(len(raw) // (W * H * 3))]
    while len(frames) < n:
        frames.append(frames[-1])
    return frames[:n]


def _clip_audio(path: Path, t0: float, t1: float, speed: float):
    p = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-vn", "-af",
                        f"atrim={t0}:{t1},asetpts=PTS-STARTPTS,atempo={1 / speed:.4f}", "-ac", "1", "-ar", str(SR),
                        "-f", "s16le", "-"], capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
    if p.returncode or not p.stdout:
        return np.zeros(int((t1 - t0) * speed * SR), dtype=np.float32)
    return np.frombuffer(p.stdout, "<i2").astype(np.float32) / 32768


def render(series: str, cut: str) -> dict:
    from PIL import Image

    base = ROOT / "stories" / series
    story = json.loads((base / f"{cut}.json").read_text())
    segs = story["segments"]
    # voices: reuse kadha.voices (scenes -> lines)
    for i, s in enumerate(segs):
        if s.get("clip") and not (base / "clips" / s["clip"]).exists() and s.get("else"):
            segs[i] = s["else"]
    spoken = [{"lines": [ln for ln in s.get("lines", []) if not ln.get("silent")]} for s in segs]
    said = K.voices({"cast": story["cast"], "scenes": spoken})
    clips = {}
    for si, s in enumerate(segs):                           # silent lines: words already in the clip
        k = 0
        for li, ln in enumerate(s.get("lines", [])):
            if ln.get("silent"):
                clips[(si, li)] = np.zeros(int(ln.get("dur", 3) * SR), dtype=np.float32)
            else:
                clips[(si, li)] = said[(si, k)]
                k += 1

    for i, s in enumerate(segs):                            # a clip not made yet: use its stand-in
        if s.get("clip") and not (base / "clips" / s["clip"]).exists() and s.get("else"):
            segs[i] = s["else"]
    t, plan = 0.0, []
    for si, s in enumerate(segs):
        if s.get("clip") and not (base / "clips" / s["clip"]).exists():
            continue                                         # a clip not made yet
        base_dur = (s["to"] - s["from"]) if "clip" in s else s.get("dur", 2.0)
        lines, cur = [], t + s.get("at", 0.5)
        for li, ln in enumerate(s.get("lines", [])):
            a = clips[(si, li)]
            t0 = max(cur, t + ln.get("at", 0.0))
            lines.append({"t0": t0, "t1": t0 + len(a) / SR, "who": ln["who"], "say": ln.get("shown", ln["say"]), "audio": a, "silent": ln.get("silent", False)})
            cur = t0 + len(a) / SR + s.get("gap", 0.35)
        need = (lines[-1]["t1"] + s.get("tail", 0.45) - t) if lines else 0
        dur = max(base_dur, need)
        if "clip" in s:                                      # slow the clip a little to fit the words
            s["speed"] = round(min(1.35, max(s.get("speed", 1.0), dur / base_dur)), 3)
        plan.append({"start": t, "end": t + dur, "s": s, "lines": lines})
        t += dur
    end0, total = t, t + 3.6

    n = int(total * SR)
    voice, amb, duck, fx = (np.zeros(n + SR, dtype=np.float32) for _ in range(4))
    duck[:] = 1
    for p in plan:
        s = p["s"]
        if "clip" in s:
            a = _clip_audio(base / "clips" / s["clip"], s["from"], s["to"], s.get("speed", 1.0))
            st = int(p["start"] * SR)
            a = a / (abs(a).max() + 1e-9) * 0.12 * s.get("amb", 1.0)   # amb > 1 when the clip's own voice is used
            amb[st:st + len(a)] += a[: len(amb) - st]
        ins = s.get("insert") or {}
        if ins.get("kind") == "phone":
            fx[:n] += 0.35 * A._ding(p["start"] + 0.15, total)[:n]
        if ins.get("kind") == "result":
            fx[:n] += 0.6 * A._thud(p["start"] + ins.get("at", 1.3), total)[:n]
        for ln in p["lines"]:
            st = int(ln["t0"] * SR)
            voice[st:st + len(ln["audio"])] += ln["audio"][: len(voice) - st]
            if not ln.get("silent"):
                duck[int(ln["t0"] * SR): int(ln["t1"] * SR)] *= 0.5
        for e in s.get("sfx", []):                           # sound effects (stories/<series>/sfx/<name>.mp3)
            f = base / "sfx" / f"{e['name']}.mp3"
            if not f.exists():
                continue
            seg_len = p["end"] - p["start"]
            want = seg_len - e.get("at", 0) if e.get("loop") else e.get("dur", 30)
            want = max(0.2, want)
            r = subprocess.run(["ffmpeg", "-loglevel", "error", "-stream_loop", "-1" if e.get("loop") else "0",
                                "-ss", str(e.get("from", 0)), "-t", f"{want:.2f}", "-i", str(f), "-ac", "1", "-ar", str(SR),
                                "-af", f"atrim=0:{want:.2f},afade=t=in:d=0.3,afade=t=out:st={max(0, want - 0.6):.2f}:d=0.6",
                                "-f", "s16le", "-"], capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
            a = np.frombuffer(r.stdout, "<i2").astype(np.float32) / 32768 * e.get("vol", 0.4)
            st = int((p["start"] + e.get("at", 0)) * SR)
            fx[st:st + len(a)] += a[: max(0, len(fx) - st)]
        if "music" in s:
            a, b = int(p["start"] * SR), int(p["end"] * SR)
            duck[a:b] *= s["music"]
    voice, amb, duck, fx = voice[:n], amb[:n], duck[:n], fx[:n]
    voice = voice / (abs(voice).max() + 1e-9) * 0.9
    amb_duck = np.minimum(1.0, duck * 2)                    # clips' own sound is only lowered, never cut
    mix = voice + K.music(total)[:n] * 0.13 * duck + amb * amb_duck + fx
    mix = (mix / max(1.0, abs(mix).max()) * 32000).astype(np.int16)
    out = base / "out"
    out.mkdir(exist_ok=True)
    raw = out / f"{cut}.raw"
    raw.write_bytes(mix.tobytes())

    mp4 = out / f"{cut}.mp4"
    ff = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-f", "s16le", "-ar", str(SR), "-ac", "1",
                           "-i", str(raw), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(mp4)],
                          stdin=subprocess.PIPE)
    endc = A.end_card({"end_question": story["end_question"], "next": story.get("next")})
    cache: dict[int, list] = {}

    def seg_frame(i, tt):
        p = plan[i]
        s = p["s"]
        lt = tt - p["start"]
        if "clip" in s:
            if i not in cache:
                cache.clear()
                cache[i] = _clip_frames(base / "clips" / s["clip"], s["from"], s["to"], s.get("speed", 1.0))
            fr = cache[i]
            img = fr[min(len(fr) - 1, int(lt * FPS))].convert("RGBA")
            if s.get("grade") == "night":                    # a daytime clip made to look like night
                from PIL import ImageEnhance
                img = ImageEnhance.Brightness(img).enhance(0.62)
                tint = Image.new("RGBA", img.size, (20, 40, 110, 70))
                img.alpha_composite(tint)
            img.alpha_composite(A._shade())
        else:
            img = A.INSERTS[s["insert"]["kind"]](lt, s["insert"])
        if s.get("caption"):
            A._caption(img, s["caption"], min(1.0, lt / 0.5))
        for ln in p["lines"]:
            if ln["t0"] - 0.1 <= tt <= ln["t1"] + 0.35:
                c = story["cast"][ln["who"]]
                kk = min(1.0, (tt - ln["t0"] + 0.1) / 0.2, (ln["t1"] + 0.35 - tt) / 0.2)
                A._subtitle(img, "" if ln["who"] == "narrator" else c["label"], c["color"], ln["say"], max(0.0, kk))
        return img

    cover = None
    nxt_first = {}
    print(f"voices done; drawing {int(total * FPS)} frames", flush=True)
    for f in range(int(total * FPS)):
        tt = f / FPS
        if f % 600 == 0:
            print(f"frame {f}", flush=True)
        if tt >= end0:
            img = endc.copy()
        else:
            i = max(j for j, p in enumerate(plan) if p["start"] <= tt)
            img = seg_frame(i, tt)
            e = plan[i]["end"]
            if tt > e - XF and plan[i]["s"].get("fade", True):
                if i + 1 < len(plan):
                    if i + 1 not in nxt_first:
                        q = plan[i + 1]
                        if "clip" in q["s"]:
                            fr = _clip_frames(base / "clips" / q["s"]["clip"], q["s"]["from"], q["s"]["from"] + 0.1, 1.0)
                            o = fr[0].convert("RGBA")
                            o.alpha_composite(A._shade())
                        else:
                            o = A.INSERTS[q["s"]["insert"]["kind"]](0, q["s"]["insert"])
                        nxt_first[i + 1] = o
                    other = nxt_first[i + 1]
                else:
                    other = endc
                img = Image.blend(img.convert("RGBA"), other.convert("RGBA"), (tt - (e - XF)) / XF)
            A._title(img, story["title"])
        if cover is None and tt > 1.5:
            cover = img.copy()
        ff.stdin.write(img.convert("RGB").tobytes())
    ff.stdin.close()
    ff.wait()
    raw.unlink(missing_ok=True)
    cover.convert("RGB").save(out / f"{cut}_cover.jpg", quality=90)
    return {"video": str(mp4.relative_to(ROOT)), "seconds": round(total, 1)}


if __name__ == "__main__":  # python -m mcq_agent.kadha_cut arjun cut3d
    import sys
    print(render(sys.argv[1], sys.argv[2]))
