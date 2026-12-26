"""Check the operand theorem against both actual indexed producers and their reader."""

from pathlib import Path

import pytest

from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_verify import verify_parsed_module
from pcc.ir import ir
from pcc.proof import indexed_operands as model
from pcc.proof.session import CheckError, Session
from tests.ir_evolution import _capture, _round_trip
from tests.proof.support import confirm_natively


PROOF = Path(model.__file__)


def test_uses_round_trip_and_spills_do_not_overlap():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))


@pytest.mark.parametrize("good,bad", [
    ("-nonneg(start) - nonneg(2)", "-nonneg(start) - nonneg(1)"),
    ("[pos(row.second), value]", "[value, pos(row.second)]"),
    ("row.arena + [value]", "row.arena"),
    ("Row(row.count + 1,", "Row(row.count + 2,"),
])
def test_wrong_publication_has_no_certificate(good, bad):
    source = PROOF.read_text()
    assert source.count(good) == 1
    with pytest.raises(CheckError) as failure:
        Session()._check_source(str(PROOF), "pcc.proof.indexed_operands", source.replace(good, bad))
    assert failure.value.line >= source[:source.index("def invert")].count("\n")
    assert "type" in failure.value.message.lower() or "linear" in failure.value.message.lower()


def _calls(direct, uses):
    with _capture(direct):
        module = ir.Module("operand_facts")
        module.triple = "arm64-apple-darwin"
        i32 = ir.IntType(32)
        fn = ir.Function(module, ir.FunctionType(i32, [i32] * 3), name="f")
        for arg, name in zip(fn.args, ("a", "b", "c")):
            arg.name = name
        builder = ir.IRBuilder(fn.append_basic_block("entry"))
        for index, operands in enumerate(uses):
            callee = ir.Function(module, ir.FunctionType(i32, [i32] * len(operands)), name=f"g{index}")
            builder.call(callee, [fn.args[v] for v in operands], name=f"call{index}")
        builder.ret(fn.args[0])
        if not direct:
            return parse_self_backend_module(str(module))
        graph = module.direct_indexed_module()
        assert module._direct_indexed_fallback_records == 0
        return graph


@pytest.mark.parametrize("direct", [True, False], ids=["direct", "text"])
def test_real_instruction_arenas_agree_with_the_checked_layout(direct):
    uses = [[], [0], [2, 2], [2, 0, 2], [0, 2, 1, 1, 0], [1, 0], [1, 2, 1] * 9, []]
    original = _calls(direct, uses)
    for graph in (original, _round_trip(original)):
        verify_parsed_module(graph)
        kernel = get_indexed_function_kernel(next(fn for fn in graph.functions if fn.name == "f"))
        assert kernel.instruction_count(0) == len(uses)
        spill = kernel.instruction_overflow_use_ids
        actual = [spill.get_unchecked(i) for i in range(len(spill))]
        before = []
        for index, operands in enumerate(uses):
            ids = [kernel.value_id(("a", "b", "c")[v]) for v in operands]
            row = model.publish(ids, before)
            fact = kernel.instruction_fact(0, index)
            assert (fact.second, fact.third, fact.fourth) == (row.count, row.first, row.second)
            assert actual[:len(row.arena)] == row.arena
            assert model.read(row, actual[len(row.arena):]) == ids
            assert [kernel.instruction_use_id(0, index, k) for k in range(row.count)] == ids
            for bad in (-1, row.count):
                with pytest.raises(IndexError):
                    kernel.instruction_use_id(0, index, bad)
            before = row.arena
        assert actual == before
