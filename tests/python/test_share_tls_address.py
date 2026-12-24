"""share-tls-address keeps one lookup of a thread-local address wherever an
equal lookup dominates the others, on Darwin only."""

import platform
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.backend.macho_exec import link_executable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.ir.optimization.share_tls_address import share_tls_address_text

DARWIN = 'target triple = "arm64-apple-darwin"\n\n'
LINUX = 'target triple = "aarch64-unknown-linux-gnu"\n\n'
GLOBALS = (
    "@state = thread_local global i64 0\n"
    "@other = thread_local global i64 0\n"
    "declare ptr @llvm.threadlocal.address.p0(ptr)\n"
    "declare void @work()\n\n"
)


def _find(name, symbol="state"):
    return f"  %{name} = call ptr (ptr) @llvm.threadlocal.address.p0(ptr @{symbol})\n"


def _run(body, header=DARWIN):
    text = header + GLOBALS + "define i64 @f(i1 %c) {\nentry:\n" + body + "}\n"
    result, changed = share_tls_address_text(text)
    assert changed == (result != text)
    return result[result.index("define "):]


STRAIGHT = (
    _find("a") + "  %x = load i64, ptr %a\n  call void @work()\n"
    + _find("b") + "  store i64 1, ptr %b\n  %y = add i64 %x, 1\n  ret i64 %y\n"
)


def test_a_later_lookup_reads_the_first_address():
    result = _run(STRAIGHT)
    assert result.count("@llvm.threadlocal.address") == 1
    assert "%b" not in result
    assert "store i64 1, ptr %a\n" in result


def test_other_images_add_an_offset_and_are_left_alone():
    assert _run(STRAIGHT, LINUX).count("@llvm.threadlocal.address") == 2


def test_two_variables_keep_their_own_lookups():
    result = _run(
        _find("a") + _find("o", "other") + _find("b") + _find("p", "other")
        + "  %x = load i64, ptr %b\n  store i64 %x, ptr %p\n  ret i64 %x\n"
    )
    assert result.count("ptr @state)") == 1 and result.count("ptr @other)") == 1
    assert "load i64, ptr %a\n" in result and "store i64 %x, ptr %o\n" in result


def test_a_branch_shares_the_dominating_lookup_and_siblings_keep_theirs():
    result = _run(
        "  br i1 %c, label %left, label %right\n"
        "left:\n" + _find("a") + _find("b") + "  store i64 1, ptr %b\n  br label %end\n"
        "right:\n" + _find("d") + "  store i64 2, ptr %d\n  br label %end\n"
        "end:\n" + _find("e") + "  %x = load i64, ptr %e\n  ret i64 %x\n"
    )
    # Neither arm runs before the other or always before the end.
    assert [line.split()[0] for line in result.splitlines()
            if "@llvm.threadlocal.address" in line] == ["%a", "%d", "%e"]
    assert "store i64 1, ptr %a\n" in result


def test_a_loop_and_a_phi_read_the_entry_lookup():
    result = _run(
        _find("a") + "  br label %loop\n"
        "loop:\n  %n = phi i64 [ 0, %entry ], [ %m, %loop ]\n"
        "  %p = phi ptr [ %a, %entry ], [ %b, %loop ]\n"
        + _find("b") + "  store i64 %n, ptr %p\n  %m = add i64 %n, 1\n"
        "  %go = icmp slt i64 %m, 9\n  br i1 %go, label %loop, label %end\n"
        "end:\n" + _find("d") + "  %x = load i64, ptr %d\n  ret i64 %x\n"
    )
    assert result.count("@llvm.threadlocal.address") == 1
    assert "%p = phi ptr [ %a, %entry ], [ %a, %loop ]" in result
    assert "load i64, ptr %a\n" in result


