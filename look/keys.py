"""One entry for each version: read the one of the version before once, with a yes, and keep an own one."""
import ctypes, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import api
SAYS = {0: "ok", -25300: "not found", -128: "denied", -25293: "auth failed", -25308: "interaction not allowed", -25244: "not the owner"}
def ask(function, name, **more):
    more = {"kSecClass": api.k_("kSecClassGenericPassword"), "kSecAttrService": "NEXUS", **({"kSecAttrAccount": name} if name else {}), **more}
    began = time.monotonic(); data = ctypes.c_void_p()
    status = function(api.create_query(**more), ctypes.byref(data)) if function is not api.SecItemDelete else function(api.create_query(**more))
    return status, SAYS.get(status, "?"), round(time.monotonic() - began, 3), data
def quiet(on): api._sec.SecKeychainSetUserInteractionAllowed(ctypes.c_ubyte(0 if on else 1))
for step in sys.argv[1:]:
    what, _, rest = step.partition(":"); name, _, value = rest.partition("=")
    if what == "add": print(step, ask(api.SecItemAdd, name, kSecValueData=value, kSecAttrComment='["claude", "mail"]')[:3], flush=True)
    if what == "quiet": quiet(True)
    if what == "loud": quiet(False)
    if what == "get":
        status, says, took, data = ask(api.SecItemCopyMatching, name, kSecMatchLimit=api.k_("kSecMatchLimitOne"), kSecReturnData=True)
        print(step, status, says, took, api.cfstr_to_str(data) if not status else "", flush=True)
    if what == "delete": print(step, ask(api.SecItemDelete, name)[:3], flush=True)
