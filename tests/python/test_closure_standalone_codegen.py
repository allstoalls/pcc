"""Every module of the stage1 closure compiles alone, in both scaffold modes.

Its fallbacks are not counted: without the other modules' types a dynamic
operation is the expected lowering, not a regression.
"""
from __future__ import annotations

import pytest

from tests.python.test_fallback_baseline import (  # noqa: F401 (fixtures)
    closure_compile,
    closure_compile_on,
)

# Each mode fills its own process pool, so the two must not run together.
pytestmark = pytest.mark.xdist_group(name="closure_standalone_codegen")


def _assert_every_module_compiles_standalone(results, label):
    failed = [f"{mod}: {error}" for mod, error in sorted(results["per_module_errors"].items())]
    assert results["per_module_ok"] == results["files"] and not failed, (
        f"{label} standalone codegen failed for "
        f"{results['files'] - results['per_module_ok']}/{results['files']} "
        f"modules:\n  " + "\n  ".join(failed)
    )


def test_closure_per_module_codegen_passes(closure_compile):
    """Every module in the closure must compile alone, without the other
    modules as context. Its fallbacks are not counted; a failure here is a
    frontend gap in the self-compile path -- fix immediately."""
    _assert_every_module_compiles_standalone(closure_compile, "OFF-mode")


def test_on_mode_closure_per_module_codegen_passes(closure_compile_on):
    _assert_every_module_compiles_standalone(closure_compile_on, "ON-mode")
