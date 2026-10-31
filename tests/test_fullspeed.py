"""Opting out of Windows power throttling: accepted on Windows, harmless everywhere else, never an error."""
import ctypes
import sys

import pytest

import fullspeed


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_accepts_the_request_and_it_can_be_repeated():
    assert fullspeed.keep_full_speed() is True
    assert fullspeed.keep_full_speed() is True  # the app calls it on every page load


def test_other_systems_are_left_alone(monkeypatch):
    monkeypatch.setattr(fullspeed.sys, "platform", "linux")
    assert fullspeed.keep_full_speed() is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_a_failure_is_swallowed(monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("no kernel32 today")
    monkeypatch.setattr(ctypes, "WinDLL", broken)
    assert fullspeed.keep_full_speed() is False
