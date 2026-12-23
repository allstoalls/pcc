"""Explicit CPython-hosted system-link oracle for extension slot tests."""
from __future__ import annotations

import os
from pathlib import Path
import sys

import pytest

# The program is linked by the system linker so that an extension can bind to
# its symbols. A Linux program starts and runs without the host C library, so
# the system linker cannot build one, and a Windows program links named DLLs.
host_linked_program = pytest.mark.pcc_gate(platforms=("darwin",), tools=("cc",))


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
    # The program is self-backend/no-libpython, but loading a native extension
    # requires export anchors that the pcc-owned final linker deliberately
    # rejects until it implements that public link surface.  Select the system
    # linker explicitly so this regression remains about runtime slot dispatch.
    env["PCC_SELF_LINK"] = "cc"
    env["PCC_RUNTIME_CC"] = "pcc"
    env["PCC_RUNTIME_ARCHIVE"] = str(pcc_runtime_archive)

    # This explicitly labeled system-linker oracle needs textual emission;
    # direct indexed artifacts can only be consumed by the owned linker.
    env["PCC_DIRECT_INDEXED_KERNEL_CAPTURE"] = "0"
    env["PCC_DIRECT_INDEXED_KERNEL_EMIT"] = "0"
    return env
