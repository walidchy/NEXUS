"""Whom the keychain asks when another version of a program wants the key that the version before put there."""
import ctypes, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import api
what, name = sys.argv[1], sys.argv[2]
SAYS = {0: "ok", -25300: "not found", -128: "denied", -25293: "auth failed", -25308: "interaction not allowed"}
def query(**more):
    q = api.create_query(kSecClass=api.k_("kSecClassGenericPassword"), kSecAttrService="NEXUS", kSecAttrAccount=name, **more)
    data = ctypes.c_void_p(); began = time.monotonic(); status = api.SecItemCopyMatching(q, ctypes.byref(data))
    return status, SAYS.get(status), round(time.monotonic() - began, 3), data
if what == "set":
    began = time.monotonic(); api.set_generic_password(None, "NEXUS", name, sys.argv[3]); print("set", round(time.monotonic() - began, 3), flush=True)
if what == "has": print("has", query(kSecMatchLimit=api.k_("kSecMatchLimitOne"), kSecReturnAttributes=True)[:3], flush=True)
if what in {"quiet", "get"}:
    allowed = ctypes.c_ubyte(9); api._sec.SecKeychainGetUserInteractionAllowed(ctypes.byref(allowed))
    if what == "quiet": print("switched off:", api._sec.SecKeychainSetUserInteractionAllowed(ctypes.c_ubyte(0)))
    status, says, took, data = query(kSecMatchLimit=api.k_("kSecMatchLimitOne"), kSecReturnData=True)
    print(what, "allowed before:", allowed.value, status, says, took, api.cfstr_to_str(data) if not status else "", flush=True)
if what == "delete":
    q = api.create_query(kSecClass=api.k_("kSecClassGenericPassword"), kSecAttrService="NEXUS", kSecAttrAccount=name)
    began = time.monotonic(); status = api.SecItemDelete(q); print("delete", status, SAYS.get(status), round(time.monotonic() - began, 3), flush=True)
