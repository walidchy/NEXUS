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
    from nexus.infrastructure.gguf import as_half_floats
    folder = MODELS / "ears/fihria"; whole_file = folder / "mmproj-fihria-asr-0.6b-BF16.gguf"; halves = folder / "mmproj-fihria-asr-0.6b-F16.gguf"
    began = time.monotonic(); as_half_floats(whole_file, halves); print(f"half floats made in {time.monotonic() - began:.1f} s", flush=True)
    half = lambda a: [str(halves) if one == str(whole_file) else one for one in a]
    off = lambda a: [one for one in a if one != "--no-mmproj-offload"]
    alone = lambda *a: launch(*a, "--device", "none")
    ways = [("warm", alone), ("without the graphics", alone), ("half floats, without the graphics", lambda *a: launch(*half(a), "--device", "none")), ("half floats, as it is", lambda *a: launch(*half(a))),
            ("half floats, without the graphics, again", lambda *a: launch(*half(a), "--device", "none")), ("half floats, all of it on the graphics", lambda *a: launch(*off(half(a))))]
    for how, way in ways:
        hearing.launch = way
        if app.voice.hearing is not None and getattr(app.voice.hearing, "close", None): app.voice.hearing.close()
        await app.voice.transcribe(sounds[0]) if how == "warm" else None
        ear = app.voice.hearing; ear.close()
        began = time.monotonic(); ear.load(); print(f"== {how}: ready in {time.monotonic() - began:.1f} s", flush=True)
        rows = []
        for words, order in zip(SAID, sounds):
            engine = psutil.Process(ear._engine.process.pid); before = engine.cpu_times(); began = time.monotonic()
            heard = await app.voice.transcribe(order); took = time.monotonic() - began; after = engine.cpu_times()
            rows.append((words, heard.text, round(took, 2), round(after.user + after.system - before.user - before.system, 2)))
            if how == "warm": break
        told[how] = rows
        print(f"   {sum(row[2] for row in rows) / len(rows):.2f} s and {sum(row[3] for row in rows) / len(rows):.2f} s of the processor for one; the first {rows[0][2]} s, the longest {max(row[2] for row in rows)} s; {engine.memory_info().rss / 1e9:.2f} GB", flush=True)
        for row in rows: print("     ", row, flush=True)
    (OUT / "darija.json").write_text(json.dumps(told, ensure_ascii=False, indent=1), encoding="utf-8")
    app.voice.hearing.close(); os._exit(0)
asyncio.run(main())
