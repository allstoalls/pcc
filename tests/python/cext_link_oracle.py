"""Programs that load an extension, for the tests of extension slots.

On macOS the system linker makes them, as an independent oracle. On Linux it
cannot: a program there runs without the host C library, and only pcc's linker
publishes the names that an extension needs.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys

import pytest

# The host compiler builds the extension.
host_linked_program = pytest.mark.pcc_gate(platforms=("darwin", "linux"), tools=("cc",))


def cext_oracle_command(source: Path, output: Path) -> list[str]:
    # The installed launcher routes to PCC_TEST_COMPILER in native CI.
    # Only the host driver implements the reference system-link override.
    return [
        sys.executable, "-m", "pcc", "--backend", "self", "--ir-scaffold=on",
        str(source), "-o", str(output),
    ]


def cext_oracle_environment(site: Path, pcc_runtime_archive: Path) -> dict:
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_RUNTIME_CC"] = "pcc"
    env["PCC_RUNTIME_ARCHIVE"] = str(pcc_runtime_archive)
    if sys.platform != "darwin":
        env["PCC_SELF_LINK"] = "pcc"
        return env
    env["PCC_SELF_LINK"] = "cc"
    # This explicitly labeled system-linker oracle needs textual emission;
    # direct indexed artifacts can only be consumed by the owned linker.
    env["PCC_DIRECT_INDEXED_KERNEL_CAPTURE"] = "0"
    env["PCC_DIRECT_INDEXED_KERNEL_EMIT"] = "0"
    return env
