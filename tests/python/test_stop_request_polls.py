"""Thread polls read the stop request only.

Host IR contracts exercise both production emitters and the exact inliner
recognizer. They do not execute a collector or qualify native self-hosting.
"""
from __future__ import annotations

import re

import pytest

from pcc.frontends.python.codegen.core_helpers import CoreHelperMixin
from pcc.frontends.python.codegen.user_function_lowering import (
    _emit_thread_safepoint_poll_llvm,
)
from pcc.ir.compat import ir
from pcc.ir.optimization.inline import (
    SAFEPOINT_POLL_LOAD_ORDERING,
    _drop_acyclic_inlined_polls,
)
from tests.python.test_inline_acyclic_polls import POLL


STOP = "pcc_thread_stop_requested"
PLAIN = "pcc_thread_safepoint"
ORDER = " " + SAFEPOINT_POLL_LOAD_ORDERING
GATE = "pcc_thread_safepoint_gate"
TURN = "pcc_thread_safepoint_turn"


class _PollHost(CoreHelperMixin):
    def __init__(self, *, library=False, runtime_port=False, enabled=True,
                 function_name="poll_owner"):
        self.module = ir.Module(name="poll_contract")
        self.current_function = ir.Function(
            self.module, ir.FunctionType(ir.VoidType(), []), function_name,
        )
        self.builder = ir.IRBuilder(self.current_function.append_basic_block("entry"))
        self.runtime = {
            name: ir.Function(self.module, ir.FunctionType(ir.VoidType(), []), name)
            for name in (PLAIN, GATE, TURN)
        }
        self._python_library = library
        self._runtime_port_module = runtime_port
        self._thread_safepoints_enabled = enabled
        self.serial = 0

    def _fresh(self, name):
        self.serial += 1
        return name + "." + str(self.serial)


def _assert_stop_poll(text, callee):
    assert "@" + STOP + " = external global i32" in text
    assert " or i32 " not in text
    match = re.search(r"%([\w.$-]+) = load atomic i32, ptr @" + STOP
                      + ORDER + r", align 4", text)
    assert match, text
    need = re.search(r"%([\w.$-]+) = icmp ne i32 %" + re.escape(match[1])
                     + r", 0", text)
    assert need, text
    assert "br i1 %" + need[1] + ", label %" in text
    assert re.search(r"call void (?:\(\) )?@" + callee + r"\(\)", text)


@pytest.mark.parametrize("library,runtime_port,callee", [
    (False, False, GATE), (True, False, PLAIN), (False, True, PLAIN),
])
def test_core_poll_reads_only_the_stop_request_without_changing_gate_owner(
    library, runtime_port, callee,
):
    host = _PollHost(library=library, runtime_port=runtime_port)
    host._emit_thread_safepoint()
    host.builder.ret_void()
    _assert_stop_poll(str(host.module), callee)


def test_low_ir_poll_reads_only_the_stop_request():
    host = _PollHost()
    _emit_thread_safepoint_poll_llvm(
        host.builder, host.module, host.current_function, host.runtime, TURN,
    )
    host.builder.ret_void()
    _assert_stop_poll(str(host.module), TURN)


@pytest.mark.parametrize("condition", ["disabled", "leaf", "terminated"])
def test_core_poll_retains_existing_suppression_conditions(condition):
    host = _PollHost(enabled=condition != "disabled",
                     function_name="py_tuple_len" if condition == "leaf" else "poll_owner")
    if condition == "terminated":
        host.builder.ret_void()
    host._emit_thread_safepoint()
    if condition != "terminated":
        host.builder.ret_void()
    text = str(host.module)
    assert "@" + STOP not in text
    assert "call " not in text


def test_low_ir_poll_does_not_emit_after_terminator():
    host = _PollHost()
    host.builder.ret_void()
    _emit_thread_safepoint_poll_llvm(
        host.builder, host.module, host.current_function, host.runtime, TURN,
    )
    assert "@" + STOP not in str(host.module)
    assert "call " not in str(host.module)


def test_low_ir_poll_does_not_append_branch_after_terminated_slow_path(monkeypatch):
    host = _PollHost()
    original_call = host.builder.call

    def terminating_call(callee, args):
        result = original_call(callee, args)
        host.builder.unreachable()
        return result

    monkeypatch.setattr(host.builder, "call", terminating_call)
    _emit_thread_safepoint_poll_llvm(
        host.builder, host.module, host.current_function, host.runtime, TURN,
    )
    host.builder.ret_void()
    slow = next(block for block in host.current_function.blocks
                if block.name == "low.safepoint.slow")
    instructions = [str(instruction).strip() for instruction in slow.instructions]
    assert len(instructions) == 2
    assert "@pcc_thread_safepoint_turn()" in instructions[0]
    assert instructions[1] == "unreachable"


def _coalescing_fixture(inner_poll):
    return ("@" + STOP + " = external global i32\ndeclare void @pcc_thread_safepoint()\n"
            "define i32 @coverage() {\nentry:\n"
            + POLL.format(p="entry")
            + "  br label %inl.cfg.1.entry\ninl.cfg.1.entry:\n"
            + inner_poll + "  ret i32 0\n}\n")


@pytest.mark.parametrize("before,after", [
    ("stop_requested" + ORDER, "stop_requested acquire"),
    ("%inner.flag, 0", "%inner.flag, 1"),
    ("icmp ne i32 %inner.flag", "icmp ne i32 %entry.flag"),
    ("inner.cont:\n", "inner.cont:\n  %extra = add i32 %inner.flag, 1\n"),
])
def test_coalescing_rejects_inexact_or_shared_poll_values(before, after):
    inner = POLL.format(p="inner")
    assert before in inner
    module = _coalescing_fixture(inner.replace(before, after))
    assert _drop_acyclic_inlined_polls(module) == module


def test_coalescing_removes_the_whole_inner_poll():
    module = _coalescing_fixture(POLL.format(p="inner"))
    text = _drop_acyclic_inlined_polls(module)
    assert text != module
    assert "%inner.flag" not in text and "inner.slow" not in text
    assert text.count("@" + STOP + ORDER) == 1


@pytest.mark.parametrize("handler", [
    "  br label %entry.cont\n",
    "  call void () @not_a_safepoint()\n  br label %entry.cont\n",
    "  call void () @pcc_thread_safepoint()\n  ret i32 1\n",
])
def test_entry_flag_shape_without_valid_safepoint_cannot_cover_inner_poll(handler):
    module = _coalescing_fixture(POLL.format(p="inner"))
    module = module.replace("declare void @pcc_thread_safepoint()\n",
                            "declare void @pcc_thread_safepoint()\n"
                            "declare void @not_a_safepoint()\n")
    module = module.replace(
        "entry.slow:\n  call void () @pcc_thread_safepoint()\n  br label %entry.cont\n",
        "entry.slow:\n" + handler,
    )
    assert _drop_acyclic_inlined_polls(module) == module
