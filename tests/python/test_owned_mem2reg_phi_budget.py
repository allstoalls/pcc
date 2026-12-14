"""mem2reg keeps a slot in memory when its phis cost far more than its accesses.

Stage1's largest module (pipeline_context.build_closed_world_context) has one
shared error exit with 2178 predecessors.  The frontend gives every owned local
an i1 ``<name>.owned`` flag that the exit reads once.  Promoting 240 such flags
put a 2178-operand phi per flag at the exit: 522k phi operands, 25.7 MB of the
module's 33.6 MB IR, and one edge copy per operand in machine code, to remove a
handful of loads and stores per flag.  A slot is now promoted only while its
phi operands stay within a fixed multiple of its loads and stores.
"""

from __future__ import annotations

from tests.owned_ir_validation import verify_ir_text

from pcc.ir.optimization import mem2reg as owned


def _funnel(calls: int) -> str:
    """``calls`` checked calls, each failing into one shared exit that reads
    a flag set midway, so the exit's predecessors disagree on its value."""
    lines = [
        "declare i1 @step(i64)",
        "declare void @release(i1)",
        "",
        "define i64 @funnel() {",
        "entry:",
        "  %flag = alloca i1, align 1",
        "  store i1 0, ptr %flag, align 1",
        "  br label %call.0",
    ]
    for index in range(calls):
        lines.append("call." + str(index) + ":")
        lines.append("  %failed." + str(index) + " = call i1 @step(i64 " + str(index) + ")")
        if index == calls // 2:
            lines.append("  store i1 1, ptr %flag, align 1")
        following = "call." + str(index + 1) if index + 1 < calls else "done"
        lines.append(
            "  br i1 %failed." + str(index) + ", label %err.exit, label %" + following
        )
    lines.extend([
        "done:",
        "  ret i64 0",
        "err.exit:",
        "  %owned = load i1, ptr %flag, align 1",
        "  call void @release(i1 %owned)",
        "  ret i64 1",
        "}",
        "",
    ])
    return "\n".join(lines)


def test_small_error_funnel_is_still_promoted():
    out, changed = owned.mem2reg_text(_funnel(8))
    assert changed
    verify_ir_text(out)
    assert " = alloca " not in out
    assert "%flag.phi = phi i1 " in out


def test_wide_error_funnel_keeps_the_flag_in_memory():
    text = _funnel(300)
    out, changed = owned.mem2reg_text(text)
    assert not changed
    assert out == text
    assert " = phi " not in out


def test_budget_is_operands_against_accesses():
    # Three accesses (entry store, one store, one load) allow 4 * 3 + 64 = 76
    # phi operands: 76 predecessors promote, 77 do not.
    assert owned._PHI_OPERANDS_PER_ACCESS == 4
    assert owned._PHI_OPERAND_SLACK == 64
    assert owned.mem2reg_text(_funnel(76))[1]
    assert not owned.mem2reg_text(_funnel(77))[1]


def test_decisions_record_the_actual_phi_budget_without_changing_ir(monkeypatch):
    def unexpected_decision(*args):
        raise AssertionError("disabled tracing allocated a decision")

    for count, outcome, category, reason in (
        (76, "promoted", "applied", "slot_promoted"),
        (77, "rejected", "cost", "phi_operand_budget_exceeded"),
    ):
        text = _funnel(count)
        with monkeypatch.context() as silent:
            silent.setattr(owned, "_decision", unexpected_decision)
            expected = owned.mem2reg_text(text)
        decisions = []
        assert owned.mem2reg_with_decisions(text, decisions) == expected
        assert decisions == [{
            "schema": "pcc.optimization_decision.v1",
            "event": "decision", "pass": "mem2reg", "phase": "cfg",
            "function": "funnel", "candidate": "flag",
            "decision": outcome, "category": category, "reason": reason,
            "accesses": 3, "estimated_phi_operands": count, "budget": 76,
        }]
