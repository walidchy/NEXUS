"""What the hearing for Darija makes of sixteen orders in the voice of NEXUS, on the graphics of this computer and without."""
import asyncio, json, os, sys, time, wave
from pathlib import Path
sys.path.insert(0, "backend"); sys.path.insert(0, ".")
import numpy as np, psutil
from nexus.bootstrap import build
from nexus.voice import hearing
from nexus.voice.hearing import RATE
MODELS, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True)
SAID = ["حل ليا يوتوب", "سد كروم", "شحال فالساعة", "طلع الصوت شوية", "نقص الصوت", "حل ليا الداونلودز", "كيداير الجو فمراكش", "دير ليا موسيقى", "فتح الكاميرا", "سكت", "صافي شكرا", "واش كاين شي ميل جديد", "فكرني غدا مع الثمنية نعيط للطبيب", "حل ليا المشروع ديالي", "قلب ليا على ريسيت ديال الطاجين", "صيفط ميساج لسارة"]
waves = Path(sys.argv[3]) if len(sys.argv) > 3 else None
async def main():
    app = build(OUT / "data", applications=[])
    app.downloads.folder = MODELS
    app.settings.update({"voice": {"hears": "darija", "speaker": "atlas"}})
    sounds = []
    for number, words in enumerate(SAID):
        if waves:
            with wave.open(str(waves / f"{number:02}.wav")) as file: order = np.frombuffer(file.readframes(file.getnframes()), np.int16).astype(np.float32) / 32768
        else:
            sound, rate = await app.voice.sound(words, "ary")
            places = np.arange(0, len(sound) - 1, rate / RATE); still = np.zeros(RATE // 2, np.float32)
            order = np.concatenate([still, np.interp(places, np.arange(len(sound)), sound).astype(np.float32), still])
            with wave.open(str(OUT / f"{number:02}.wav"), "wb") as file: file.setnchannels(1); file.setsampwidth(2); file.setframerate(RATE); file.writeframes((np.clip(order, -1, 1) * 32767).astype(np.int16).tobytes())
        sounds.append(order)
    launch, told = hearing.launch, {}
    for how, more in {"as it is": (), "without the graphics": ("--device", "none")}.items():
        hearing.launch = lambda *a, more=more: launch(*a, *more)
        if app.voice.hearing is not None and getattr(app.voice.hearing, "close", None): app.voice.hearing.close()
        began = time.monotonic(); await app.voice.transcribe(sounds[0]); print(f"== {how}: ready and the first one in {time.monotonic() - began:.1f} s", flush=True)
        rows = []
        for words, order in zip(SAID, sounds):
            engine = psutil.Process(app.voice.hearing._engine.process.pid); before = engine.cpu_times(); began = time.monotonic()
            heard = await app.voice.transcribe(order); took = time.monotonic() - began; after = engine.cpu_times()
            rows.append((words, heard.text, round(took, 2), round(after.user + after.system - before.user - before.system, 2)))
            print(f"   {took:5.2f} s, processor {rows[-1][3]:5.2f} s   {words}   ->   {heard.text}", flush=True)
        told[how] = rows
    (OUT / "darija.json").write_text(json.dumps(told, ensure_ascii=False, indent=1), encoding="utf-8")
    app.voice.hearing.close(); os._exit(0)
asyncio.run(main())
