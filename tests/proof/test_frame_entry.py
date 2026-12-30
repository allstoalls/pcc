"""A function that links the record of its frame itself: the theorems, and the runtime and the machine code against their model."""

from __future__ import annotations

import ast
import re
from itertools import product

import pytest

from pcc.backend.self_backend_x86_64_linux import emit_x86_64_linux_asm
from pcc.frontends.python.pipeline import compile_python
from pcc.proof.frame_entry import Refused, enters
from pcc.proof.session import Session
from pcc.proof.ways import RUNTIME, functions_of, statements

CLAIMS = '''
from pcc.proof.frame_entry import Calls, counted, entered_alike, enters, enters_here, never_below, restores, run
from pcc.proof.prelude import Both, Eq
from pcc.proof.runtime import Bool, Nat


def the_entry_is_the_same(place: Nat, top: Nat, depth: Nat, limit: Nat, refuses: Bool) -> Eq[
        enters_here(place, top, depth, limit, refuses), enters(place, top, depth, limit, refuses)]:
    return entered_alike(place, top, depth, limit, refuses)


def the_thread_is_as_before(calls: Calls, top: Nat, depth: Nat) -> Eq[run(calls, top, depth), Both(top, depth)]:
    return restores(calls, top, depth)


def no_exit_finds_a_count_of_0(calls: Calls, top: Nat, depth: Nat) -> Eq[counted(calls, top, depth), True]:
    return never_below(calls, top, depth)
'''
PROGRAM = '''target triple = "x86_64-unknown-linux-gnu"

@code = internal global [18 x i64] zeroinitializer
declare i64 @py_recursion_enter(ptr, ptr)
declare void @py_recursion_leave(ptr, i64)
declare i64 @work(i64)

define i64 @f(i64 %x) {
guard:
  %r = alloca [3 x i64]
  %e = call i64 @py_recursion_enter(ptr RECORD, ptr @code)
  %ok = icmp ne i64 %e, 0
  br i1 %ok, label %entry, label %no
no:
  ret i64 -1
entry:
  %a = call i64 @work(i64 %x)
  %some = icmp ne i64 %a, 0
  br i1 %some, label %more, label %less
more:
  call void @py_recursion_leave(ptr RECORD, i64 %e)
  ret i64 %a
less:
  call void @py_recursion_leave(ptr RECORD, i64 %e)
  ret i64 %x
}
'''


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_runtime():
    functions = functions_of(RUNTIME, "py_recursion_runtime.py")
    assert [ast.unparse(node) for node in statements(functions["py_recursion_enter"])] == [
        "state = global_addr('pcc_py_frame_state')",
        "depth: int = load_i64(state, _STATE_DEPTH)",
        "limit: int = atomic_load_i32(global_addr('pcc_py_recursion_entry_limit'), 0, 'acquire')",
        "if depth >= limit:\n    if _entry_refused(depth) != 0:\n        return 0",
        "store_i64(state, _STATE_DEPTH, depth + 1)",
        "if not ptr_is_null(record):\n    _frame_link(state, record, descriptor)",
        "return ptr_to_int(state)",
    ]
    assert [ast.unparse(node) for node in statements(functions["_frame_link"])] == [
        "store_i64(record, _FRAME_RECORD_LINE, 0)",
        "store_ptr(record, _FRAME_RECORD_BACK, load_ptr(state, _STATE_TOP))",
        "store_ptr(record, _FRAME_RECORD_DESC, descriptor)",
        "store_ptr(state, _STATE_TOP, record)",
    ]
    assert [ast.unparse(node) for node in statements(functions["py_recursion_leave"])] == [
        "if entered == 0:\n    return",
        "state = int_to_ptr(entered)",
        "if not ptr_is_null(record):\n    store_ptr(state, _STATE_TOP, load_ptr(record, _FRAME_RECORD_BACK))",
        "depth: int = load_i64(state, _STATE_DEPTH)",
        "if depth <= 0:\n    py_raise_owned(py_exc_new(7, cstr('pcc recursion: leave without an active entry')))\n    return",
        "store_i64(state, _STATE_DEPTH, depth - 1)",
    ]


TOP, DEPTH = "fs:pcc_py_frame_state@TPOFF", "fs:pcc_py_frame_state@TPOFF + 8"
FRAME = 4096
WORK = 5


