"""Runs a script or a module as if this computer had an x64 processor. An ARM one runs the programs made for it, slowly."""

import platform
import runpy
import sys

platform.machine = lambda: "AMD64"
sys.path.insert(0, ".")
sys.argv = sys.argv[1:]
if sys.argv[0].endswith(".py"):
    runpy.run_path(sys.argv[0], run_name="__main__")
else:
    runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
