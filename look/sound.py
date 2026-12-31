"""A microphone that is open, and a loudspeaker on the same device that begins to speak: what breaks, and what it costs."""
import sys, threading, time
import numpy as np, sounddevice as sd
print(sd.__version__, sd.get_portaudio_version()); print(sd.query_devices())
number = next(i for i, d in enumerate(sd.query_devices()) if "BlackHole" in d["name"]); print(sd.query_devices(number))
class Mic:
    def __init__(self, blocksize, latency, extra=None):
        self.blocks, self.lost, self.times, self.loud = 0, None, [], []
        def heard(block, frames, when, status):
            self.blocks += 1; self.times.append(time.monotonic()); self.loud.append(float(np.abs(np.frombuffer(block, np.int16)).max()))
        def ended(): self.lost = time.monotonic()
        self.stream = sd.RawInputStream(samplerate=16000, blocksize=blocksize, device=number, channels=1, dtype="int16", latency=latency, callback=heard, finished_callback=ended, extra_settings=extra)
        self.stream.start()
    def close(self): self.stream.abort(); self.stream.close()
class Out:
    def __init__(self, rate, blocksize, latency, extra=None):
        self.at, self.sizes = 0, set()
        def fill(out, frames, when, status):
            t = (self.at + np.arange(frames)) / rate; out[:, 0] = 0.3 * np.sin(2 * np.pi * 440 * t) if self.at > rate // 2 else 0; self.at += frames; self.sizes.add(frames)
        self.stream = sd.OutputStream(samplerate=rate, blocksize=blocksize, device=number, channels=1, dtype="float32", latency=latency, callback=fill, extra_settings=extra)
        self.stream.start()
    def close(self): self.stream.abort(); self.stream.close()
def trial(name, mic, out):
    m = Mic(*mic); time.sleep(1.5); before = m.blocks; began = time.monotonic(); o = Out(*out); took = time.monotonic() - began; time.sleep(2)
    lost = m.lost; gaps = np.diff([t for t in m.times if t > began - 0.5]) if len(m.times) > 3 else [0]
    print(f"{name:58} mic latency {m.stream.latency:.3f} blocks {before} then {m.blocks - before} longest gap {max(gaps) if len(gaps) else 0:.3f} lost after {None if lost is None else round(lost - began, 3)} | out latency {o.stream.latency:.3f} opened in {took:.3f} sizes {sorted(o.sizes)} heard {max(m.loud[-5:] or [0]):.0f}", flush=True)
    o.close(); time.sleep(0.7); after = m.lost; print(f"{'':58} after closing: lost {after is not None}", flush=True); m.close(); time.sleep(0.3)
for turn in range(2):
    trial("as it is, 24000", (1280, None), (24000, 480, "low"))
    trial("as it is, 44100", (1280, None), (44100, 882, "low"))
    trial("the same size, 1280, latency 0", (1280, 0), (24000, 1280, 0))
    trial("the same size, 640, latency 0", (640, 0), (24000, 640, 0))
    trial("the same size, 640, 44100", (640, 0), (44100, 640, 0))
    trial("the same size, 480, latency 0", (480, 0), (24000, 480, 0))
    trial("the output as it is, the microphone 480", (480, 0), (24000, 480, "low"))
    trial("the output without a size", (1280, None), (24000, 0, "low"))
    trial("the output without a size, high", (1280, None), (24000, 0, "high"))
def cost(name, *mic):
    m = Mic(*mic); time.sleep(1); began, used = time.monotonic(), time.process_time(); time.sleep(6)
    print(f"{name:58} {100 * (time.process_time() - used) / (time.monotonic() - began):.2f} percent of a core, {m.blocks} blocks", flush=True); m.close()
cost("microphone as it is", 1280, None)
cost("microphone 1280, latency 0", 1280, 0)
cost("microphone 640, latency 0", 640, 0)
for quality in ("max", "high", "medium", "low"): cost(f"microphone as it is, quality {quality}", 1280, None, sd.CoreAudioSettings(conversion_quality=quality))
