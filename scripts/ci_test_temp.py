"""Where a CI test run keeps the temporary files of its tests."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import tempfile


def fixture_directory(reports):
    """A pytest base directory for ``reports``, outside the checkout.

    pcc finds the packages next to a program in the directories above it. A
    program that a test writes inside the checkout therefore has the
    checkout's own ``pcc`` package beside it, and ``import pcc`` compiles that
    package with the modules it loads, about 35, once per program.
    """
    key = hashlib.sha256(os.fspath(Path(reports).resolve()).encode()).hexdigest()[:16]
    return Path(tempfile.gettempdir()).resolve() / ("pcc-ci-tests-" + key)
