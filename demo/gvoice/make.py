"""Gemini TTS (Interactions API) samples of the Malayalam (Manglish) trap script: one take per voice."""
import base64, json, os, subprocess
from pathlib import Path
import requests

D = Path("demo/gvoice")
SCRIPT = (D / "script_ml.txt").read_text().strip()
STYLE = ("A popular young CA teacher from Kerala recording an Instagram reel for CA Foundation students. "
         "Natural Kerala Malayalam, the way students talk; English words (question, floor, minute, speed, step, "
         "trap, answer, plus, minus, divided by) said naturally with an Indian English accent. Warm, friendly, "
         "confident, like explaining to a friend; an attention-grabbing hook; surprised and dramatic on 'Wrong! "
         "19 ആണ് trap.'; calm and clear on the steps, a little slower on numbers; upbeat, inviting ending.")
VOICES = ["Charon", "Puck", "Kore", "Fenrir"]
MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]
KEY = os.environ["GEMINI_API_KEY"].strip()


def find_audio(o):
    if isinstance(o, dict):
        if o.get("type") == "audio" and isinstance(o.get("data"), str):
            return o["data"]
        for v in o.values():
            a = find_audio(v)
            if a:
                return a
    elif isinstance(o, list):
        for v in o:
            a = find_audio(v)
            if a:
                return a
    return None


log = []
for v in VOICES:
    for m in MODELS:
        body = {"model": m,
                "input": [{"type": "user_input", "content": [{"type": "text", "text": SCRIPT,
                           "annotations": [{"type": "speech_metadata", "style": STYLE}]}]}],
                "response_format": {"type": "audio"},
                "generation_config": {"speech_config": [{"voice": v}]}}
        r = requests.post("https://generativelanguage.googleapis.com/v1beta/interactions",
                          headers={"x-goog-api-key": KEY, "Content-Type": "application/json"},
                          data=json.dumps(body), timeout=300)
        if not r.ok:
            log.append(f"{v}: {m} HTTP {r.status_code} {r.text[:300]}")
            continue
        a = find_audio(r.json())
        if not a:
            log.append(f"{v}: {m} no audio in reply; keys {list(r.json())[:8]}")
            continue
        wav = D / f"{v}.wav"
        wav.write_bytes(base64.b64decode(a))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", "loudnorm=I=-15:TP=-1.5",
                        "-ar", "44100", "-b:a", "128k", str(D / f"{v}.mp3")], check=True)
        dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                              str(wav)], capture_output=True, text=True).stdout.strip()
        wav.unlink()
        log.append(f"{v}: ok with {m}, {dur}s")
        break
(D / "result.txt").write_text("\n".join(log)); print("\n".join(log))
