"""Every module of the stage1 closure leaves nothing to CPython.

Each module compiles with the whole closure as its context, as the self-compile
sees it. The compiled units are the ones the real build links, so zero
``py_cpy_*`` calls and zero no-libpython stubs in each of them means zero in
the whole compiler.
"""
from __future__ import annotations

import pytest

from tests.python.test_fallback_baseline import (  # noqa: F401 (fixtures)
    closure_compile,
    closure_compile_on,
)

# Each mode fills its own process pool, so the two must not run together.
pytestmark = pytest.mark.xdist_group(name="closure_contextual_codegen")


def _check_contextual_per_module(
    actual_by_module: dict[str, int],
    module_names,
    *,
    label: str,
) -> None:
    """Every closure module compiled in context, with zero fallbacks."""
    from pcc.frontends.python.pipeline import (
        PROBE_POLICY_CONTEXTUAL_MIXIN,
        contextual_host_for_module,
        per_module_probe_policy,
    )

    failures: list[str] = []
    for mod in module_names:
        if (
            per_module_probe_policy(mod) == PROBE_POLICY_CONTEXTUAL_MIXIN
            and not contextual_host_for_module(mod)
        ):
            failures.append(f"{mod}: contextual probe has no host contract")
        actual = actual_by_module.get(mod)
        if actual is None:
            failures.append(f"{mod}: missing from contextual run")
        elif actual == -1:
            failures.append(f"{mod}: contextual codegen failed")
        elif actual != 0:
            failures.append(
                f"{mod}: {actual} py_cpy calls or no-libpython stubs; expected 0"
            )
    assert not failures, (
        f"{label} contextual per-module compile:\n  " + "\n  ".join(failures)
    )


def test_every_module_compiles_in_context_with_zero_fallbacks(closure_compile):
    _check_contextual_per_module(
        closure_compile["contextual_per_module"],
        closure_compile["module_names"],
        label="OFF-mode",
    )


def test_on_mode_every_module_compiles_in_context_with_zero_fallbacks(
    closure_compile_on,
):
    _check_contextual_per_module(
        closure_compile_on["contextual_per_module"],
        closure_compile_on["module_names"],
        label="ON-mode",
    )
