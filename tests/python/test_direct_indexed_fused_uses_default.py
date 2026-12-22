"""Direct capture publishes operand uses while it appends records.

The builder no longer has a switch for this: an ordinary capture, with no
Python IR passes and no environment setting, must hand the kernel complete
use records, so the kernel never rescans the finished function. The facts it
publishes must equal the ones the kernel derives from the same program's text.
"""

import pytest

from pcc.backend import BackendUnavailable, self_backend_kernel
from pcc.backend.self_backend_indexed_codec import (
    decode_indexed_module_file,
    encode_indexed_module_file,
)
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_verify import verify_parsed_module
from pcc.backend.target_objects import emit_indexed_assembly
from pcc.frontends.python.codegen.class_gen import _classgen_emit_discarded_call
from pcc.ir import ir


def _module(monkeypatch, *, direct):
    flag = "1" if direct else "0"
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", flag)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", flag)
    monkeypatch.delenv("PCC_DIRECT_INDEXED_KERNEL_VALIDATE", raising=False)
    monkeypatch.delenv("PCC_TEXT_INDEXED_KERNEL_EMIT", raising=False)
    module = ir.Module(name="fused_uses")
    module.triple = "aarch64-apple-darwin"
    i64 = ir.IntType(64)
    callee = ir.Function(module, ir.FunctionType(i64, [i64]), name="callee")
    fn = ir.Function(module, ir.FunctionType(i64, [i64, i64]), name="join")
    x, y = fn.args
    x.name, y.name = "x", "y"
    entry = fn.append_basic_block("entry")
    left = fn.append_basic_block("left")
    right = fn.append_basic_block("right")
    done = fn.append_basic_block("done")
    b = ir.IRBuilder(entry)
    total = b.add(x, y, name="total")  # used in two later blocks
    flag_value = b.icmp_signed("<", x, y, name="flag")
    b.cbranch(flag_value, left, right)
    b.position_at_end(left)
    called = b.call(callee, [total], name="called")
    local = b.mul(called, called, name="local")  # two uses, one block
    b.branch(done)
    b.position_at_end(right)
    twice = b.add(total, total, name="twice")
    b.branch(done)
    b.position_at_end(done)
    joined = b.phi(i64, name="joined")
    joined.add_incoming(local, left)
    joined.add_incoming(twice, right)
    b.ret(b.sub(joined, y, name="result"))
    return module


def _use_facts(function):
    kernel = get_indexed_function_kernel(function)
    name = kernel.value_name
    rows = []
    for block in range(len(kernel.block_names)):
        for index in range(kernel.instruction_count(block)):
            uses = [name(kernel.instruction_use_id(block, index, use))
                    for use in range(kernel.instruction_use_count(block, index))]
            value = kernel.defined_value_id(block, index)
            defined = name(value) if value >= 0 else None
            last = kernel.last_use(block, value) if value >= 0 else None
            rows.append((kernel.block_names[block], index, defined, uses, last))
        rows.append((kernel.block_names[block], "terminator",
                     [name(kernel.terminator_use_id(block, use))
                      for use in range(kernel.terminator_use_count(block))]))
    used = sorted(name(value) for value in range(len(kernel.value_names))
                  if kernel.value_is_used(value))
    return rows, used


@pytest.mark.parametrize("retired_switch", [None, "0"])
def test_capture_publishes_use_records_without_a_kernel_rescan(monkeypatch, retired_switch):
    text = str(_module(monkeypatch, direct=False))
    expected = _use_facts(next(f for f in parse_self_backend_module(text).functions
                               if f.name == "join"))

    if retired_switch is None:
        monkeypatch.delenv("PCC_DIRECT_INDEXED_KERNEL_FUSE_USES", raising=False)
    else:
        # The retired setting is not read: "0" cannot restore the rescan.
        monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_FUSE_USES", retired_switch)
    rescans = []
    original = self_backend_kernel.IndexedFunctionKernel._index_seed_function_uses

    def record_rescan(kernel, func):
        rescans.append(func.name)
        return original(kernel, func)

    monkeypatch.setattr(self_backend_kernel.IndexedFunctionKernel,
                        "_index_seed_function_uses", record_rescan)
    module = _module(monkeypatch, direct=True)
    assert not module._direct_indexed_passes
    join = next(f for f in module.direct_indexed_module().functions if f.name == "join")

    assert module._direct_indexed_fallback_records == 0
    assert rescans == []
    rows, used = _use_facts(join)
    assert (rows, used) == expected
    assert {"total", "called", "local", "twice", "joined"} <= {
        value.lstrip("%").split(".")[0] for value in used
    }


