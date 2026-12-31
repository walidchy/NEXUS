"""The real code with the keychain, run by programs with three signatures, and a real yes."""
import sys, threading, time
sys.path[:0] = ["backend", "look"]
import Security as mac
from nexus.security.keychain import MacKeychain
from nexus.security.secrets import OnAMac
import press
who, step = sys.argv[1:3]
chain = MacKeychain(); store = OnAMac(chain); told = threading.Event(); store.answered = told.set
def show(what, value): print(f"   {who}: {what}: {value}", flush=True)
def took(what, work): began = time.monotonic(); value = work(); show(what, f"{value!r} in {time.monotonic() - began:.3f} s"); return value
took("entries", lambda: [(e.account, sorted(e.names)) for e in chain.entries()])
took("has claude", lambda: store.has("claude_key")); took("has openai", lambda: store.has("openai_key")); took("locked", lambda: store.locked("claude_key"))
if step == "fill": took("set", lambda: store.set("claude_key", "secret-1")); took("set", lambda: store.set("mail a@b.c", "secret-2"))
if step in {"yes", "no"}:
    took("get", lambda: store.get("claude_key")); took("get again", lambda: store.get("claude_key"))
    press.answer(f"{who}-{step}", step == "yes"); show("answered", told.wait(5)); took("locked", lambda: store.locked("claude_key"))
if step == "no": took("a new key", lambda: store.set("claude_key", "secret-3")); took("the mail goes", lambda: store.remove("mail a@b.c"))
took("get", lambda: store.get("claude_key")); took("mail", lambda: store.get("mail a@b.c"))
took("entries", lambda: [(e.account, sorted(e.names)) for e in chain.entries()])
