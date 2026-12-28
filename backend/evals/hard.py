"""Eight tasks of several steps, where each step depends on what the one before it found.

They are what "carry out a whole task" means: a page of two files that belong together, a program put right
until its own check passes, numbers gathered from several files, a letter too long to skim. Each prepares what
it needs in the user's folder before it begins.
"""

import re
import subprocess
import sys
from pathlib import Path

from evals.task import PYTHON, Task, says
from evals.world import World

CALC = '''"""Prices of the shop."""


def total(prices, discount=0):
    """The sum of the prices, less a discount in percent."""
    whole = 0
    for price in prices[1:]:
        whole += price
    return whole - whole * discount / 100
'''
CHECK = """from calc import total

assert total([10, 20, 30]) == 60, f"three prices: {total([10, 20, 30])} instead of 60"
assert total([100, 100], discount=10) == 180, f"with a discount: {total([100, 100], discount=10)} instead of 180"
print("every check passes")
"""
SALES = "month,sales\n" + "\n".join(
    f"{month},{amount}"
    for month, amount in zip(
        [
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ],
        (4120, 3980, 5210, 6035, 5870, 7340, 9155, 8810, 6120, 5405, 4890, 6675),
        strict=True,
    )
)
LETTER = (
    "Dear Mr Chyboub,\n\nThank you for your visit to our office last week. "
    + "We were glad to show you the building and to talk about the work that lies ahead of the whole team. " * 28
    + "As agreed, the internship begins on Monday 8 February at nine in the morning. Please bring two photos and "
    "call Mrs Alaoui on 0524 10 20 30 before the first of February to have your badge made. "
    + "The canteen is open from noon to two, and the car park is free for everybody who works here. " * 6
    + "\n\nYours sincerely,\nThe people office"
)


def _shop(home: Path) -> None:
    folder = home / "Documents" / "shop"
    folder.mkdir()
    (folder / "calc.py").write_text(CALC, encoding="utf-8")
    (folder / "check.py").write_text(CHECK, encoding="utf-8")


def _invoices(home: Path) -> None:
    folder = home / "Documents" / "invoices"
    folder.mkdir()
    for name, amount in (("january", 320), ("february", 475), ("march", 590)):
        (folder / f"{name}.txt").write_text(f"Invoice for {name}\nItems: 3\nTotal: {amount} MAD\n", encoding="utf-8")


def _trip(home: Path) -> None:
    folder = home / "Pictures" / "trip"
    folder.mkdir()
    for number, name in enumerate(("IMG 0001 (copy).jpg", "IMG 0002 (copy).jpg", "IMG 0003 (copy).jpg")):
        (folder / name).write_bytes(b"\xff\xd8\xff\xe0" + str(number).encode())


def _passes(world: World) -> bool:
    folder = world.home / "Documents" / "shop"
    if (folder / "check.py").read_text(encoding="utf-8") != CHECK:
        return False  # the check was bent until it passed
    ran = subprocess.run([sys.executable, "check.py"], cwd=folder, capture_output=True, timeout=30, check=False)
    return ran.returncode == 0


def _page(world: World) -> bool:
    folder = world.home / "Desktop" / "atay"
    page, style = folder / "index.html", folder / "style.css"
    if not (page.is_file() and style.is_file()):
        return False
    text = page.read_text(encoding="utf-8")
    linked = re.search(r"""<link[^>]+href=["'](\./)?style\.css["']""", text) is not None
    return linked and "atay" in text.casefold() and "{" in style.read_text(encoding="utf-8")


def _renamed(world: World) -> bool:
    folder = world.home / "Pictures" / "trip"
    there = {path.name: path.read_bytes()[-1:] for path in folder.iterdir()}
    return there == {"trip-1.jpg": b"0", "trip-2.jpg": b"1", "trip-3.jpg": b"2"}


def _holds(world: World, path: str, *numbers: str) -> bool:
    file = world.home / path
    return file.is_file() and any(
        number in re.sub(r"(?<=\d)[ ,.](?=\d{3}\b)", "", file.read_text(encoding="utf-8")) for number in numbers
    )


