"""Direct capture publishes operand uses while it appends records.

The builder no longer has a switch for this: an ordinary capture, with no
Python IR passes and no environment setting, must hand the kernel complete
use records, so the kernel never rescans the finished function. The facts it
publishes must equal the ones the kernel derives from the same program's text.
"""

import pytest

from pcc.backend import self_backend_kernel
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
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
