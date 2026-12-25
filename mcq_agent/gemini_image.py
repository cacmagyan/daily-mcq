"""Pictures for നാട്ടിലെ കണക്ക് from the Gemini API (GEMINI_API_KEY): flat-vector items on white, cut out
to transparent PNGs. Tries each model in MODELS until one answers; returns None when none can."""

from __future__ import annotations

import base64
import io
import os

import requests

MODELS = ["gemini-2.5-flash-image", "gemini-2.5-flash-image-preview", "gemini-2.0-flash-preview-image-generation"]
STYLE = ("Clean flat vector cartoon illustration, bold dark outlines, soft flat colours, friendly Kerala / Indian "
         "context, ONE single item centred, PURE WHITE background, no text, no letters, no numbers, no shadow on the "
         "background, generous white margin around the item.")


def generate(what: str) -> tuple[bytes, str] | tuple[None, str]:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None, "no GEMINI_API_KEY"
    notes = []
    for m in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
        body = {"contents": [{"parts": [{"text": f"{STYLE} Subject: {what}"}]}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}
        try:
            r = requests.post(url, params={"key": key}, json=body, timeout=120)
        except requests.RequestException as exc:
            notes.append(f"{m}: {exc.__class__.__name__}")
            continue
        if not r.ok:
            notes.append(f"{m}: HTTP {r.status_code} {r.text[:160]}")
            continue
        for c in r.json().get("candidates", []):
            for p in (c.get("content") or {}).get("parts", []):
                d = p.get("inlineData") or p.get("inline_data")
                if d and d.get("data"):
                    return base64.b64decode(d["data"]), m
        notes.append(f"{m}: no image in the answer")
    return None, " | ".join(notes)


def cutout(png: bytes, out_path, thresh: int = 232) -> None:
    """White background (connected to the edges) -> transparent; crops to the item. Pillow + numpy only."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    img = Image.open(io.BytesIO(png)).convert("RGB")
    im = np.array(img)
    h, w = im.shape[:2]
    m = Image.fromarray(((im.min(axis=2) <= thresh) * 255).astype(np.uint8))
    m = m.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    for p in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (w // 2, h - 1), (0, h // 2), (w - 1, h // 2)]:
        if m.getpixel(p) == 0:
            ImageDraw.floodfill(m, p, 128)
    a = ((np.array(m) != 128) * 255).astype(np.uint8)
    am = Image.fromarray(a).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.8))
    rgba = img.convert("RGBA")
    rgba.putalpha(am)
    bbox = am.point(lambda v: 255 if v > 10 else 0).getbbox()
    if bbox:
        rgba = rgba.crop(bbox)
    if max(rgba.size) > 900:
        rgba.thumbnail((900, 900), Image.LANCZOS)
    rgba.save(out_path)


if __name__ == "__main__":   # python -m mcq_agent.gemini_image "a red price tag" out.png
    import sys
    data, how = generate(sys.argv[1])
    print(how)
    if data:
        cutout(data, sys.argv[2])
        print("saved", sys.argv[2])
