"""What the installed service runs. A frozen program needs a file to start from, not a module."""

import multiprocessing

from nexus.cli import app

if __name__ == "__main__":
    multiprocessing.freeze_support()
    app()
