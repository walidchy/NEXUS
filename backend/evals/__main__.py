"""`python -m evals`: measure NEXUS with one language model.

python -m evals --url http://127.0.0.1:8080/v1 --name local --label "Gemma 4 E2B"
python -m evals --builtin mind-quick           the model NEXUS downloaded for itself
python -m evals --ollama qwen3:4b
python -m evals --claude                       Claude, with the key in NEXUS_EVAL_KEY
python -m evals --claude claude-sonnet-5-6     another model of the same key
python -m evals --none                         the grammar alone, with no model
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

# The pretend programs are those of Windows, on whatever computer this runs. The real ones have the names from here.
if "--real" not in sys.argv:
    os.environ.setdefault("NEXUS_WORDS_OF", "win32")

from evals.real import REAL
from evals.run import every, summary, write
from evals.tasks import TASKS
from nexus.application.bus import Bus
from nexus.infrastructure.downloads import PACKS, Downloads
from nexus.providers.base import LanguageModel
from nexus.providers.claude import MODEL, Claude, in_words
from nexus.providers.local import LocalModel
from nexus.providers.ollama import Ollama
from nexus.providers.openai import OpenAICompatible
from nexus.settings import Paths


def chosen(args: argparse.Namespace) -> tuple[LanguageModel | None, str]:
    if args.none:
        return None, "no model"
    if args.builtin:
        pack = PACKS[args.builtin]
        downloads = Downloads(Paths().models, Bus())
        return LocalModel(downloads.path("engine"), downloads.path(pack.parts[1]), f"Built-in · {pack.name}"), pack.name
    if args.ollama:
        return Ollama(args.ollama_url, args.ollama), f"Ollama · {args.ollama}"
    key = os.environ.get("NEXUS_EVAL_KEY") or None
    if args.claude:
        if key is None:
            raise SystemExit("Put the key in NEXUS_EVAL_KEY. It is read from there and written nowhere.")
        return Claude(key, args.claude), args.label or in_words(args.claude)
    extra = (
        {"chat_template_kwargs": {"enable_thinking": False}}
        if "127.0.0.1" in args.url or "localhost" in args.url
        else {}
    )
    return OpenAICompatible(
        args.url, args.name, key, label=args.label or args.name, extra=extra
    ), args.label or args.name


async def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m evals", description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8080/v1", help="a server that speaks the OpenAI chat format")
    parser.add_argument("--name", default="local", help="the model's name on that server")
    parser.add_argument("--label", default="", help="how the model is called in the report")
    parser.add_argument("--builtin", choices=[id for id, pack in PACKS.items() if pack.kind == "mind"])
    parser.add_argument("--ollama", default="", help="a model of a local Ollama")
    parser.add_argument("--ollama-url", default="")
    parser.add_argument("--claude", nargs="?", const=MODEL, default="", help="Claude, with the key in NEXUS_EVAL_KEY")
    parser.add_argument("--none", action="store_true", help="no model: what the grammar does alone")
    parser.add_argument("--only", nargs="*", help="run these tasks only, or these kinds of tasks")
    parser.add_argument("--but", nargs="*", help="leave out these kinds of tasks, like safety")
    parser.add_argument("--times", type=int, default=1, help="run every task so many times")
    parser.add_argument("--control", action="store_true", help="with “Desktop control” on in every task")
    parser.add_argument("--real", action="store_true", help="the tasks in the real Notepad, on a computer nobody uses")
    parser.add_argument("--out", type=Path, help="write every answer and number to this JSON file")
    args = parser.parse_args()
    model, label = chosen(args)
    tasks = REAL if args.real else TASKS
    results = await every(model, args.only, but=args.but, times=args.times, tasks=tasks, control=args.control)
    if model is not None:
        await model.close()
    found = summary(results, label)
    print(f"\n{label}: {found['passed']} of {found['tasks']} ({found['percent']}%)")
    print(f"  the 13 requests of the audit: {found['audit']}")
    print("  by kind: " + ", ".join(f"{kind} {rate}" for kind, rate in found["by_kind"].items()))
    print("  by language: " + ", ".join(f"{language} {rate}" for language, rate in found["by_language"].items()))
    if found["first_ms_median"] is not None:
        print(f"  first word after {found['first_ms_median']:.0f} ms (median), {found['first_ms_p95']:.0f} ms (95th)")
    if args.out:
        write(results, label, args.out)
        print(f"  written to {args.out}")


if __name__ == "__main__":
    asyncio.run(main())
