"""The Python that comes with NEXUS, for the short scripts it writes.

A computer need not have one, and on a new Windows `python` is only a door to the Store. This one knows the whole
standard library and nothing of NEXUS: `nexus-python run.py` does what `python run.py` does.
"""

import builtins
import runpy
import sys
import traceback


def main(path: str) -> int:
    sys.argv = sys.argv[1:]
    # An ordinary Python is given these two by `site`, which a frozen program does not have. Scripts end with them.
    vars(builtins).update(exit=sys.exit, quit=sys.exit)
    try:
        runpy.run_path(path, run_name="__main__")
    except Exception as error:
        # The frames of this file say nothing to whoever wrote the script.
        frame = error.__traceback__
        while frame is not None and frame.tb_frame.f_code.co_filename != path:
            frame = frame.tb_next
        traceback.print_exception(error.with_traceback(frame))
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("nexus-python runs one script: nexus-python run.py")
    sys.exit(main(sys.argv[1]))
