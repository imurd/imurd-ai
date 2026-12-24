"""The program folder goes into the user's PATH once, with the rest kept as it was."""

import os

import pytest

import userpath

pytestmark = pytest.mark.skipif(os.name != "nt", reason="PATH of a Windows user")


def store(value, kind=2):
    box = {"value": value, "kind": kind}
    return box, (lambda: (box["value"], box["kind"])), (lambda v, k: box.update(value=v, kind=k))


@pytest.mark.parametrize(
    "before, after",
    [
        ("", r"C:\imurd"),
        (r"%USERPROFILE%\bin;C:\tools", r"%USERPROFILE%\bin;C:\tools;C:\imurd"),
        (r"C:\tools;", r"C:\tools;C:\imurd"),
    ],
)
def test_add_keeps_the_rest(before, after):
    box, read, write = store(before)
    assert userpath.add(r"C:\imurd", read, write) is True
    assert box["value"] == after and box["kind"] == 2


@pytest.mark.parametrize("before", [r"C:\tools;C:\imurd", r"c:\IMURD\;C:\tools"])
def test_add_once(before):
    box, read, write = store(before)
    assert userpath.listed(r"C:\imurd", read)
    assert userpath.add(r"C:\imurd", read, lambda v, k: pytest.fail("written")) is False
