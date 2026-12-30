"""Check the exact compiler input retained during executable emission.

The checked rewrites in docs/design/pcc-ir-optimization.md must reach both
Python drivers. Output parity alone would also pass if search were disabled.
"""

from contextlib import nullcontext
from pathlib import Path

import pytest

from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
from tests.python.indexed_receipt_support import decoded_module
from tests.python.owned_regression_support import (
    assert_owned_program,
    explicit_owned_runtime,
    select_program_ir,
)

PROGRAM = """import pcc

def factor(x: pcc.i64, y: pcc.i64, z: pcc.i64) -> pcc.i64:
    return x * (y + z) - x * y

def masked(value):
    if value & 5:
        return 11
    return 3

def scale(value, *, by):
    return value * by

def packed(fn, value):
    return fn(value, **{"by": 3})

def unpack(fn, options):
    return fn(14, **options)

class Count(int):
    def __new__(cls, value):
        return super().__new__(cls, value + 1)

class Weight(float):
    def __new__(cls, value):
        return super().__new__(cls, value + 0.5)

def construct(value):
    count = Count(value)
    weight = Weight(value)
    return count + int(2 * weight)

class Row(list):
    pass

class Tags(set):
    pass

class Fixed(frozenset):
    pass

def containers(value):
    copied = Row([value]) + [value + 1]
    union = Tags([value]) | {value + 2}
    frozen = Fixed([value]) | {value + 3}
    return copied[1], sorted(union), sorted(frozen), type(frozen) is frozenset

print("CHECKED_CALLS", factor(-3, 9223372036854775807, 7))
print(masked(8), masked(4), masked(-3), masked(1 << 67), masked((1 << 67) + 1))
print(packed(scale, 14), unpack(scale, {"by": 4}))
print(construct(4))
print(containers(5))
"""


def _check_lowering(modules):
    selected = select_program_ir(modules, "CHECKED_CALLS")
    raw = modules[selected[0]]
    context = decoded_module(raw) if isinstance(raw, bytes) else nullcontext(parse_self_backend_module(raw))
    with context as module:
        functions = {fn.name: fn for fn in module.functions}

        def instructions(name, kind):
            kernel = get_indexed_function_kernel(functions["user_program_" + name])
            return [op.data for i in range(len(kernel.block_names))
                    for op in kernel.diagnostic_block(i).instructions if op.kind == kind]

        def callees(name):
            return [op[2] for op in instructions(name, "call")]

        assert [(op[0], op[3], op[4]) for op in instructions("factor", "binop")] == [("mul", "x", "z")]
        assert any(op[0] == "and" and op[4] == "10" for op in instructions("masked", "binop"))
        assert {"py_obj_and", "py_obj_truthy"} <= set(callees("masked"))
        packed = callees("packed")
        assert packed.count("py_obj_call_keywords_borrowed_roots") == 1
        assert "py_call_merge_kwargs_for_call" not in packed
        assert "py_call_merge_kwargs_for_call" in callees("unpack")
        binary = callees("containers")
        assert binary.count("py_obj_add_list_rhs") == 1
        assert binary.count("py_obj_or_set_rhs") == 2
        # Both outer calls and both inner allocations consume the checked
        # roots. Class lookup must still precede each allocator invocation.
        for name in ("construct", "Count___new__", "Weight___new__"):
            calls = callees(name)
            vector = "py_obj_call_vector_borrowed_roots"
            assert calls.count(vector) == (2 if name == "construct" else 1)
            assert "py_tuple_from_owned_roots" not in calls
            assert "py_obj_call_slots" not in calls
            if name != "construct":
                assert calls.index("py_super_new_lookup_slots") < calls.index(vector)
    return selected


@pytest.mark.integration
def test_checked_rewrites_reach_the_executable(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd, monkeypatch,
):
    # The CPython reference reads pcc.i64 from the checkout under test.
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[2]))
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        PROGRAM, "CHECKED_CALLS -21\n3 11 11 3 11\n42 56\n14\n(6, [5, 7], [5, 8], True)\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd,
        emitted_ir_check=_check_lowering, retain_dump_evidence=True,
    )