def _raw_call(monkeypatch, *, direct, width, indirect=False):
    flag = "1" if direct else "0"
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", flag)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", flag)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK", "1")
    module = ir.Module(name="raw_call")
    module.triple = "aarch64-apple-darwin"
    i64 = ir.IntType(64)
    signature = ir.FunctionType(ir.VoidType(), [ir.IntType(1), i64, i64, i64])
    args = [ir.PointerType(ir.IntType(8)), ir.IntType(width), i64]
    fn = ir.Function(module, ir.FunctionType(ir.VoidType(), args), name="probe")
    fun, x, y = fn.args
    fun.name, x.name, y.name = "fun", "x", "y"
    callee = str(fun) if indirect else ir.Function(module, signature, name="consume")
    builder = ir.IRBuilder(fn.append_basic_block("entry"))
    _classgen_emit_discarded_call(
        builder, callee, [ir.Constant(ir.IntType(1), 1), x, y, x],
        ["i1", "i64", "i64", "i64"], ["true", str(x), str(y), str(x)], True,
    )
    builder.ret_void()
    if not direct:
        return parse_self_backend_module(str(module))
    graph = module.direct_indexed_module()
    assert module._direct_indexed_fallback_records == 0
    return graph


def _raw_call_graphs(monkeypatch, tmp_path, **options):
    text = _raw_call(monkeypatch, direct=False, **options)
    direct = _raw_call(monkeypatch, direct=True, **options)
    path = str(tmp_path / "call.pidx")
    encode_indexed_module_file(path, direct)
    return text, direct, decode_indexed_module_file(path)


def test_raw_call_preserves_local_argument_type_checks(monkeypatch, tmp_path):
    for graph in _raw_call_graphs(monkeypatch, tmp_path, width=32):
        with pytest.raises(BackendUnavailable, match=r"operand-type.*expects i64 for 'x', got i32"):
            verify_parsed_module(graph)


@pytest.mark.parametrize("indirect", [True, False])
def test_raw_call_use_order_and_argument_ids_match_text(monkeypatch, tmp_path, indirect):
    assemblies = []
    for graph in _raw_call_graphs(monkeypatch, tmp_path, width=64, indirect=indirect):
        verify_parsed_module(graph)
        function = next(f for f in graph.functions if f.name == "probe")
        kernel = get_indexed_function_kernel(function)
        count = kernel.instruction_use_count(0, 0)
        uses = [kernel.instruction_use_id(0, 0, i) for i in range(count)]
        expected = (["fun"] if indirect else []) + ["x", "y", "x"]
        assert [kernel.value_name(i) for i in uses] == expected
        start = kernel.call_header(kernel.instruction_call_id(0, 0)).fourth
        assert kernel.call_arg(start).second == -1
        assert kernel.call_arg_value(start) == "1"
        for index, value in enumerate(uses[-3:], start + 1):
            arg = kernel.call_arg(index)
            assert (arg.second, arg.third) == (value, -1)
        assemblies.append(emit_indexed_assembly(graph, optimize=False))
    assert assemblies[0] == assemblies[1] == assemblies[2]


def _interleaved_edges(monkeypatch, *, direct):
    """Two PHIs of one block and two switches fill their edges in turns."""
    flag = "1" if direct else "0"
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", flag)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", flag)
    module = ir.Module(name="interleaved")
    module.triple = "aarch64-apple-darwin"
    i64 = ir.IntType(64)
    fn = ir.Function(module, ir.FunctionType(i64, [i64, i64]), name="join")
    x, y = fn.args
    x.name, y.name = "x", "y"
    entry, left, right, done = (
        fn.append_basic_block(name) for name in ("entry", "left", "right", "done")
    )
    b = ir.IRBuilder(entry)
    first_switch = b.switch(x, left)
    b.position_at_end(left)
    second_switch = b.switch(y, done)
    first_switch.add_case(1, right)
    second_switch.add_case(3, right)
    first_switch.add_case(2, done)
    b.position_at_end(right)
    b.branch(done)
    b.position_at_end(done)
    first, second = b.phi(i64, name="first"), b.phi(i64, name="second")
    for index, block in enumerate((entry, left, right)):
        first.add_incoming(ir.Constant(i64, 10 + index), block)
        second.add_incoming(ir.Constant(i64, 20 + index), block)
    b.ret(b.sub(first, second, name="result"))
    return module


def test_edges_published_in_turns_stay_with_their_owner(monkeypatch):
    expected = emit_indexed_assembly(
        parse_self_backend_module(str(_interleaved_edges(monkeypatch, direct=False))),
        optimize=False,
    )
    module = _interleaved_edges(monkeypatch, direct=True).direct_indexed_module()
    verify_parsed_module(module)
    kernel = get_indexed_function_kernel(module.functions[0])
    phis = [kernel.diagnostic_phi(3, index) for index in range(2)]
    assert [[edge.value for edge in phi.incoming] for phi in phis] == [
        ["10", "11", "12"], ["20", "21", "22"],
    ]
    assert emit_indexed_assembly(module, optimize=False) == expected
