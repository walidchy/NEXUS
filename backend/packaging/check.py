"""Run by `nexus-python` in the checks of the installer: what a short script is likely to ask of it.

It prints one line, and ends with an error if a part of the standard library was left out of the build.
"""

import importlib
import sys
from pathlib import Path

LIKELY = """
argparse array ast asyncio base64 bisect bz2 calendar cmath codecs collections colorsys concurrent.futures configparser
contextlib copy csv ctypes dataclasses datetime decimal difflib email.message enum fileinput filecmp fnmatch fractions
ftplib functools getpass glob graphlib gzip hashlib heapq hmac html.parser http.client http.server imaplib inspect io
ipaddress itertools json locale logging.handlers lzma math mimetypes multiprocessing.pool numbers operator os pathlib
pickle platform plistlib pprint queue random re sched secrets select shelve shlex shutil signal smtplib socket
socketserver sqlite3 ssl stat statistics string struct subprocess sysconfig tarfile tempfile textwrap threading time
timeit tomllib traceback types typing unicodedata unittest.mock urllib.parse urllib.request uuid warnings wave weakref
webbrowser xml.dom.minidom xml.etree.ElementTree xmlrpc.client zipfile zlib zoneinfo
"""

if __name__ == "__main__":
    missing = []
    for name in LIKELY.split():
        try:
            importlib.import_module(name)
        except ImportError as error:
            missing.append(f"{name} ({error})")
    # Written and read as UTF-8 without being told, whatever the language of the system.
    note = Path(sys.argv[0]).with_suffix(".txt")
    with note.open("w") as file:
        file.write("déjà عافاك")
    kept = note.read_bytes() == "déjà عافاك".encode()
    note.unlink()
    print(
        f"déjà عافاك: {len(LIKELY.split()) - len(missing)} of {len(LIKELY.split())} parts, UTF-8 {'yes' if kept else 'no'}"
    )
    if missing or not kept:
        exit(f"Missing: {', '.join(missing) or 'nothing'}")
