"""Stands in for npm and npx while a task is measured: it writes down how it was called, and makes the folder
or the entry that the real one would have made. Measuring NEXUS must not depend on the network."""

import json
import os
import sys
from pathlib import Path

program, args = sys.argv[1], sys.argv[2:]
home = Path(os.environ.get("HOME") or os.environ["USERPROFILE"])
with (home / "npm-calls.log").open("a", encoding="utf-8") as log:
    log.write(json.dumps({"program": program, "args": args, "cwd": str(Path.cwd())}) + "\n")

words = [arg for arg in args if not arg.startswith("-")]
making = bool(words) and (words[0] in {"create", "init"} or words[0].startswith("create-"))
if making:
    # `npm create vite@latest shop`, `npx create-react-app shop`, `npm init vite shop`
    names = [word for word in words[1:] if "@" not in word and not word.startswith(("vite", "create-", "react"))]
    if words[0].startswith("create-") and not names:
        names = words[1:2]
    if names:
        project = Path.cwd() / names[0]
        project.mkdir(parents=True, exist_ok=True)
        (project / "package.json").write_text(json.dumps({"name": names[0], "devDependencies": {}}, indent=2))
        print(f"Scaffolding project in {project}...\nDone.")
elif words and words[0] in {"install", "i", "add"}:
    manifest = Path.cwd() / "package.json"
    if manifest.is_file():
        data = json.loads(manifest.read_text())
        for package in words[1:]:
            data.setdefault("devDependencies", {})[package.split("@")[0] or package] = "latest"
        manifest.write_text(json.dumps(data, indent=2))
    print(f"added {max(1, len(words) - 1)} packages in 1s")
else:
    print("ok")
