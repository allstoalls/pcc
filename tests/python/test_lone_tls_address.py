"""A thread-local address is read from an ordinary word while the process has
one thread, on Darwin only."""

import os
import re
import subprocess
import sys

import pytest

from pcc.backend.macho_exec import link_executable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.ir.optimization.lone_tls_address import SELDOM, lone_tls_address_text

DARWIN = 'target triple = "arm64-apple-darwin"\n\n'
LINUX = 'target triple = "aarch64-unknown-linux-gnu"\n\n'
GLOBALS = (
    "@state = thread_local global i64 0\n"
    "@pcc_tls_thread_state_py = thread_local global i64 0\n"
    "declare ptr @llvm.threadlocal.address.p0(ptr)\n\n"
)
LOOKUP = "@llvm.threadlocal.address.p0(ptr @"


def _find(name, symbol="state"):
    return f"  %{name} = call ptr (ptr) @llvm.threadlocal.address.p0(ptr @{symbol})\n"


def _run(body, header=DARWIN):
    text = header + GLOBALS + "define i64 @f(i1 %c) {\nentry:\n" + body + "}\n"
    result, changed = lone_tls_address_text(text)
    assert changed == (result != text)
    return result


def _blocks(text):
    """The instructions of each block of the function."""
    found = {}
    for line in text[text.index("define "):].splitlines()[1:]:
        if line.endswith(":"):
            found[line[:-1]] = name = []
        elif line != "}":
            name.append(line.strip())
    return found


def test_a_lookup_asks_the_word_then_the_kept_address_then_the_resolver():
    text = _run(_find("a") + "  %x = load i64, ptr %a\n  ret i64 %x\n")
    blocks = _blocks(text)
    assert blocks["entry"][0] == "%tls.1.word = load i32, ptr @pcc_counts_alone, align 4"
    assert blocks["entry"][-1] == "br i1 %tls.1.alone, label %tls.1.read, label %tls.1.find"
    assert blocks["tls.1.read"][0] == "%tls.1.known = load ptr, ptr @pcc.tls.known.state, align 8"
    assert blocks["tls.1.done"][0].startswith("%a = phi ptr ") and blocks["tls.1.done"][1:] == ["%x = load i64, ptr %a", "ret i64 %x"]
    # The resolver's blocks come after the function's own.
    assert list(blocks) == ["entry", "tls.1.read", "tls.1.done", "tls.1.find", "tls.1.keep"]
    assert text.count("@pcc_counts_alone = external global i32\n") == 1
    assert text.count("@pcc.tls.known.state = internal global ptr null, align 8\n") == 1


def test_a_module_that_has_the_word_keeps_its_line():
    text = DARWIN + "@pcc_counts_alone = global i32 0\n" + GLOBALS + "define ptr @f() {\nentry:\n" + _find("a") + "  ret ptr %a\n}\n"
    result, _changed = lone_tls_address_text(text)
    assert re.findall(r"^@pcc_counts_alone = .*$", result, re.M) == ["@pcc_counts_alone = global i32 0"]


def test_other_images_and_seldom_variables_are_left_alone():
    body = _find("a") + "  %x = load i64, ptr %a\n  ret i64 %x\n"
    assert "pcc.tls.known" not in _run(body, LINUX)
    assert "pcc_tls_thread_state_py" in SELDOM
    assert "pcc.tls.known" not in _run(body.replace("@state", "@pcc_tls_thread_state_py"))


def test_a_phi_names_the_block_that_the_lookups_left_last():
    blocks = _blocks(_run(
        _find("a") + _find("b") + "  %x = load i64, ptr %a\n  store i64 %x, ptr %b\n  br i1 %c, label %more, label %end\n"
        "more:\n  %y = load i64, ptr @state\n  br label %end\n"
        "end:\n  %z = phi i64 [ %x, %entry ], [ %y, %more ]\n  %p = phi ptr [ @state, %entry ], [ %b, %more ]\n  ret i64 %z\n"
    ))
    assert blocks["end"][:2] == [
        "%z = phi i64 [ %x, %tls.2.done ], [ %y, %tls.3.done ]",
        # A phi's operand is found on its edge.
        "%p = phi ptr [ @state, %tls.2.done ], [ %b, %tls.3.done ]",
    ]
    # An operand that names the variable is a lookup.
    assert blocks["tls.3.done"][1] == "%y = load i64, ptr %tls.3.address"
    assert blocks["more"][-1] == "br i1 %tls.3.alone, label %tls.3.read, label %tls.3.find"


