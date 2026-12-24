"""A helper process ends with NEXUS, however NEXUS ends."""

import subprocess
import sys
import time

import psutil
import pytest

PARENT = """
import subprocess, sys, time
from nexus.infrastructure.leash import Leash, before_start
leash = Leash()
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], preexec_fn=before_start())
leash.hold(child)
print(child.pid, flush=True)
time.sleep(60)
"""


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS has no such link between processes")
def test_a_helper_does_not_outlive_a_crash() -> None:
    parent = subprocess.Popen([sys.executable, "-c", PARENT], stdout=subprocess.PIPE, text=True)
    assert parent.stdout is not None
    helper = psutil.Process(int(parent.stdout.readline()))
    assert helper.is_running()
    parent.kill()  # no clean-up code runs
    parent.wait()
    deadline = time.monotonic() + 5
    while helper.is_running() and helper.status() != psutil.STATUS_ZOMBIE and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not helper.is_running() or helper.status() == psutil.STATUS_ZOMBIE
