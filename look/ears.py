"""Only for this trial: the canceller writes down what it is given and what it makes of it, to be played again elsewhere."""
from pathlib import Path

file = Path("backend/nexus/voice/echo.py")
text = file.read_text(encoding="utf-8")
old = '''    def clean(self, block: Pcm, far: Wave) -> Left:
'''
assert text.count(old) == 1
new = '''    def clean(self, block: Pcm, far: Wave) -> Left:
        import os, struct, time
        from pathlib import Path as _Path

        began = time.perf_counter()
        left = self._clean(block, far)
        took = time.perf_counter() - began
        with open(_Path(os.environ.get("NEXUS_HOME", ".")) / "echo.bin", "ab") as out:
            late = -1 if self._late_by is None else self._late_by
            out.write(struct.pack("<diiifiiddd", time.time(), len(block), len(far), late, left.other, self._looked, self._new, self._now, self._at, took))
            out.write(np.asarray(block, np.int16).tobytes())
            out.write(np.asarray(far, np.float32).tobytes())
        return left

    def _clean(self, block: Pcm, far: Wave) -> Left:
'''
file.write_text(text.replace(old, new), encoding="utf-8")

# The stumbles of the sound card, on both sides, with their time.
file = Path("backend/nexus/infrastructure/sound.py")
text = file.read_text(encoding="utf-8")
old = '''            if status:
                self.waits += 1
'''
assert text.count(old) == 1
text = text.replace(old, '''            if status:
                self.waits += 1
                _wrote("out", status)
''')
old = '''    def ready(block: Any, frames: int, time: Any, status: Any) -> None:
'''
assert text.count(old) == 1
text = text.replace(old, old + '''        if status:
            _wrote("in", status)
''')
old = '''def _to(hear: Callable[[Pcm], None]) -> Callable[..., None]:
'''
text = text.replace(old, '''def _wrote(side: str, status: Any) -> None:
    import os, time
    with open(os.path.join(os.environ.get("NEXUS_HOME", "."), "stumbles.txt"), "a") as out:
        out.write(f"{time.time():.3f} {side} {status}\\n")


''' + old)
file.write_text(text, encoding="utf-8")
print("the ears write things down")