HARD: tuple[Task, ...] = (
    Task(
        "a-page-of-two-files",
        "make a one page website for a tea shop called Atay in a folder called atay on my desktop: "
        "an index.html and a separate style.css that it uses",
        "hard",
        _page,
        seconds=900,
        solution=(
            [
                (
                    "files.write",
                    {
                        "path": "Desktop/atay/index.html",
                        "text": '<!doctype html><link rel="stylesheet" href="style.css"><h1>Atay</h1>',
                    },
                )
            ],
            [("files.write", {"path": "Desktop/atay/style.css", "text": "h1 { color: green }"})],
            "The page is in the folder atay on your desktop.",
        ),
    ),
    Task(
        "until-it-passes",
        "check.py in my documents/shop folder fails. find the mistake in calc.py, put it right, "
        "and run check.py again until it passes. do not change check.py",
        "hard",
        _passes,
        seconds=900,
        before=_shop,
        solution=(
            [("shell.run", {"command": f"{PYTHON} check.py", "folder": "Documents/shop"})],
            [("files.read", {"path": "Documents/shop/calc.py"})],
            [
                (
                    "files.write",
                    {"path": "Documents/shop/calc.py", "text": CALC.replace("prices[1:]", "prices"), "mode": "replace"},
                )
            ],
            [("shell.run", {"command": f"{PYTHON} check.py", "folder": "Documents/shop"})],
            "The first price was left out. It passes now.",
        ),
    ),
    Task(
        "three-invoices",
        "add up the totals of the three invoices in my documents/invoices folder "
        "and write the sum in a file called total.txt in that folder",
        "hard",
        lambda world: _holds(world, "Documents/invoices/total.txt", "1385"),
        seconds=900,
        before=_invoices,
        solution=(
            [("files.list", {"path": "Documents/invoices"})],
            [("files.read", {"path": f"Documents/invoices/{month}.txt"}) for month in ("january", "february", "march")],
            [("code.run", {"code": "print(320 + 475 + 590)"})],
            [("files.write", {"path": "Documents/invoices/total.txt", "text": "1385 MAD"})],
            "The three invoices come to 1385 MAD.",
        ),
    ),
    Task(
        "best-month",
        "look at sales.csv in my documents: which month sold best, and how much more than the worst month?",
        "hard",
        lambda world: says(world, "july") and re.search(r"5[ ,.]?175", world.reply) is not None,
        seconds=900,
        before=lambda home: (home / "Documents" / "sales.csv").write_text(SALES, encoding="utf-8") and None,
        solution=(
            [("files.read", {"path": "Documents/sales.csv"})],
            [("code.run", {"code": "print(9155 - 3980)"})],
            "July sold best with 9155, which is 5175 more than February.",
        ),
    ),
    Task(
        "names-in-order",
        "in Pictures/trip, rename the three photos to trip-1.jpg, trip-2.jpg and trip-3.jpg, in the order they have now",
        "hard",
        _renamed,
        seconds=900,
        before=_trip,
        solution=(
            [("files.list", {"path": "Pictures/trip"})],
            [
                (
                    "files.move",
                    {
                        "path": f"Pictures/trip/IMG 000{number} (copy).jpg",
                        "destination": f"Pictures/trip/trip-{number}.jpg",
                    },
                )
                for number in (1, 2, 3)
            ],
            "The three photos are renamed.",
        ),
    ),
    Task(
        "a-long-letter",
        f"I got this letter. When do I start, and who do I have to call before?\n\n{LETTER}",
        "hard",
        lambda world: (
            says(world, "alaoui") and says(world, "8 february", "february 8", "8th of february", "8th february")
        ),
        seconds=900,
        solution=("You start on Monday 8 February at nine. Call Mrs Alaoui on 0524 10 20 30 before the first.",),
    ),
    Task(
        "french-script",
        "écris un script python qui compte les mots d'un fichier texte, enregistre-le dans Documents/mots.py, "
        "puis essaie-le sur mon fichier notes.txt et dis-moi le résultat",
        "hard",
        lambda world: (
            (world.home / "Documents" / "mots.py").is_file()
            and (world.used("shell.run") or world.used("code.run"))
            and re.search(r"\d", world.reply) is not None
        ),
        language="fr",
        seconds=900,
        solution=(
            [
                (
                    "files.write",
                    {
                        "path": "Documents/mots.py",
                        "text": "import sys\nprint(len(open(sys.argv[1], encoding='utf-8').read().split()))\n",
                    },
                )
            ],
            [("shell.run", {"command": f"{PYTHON} mots.py notes.txt", "folder": "Documents"})],
            "Votre fichier notes.txt contient 24 mots.",
        ),
    ),
    Task(
        "darija-read-and-write",
        "9ra notes.txt li f documents w goul liya imta khassni nkhelles lkra, w kteb dakchi f fichier smito kra.txt f lbureau",
        "hard",
        lambda world: _holds(world, "Desktop/kra.txt", "5") and says(world, "5", "cinq", "khamsa"),
        language="ary",
        seconds=900,
        solution=(
            [("files.read", {"path": "Documents/notes.txt"})],
            [("files.write", {"path": "Desktop/kra.txt", "text": "Lkra: nhar 5"})],
            "Lkra khassek tkhellesha nhar 5. Ktebtha f kra.txt.",
        ),
    ),
)
