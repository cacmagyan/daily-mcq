"""Gemini TTS samples of the Malayalam (Manglish) trap script: the whole script in one take per voice."""
import os, subprocess, wave
from pathlib import Path
from google import genai
from google.genai import types

D = Path("demo/gvoice")
SCRIPT = (D / "script_ml.txt").read_text().strip()
STYLE = ("You are a popular young CA teacher from Kerala recording an Instagram reel for CA Foundation students. "
         "Speak natural Kerala Malayalam the way students talk, and say every English word (question, floor, "
         "minute, speed, step, trap, answer, plus, minus, divided by) with a natural Indian English accent. "
         "Warm, friendly and confident, like explaining to a friend. Start with a hook that grabs attention. "
         "On 'Wrong! 19 ആണ് trap.' sound surprised and dramatic, with a short pause before it. Explain the steps "
         "clearly and calmly, a little slower on the numbers. End upbeat and inviting. Read this script exactly:\n\n")
VOICES = ["Charon", "Puck", "Kore", "Fenrir"]
MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-2.5-flash-preview-tts"]
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
log = []
for v in VOICES:
    for m in MODELS:
        try:
            r = client.models.generate_content(
                model=m, contents=STYLE + SCRIPT,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=v)))))
            pcm = r.candidates[0].content.parts[0].inline_data.data
            wav = D / f"{v}.wav"
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", "loudnorm=I=-15:TP=-1.5",
                            "-ar", "44100", "-b:a", "128k", str(D / f"{v}.mp3")], check=True)
            wav.unlink()
            log.append(f"{v}: ok with {m}, {len(pcm) / 48000:.1f}s")
            break
        except Exception as e:
            log.append(f"{v}: {m} failed: {str(e)[:200]}")
(D / "result.txt").write_text("\n".join(log)); print("\n".join(log))
# retry