def test_an_operand_that_names_the_variable_is_a_lookup():
    body = (
        "  %x = load i64, ptr @state\n  br i1 %c, label %more, label %end\n"
        "more:\n  %p = getelementptr i8, ptr @state, i64 0\n  store i64 %x, ptr %p\n"
        "  br label %end\n"
        "end:\n  %q = phi ptr [ @state, %entry ], [ %p, %more ]\n"
        "  %y = load i64, ptr %q\n  %z = load i64, ptr @state.other\n"
        "  %s = add i64 %y, %z\n  ret i64 %s\n"
    )
    text = DARWIN + (
        "@state = thread_local global i64 0\n@state.other = external thread_local global i64\n\n"
        "define i64 @f(i1 %c) {\nentry:\n" + body + "}\n"
    )
    result, changed = share_tls_address_text(text)
    assert changed
    assert result.count("declare ptr @llvm.threadlocal.address.p0(") == 1
    result = result[result.index("define "):]
    assert result.count("@llvm.threadlocal.address.p0(ptr @state)") == 1
    assert "%x = load i64, ptr %tls.address.1\n" in result
    assert "%p = getelementptr i8, ptr %tls.address.1, i64 0\n" in result
    # A phi operand is evaluated on its edge, and one use shares nothing.
    assert "phi ptr [ @state, %entry ], [ %p, %more ]" in result
    assert "load i64, ptr @state.other\n" in result


def test_a_block_that_nothing_reaches_keeps_its_lookup():
    result = _run(
        _find("a") + "  %x = load i64, ptr %a\n  ret i64 %x\n"
        "dead:\n" + _find("b") + "  %y = load i64, ptr %b\n  ret i64 %y\n"
    )
    assert result.count("@llvm.threadlocal.address") == 2


def test_the_runtime_builds_with_the_pass(monkeypatch):
    """Both build phases run it, after the inlining that repeats lookups."""
    from pcc.frontends.python import owned_runtime_build, runtime_cross_module_inline

    monkeypatch.delenv("PCC_RUNTIME_IR_PASSES", raising=False)
    runtime_dir = str(Path(owned_runtime_build.__file__).parents[2] / "runtime")
    for passes in (owned_runtime_build.runtime_ir_passes(runtime_dir),
                   runtime_cross_module_inline.IMPORT_PASSES):
        names = passes.split(",")
        assert names.index("share-tls-address") > max(
            index for index, name in enumerate(names) if name.startswith("inline"))


def _returns(text, tmp_path, name):
    output = tmp_path / name
    output.write_bytes(link_executable([emit_owned_object(text, "arm64-apple-darwin")], entry="_main"))
    output.chmod(0o755)
    return subprocess.run([str(output)], timeout=10).returncode


@pytest.mark.skipif(sys.platform != "darwin" or platform.machine() != "arm64",
                    reason="runs an arm64 macOS image")
def test_a_shared_address_reaches_this_threads_variable(tmp_path):
    """Two variables, a loop, a call that writes one of them and a branch
    compute the same with and without sharing."""
    text = DARWIN + '''@state = thread_local global i64 5
@other = thread_local global i64 0

define internal void @bump(i64 %by) noinline {
entry:
  %v = load i64, ptr @state
  %w = add i64 %v, %by
  store i64 %w, ptr @state
  ret void
}

define i32 @main() {
entry:
  %a = getelementptr i8, ptr @state, i64 0
  store i64 1, ptr %a
  br label %loop
loop:
  %n = phi i64 [ 0, %entry ], [ %m, %next ]
  call void @bump(i64 %n)
  %v = load i64, ptr @state
  %odd = and i64 %n, 1
  %skip = icmp eq i64 %odd, 0
  br i1 %skip, label %next, label %add
add:
  %o = load i64, ptr @other
  %p = add i64 %o, %v
  store i64 %p, ptr @other
  br label %next
next:
  %m = add i64 %n, 1
  %go = icmp slt i64 %m, 6
  br i1 %go, label %loop, label %end
end:
  %x = load i64, ptr @state
  %y = load i64, ptr @other
  %s = add i64 %x, %y
  %t = trunc i64 %s to i32
  ret i32 %t
}
'''
    state, other = 1, 0
    for n in range(6):
        state += n
        if n & 1:
            other += state
    shared, changed = share_tls_address_text(text)
    assert changed
    main = shared[shared.index("define i32 @main"):]
    assert main.count("ptr @state)") == 1 and main.count("ptr @other)") == 2
    for name, module in (("plain", text), ("shared", shared)):
        assert _returns(module, tmp_path, name) == state + other
