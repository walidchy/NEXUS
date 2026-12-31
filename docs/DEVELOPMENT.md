# Development

## Run it

Python 3.12 or newer and Node.js 22 or newer are enough for the service and the window in a browser. The desktop shell also needs [Rust](https://rustup.rs) and, on Linux, the [libraries of Tauri](https://tauri.app/start/prerequisites/).

```bash
python -m venv backend/.venv
backend/.venv/bin/pip install -e "backend[voice,documents,vision,windows,dev]"   # Scripts\pip on Windows, mac for windows on a Mac
cd desktop && npm ci
```

**In a browser**, with changes applied as you save:

```bash
backend/.venv/bin/nexus serve --dev --port 47800          # prints a key
cd desktop && npm run dev                                 # http://localhost:1420/#token=KEY&port=47800
```

**As the desktop application**: `cd desktop && npm run tauri dev`. The shell starts the service of `backend/.venv` by itself.

**On Windows without thinking about it**: `Start-NEXUS.bat`.

Useful on the way: `nexus do "why is my computer slow?"`, `nexus do --dry-run "prepare shop"`, `nexus doctor`, `nexus audit verify`.

## Check it

```bash
cd backend && ruff format --check . && ruff check . && mypy nexus && pytest
cd desktop && npm run lint && npm run types && npm test && npm run build && npm run e2e
cd desktop/src-tauri && cargo fmt --check && cargo clippy -- -D warnings && cargo test
python scripts/reference.py --check
```

- `npm run e2e` starts the real service with an empty home folder. Set `NEXUS_PYTHON` to the interpreter that has NEXUS installed.
- Tests with PostgreSQL and Redis run when these programs are installed, and are skipped otherwise.
- `NEXUS_TEST_MODELS=<folder>` also runs the speech tests with the real models. `python scripts/packs.py <folder> voice ears-darija` fetches them the way the program does.
- The workflow **Models on Windows** is started by hand on GitHub. It reads a sentence in Darija on a real Windows, and gives the model that comes along the 77 tasks of [`backend/evals`](../backend/evals/README.md) that are not about safety, with the real PowerShell and pretend applications, and three more in the real Notepad. No push runs any of it.
- `NEXUS_DESKTOP_TESTS=1` lets the tests in `tests/desktop` use the mouse and keyboard. CI runs them on Windows Server and on a Mac, the workflow **The newest macOS** repeats them on macOS 27 with what the CI has built, and the workflow **Programs of Windows 11** runs them there when something changed that they are about: its Notepad is another program. On a Mac the program that runs them needs a yes for **Accessibility** and **Screen Recording**.
- `NEXUS_WORDS_OF=win32` or `darwin` lets a test read sentences as on that system, wherever it runs. The tests are written for the names of Windows, and `tests/test_mac.py` for those of a Mac.
- No test calls an outside service.

## Add something

**A sentence.** Add it to `backend/tests/sentences.json` with the goals it should give, see it fail, then teach `domain/language/lexicon.py` or `grammar.py`.

**A tool.** Write a class in `backend/nexus/tools` with parameters, a risk, a scope, `run` and `verify`, and add it to `registry.py`. Give it a title and its facts in `application/say.py`, in the three languages. Teach the planner which goal leads to it. A tool that changes something and has no `verify` does not pass review.

**A table.** Change `tables.py`, write an Alembic migration, then run `python scripts/reference.py`.

**A screen.** Give it its loading, empty and error states, and a line in `e2e/journeys.spec.ts` that checks its accessibility. Build it from `Screen`, `Heading`, `Card`, `Empty` and `Failure` in `components/ui.tsx`, so it opens like every other one.

**A value.** A size, a corner, a shadow, a colour or a duration is named once, in `desktop/src/styles/app.css`, and a screen picks from those names. The eight sizes of text are `display`, `title`, `lead`, `heading`, `body`, `note`, `meta` and `micro`; numbers that are measurements take `num`, or `figure` when they are the point of their block. What React moves takes `QUICK` or `MOVE` from `lib/motion.ts`. If a screen needs a value that has no name, the value gets a name first.

**A kind of entry in the sealed log.** Give it its words in `desktop/src/lib/audit.ts`. A test reads the service and fails when one is missing.
