# PyInstaller: the service as one folder, so it starts without unpacking itself every time.
#
#   pyinstaller backend/packaging/nexus.spec --distpath backend/packaging/dist --workpath backend/packaging/build

import sys
from importlib.util import find_spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules, copy_metadata

here = Path(SPECPATH)
# The detectors of the voice are small files beside the code. Without them NEXUS cannot be called by voice.
# The page a phone is shown is there too: without it Phone Link has nothing to serve.
# The licence of a network by somebody else travels with it.
kinds = ["py", "mako", "sql", "npz", "onnx", "LICENSE", "html", "js", "css", "webmanifest", "png", "svg"]
datas = collect_data_files("nexus", includes=[f"**/*.{kind}" for kind in kinds], include_py_files=True)
binaries = []
hidden = [
    *collect_submodules("nexus"),
    *collect_submodules("uvicorn"),
    "keyring.backends.Windows",
    "keyring.backends.macOS",
    "keyring.backends.SecretService",
    # The kind of picture a model is shown is looked up by its name.
    "PIL.WebPImagePlugin",
]
# It asks for its own version when it is loaded, and that is written in these files.
datas += copy_metadata("ical")
for package in ("sherpa_onnx", "rapidocr"):
    found = collect_all(package)
    datas += found[0]
    binaries += found[1]
    hidden += found[2]
if sys.platform == "win32":
    hidden += collect_submodules("comtypes")
    # The time zones are files, read by name when a city is asked about.
    found = collect_all("tzdata")
    datas += found[0]
    hidden += found[2]

analysis = Analysis(
    [str(here / "entry.py")],
    pathex=[str(here.parent)],
    datas=datas,
    binaries=binaries,
    hiddenimports=hidden,
    # Large libraries that come along with others and are never used.
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "mypy", "hypothesis", "torch", "pandas", "scipy"],
)
program = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="nexus-service",
    icon=str(here.parents[1] / "desktop" / "src-tauri" / "icons" / "icon.ico"),
    # The window starts it without a console. Started from a terminal, it still answers there.
    console=True,
    upx=False,
)

# A Python for the short scripts NEXUS writes: all of the standard library, and nothing of NEXUS. It is a program of
# its own, beside the service, so that it starts at once and reads and writes UTF-8 whatever the language of Windows.
left_out = {"antigravity", "ensurepip", "idlelib", "lib2to3", "pydoc_data", "test", "this", "tkinter", "turtledemo", "venv"}
library = [name for name in sorted(sys.stdlib_module_names - left_out) if name[0] != "_" and find_spec(name)]
scripts = Analysis(
    [str(here / "script.py")],
    hiddenimports=[part for name in library for part in [name, *collect_submodules(name)]],
    excludes=sorted(left_out),
)
python = EXE(
    PYZ(scripts.pure),
    scripts.scripts,
    [("X utf8=1", None, "OPTION")],
    exclude_binaries=True,
    name="nexus-python",
    console=True,
    upx=False,
)
COLLECT(
    program,
    analysis.binaries,
    analysis.datas,
    python,
    scripts.binaries,
    scripts.datas,
    name="nexus-service",
    upx=False,
)
