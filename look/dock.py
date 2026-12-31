import plistlib, shutil, subprocess, time
from pathlib import Path
out = Path("out"); out.mkdir(exist_ok=True)
Path("/tmp/m.swift").write_text('import AppKit\nlet a = NSApplication.shared; a.setActivationPolicy(.regular); a.run()\n')
subprocess.run(["swiftc", "/tmp/m.swift", "-o", "/tmp/m"], check=True)
for name in ("old", "new"):
    app = Path(f"/Applications/Icon {name}.app"); shutil.rmtree(app, ignore_errors=True)
    (app / "Contents/MacOS").mkdir(parents=True); (app / "Contents/Resources").mkdir()
    shutil.copy("/tmp/m", app / "Contents/MacOS/m"); shutil.copy(f"look/{name}.icns", app / "Contents/Resources/icon.icns")
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": f"com.example.icon.{name}", "CFBundleExecutable": "m", "CFBundleName": f"Icon {name}", "CFBundlePackageType": "APPL", "CFBundleIconFile": "icon.icns", "NSHighResolutionCapable": True}))
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True)
    subprocess.run(["open", str(app)], check=True)
time.sleep(8); subprocess.run(["defaults", "write", "com.apple.dock", "tilesize", "-int", "96"]); subprocess.run(["killall", "Dock"]); time.sleep(8)
subprocess.run(["screencapture", "-x", str(out / "dock.png")])
subprocess.run(["open", "/Applications"]); time.sleep(6); subprocess.run(["screencapture", "-x", str(out / "finder.png")])
