# Packaging for Windows

`NEXUS-Setup.exe` holds the window (Tauri) and the service (PyInstaller, one folder). It installs for the current user, without administrator rights, and brings WebView2 if Windows does not have it.

Beside the service lies `nexus-python.exe`: a Python with the whole standard library and nothing of NEXUS (`backend/packaging/script.py`). The short scripts NEXUS writes run with it, so the computer needs no Python of its own.

## Build it

On Windows, with Python, Node.js, Rust and the Visual Studio build tools:

```powershell
pip install -e "backend[voice,documents,vision,windows]" pyinstaller
pyinstaller backend/packaging/nexus.spec --noconfirm --distpath backend/packaging/dist --workpath backend/packaging/build
cd desktop
npm ci
npx tauri build --config src-tauri/tauri.release.json
```

The installer is in `desktop/src-tauri/target/release/bundle/nsis`.

## Release it

Raise the version in `desktop/package.json`, `backend/pyproject.toml`, `backend/nexus/__init__.py` and `desktop/src-tauri/Cargo.toml`, write `docs/RELEASE_NOTES.md`, and push to `main`.

Every push builds the installer, installs it on a clean Windows and starts it. The checks make sure that the service listens on this computer only, refuses a request without a key and ends with its window. They measure memory and processor use, then install the new version over one that has been used and compare its settings, memory, automations and models. A version that is not on Releases yet is published there, with its SHA-256, only when all of this has passed.

## What is not inside

The models are not in the installer. The user gets them from Settings: hearing (489 MB), speech (129 MB) and a language model (557 MB to 2.8 GB). Each comes from a fixed address and is compared with a known SHA-256.