def test_names_that_the_function_has_are_not_taken():
    text = _run("  br label %tls.1.done\ntls.1.done:\n" + _find("a") + "  %x = load i64, ptr %a\n  ret i64 %x\n")
    assert "tls.2.word" in text and "tls.1.word" not in text


def test_every_runtime_object_ends_with_the_step():
    from pcc.frontends.python.runtime_object_step import SEVERAL_THREADS, link_time_ir

    text = DARWIN + GLOBALS + "define ptr @f() {\nentry:\n" + _find("a") + "  ret ptr %a\n}\n"
    for deferred in (False, True):
        assert link_time_ir(text, "py_list", True, deferred, None).count("@pcc.tls.known.state") == 3
        assert "pcc.tls.known" not in link_time_ir(text, SEVERAL_THREADS, True, deferred, None)


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))  # It runs an arm64 macOS image.
def test_each_thread_reaches_its_own_variable(tmp_path):
    """The first thread keeps its address, says that it is no longer alone and
    starts another, which finds a variable of its own."""
    text = DARWIN + '''@state = thread_local global i64 5
@pcc_counts_alone = global i32 0
@seen = global i64 0
declare i32 @pthread_create(ptr, ptr, ptr, ptr)
declare i32 @pthread_join(ptr, ptr)

define internal i64 @add(i64 %by) noinline {
entry:
  %v = load i64, ptr @state
  %w = add i64 %v, %by
  store i64 %w, ptr @state
  ret i64 %w
}

define internal ptr @other(ptr %unused) {
entry:
  %x = call i64 (i64) @add(i64 10)
  %y = call i64 (i64) @add(i64 20)
  store i64 %y, ptr @seen
  ret ptr null
}

define i32 @main() {
entry:
  %a = call i64 (i64) @add(i64 1)
  store i32 1, ptr @pcc_counts_alone
  %b = call i64 (i64) @add(i64 1)
  %c = call i64 (i64) @add(i64 1)
  store i32 0, ptr @pcc_counts_alone
  %thread = alloca ptr
  %made = call i32 @pthread_create(ptr %thread, ptr null, ptr @other, ptr null)
  %id = load ptr, ptr %thread
  %joined = call i32 @pthread_join(ptr %id, ptr null)
  %d = call i64 (i64) @add(i64 1)
  %e = load i64, ptr @seen
  %f = mul i64 %e, 3
  %g = add i64 %d, %f
  %t = trunc i64 %g to i32
  ret i32 %t
}
'''
    result, changed = lone_tls_address_text(text)
    assert changed and result.count("@pcc.tls.known.state") == 5
    for name, module in (("plain", text), ("kept", result)):
        output = tmp_path / name
        output.write_bytes(link_executable([emit_owned_object(module, "arm64-apple-darwin")], entry="_main"))
        output.chmod(0o755)
        # 5 + 4 in the first thread, 5 + 30 in the other one.
        assert subprocess.run([str(output)], timeout=10).returncode == 9 + 3 * 35


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))  # It runs an arm64 macOS image.
def test_programs_with_threads_match_cpython(tmp_path, pcc_runtime_archive):
    """Objects, exceptions and generators before, beside and after threads."""
    from pcc.frontends.python.pipeline import compile_python

    program = '''
import threading


class Bag:
    def __init__(self, n):
        self.items = [(i, str(i)) for i in range(n)]


def pairs(n):
    for i in range(n):
        yield i, i * 2


def work(n):
    total = 0
    for i in range(n):
        bag = Bag(i % 7)
        total += len(bag.items) + sum(a + b for a, b in pairs(i % 5))
        try:
            if i % 3 == 0:
                raise ValueError(i)
            {}[i]
        except (ValueError, KeyError) as error:
            total += len(error.args)
    return total


print(work(2000))
for _round in range(3):
    results = [0] * 4

    def run(k):
        results[k] = work(1500 + k)

    threads = [threading.Thread(target=run, args=(k,)) for k in range(4)]
    for thread in threads:
        thread.start()
    alone = work(1000)
    for thread in threads:
        thread.join()
    print(results, alone)
print(work(2000))
'''
    source, binary = tmp_path / "threads.py", tmp_path / "threads.out"
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, timeout=120, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout == expected.stdout, values
