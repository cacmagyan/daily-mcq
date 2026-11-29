"""Voice samples for the Malayalam (Manglish) trap reels: one mp3 per voice."""
import os, subprocess, requests
from xml.sax.saxutils import escape
from pathlib import Path

TEXT = ("പുരു 11th floor-ൽ നിന്ന് ഒരു minute-ൽ 57 floors മുകളിലേക്ക് പോകുന്നു. "
        "ഇഷു 51st floor-ൽ നിന്ന് ഒരു minute-ൽ 63 floors താഴേക്ക് വരുന്നു. "
        "ഏത് floor-ൽ വെച്ചാണ് ഇവർ cross ചെയ്യുക? "
        "Step two. Time, 40 divided by 120, അതായത് one-third minute. "
        "അപ്പോൾ പുരു climb ചെയ്യുന്നത് 19 floors. പക്ഷേ ഇതാണ് trap!")
VOICES = {
    "A_midhun": ("ml-IN-MidhunNeural", False),
    "B_sobhana": ("ml-IN-SobhanaNeural", False),
    "C_andrew_multilingual": ("en-US-AndrewMultilingualNeural", True),
    "D_ava_multilingual": ("en-US-AvaMultilingualNeural", True),
}
region, key = os.environ["AZURE_SPEECH_REGION"].strip(), os.environ["AZURE_SPEECH_KEY"].strip()
out = Path("demo/voice"); log = []
for name, (voice, multi) in VOICES.items():
    body = f"<lang xml:lang='ml-IN'>{escape(TEXT)}</lang>" if multi else escape(TEXT)
    ssml = (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xmlns:mstts='http://www.w3.org/2001/mstts' "
            f"xml:lang='ml-IN'><voice name='{voice}'><prosody rate='+0%'>{body}</prosody></voice></speak>")
    r = requests.post(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1", data=ssml.encode(),
                      headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml",
                               "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3"}, timeout=60)
    if r.ok:
        (out / f"{name}.mp3").write_bytes(r.content); log.append(f"{name}: ok {len(r.content)}")
    else:
        log.append(f"{name}: HTTP {r.status_code}")
(out / "result.txt").write_text("\n".join(log)); print("\n".join(log))
