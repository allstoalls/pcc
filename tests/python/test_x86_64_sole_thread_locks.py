"""The runtime's atomic operations drop the lock prefix while the process has one thread.

A program that starts threads after it has worked alone must see the prefix
again: the counters and containers below are written by several threads.
"""

import platform
import re
import subprocess
import sys
import textwrap

import pytest

from pcc.backend.elf_x86_64 import parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.x86_64_encode import encode_instruction
from pcc.backend.x86_64_sole_thread import skip_locks_of_one_thread

LINUX = "x86_64-unknown-linux-gnu"
COUNTER = """
define i64 @count(ptr %cell) {
entry:
  %old = atomicrmw add ptr %cell, i64 1 acq_rel
  %pair = cmpxchg ptr %cell, i64 9, i64 5 acq_rel acquire
  %seen = extractvalue { i64, i1 } %pair, 0
  %sum = add i64 %old, %seen
  ret i64 %sum
}
"""


def test_each_lock_prefix_gets_its_own_jump():
    lines = ["f:", "  lock xadd QWORD PTR [rdi], rax", "  mov rcx, rax", "  lock add DWORD PTR [rsi], 1", "  ret"]
    assert skip_locks_of_one_thread(lines, ".L") == [
        "f:",
        "  cmp DWORD PTR pcc_sole_thread[rip], 0", "  jg .L_0", "  lock", ".L_0:", "  xadd QWORD PTR [rdi], rax",
        "  mov rcx, rax",
        "  cmp DWORD PTR pcc_sole_thread[rip], 0", "  jg .L_1", "  lock", ".L_1:", "  add DWORD PTR [rsi], 1",
        "  ret",
    ]
    assert skip_locks_of_one_thread(["g:", "  ret"], ".L") == ["g:", "  ret"]


@pytest.mark.parametrize("operation", [
    "add DWORD PTR [rax], 1", "sub QWORD PTR [rdi+8], 2", "or DWORD PTR [rsi], 512", "and QWORD PTR [r9], -2",
    "xadd QWORD PTR [rdi], rax", "cmpxchg DWORD PTR [rdi], ecx", "add QWORD PTR [r12+16], rdx",
])
def test_the_prefix_alone_makes_the_same_bytes(operation):
    def code(text):
        return encode_instruction(text, pc=0, labels={}, section_name=".text").code

    assert code("lock") + code(operation) == code("lock " + operation)


def text_of(obj):
    parsed = parse_relocatable(obj)
    section = next(section for section in parsed.sections if section.name == ".text")
    return section.data, sorted({parsed.symbols[item.symbol_index].name for item in section.relocations})


@pytest.mark.parametrize("passes", ["off", "strip-trailing-whitespace"])
def test_only_runtime_objects_test_the_word(monkeypatch, passes):
    from pcc.frontends.python.runtime_object_step import emit_runtime_object

    monkeypatch.setenv("PCC_SELF_TARGET_PASSES", passes)
    monkeypatch.setenv("PCC_SELF_TARGET_PASS_TRANSPORT", "text")
    monkeypatch.delenv("PCC_SELF_X86_SOLE_THREAD_LOCKS", raising=False)
    application = emit_owned_object(COUNTER, LINUX)
    assert text_of(application)[1] == []
    assert b"\xf0" in text_of(application)[0]
    # A private process word cannot decide how to update a user's shared cell.
    monkeypatch.setenv("PCC_SELF_X86_SOLE_THREAD_LOCKS", "1")
    assert emit_owned_object(COUNTER, LINUX) == application
    private = emit_runtime_object(COUNTER, LINUX, "py_list")
    data, names = text_of(private)
    assert names == ["pcc_sole_thread"]
    # cmp dword ptr [rip+word], 0; jg over one byte; the prefix
    assert len(re.findall(rb"\x83\x3d\x00{4}\x00\x0f\x8f\x01\x00{3}\xf0", data)) == 2
    monkeypatch.setenv("PCC_SELF_X86_SOLE_THREAD_LOCKS", "0")
    assert emit_runtime_object(COUNTER, LINUX, "py_list") == private
    assert emit_owned_object(COUNTER, LINUX) == application


def test_a_mutex_that_processes_share_keeps_its_locks(monkeypatch):
    from pcc.frontends.python.runtime_object_step import emit_runtime_object

    monkeypatch.setenv("PCC_SELF_X86_SOLE_THREAD_LOCKS", "1")
    data, names = text_of(emit_runtime_object(COUNTER, LINUX, "freestanding_linux_threads"))
    assert "pcc_sole_thread" not in names
    # The lock prefixes are immediately followed by REX.W and xadd or cmpxchg.
    assert len(re.findall(rb"\xf0[\x48-\x4f]\x0f[\xc1\xb1]", data)) == 2


PROGRAM = """
    import threading


    class Node:
        def __init__(self, value):
            self.value = value


    shared = Node("shared")
    table = {}
    items = []


    def alone():
        total = 0
        for index in range(20000):
            node = Node(index)
            items.append(node)
            table[index % 97] = node
            total += node.value
        items.clear()
        return total


    def work(name, rounds, barrier):
        barrier.wait()
        for index in range(rounds):
            node = Node(index)
            node.other = shared
            items.append(node)
            table[(name, index % 13)] = [shared, node]
            pair = (shared, shared, node)
            del pair


    print(alone())
    for turn in range(3):
        barrier = threading.Barrier(4)
        workers = [threading.Thread(target=work, args=(name, 6000, barrier)) for name in range(4)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        print(len(items), len(table), sum(node.value for node in items), all(node.other is shared for node in items))
        items.clear()
        print(alone())
    shared_value = shared.value
    table.clear()
    print(shared_value, shared.value)
    """


def test_a_program_that_starts_threads_later(tmp_path, python_program_compiler, pcc_runtime_archive):
    source, binary = tmp_path / "threads.py", tmp_path / "threads.out"
    source.write_text(textwrap.dedent(PROGRAM), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    for _run in range(5):
        native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
        assert (native.returncode, native.stderr) == (0, "")
        assert native.stdout == expected.stdout


WORD = """
    import threading

    from pcc.unsafe import global_addr, load_i32


    def word():
        return load_i32(global_addr("pcc_sole_thread"), 0)


    print(word())
    thread = threading.Thread(target=lambda: print(word()))
    thread.start()
    thread.join()
    print(word())
    """


@pytest.mark.skipif(sys.platform != "linux" or platform.machine() != "x86_64", reason="the word is for x86-64 Linux programs")
def test_the_word_follows_the_threads(tmp_path, python_program_compiler, pcc_runtime_archive):
    source, binary = tmp_path / "word.py", tmp_path / "word.out"
    source.write_text(textwrap.dedent(WORD), encoding="utf-8")
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stdout, native.stderr) == (0, "1\n-1\n-1\n", "")
