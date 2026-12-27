"""IR-pass policy contracts extracted from the pipeline facade."""

from __future__ import annotations

import pytest

from pcc.frontends.python import pipeline
from pcc.frontends.python import pipeline_pass_config


def test_pipeline_facade_reexports_pass_policy_helpers():
    assert (
        pipeline._resolve_python_ir_pass_names
        is pipeline_pass_config.resolve_python_ir_pass_names
    )
    assert (
        pipeline._python_ir_pass_timeout_seconds
        is pipeline_pass_config.python_ir_pass_timeout_seconds
    )
    assert pipeline._small_int_decimal is pipeline_pass_config.small_int_decimal
    assert (
        pipeline._python_ir_pass_should_skip_module
        is pipeline_pass_config.python_ir_pass_should_skip_module
    )


def test_pass_presets_are_deduplicated_and_off_is_empty():
    assert pipeline_pass_config.resolve_python_ir_pass_names("off") == []
    assert pipeline_pass_config.resolve_python_ir_pass_names(
        "fast,mem2reg,dce,fast"
    ) == ["mem2reg", "sroa", "dce"]


def test_pass_timeout_and_positive_integer_parsing_fail_closed(monkeypatch):
    monkeypatch.setenv(pipeline_pass_config.PYTHON_IR_PASS_TIMEOUT_ENV, "invalid")
    monkeypatch.setenv("PCC_TEST_POSITIVE_INT", "-7")

    assert pipeline_pass_config.python_ir_pass_timeout_seconds() == 120.0
    assert pipeline_pass_config.positive_int_env("PCC_TEST_POSITIVE_INT", 9) == 1


def test_bootstrap_integer_text_uses_canonical_python_semantics():
    cases = (
        (0, "0"),
        (7, "7"),
        (20, "20"),
        (21, "21"),
        (987654321, "987654321"),
        (-1, "-1"),
        (-987654321, "-987654321"),
    )
    for value, expected in cases:
        assert pipeline_pass_config.small_int_decimal(value) == expected

    assert pipeline_pass_config.seconds_debug_text(0.007) == "0.007s"
    assert pipeline_pass_config.seconds_debug_text(21.125) == "21.125s"
    assert pipeline_pass_config.seconds_debug_text(-21.125) == "-21.125s"


def test_only_the_modules_that_the_environment_names_are_skipped(monkeypatch):
    """The compiler's own modules get the passes that a program gets."""
    names = ("pcc.frontends.python.codegen.literal_lowering", "pcc.ir.ir", "application.main")
    monkeypatch.delenv(pipeline_pass_config.PYTHON_IR_PASS_SKIP_MODULE_PREFIXES_ENV, raising=False)
    assert not any(pipeline_pass_config.python_ir_pass_should_skip_module(name) for name in names)
    monkeypatch.setenv(pipeline_pass_config.PYTHON_IR_PASS_SKIP_MODULE_PREFIXES_ENV, "pcc.ir, application.main")
    assert [pipeline_pass_config.python_ir_pass_should_skip_module(name) for name in names] == [False, True, True]


@pytest.mark.parametrize("cpus,outer,expected", [
    (1, "", 1), (4, "", 4), (8, "", 8), (10, "", 10), (12, "", 10), (64, "", 10),
    (12, "2", 6), (64, "4", 10), (12, "24", 1), (12, "invalid", 10),
])
def test_parallel_cpu_budget_leaves_the_desktop_two_cores_of_twelve(monkeypatch, cpus, outer, expected):
    # Stage1 and Stage2 take their worker width from this budget. On a
    # 12-core M2 Max (8 performance, 4 efficiency) width 12 left nothing for
    # the desktop: load average 226 during Stage2 at 002aeff9d+priors, with
    # 11 workers each 2.5x slower than at 4-7 workers. The maintainer set
    # the width to 10; smaller machines keep every core.
    monkeypatch.setattr(pipeline_pass_config.os, "cpu_count", lambda: cpus)
    monkeypatch.setenv(pipeline_pass_config.OUTER_PARALLELISM_ENV, outer)
    assert pipeline_pass_config.parallel_cpu_budget() == expected
