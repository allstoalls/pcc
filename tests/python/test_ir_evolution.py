"""Check architecture capabilities, task selection and round acceptance."""

import subprocess

import pytest

from tests import ir_evolution as evolution


@pytest.mark.parametrize(
    "case", [case for case in evolution.CASES if case.adapter is not None],
    ids=lambda case: case.name,
)
def test_bound_cases_execute(case):
    case.check(case.adapter)


def test_missing_and_incorrect_implementations_cannot_report_success(monkeypatch, capsys):
    # Use an isolated inventory so implementing a pending case never requires
    # weakening this negative control.
    missing = evolution.Case("missing", evolution._text_dce)
    identity = evolution.Case("identity", evolution._text_dce, lambda text: text)
    monkeypatch.setattr(evolution, "CASES", (missing, identity))
    assert evolution.main(["missing"]) == 2
    assert capsys.readouterr().out.split()[:2] == ["PENDING", "missing"]
    assert evolution.main([]) == 1
    output = capsys.readouterr().out
    assert "FAIL identity" in output and "PASS" not in output


def test_indexed_uses_rejects_dropping_the_tail_requirement():
    from pcc.backend.self_backend_call_flags import CALL_FLAG_REQUIRED_TAIL

    def forget_requirement(module):
        graph = module.direct_indexed_module()
        if module.name == "tail_callback":
            kernel = evolution.get_indexed_function_kernel(graph.functions[0])
            call = kernel.instruction_call_id(0, kernel.instruction_count(0) - 1)
            kernel.call_scalars.set(call * 8 + 2, kernel.call_flags(call) & ~CALL_FLAG_REQUIRED_TAIL)
        return graph

    with pytest.raises(AssertionError, match="required jump"):
        evolution._indexed_uses(forget_requirement)


def test_unoptimized_indexed_records_fail_the_elimination_check():
    with pytest.raises(AssertionError, match="binop"):
        evolution._indexed_dce(evolution.ir.Module.direct_indexed_module)


@pytest.mark.parametrize("discard", [
    {"mul", "store", "fence"}, {"mul"}, {"add"}, {"store"}, {"fence"},
    {"load"}, {"load_atomic"}, {"store_atomic"},
])
def test_indexed_dce_rejects_removing_observable_instructions(discard):
    def overdelete(module):
        # This handles the original dead chain exactly. On the next input
        # it also removes the nominated live or observable instruction.
        deleted = {"mul"} if module.name == "uses" else discard
        for function in module.functions:
            for block in function.blocks:
                block._instrs[:] = [op for op in block._instrs if op.opname not in deleted]
        return module.direct_indexed_module()

    with pytest.raises(AssertionError, match="lost a live value or effect"):
        evolution._indexed_dce(overdelete)


def test_indexed_preservation_requires_removal_before_the_error_edge():
    def remove_inserted_prefix(module):
        left = module.functions[0].blocks[1]
        assert [op.opname for op in left._instrs[:4]] == ["mul", "sub", "add", "icmp"]
        del left._instrs[:2]
        return module.direct_indexed_module()

    with pytest.raises(AssertionError):
        evolution._indexed_preservation(evolution.ir.Module.direct_indexed_module, dead_prefix=True)
    evolution._indexed_preservation(remove_inserted_prefix, dead_prefix=True)


def test_indexed_preservation_checks_exceptional_uses_after_decoding(monkeypatch):
    from pcc.backend.self_backend_kernel import INLINE_ERROR_EDGE_WIDTH

    decode = evolution.decode_indexed_module_file

    def drop_location(path):
        decoded = decode(path)
        kernel = evolution.get_indexed_function_kernel(decoded.functions[0])
        edge = kernel.inline_error_edge_span(kernel.block_id("left")).first
        kernel.error_edge_scalars.set(edge * INLINE_ERROR_EDGE_WIDTH + 4, 0)
        return decoded

    monkeypatch.setattr(evolution, "decode_indexed_module_file", drop_location)
    with pytest.raises(AssertionError, match="lost error location"):
        evolution._indexed_preservation(evolution.ir.Module.direct_indexed_module)


def test_indexed_dce_rejects_rendering_before_elimination():
    def via_text(module):
        return evolution.verify_ir_text(str(module))

    with pytest.raises(AssertionError, match="rendered indexed IR"):
        evolution._indexed_dce(via_text)


def test_dual_lowering_detects_a_valid_but_different_decoded_program(monkeypatch):
    def wrong_result(path):
        return evolution.verify_ir_text(
            'target triple = "arm64-apple-darwin"\n'
            "define i32 @evaluate() {\nentry:\n  ret i32 0\n}\n"
        )

    monkeypatch.setattr(evolution, "decode_indexed_module_file", wrong_result)
    with pytest.raises(AssertionError, match="decoded"):
        evolution._dual_lowering(evolution.lower_fill)


