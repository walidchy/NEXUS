# Packaging

## For Windows

`NEXUS-Setup.exe` holds the window (Tauri) and the service (PyInstaller, one folder). It installs for the current user, without administrator rights, and brings WebView2 if Windows does not have it.

Beside the service lies `nexus-python.exe`: a Python with the whole standard library and nothing of NEXUS (`backend/packaging/script.py`). The short scripts NEXUS writes run with it, so the computer needs no Python of its own.

### Build it

With Python, Node.js, Rust and the Visual Studio build tools:

```powershell
pip install -e "backend[voice,documents,vision,windows]" pyinstaller
pyinstaller backend/packaging/nexus.spec --noconfirm --distpath backend/packaging/dist --workpath backend/packaging/build
cd desktop
npm ci
npx tauri build --config src-tauri/tauri.release.json
```

The installer is in `desktop/src-tauri/target/release/bundle/nsis`.

## For a Mac

`NEXUS.dmg` holds the application, with the service and `nexus-python` inside it, for chips by Apple and macOS 14 or newer. It is dragged into **Applications**.

### Build it

On a Mac with a chip by Apple, with Python, Node.js, Rust and the command line tools of Xcode:

```bash
pip install -e "backend[voice,documents,vision,mac]" pyinstaller
pyinstaller backend/packaging/nexus.spec --noconfirm --distpath backend/packaging/dist --workpath backend/packaging/build
cd desktop
npm ci
npx tauri build --config src-tauri/tauri.release.macos.json
```

The image is in `desktop/src-tauri/target/release/bundle/dmg`.

### What a signature would change

The application is signed by itself and by nobody whom Apple knows, because that takes an account at Apple which costs money every year. Two things follow. macOS stops it at the first start until the user allows it under **Privacy & Security**. And macOS takes every version for another program, so what it was allowed (to hear, to work in other programs, to see a window) has to be allowed again after an update, and so is the password of the Mac before it may read the keys that NEXUS keeps. With such an account both go away: the certificate goes into `bundle.macOS.signingIdentity`, and nothing in the program has to change.

### How it updates itself

The button under **Settings, Updates** fetches the image, compares it with its SHA-256, and leaves the rest to a few lines of a shell that outlive the program (`REPLACE` in `desktop/src-tauri/src/update.rs`). They wait until NEXUS has ended, put the new application beside the old one, change the two over, and start it. When a step fails, the old one stays where it is, and the image is opened for the user.

## Release it

Raise the version in `desktop/package.json`, `backend/pyproject.toml`, `backend/nexus/__init__.py` and `desktop/src-tauri/Cargo.toml`, write `docs/RELEASE_NOTES.md`, and push to `main`.

Every push builds the installer, installs it on a clean Windows and starts it. The checks make sure that the service listens on this computer only, refuses a request without a key and ends with its window. They measure memory and processor use, then install the new version over one that has been used and compare its settings, memory, automations and models. The image goes the same way on a Mac (`scripts/macos`): installed, started, given ten orders, and changed over by its own update, once with a good image and once with a broken one. A version that is not on Releases yet is published there, both files with their SHA-256, only when all of this has passed.

## What is not inside

The models are in neither of the two. The user gets them from Settings: hearing (489 MB), speech (129 MB) and a language model (557 MB to 2.8 GB). Each comes from a fixed address and is compared with a known SHA-256.
