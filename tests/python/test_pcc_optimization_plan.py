"""Exercise controlled cost changes, unchanged legality and checked native replay."""
import copy

import pytest

from pcc.ir.optimization import mem2reg
from scripts import pcc_optimization_plan as plan


def funnel(count=76):
    lines = [
        'target triple = "arm64-apple-darwin"',
        "define i32 @funnel(i32 %failure) {", "entry:",
        "  %flag = alloca i32, align 4", "  store i32 0, ptr %flag, align 4",
        "  br label %step0",
    ]
    for i in range(count):
        lines.append(f"step{i}:")
        if i == count // 2:
            lines.append("  store i32 1, ptr %flag, align 4")
        lines.append(f"  %failed{i} = icmp eq i32 %failure, {i}")
        target = "done" if i + 1 == count else f"step{i+1}"
        lines.append(f"  br i1 %failed{i}, label %exit, label %{target}")
    lines += [
        "exit:", "  %v = load i32, ptr %flag, align 4", "  ret i32 %v",
        "done:", "  ret i32 2", "}", "define i32 @main() {", "entry:",
        "  br label %loop", "loop:", "  %i = phi i32 [ 0, %entry ], [ %next, %ok ]",
        "  %result = call i32 @funnel(i32 %i)",
        f"  %early = icmp slt i32 %i, {count//2}",
        "  %value = select i1 %early, i32 0, i32 1",
        f"  %last = icmp eq i32 %i, {count}",
        "  %expected = select i1 %last, i32 2, i32 %value",
        "  %match = icmp eq i32 %result, %expected",
        "  br i1 %match, label %ok, label %bad",
        "ok:", "  %next = add i32 %i, 1", "  br i1 %last, label %end, label %loop",
        "bad:", "  ret i32 1", "end:", "  ret i32 0", "}", "",
    ]
    return "\n".join(lines)


@pytest.mark.parametrize("count,slack,expected", [
    (76, 64, "promoted"), (77, 64, "rejected"), (77, 128, "promoted"), (76, 0, "rejected"),
])
def test_control_preserves_default(count, slack, expected):
    original = funnel(count)
    transformed, records = plan.transform(original, slack)
    assert records[0]["decision"] == expected
    if expected == "rejected":
        assert transformed == original
    assert mem2reg._PHI_OPERAND_SLACK == 64
    assert mem2reg.mem2reg_text(original)[1] == (count == 76)


def test_no_slack_can_promote_escaped_memory():
    text = funnel().replace("  br label %step0", "  call void @escape(ptr %flag)\n  br label %step0")
    for slack in plan.BUDGETS:
        ir, records = plan.transform(text, slack)
        assert ir == text
        assert records[0]["decision"] == "rejected"
        assert records[0]["category"] != "cost"


@pytest.mark.parametrize("invalid", [True, None, -1, 129, "0"])
def test_unsupported_control_rejected(invalid):
    with pytest.raises(ValueError, match="slack"):
        plan.transform(funnel(), invalid)


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_native_search_and_replay():
    original = funnel()
    result, ir, image = plan.optimize(original)
    assert result["selected_slack"] == 0
    assert result["saved_text_bytes"] > 0
    assert plan.optimize(original, replay=result) == (result, ir, image)
    damaged = copy.deepcopy(result)
    damaged["candidates"][1]["decisions"][0]["decision"] = "promoted"
    with pytest.raises(ValueError, match="replay evidence"):
        plan.optimize(original, replay=damaged)
    with pytest.raises(ValueError, match="identity"):
        plan.optimize(funnel(77), replay=result)


def test_mismatched_behavior_stops_selection(monkeypatch):
    monkeypatch.setattr(plan, "_identity", lambda text: {})
    monkeypatch.setattr(plan, "_emit", lambda text: (1, b"image"))
    responses = iter([{"exit": 0}, {"exit": 0}, {"exit": 1}])
    monkeypatch.setattr(plan, "_execute", lambda image: next(responses))
    with pytest.raises(ValueError, match="candidate behavior"):
        plan.optimize(funnel())


def test_replay_refuses_different_compiler_before_running(monkeypatch):
    monkeypatch.setattr(plan, "_identity", lambda text: {"compiler": "current"})
    monkeypatch.setattr(plan, "_execute", lambda image: pytest.fail("executed stale plan"))
    with pytest.raises(ValueError, match="identity"):
        plan.optimize(funnel(), replay={"identity": {"compiler": "stale"}})


def test_no_winner_keeps_default(monkeypatch):
    monkeypatch.setattr(plan, "_identity", lambda text: {})
    monkeypatch.setattr(plan, "_emit", lambda text: (8, b"image"))
    monkeypatch.setattr(plan, "_execute", lambda image: {"exit": 0})
    report, ir, _ = plan.optimize(funnel(), slack=0)
    assert report["saved_text_bytes"] == 0
    assert report["selected_slack"] == 64
    assert ir == mem2reg.mem2reg_text(funnel())[0]
