"""How often the small window comes at its first call, when nothing has prepared it. For a computer that is thrown away."""
import subprocess, sys, time
from pathlib import Path
sys.path.insert(0, "scripts/macos")
import check_install as c
OUT = Path("out"); OUT.mkdir(exist_ok=True)
def shot(name): subprocess.run(["screencapture", "-x", str(OUT / f"{name}.png")])
def over():
    for one in [*c.named(c.WINDOW), *c.named(c.SERVICE)]:
        try: one.kill()
        except Exception as error: print("   ", error)
    c.until(lambda: not c.named(c.WINDOW) and not c.named(c.SERVICE), 20, "It did not end")
def watched(seconds):
    """What was seen, each time that it changed: how many windows, and whether one takes a click where it is drawn."""
    began, told, last = time.monotonic(), [], None
    while time.monotonic() - began < seconds:
        there = c.windows(); hit = any(c.takes(one, 0.95) for one in there)
        if (len(there), hit) != last:
            last = (len(there), hit); told.append((round(time.monotonic() - began, 2), *last))
    return told
came = 0
rounds = int(sys.argv[1])
for number in range(rounds):
    over(); time.sleep(1)
    subprocess.run(["open", "-a", str(c.APPLICATION), "--args", "--hidden"], check=True)
    c.until(c.port, 90, "It never listened")
    time.sleep([1, 4, 8][number % 3])
    before = len(c.windows())
    c.press(c.SPACE); first = watched(6); shot(f"{number:02}-first")
    good = bool(first) and first[-1][2]
    came += good
    print(f"round {number}: windows before {before}, after the keys {first} -> {'came' if good else 'DID NOT COME'}", flush=True)
    if not good:
        c.press(c.SPACE); again = watched(4); shot(f"{number:02}-again")
        print(f"         the keys once more {again}", flush=True)
print(f"It came at the first call in {came} of {rounds} rounds", flush=True)
over()