@pytest.mark.parametrize("width", ["i8", "i64"])
def test_python_input_rejects_narrow_or_hardcoded_addition(width):
    def always_increment(source):
        if "pcc.i64" not in source:
            raise ValueError("requires fixed width")
        builder = evolution.Builder()
        value = builder.argument(width)
        one = builder.literal(width, 1)
        return builder.finish(builder.binary("add", value, one))

    with pytest.raises(AssertionError, match="i64" if width == "i8" else "addition"):
        evolution._python_frontend(always_increment)


def test_c_input_rejects_a_widened_product():
    def widened(source):
        if "volatile" in source:
            raise ValueError("volatile access")
        builder = evolution.Builder()
        x = builder.argument("i64")
        total = builder.binary("add", x, builder.literal("i64", 1))
        return builder.finish(builder.binary("mul", total, x))

    with pytest.raises(AssertionError):
        evolution._c_frontend(widened)


@pytest.mark.parametrize("check,stub", [
    (evolution._effects, lambda action, operation: True),
    (evolution._schedule, lambda program, passes: (program, ())),
    (evolution._interpret, lambda program, args, budget: 0),
])
def test_pending_contracts_reject_vacuous_answers(check, stub):
    with pytest.raises(AssertionError):
        check(stub)


def test_kernel_map_rejects_copying_the_input_without_evaluating_the_function():
    def copy_only(function, shape):
        b = evolution.Builder()
        return evolution.lower_map(b.finish(b.argument("i32")), shape)

    with pytest.raises(AssertionError):
        evolution._kernel_map(copy_only)


def test_architecture_order_uses_real_consumers_before_indexed_elimination():
    order = [case.name for case in evolution.CASES]
    gates = ["runtime-calls", "indexed-execution", "python-consumer", "kernel-map",
             "indexed-publication", "indexed-dce"]
    assert [name for name in order if name in gates] == gates
    with pytest.raises(AssertionError, match="ordinary frontend"):
        evolution._python_consumer(lambda host, module: module)
    with pytest.raises(AssertionError):
        evolution._indexed_execution(lambda graph, args, budget: 0)
    with pytest.raises(AssertionError, match="ordinary worker"):
        evolution._indexed_publication(lambda worker: None)


