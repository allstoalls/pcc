"""First-match proof ownership for the legacy AArch64 text finalizer."""
import pytest

from pcc.backend import self_backend_aarch64_darwin as owner


def _indexed(lines, edges):
    index = owner._first_cold_fallthrough_edge_ordinals(edges)
    return owner._fold_cond_branch_to_fallthrough(
        lines, edges, _owned_proof_index=index,
    )


@pytest.mark.parametrize(
    "conditional,inverse",
    [
        ("  cbz x0, L_success", "  cbnz x0, L_error"),
        ("  b.eq L_success", "  b.ne L_error"),
        ("  tbz x0, #3, L_success", "  tbnz x0, #3, L_error"),
    ],
)
def test_owned_proofs_preserve_exact_fold_and_anchor(conditional, inverse):
    lines = [
        "L_source:",
        "L_pcc_smap_1:",
        conditional,
        "  b L_error",
        "",
        "L_success:",
        "  ret",
        "L_error:",
        "  ret",
    ]
    before = list(lines)
    edges = [("L_source", "L_error", "L_success")]
    expected = ["L_source:", "L_pcc_smap_1:", inverse, "", "L_success:",
                "  ret", "L_error:", "  ret"]
    assert owner._fold_cond_branch_to_fallthrough(lines, edges) == expected
    assert _indexed(lines, edges) == expected
    assert lines == before
    assert edges == [("L_source", "L_error", "L_success")]


def test_owned_proof_index_keeps_first_duplicate_even_when_invalid_target():
    lines = ["L_source:", "  cbz x0, L_success", "  b L_error",
             "L_success:", "  ret", "L_error:", "  ret"]
    wrong = ("L_source", "L_missing", "L_success")
    right = ("L_source", "L_error", "L_success")
    edges = [wrong, right, ("L_unused", "L_error", "L_success")]
    assert owner._first_cold_fallthrough_edge_ordinals(edges) == {
        "L_source": 0, "L_unused": 2,
    }
    assert owner._fold_cond_branch_to_fallthrough(lines, edges) == lines
    assert _indexed(lines, edges) == lines
    assert _indexed(lines, [right, wrong]) == owner._fold_cond_branch_to_fallthrough(
        lines, [right, wrong],
    )
    assert _indexed(lines, [right, wrong]) != lines


@pytest.mark.parametrize("reset", ["L_other:", "next_function:", ".directive"])
def test_owned_proof_reset_matches_linear_oracle(reset):
    # Directives do not reset the old proof; a different local/function label
    # does. Preserve the old behavior rather than guessing a new boundary.
    lines = ["L_source:", reset, "  cbz x0, L_success", "  b L_error",
             "L_success:", "  ret", "L_error:", "  ret"]
    edges = [("L_source", "L_error", "L_success")]
    expected = owner._fold_cond_branch_to_fallthrough(lines, edges)
    assert _indexed(lines, edges) == expected
    if reset != ".directive":
        assert expected == lines
    else:
        assert expected != lines


def test_owned_proofs_keep_line_distance_guard():
    lines = ["L_source:", "  cbz x0, L_success", "  b L_error",
             "L_success:"] + ["  nop"] * 200005 + ["L_error:", "  ret"]
    edges = [("L_source", "L_error", "L_success")]
    assert owner._fold_cond_branch_to_fallthrough(lines, edges) == lines
    assert _indexed(lines, edges) == lines


def test_direct_custom_proof_iteration_remains_lazy_and_ordered():
    events = []

    class Proofs:
        def __iter__(self):
            events.append("iterate")
            yield "L_source", "L_error", "L_success"
            events.append("too-late")
            raise AssertionError("the original first match stopped iteration")

    lines = ["L_source:", "L_pcc_smap_1:", "ordinary_function:"]
    assert owner._fold_cond_branch_to_fallthrough(lines, Proofs()) == lines
    assert events == ["iterate"]


def test_direct_malformed_proofs_keep_original_first_error():
    with pytest.raises(ValueError):
        owner._fold_cond_branch_to_fallthrough(["L_source:"], [("broken",)])


_TINY_SOURCE = """target triple = "arm64-apple-darwin"
define i64 @f(i64 %x) {
entry:
  ret i64 %x
}
"""


def _emit_tiny(timer):
    from pcc.backend.self_backend_parse import parse_self_backend_module

    return owner.emit_aarch64_darwin_indexed_module(
        parse_self_backend_module(_TINY_SOURCE), optimize=True,
        phase_timing=timer,
    )


@pytest.mark.parametrize("timer_kind", ["untimed", "unmarked", "custom"])
def test_legacy_actual_observer_gets_original_two_argument_call(monkeypatch, timer_kind):
    from pcc.backend.indexed_phase_timing import ModulePhaseTiming

    class CustomTimer(ModulePhaseTiming):
        pass

    timer = None
    if timer_kind == "unmarked":
        timer = ModulePhaseTiming("legacy")
    elif timer_kind == "custom":
        timer = CustomTimer("legacy")
    expected = _emit_tiny(timer)
    original = owner._fold_cond_branch_to_fallthrough
    seen = []

    def old_two_argument_observer(lines, edges):
        seen.append((len(lines), len(edges)))
        return original(lines, edges)

    def no_index(*args):
        raise AssertionError("observer/unmarked route must not create proof index")

    monkeypatch.setattr(owner, "_fold_cond_branch_to_fallthrough", old_two_argument_observer)
    monkeypatch.setattr(owner, "_first_cold_fallthrough_edge_ordinals", no_index, raising=False)
    assert _emit_tiny(timer) == expected
    assert len(seen) == 1


@pytest.mark.parametrize("timer_kind", ["unmarked", "custom"])
def test_legacy_unmarked_or_custom_timer_alone_does_not_index(monkeypatch, timer_kind):
    from pcc.backend.indexed_phase_timing import ModulePhaseTiming

    class CustomTimer(ModulePhaseTiming):
        pass

    timer = ModulePhaseTiming("legacy") if timer_kind == "unmarked" else CustomTimer("legacy")
    expected = _emit_tiny(timer)

    def no_index(*args):
        raise AssertionError("unmarked/custom route must not create proof index")

    monkeypatch.setattr(owner, "_first_cold_fallthrough_edge_ordinals", no_index, raising=False)
    assert _emit_tiny(timer) == expected


def test_actual_marked_worker_uses_private_proof_index(monkeypatch):
    import sys
    from pcc.backend.indexed_phase_timing import (
        ModulePhaseTiming, mark_worker_owned_phase_timing,
        mark_worker_owned_finalize_timing, worker_owned_finalize_timing_is_stable,
    )

    monkeypatch.setattr(sys, "stderr", sys.__stderr__)
    timer = ModulePhaseTiming("legacy")
    mark_worker_owned_phase_timing(timer)
    mark_worker_owned_finalize_timing(timer)
    assert worker_owned_finalize_timing_is_stable(timer)
    seen = []
    original = getattr(owner, "_first_cold_fallthrough_edge_ordinals", None)

    def observed(edges):
        seen.append(len(edges))
        return original(edges)

    monkeypatch.setattr(owner, "_first_cold_fallthrough_edge_ordinals", observed, raising=False)
    assert _emit_tiny(timer)
    assert len(seen) == 1
