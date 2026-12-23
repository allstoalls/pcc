"""Shared setup of the C++ tests."""

import sys

import pytest

from pcc.frontends.c.c_abi_layout import c_target_triple
from pcc.frontends.cpp import types


@pytest.fixture(autouse=sys.platform == "win32")
def default_cpp_target(monkeypatch):
    """Check the language on a complete target.

    A parser made without a target uses the host's. The Windows target still
    rejects shared inline definitions and unfixed enums, so there these tests
    would see that limit instead of the rule they are about.
    """
    monkeypatch.setattr(
        types, "c_target_triple",
        lambda triple=None: c_target_triple(triple or "x86_64-unknown-linux-gnu"))
