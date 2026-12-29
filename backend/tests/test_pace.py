"""The speed that Windows is asked for while somebody waits for an answer."""

import sys

import pytest

from nexus.infrastructure.pace import hurries, hurry


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows holds back a program without a window")
def test_windows_takes_it_for_a_program_in_front_while_somebody_waits() -> None:
    try:
        assert hurry(True) is True and hurries() is True
        assert hurry(False) is True and hurries() is False, "at rest Windows decides again"
    finally:
        hurry(False)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has an answer")
def test_another_system_is_asked_for_nothing() -> None:
    assert hurry(True) is None and hurries() is None
