# Packaging for Windows

`NEXUS-Setup.exe` holds the window (Tauri) and the service (PyInstaller, one folder). It installs for the current user, without administrator rights, and brings WebView2 if Windows does not have it.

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

Push a tag such as `v0.1.0`. `release.yml` builds the installer, installs it on a clean Windows, starts it, checks that the service listens on this computer only, refuses a request without a key and ends with its window, measures memory and processor use, and only then publishes it with its SHA-256.

Every push to `main` does the same without publishing.

## What is not inside

The models are not in the installer. The user gets them from Settings: hearing (489 MB), speech (129 MB) and a language model (557 MB to 2.8 GB). Each comes from a fixed address and is compared with a known SHA-256.