class Machine:
    """Runs the instructions that the function above is made of."""

    def __init__(self, lines, memory, refuses, answer):
        self.lines, self.memory, self.refuses, self.answer = lines, memory, refuses, answer
        self.registers = {"rbp": FRAME, "rsp": FRAME - 256, "rdi": 77}
        self.labels = {line[:-1]: index for index, line in enumerate(lines) if line.endswith(":")}
        self.during = None

    def place(self, text):
        text = re.sub(r"^(QWORD|DWORD) PTR ", "", text)
        if text.startswith("["):
            register, _, number = text[1:-1].partition(" ")
            return self.registers[register] + int(number.replace(" ", "") or 0)
        return text

    def read(self, text):
        if re.fullmatch(r"-?\d+", text):
            return int(text)
        if "PTR" in text:
            return self.memory[self.place(text)]
        return self.registers["rax" if text == "eax" else "rdi" if text == "edi" else "rsi" if text == "esi" else text]

    def write(self, text, value):
        if "PTR" in text:
            self.memory[self.place(text)] = value
        else:
            self.registers[{"eax": "rax", "edi": "rdi", "esi": "rsi"}.get(text, text)] = value

    def call(self, name):
        if name == "work":
            self.during = self.memory[TOP], self.memory[DEPTH]
            result = self.answer
        else:
            assert name == "py_recursion_enter"
            record = self.registers["rdi"]
            entry = enters(record, self.memory[TOP], self.memory[DEPTH], self.memory["pcc_py_recursion_entry_limit[rip]"], self.refuses)
            result = 0
            if not isinstance(entry, Refused):
                result = 123456
                self.memory[DEPTH] = entry.depth
                if record:
                    self.memory[TOP] = entry.top
                    self.memory.update({record: 0, record + 8: entry.back, record + 16: self.registers["rsi"]})
        self.registers.update(dict.fromkeys(("rcx", "rdx", "rsi", "rdi", "r8", "r9", "r10", "r11"), -99), rax=result)

    def run(self):
        index = 0
        stack = []
        while True:
            line = self.lines[index]
            index += 1
            if line.endswith(":"):
                continue
            operation, _, rest = line.partition(" ")
            operands = rest.split(", ")
            if operation == "ret":
                return self.registers["rax"]
            if operation == "push":
                stack.append(0 if operands[0].isdigit() else self.registers.get(operands[0], 0))
            elif operation == "pop":
                self.registers[operands[0]] = stack.pop()
            elif operation == "leave":
                pass
            elif operation == "mov" and line not in ("mov rbp, rsp",):
                self.write(operands[0], self.read(operands[1]))
            elif operation == "lea":
                self.write(operands[0], self.place(operands[1]))
            elif operation == "xor":
                assert operands[0] == operands[1]
                self.write(operands[0], 0)
            elif operation in ("add", "sub"):
                if operands[0] != "rsp":
                    self.write(operands[0], self.read(operands[0]) + self.read(operands[1]) * (1 if operation == "add" else -1))
            elif operation in ("cmp", "test"):
                first, second = (self.read(operand) for operand in operands)
                difference = first - second if operation == "cmp" else first
            elif operation.startswith("j"):
                if {"jmp": True, "je": difference == 0, "jne": difference != 0, "jge": difference >= 0}[operation]:
                    index = self.labels[operands[0]]
            elif operation == "call":
                self.call(operands[0])
            else:
                assert line == "mov rbp, rsp", line


def _lines(record, program=PROGRAM):
    assembly = emit_x86_64_linux_asm(program.replace("RECORD", record))
    lines = [line.strip() for line in assembly[assembly.index("\nf:"):].splitlines()[2:]]
    return [line for line in lines if line and (not line.startswith(".") or line.startswith(".L"))]


@pytest.mark.parametrize("record", ("%r", "null"))
def test_the_code_does_what_the_runtime_does(record):
    lines = _lines(record)
    assert [line for line in lines if line.startswith("call")] == ["call work", "call py_recursion_enter"]
    # Nothing of the entry has to outlast the work but the argument.
    assert [line for line in lines if re.match(r"push r(bx|1[2-5])", line)] == ["push rbx"]
    for depth, limit, refuses, answer in product((0, 3, 1000), (0, 1000), (True, False), (0, 9)):
        memory = {TOP: 40, DEPTH: depth, "pcc_py_recursion_entry_limit[rip]": limit}
        machine = Machine(lines, memory, refuses, answer)
        result = machine.run()
        assert (memory[TOP], memory[DEPTH]) == (40, depth)
        entry = enters(1, 40, depth, limit, refuses)
        if isinstance(entry, Refused):
            assert result == -1 and machine.during is None
            continue
        assert result == (answer or 77)
        top, count = machine.during
        assert count == entry.depth
        if record == "null":
            assert top == 40
        else:
            assert (memory[top], memory[top + 8]) == (0, entry.back)
            assert str(memory[top + 16]).endswith("code[rip]")


@pytest.mark.parametrize("record", ("%r", "null"))
def test_a_function_that_may_leave_what_refused_it_asks_the_runtime(record):
    """There the runtime does nothing. The model's calls that are refused have no exit."""
    leaving = "no:\n  call void @py_recursion_leave(ptr RECORD, i64 %e)\n"
    not_asked = "  br i1 %ok, label %entry, label %no\nno:\n  ret i64 -1\n"
    for program in (PROGRAM.replace("no:\n", leaving), PROGRAM.replace(not_asked, "  br label %entry\n")):
        assert program != PROGRAM
        lines = _lines(record, program)
        assert lines.count("call py_recursion_enter") == 1 and lines.count("call py_recursion_leave") >= 2


def test_compiled_functions_leave_only_what_they_entered(tmp_path):
    source, ir_path = tmp_path / "entries.py", tmp_path / "entries.ll"
    source.write_text("def one(x):\n    if x:\n        return x\n    return [x]\n"
                      "def many(x):\n    yield x\n    yield from many(x)\n", encoding="utf-8")
    compile_python(str(source), str(ir_path), backend="self", ir_scaffold_mode="on", emit_llvm_only=True)
    text = ir_path.read_text(encoding="utf-8")
    refused = re.findall(r"^activation\.failure[^\n]*:\n(.*?)(?=^\S)", text, re.M | re.S)
    assert len(refused) >= 2 and all("call" not in block for block in refused)