def test_deferred_optimization_stays_visible_without_displacing_a_real_consumer(monkeypatch, capsys):
    deferred = evolution.Case("later", evolution._effects, owner="a", defer_reason="needs evidence")
    live = evolution.Case("consumer", evolution._effects, owner="b")
    monkeypatch.setattr(evolution, "CASES", (deferred, live))
    assert evolution.main(["--next"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "DEFER later needs evidence", "READY consumer b", "NEXT consumer b",
    ]
    monkeypatch.setattr(evolution, "CASES", (deferred,))
    assert evolution.main(["--next"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "DEFER later needs evidence" and lines[-1].startswith("REVIEW-GOALS ")
    assert evolution.main(["later"]) == 2


def test_bound_case_cannot_skip_an_unimplemented_prerequisite(monkeypatch, capsys):
    missing = evolution.Case("pending", evolution._effects, owner="pcc/analysis")
    consumer = evolution.Case("early", lambda run: run(), lambda: True, requires=("pending",))
    monkeypatch.setattr(evolution, "CASES", (missing, consumer))
    assert evolution.main(["--next"]) == 1
    output = capsys.readouterr().out
    assert "FAIL early" in output and "REPAIR early" in output and "NEXT" not in output


def test_contract_inventory_is_unambiguous():
    names = [case.name for case in evolution.CASES]
    assert len(names) == len(set(names))
    for index, case in enumerate(evolution.CASES):
        assert set(case.requires).issubset(names[:index]), case.name
        assert case.adapter is not None or case.owner, case.name
    with pytest.raises(SystemExit) as error:
        evolution.main(["typo"])
    assert error.value.code == 2


def test_ready_work_requires_passing_dependencies(monkeypatch, capsys):
    baseline = evolution.Case("baseline", evolution._scalar_effects, evolution.permits)
    first = evolution.Case("first", evolution._effects, owner="a", requires=("baseline",))
    later = evolution.Case("later", evolution._indexed_dce, owner="b", requires=("first",))
    monkeypatch.setattr(evolution, "CASES", (baseline, first, later))
    assert evolution.main(["--next"]) == 0
    assert capsys.readouterr().out.splitlines() == ["PASS baseline", "READY first a", "NEXT first a"]
    broken = evolution.Case("baseline", evolution._text_dce, lambda text: text)
    monkeypatch.setattr(evolution, "CASES", (broken, first, later))
    assert evolution.main(["--next"]) == 1
    output = capsys.readouterr().out
    assert "READY" not in output and "NEXT" not in output
    assert "REPAIR baseline" in output


def test_next_selects_one_case_in_inventory_order(monkeypatch, capsys):
    first = evolution.Case("first", evolution._scalar_effects, owner="a")
    second = evolution.Case("second", evolution._effects, owner="b")
    monkeypatch.setattr(evolution, "CASES", (first, second))
    assert evolution.main(["--next"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "READY first a", "READY second b", "NEXT first a",
    ]
    bound = evolution.Case("first", evolution._scalar_effects, evolution.permits)
    monkeypatch.setattr(evolution, "CASES", (bound, second))
    assert evolution.main(["--next"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "NEXT second b"
    monkeypatch.setattr(evolution, "CASES", (bound,))
    assert evolution.main(["--next"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "HOST-COMPLETE"


def test_round_cannot_claim_unbound_work_or_a_broken_baseline(monkeypatch, capsys):
    pending = evolution.Case("first", evolution._effects, owner="pcc/analysis")
    bound = evolution.Case("baseline", evolution._scalar_effects, evolution.permits)
    monkeypatch.setattr(evolution, "CASES", (bound, pending))
    assert evolution.main(["--check-round", "HEAD", "first"]) == 1
    assert "PENDING first" in capsys.readouterr().out
    broken = evolution.Case("broken", evolution._text_dce, lambda text: text)
    monkeypatch.setattr(evolution, "CASES", (bound, broken))
    assert evolution.main(["--check-round", "HEAD", "baseline"]) == 1
    output = capsys.readouterr().out
    assert "FAIL broken" in output and "ROUND" not in output


def test_round_replays_the_original_witness_and_requires_owner_progress(tmp_path, monkeypatch, capsys):
    from tests import ir_round

    # A tiny standalone Git history keeps the test independent of the checkout,
    # including source archives and shallow clones.
    monkeypatch.setattr(ir_round, "ROOT", tmp_path)
    for package in ("tests", "pcc"):
        (tmp_path / package).mkdir()
        (tmp_path / package / "__init__.py").touch()
    (tmp_path / "tests/owned_ir_validation.py").touch()
    implementation = tmp_path / "pcc/increment.py"
    implementation.write_text("def run(x): return x\n")
    runner = tmp_path / "tests/ir_evolution.py"
    runner.write_text('''from types import SimpleNamespace
def check(run):
    assert run(41) == 42, "old witness"
def retain(run):
    assert run("erase", "arg") is False, "lost earlier contract"
CASES = [SimpleNamespace(name="baseline", check=retain),
         SimpleNamespace(name="increment", check=check)]
if __name__ == "__main__":
    print("PASS baseline")
    print("READY increment pcc/increment.py")
''')

    def git(*args):
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
             "-c", "commit.gpgSign=false", "-c", "core.hooksPath=disabled", *args],
            cwd=tmp_path, check=True, timeout=10,
        )

    git("init", "-q")
    git("add", "pcc", "tests")
    git("commit", "-qm", "Baseline")
    baseline = evolution.Case("baseline", evolution._scalar_effects, evolution.permits)
    # A weakened candidate check on its own would accept an identity adapter.
    weak = evolution.Case("increment", lambda run: run(41), lambda x: x)
    command = ["--check-round", "HEAD", "increment"]
    monkeypatch.setattr(evolution, "CASES", (baseline, weak))
    assert evolution.main(command) == 1
    assert "no implementation change" in capsys.readouterr().out
    implementation.write_text("def run(x): return x + 1\n")
    assert evolution.main(command) == 1
    assert "old witness" in capsys.readouterr().out
    fixed = evolution.Case("increment", weak.check, lambda x: x + 1)
    monkeypatch.setattr(evolution, "CASES", (fixed,))
    assert evolution.main(command) == 1
    assert "lost baseline binding" in capsys.readouterr().out
    weakened = evolution.Case("baseline", lambda run: None, lambda action, op: True)
    monkeypatch.setattr(evolution, "CASES", (weakened, fixed))
    assert evolution.main(command) == 1
    assert "lost earlier contract" in capsys.readouterr().out
    monkeypatch.setattr(evolution, "CASES", (baseline, fixed))
    assert evolution.main(command) == 0
    assert "ROUND increment READY -> PASS" in capsys.readouterr().out

    # A previously green case needs a reproducer against the previous
    # implementation. The new test must run in the archived import tree.
    runner.write_text(runner.read_text().replace("READY increment pcc/increment.py", "PASS increment"))
    git("add", "tests")
    git("commit", "-qm", "Previously green")
    assert evolution.main(command) == 1
    assert "already passed" in capsys.readouterr().out
    runner.write_text(runner.read_text().replace('    print("PASS increment")', '''
    from pcc.increment import run
    if run(41) != 42:
        print("FAIL increment AssertionError wrong result")
        raise SystemExit(1)
    print("PASS increment")
'''))
    assert evolution.main(command) == 0
    output = capsys.readouterr().out
    assert "REPRODUCED increment AssertionError wrong result" in output
    assert "ROUND increment FAIL -> PASS" in output
