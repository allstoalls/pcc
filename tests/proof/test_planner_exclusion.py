"""Check the exclusion theorem and the two indexed predicates it protects."""

from pathlib import Path

import pytest

from pcc.backend import BackendUnavailable, self_backend_target_passes as target
from pcc.backend.self_backend_aarch64_darwin_tail_calls import require_planned_tail_calls
from pcc.backend.self_backend_call_flags import CALL_FLAG_REQUIRED_TAIL
from pcc.backend.self_backend_ir import PARSED_INSTRUCTION_KIND_CALL
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_verify import verify_parsed_module
from pcc.ir import ir
from pcc.proof import planner_exclusion as proof
from pcc.proof.session import CheckError, Session
from tests.ir_evolution import _capture, _finish_indexed, _round_trip
from tests.proof.support import confirm_natively


def test_only_a_complete_probe_has_a_certificate():
    path = Path(proof.__file__)
    Session().check_file(str(path))
    confirm_natively(str(path))
    source = path.read_text()
    step = "bor(matches(row), present(rest, matches))"
    assert source.count(step) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source(str(path), proof.__name__, source.replace(step, "matches(row)"))
    assert error.value.line > source[:source.index("def excluded")].count("\n")


def _module(direct, name, count):
    with _capture(direct):
        module = ir.Module("plan")
        module.triple = "arm64-apple-darwin"
        i64 = ir.IntType(64)
        signature = ir.FunctionType(i64, [i64])
        callee = ir.Function(module, signature, name)
        fn = ir.Function(module, signature, "f")
        builder = ir.IRBuilder(fn.append_basic_block("entry"))
        value, = fn.args
        for i in range(count):
            value = builder.call(callee, [builder.add(value, ir.Constant(i64, i))])
        builder.ret(builder.add(value, ir.Constant(i64, 1)))
        if direct:
            return _finish_indexed(ir.Module.direct_indexed_module, module)
        return parse_self_backend_module(str(module))


@pytest.mark.parametrize("direct", [False, True])
@pytest.mark.parametrize("count", [1, 4, 16])
def test_probe_excludes_work_and_preserves_interior_rejection(monkeypatch, direct, count):
    original = _module(direct, "callee", count)
    for graph in (original, _round_trip(original)):
        verify_parsed_module(graph)
        fn, = graph.functions
        kernel = get_indexed_function_kernel(fn)
        flags = [kernel.call_header(i).third for i in range(count)]
        assert len(kernel.call_scalars) == count * 8
        assert not proof.present(flags, lambda f: bool(f & CALL_FLAG_REQUIRED_TAIL))
        assert not proof.present(kernel.call_texts, lambda text: text == "mul")
        fn.aarch64_madd_fusions = [object()]
        with monkeypatch.context() as patch:
            def unexpected(*args):
                pytest.fail("negative table probe still walked instructions or uses")

            patch.setattr(type(kernel), "instruction_kind_id", unexpected)
            patch.setattr(target, "_aarch64_collect_indexed_value_use_counts", unexpected)
            require_planned_tail_calls(fn)
            target.plan_aarch64_madd_fusions(fn)
        assert fn.aarch64_madd_fusions == []
        # The final call is followed by an add. Re-read flags on every
        # invocation, including after a previously negative decision.
        last = kernel.instruction_count(0) - 2
        assert kernel.instruction_kind_id(0, last) == PARSED_INSTRUCTION_KIND_CALL
        call = kernel.instruction_call_id(0, last)
        assert call == count - 1
        flags[call] |= CALL_FLAG_REQUIRED_TAIL
        kernel.call_scalars.set(call * 8 + 2, flags[call])
        assert proof.present(flags, lambda f: bool(f & CALL_FLAG_REQUIRED_TAIL))
        with pytest.raises(BackendUnavailable, match="required tail call in 'f'/'entry'"):
            require_planned_tail_calls(fn)


def test_unreferenced_call_and_callee_named_mul_are_not_matches():
    graph = _module(True, "mul", 1)
    verify_parsed_module(graph)
    fn, = graph.functions
    kernel = get_indexed_function_kernel(fn)
    assert "mul" in kernel.call_texts
    target.plan_aarch64_madd_fusions(fn)
    assert not fn.aarch64_madd_fusions
    kernel.call_scalars.append4(0, 0, CALL_FLAG_REQUIRED_TAIL, 0)
    kernel.call_scalars.append4(0, 0, -1, 0)
    assert kernel.any_call_has_flag(CALL_FLAG_REQUIRED_TAIL)
    require_planned_tail_calls(fn)
