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


def paired_funnels():
    """Separate decisions, and check all exits of both functions in the same main."""
    definitions, main = funnel().split("define i32 @main")
    second = definitions[definitions.index("define "):].replace("@funnel", "@other")
    main = main.replace(
        "  br i1 %match,",
        "  %other = call i32 @other(i32 %i)\n"
        "  %second = icmp eq i32 %other, %expected\n"
        "  %both = and i1 %match, %second\n"
        "  br i1 %both,",
    )
    return definitions + second + "define i32 @main" + main


def test_feedback_is_per_function_and_cannot_relax_legality(monkeypatch):
    text = paired_funnels()
    default = mem2reg.mem2reg_text(text)
    # The real pass and emitter run on the host. Execution is covered separately.
    monkeypatch.setattr(plan, "_identity", lambda source: {"input": plan._sha(source.encode())})
    monkeypatch.setattr(plan, "_execute", lambda image: {"returncode": 0})
    result, ir, image = plan.refine(text, rounds=4)
    rows = result["trials"]
    selected = [rows[r["selected"]] for r in result["history"]]
    assert rows[0]["cost"] > selected[0]["cost"] > selected[1]["cost"]
    assert len(selected[0]["policy"]) == 1
    assert list(selected[1]["policy"].values()) == [0, 0]
    assert result["stop"] == "exhausted"
    assert plan._sha(image) == rows[0]["evidence"]["original"]["image_sha256"]
    assert ir == text
    assert mem2reg._PHI_OPERAND_SLACK == 64 and mem2reg.mem2reg_text(text) == default
    assert plan.refine(text, rounds=4, replay=result) == (result, ir, image)
    damaged = copy.deepcopy(result)
    damaged["history"][1]["parent"] = 0
    with pytest.raises(ValueError, match="evidence"):
        plan.refine(text, rounds=4, replay=damaged)
    with pytest.raises(ValueError, match="identity"):
        plan.refine(funnel(), rounds=4, replay=result)

    escaped = text.replace("  br label %step0", "  call void @escape(ptr %flag)\n  br label %step0", 1)
    _, decisions = plan.transform(escaped, 64)
    changes = list(plan._proposals({}, {"decisions": decisions}))
    assert changes == [{decisions[1]["function"]: 0}]
    assert plan._transform_functions(escaped, changes[0])[0] == escaped
    _, denied = plan.transform(funnel(77), 64)
    assert list(plan._proposals({}, {"decisions": denied})) == [{denied[0]["function"]: 128}]


def test_feedback_aborts_on_later_behavior_mismatch(monkeypatch, tmp_path):
    original = paired_funnels()
    source = tmp_path / "paired.ll"
    source.write_text(original)
    output = tmp_path / "result"
    monkeypatch.setattr(plan, "_identity", lambda _: {})
    monkeypatch.setattr(plan, "_emit", lambda ir: (len(ir), ir.encode()))
    calls = []

    def execute(image):
        calls.append(image)
        return {"returncode": int(len(calls) > 2 and image == original.encode())}

    monkeypatch.setattr(plan, "_execute", execute)
    with pytest.raises(SystemExit) as failed:
        plan.main([str(source), "--rounds", "4", "--output", str(output)])
    assert failed.value.code == 2 and not output.exists()
    assert len(calls) == 5


PASS_INPUT = """target triple = "arm64-apple-darwin"
define i32 @main() {
entry:
  %sum = add i32 19, 23
  %ok = icmp eq i32 %sum, 42
  br i1 %ok, label %good, label %bad
good:
  ret i32 0
bad:
  ret i32 7
}
"""


def test_pass_search_uses_owned_pipeline_and_replays_without_timings(monkeypatch):
    monkeypatch.setattr(plan, "_identity", lambda source: {"input": plan._sha(source.encode())})
    monkeypatch.setattr(plan, "_execute", lambda image: {"returncode": 0})
    result, ir, image = plan.refine(PASS_INPUT, rounds=3, pipeline=True)
    baseline = result["trials"][0]
    selected = result["trials"][result["selected"]]
    assert baseline["policy"] == ["mem2reg", "sroa"]
    assert selected["policy"][:2] == baseline["policy"]
    assert selected["cost"] < baseline["cost"]
    assert plan._pipeline(PASS_INPUT, selected["policy"])[0] == ir
    assert "seconds" not in str(selected["evidence"]["decisions"])
    assert plan.refine(PASS_INPUT, rounds=3, pipeline=True, replay=result) == (result, ir, image)
    with pytest.raises(ValueError, match="identity"):
        plan.refine(PASS_INPUT, rounds=3, replay=result)


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_native_feedback_replays_the_selected_binary(tmp_path):
    source = tmp_path / "paired.ll"
    source.write_text(paired_funnels())
    first, second = tmp_path / "first", tmp_path / "second"
    command = [str(source), "--rounds", "4"]
    plan.main([*command, "--output", str(first)])
    plan.main([*command, "--replay", str(first / "plan.json"), "--output", str(second)])
    assert (second / "program.ll").read_bytes() == source.read_bytes()
    for name in ("plan.json", "program.ll", "program"):
        assert (first / name).read_bytes() == (second / name).read_bytes()


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_native_pass_feedback(tmp_path):
    source = tmp_path / "passes.ll"
    source.write_text(PASS_INPUT)
    output = tmp_path / "checked"
    plan.main([str(source), "--pass-rounds", "3", "--output", str(output)])
    assert (output / "program.ll").read_text() != PASS_INPUT
    assert plan._execute((output / "program").read_bytes())["returncode"] == 0
