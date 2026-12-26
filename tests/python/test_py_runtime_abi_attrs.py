from __future__ import annotations

import pytest

from pcc.analysis.ownership.effects import function_effects
from pcc.analysis.ownership.runtime_calls import runtime_call
from pcc.frontends.python.codegen.runtime_abi import RUNTIME_SIGNATURES, declare_runtime
from pcc.frontends.python.codegen.runtime_call_effects import (
    ENTRY_POLL_RUNTIME_FUNCTIONS, NO_SAFEPOINT_RUNTIME_FUNCTIONS,
)
from pcc.ir.compat import ir_py as ir
from tests.owned_ir_validation import verify_ir_text


def test_runtime_declarations_emit_optimization_attrs():
    module = ir.Module(name="runtime_attrs_probe")

    runtime = declare_runtime(module)

    assert "py_bool_from_bit" in runtime
    text = str(module)
    assert (
        "declare external ptr @py_bool_from_bit(i32) "
        "nounwind readonly willreturn"
    ) in text
    assert (
        "declare external i64 @py_tuple_len(ptr) "
        "nounwind readonly willreturn"
    ) in text
    assert "declare external i64 @py_list_len(ptr)\n" in text
    verify_ir_text(text)
    emitted = function_effects(text)
    for name in RUNTIME_SIGNATURES:
        facts = runtime_call(name)
        assert emitted[name] == facts.attributes, name
        assert facts.no_safepoint == (name in NO_SAFEPOINT_RUNTIME_FUNCTIONS), name
        assert facts.entry_poll == (name in ENTRY_POLL_RUNTIME_FUNCTIONS), name
        assert not (facts.no_safepoint and facts.entry_poll), name
        if facts.entry_poll or facts.ownership in ("retain", "release", "unknown"):
            assert not facts.attributes, name


def test_ownership_and_exception_queries_are_independent_of_poll_elision():
    assert runtime_call("py_incref").ownership == "retain"
    assert runtime_call("py_decref").ownership == "release"
    assert runtime_call("py_current_exception").ownership == "borrow"
    assert not runtime_call("py_current_exception").no_safepoint
    assert runtime_call("py_tuple_len").no_safepoint
    assert runtime_call("pcc_gc_load_borrowed_ptr").entry_poll
    unknown = runtime_call("other_readonly_length")
    assert unknown.ownership == "unknown"
    assert not unknown.no_safepoint and not unknown.attributes


@pytest.mark.parametrize("name", ["py_gc_get_count", "py_set_len", "py_list_len", "py_str_byte_len"])
def test_effectful_runtime_queries_remain_in_the_actual_pipeline(name):
    from pcc.frontends.python.compiled_owned_passes import run_owned_passes

    module = ir.Module("effects_probe")
    runtime = declare_runtime(module)
    pointer = ir.IntType(8).as_pointer()
    i32 = ir.IntType(32)
    func = ir.Function(module, ir.FunctionType(i32, [pointer]), name="caller")
    b = ir.IRBuilder(func.append_basic_block("entry"))
    arg = ir.Constant(i32, 0) if name == "py_gc_get_count" else func.args[0]
    b.call(runtime[name], [arg], name="query")
    b.call(runtime["py_tuple_len"], [func.args[0]], name="unused")
    b.ret(ir.Constant(i32, 0))
    source = str(module)
    verify_ir_text(source)
    result = run_owned_passes(source, ["instcombine", "dce"])
    verify_ir_text(result)
    assert result.count(f"@{name}(") == 2, "keep declaration and call"
    assert result.count("@py_tuple_len(") == 1, "remove only the unused bounded read"


def test_dce_removes_unused_readonly_runtime_call():
    from pcc.frontends.python.ir_pass_pipeline import run_python_ir_pass_pipeline

    # This separate module explicitly supplies all three proofs. A symbol
    # name alone cannot add or remove those promises.
    ir_text = """
declare i64 @py_list_len(ptr) nounwind readonly willreturn

define i32 @main(ptr %p) {
entry:
  %n = call i64 @py_list_len(ptr %p)
  ret i32 0
}
"""

    out = run_python_ir_pass_pipeline(
        ir_text, pass_names=("dce",), module_name="probe",
    )

    assert "call i64 @py_list_len" not in out
    verify_ir_text(out)
