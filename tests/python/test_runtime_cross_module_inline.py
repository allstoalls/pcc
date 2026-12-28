"""The owned runtime archive inlines small definitions across its modules.

Each runtime module was optimized alone, so a list append called the
container lock and unlock, ``py_err_occurred`` and the GC retain of other
modules through full calls (docs/status.md, item 3). Between its two
phases the build now gives each importing module internal copies of the
small external definitions it calls (``runtime_cross_module_inline``),
then inlines them; LLVM's (Thin)LTO imports definitions the same way.
These cases pin the selection (private references, size, constructs and
frame intrinsics refused), the declarations a copy brings and the call
retargeting (address-taken uses keep the original), then link two modules
that share a thread-local variable and run them before and after.
"""
from __future__ import annotations

import subprocess

import pytest

from pcc.frontends.python import runtime_cross_module_inline as xinline
from pcc.ir.optimization.driver import optimize_ir as optimize
from pcc.ir.optimization.inline import inline_module

TARGET = 'target triple = "arm64-apple-darwin"\n'

LOCKS = TARGET + '''@lock_state = thread_local global i64 0, align 8
@stripes = global [4 x i64] [i64 0, i64 0, i64 0, i64 0], align 8
@hidden_count = internal global i64 0
declare ptr @llvm.threadlocal.address.p0(ptr)
declare ptr @llvm.frameaddress.p0(i32)
define external void @take_lock(i64 %index) "no-builtins" {
entry:
  %state = call ptr @llvm.threadlocal.address.p0(ptr @lock_state)
  %depth = load i64, ptr %state, align 8
  %next = add i64 %depth, 1
  store i64 %next, ptr %state, align 8
  %slot = getelementptr i64, ptr @stripes, i64 %index
  store i64 1, ptr %slot, align 8
  ret void
}
define external void @drop_lock(i64 %index) {
entry:
  %state = call ptr @llvm.threadlocal.address.p0(ptr @lock_state)
  %depth = load i64, ptr %state, align 8
  %next = sub i64 %depth, 1
  store i64 %next, ptr %state, align 8
  %slot = getelementptr i64, ptr @stripes, i64 %index
  store i64 0, ptr %slot, align 8
  ret void
}
define external i64 @lock_depth() {
entry:
  %depth = load i64, ptr @lock_state, align 8
  ret i64 %depth
}
define external void @take_twice(i64 %index) {
entry:
  call void @take_lock(i64 %index)
  call void @take_lock(i64 %index)
  ret void
}
define external i64 @counts_privately() {
entry:
  %n = load i64, ptr @hidden_count, align 8
  ret i64 %n
}
define external i64 @frame_bits() {
entry:
  %f = call ptr @llvm.frameaddress.p0(i32 0)
  %i = ptrtoint ptr %f to i64
  ret i64 %i
}
define internal i64 @private_helper() {
entry:
  ret i64 3
}
'''

USER = TARGET + '''declare void @take_lock(i64)
declare void @drop_lock(i64)
declare i64 @lock_depth()
declare void @take_twice(i64)
@keep = global ptr @take_lock, align 8
define i32 @main() {
entry:
  call void @take_lock(i64 2)
  %inside = call i64 @lock_depth()
  call void @drop_lock(i64 2)
  call void @take_twice(i64 1)
  %twice = call i64 @lock_depth()
  call void @drop_lock(i64 1)
  call void @drop_lock(i64 1)
  %after = call i64 @lock_depth()
  %ok1 = icmp eq i64 %inside, 1
  %ok2 = icmp eq i64 %twice, 2
  %ok3 = icmp eq i64 %after, 0
  %a = and i1 %ok1, %ok2
  %b = and i1 %a, %ok3
  %status = select i1 %b, i32 0, i32 37
  ret i32 %status
}
'''


def _table():
    return xinline.cross_module_inline_table({"locks": LOCKS, "user": USER})


def test_small_external_definitions_without_private_references_are_selected():
    table = _table()
    assert {"take_lock", "drop_lock", "lock_depth", "take_twice", "main"} <= set(table)
    # A private global, the frame address and internal linkage keep their calls.
    assert "counts_privately" not in table
    assert "frame_bits" not in table
    assert "private_helper" not in table
    entry = table["take_lock"]
    assert entry["module"] == "locks"
    assert entry["define"] == "define internal void @take_lock.pcc.xinl(i64 %index) {"
    assert entry["declarations"] == {
        "llvm.threadlocal.address.p0": "declare ptr @llvm.threadlocal.address.p0(ptr)",
        "lock_state": "@lock_state = external thread_local global i64, align 8",
        "stripes": "@stripes = external global [4 x i64], align 8",
    }


def test_oversized_definitions_are_not_selected(monkeypatch):
    monkeypatch.setattr(xinline, "MAX_INSTRUCTIONS", 4)
    table = _table()
    assert "lock_depth" in table and "take_lock" not in table


def test_a_larger_definition_with_one_call_in_the_archive_is_always_inlined():
    steps = [f"  %v{index} = add i64 {'%v' + str(index - 1) if index else '%x'}, %x" for index in range(xinline.MAX_INSTRUCTIONS + 20)]
    large = "\n".join([TARGET + "define external i64 @large(i64 %x) {", "entry:", *steps, f"  ret i64 %v{len(steps) - 1}", "}"]) + "\n"
    once = TARGET + "declare i64 @large(i64)\ndefine i64 @asks(i64 %x) {\nentry:\n  %r = call i64 @large(i64 %x)\n  ret i64 %r\n}\n"
    table = xinline.cross_module_inline_table({"large": large, "once": once})
    assert table["large"]["define"].endswith(") alwaysinline {")
    text, _ = xinline.import_cross_module_definitions(once, table, "once")
    # Far below the size: only the attribute has it inlined.
    text, _ = inline_module(text, include_definitions=True)
    assert "call i64 @large" not in text and "%x" in text
    # A second call would leave two copies of it.
    again = once.replace("@asks", "@asks_again")
    assert "large" not in xinline.cross_module_inline_table({"large": large, "once": once, "again": again})
    much = large.replace("  ret i64", "\n".join(f"  %w{index} = add i64 %x, {index}" for index in range(xinline.MAX_ONCE_INSTRUCTIONS)) + "\n  ret i64")
    assert "large" not in xinline.cross_module_inline_table({"large": much, "once": once})


def test_a_module_gets_copies_of_what_it_calls_and_their_callees():
    table = _table()
    text, copies = xinline.import_cross_module_definitions(USER, table, "user")
    assert copies == 4
    # Calls are retargeted; the address-taken use keeps the original.
    assert "call void @take_lock.pcc.xinl(i64 2)" in text
    assert "@keep = global ptr @take_lock, align 8" in text
    assert "declare void @take_lock(i64)" in text
    # take_twice's own calls reach the copy as well.
    assert text.count("define internal void @take_lock.pcc.xinl(i64 %index) {") == 1
    assert "define internal void @take_twice.pcc.xinl(i64 %index) alwaysinline {" in text
    assert text.count("@lock_state = external thread_local global i64, align 8") == 1
    assert text.count("declare ptr @llvm.threadlocal.address.p0(ptr)") == 1
    # The defining module imports nothing of its own.
    assert xinline.import_cross_module_definitions(LOCKS, table, "locks") == (LOCKS, 0)


def test_global_declarations_carry_aggregate_types_and_thread_locality():
    assert xinline._global_declaration(
        "s", "thread_local global { i64, [2 x ptr] } zeroinitializer, align 16"
    ) == "@s = external thread_local global { i64, [2 x ptr] }, align 16"
    assert xinline._global_declaration("c", "constant [3 x i8] c\"ab\\00\"") == \
        "@c = external constant [3 x i8]"
    assert xinline._global_declaration("w", "weak global i64 0") is None


@pytest.mark.parametrize("imported", (False, True))
# Native execution on Darwin arm64: the copies and the shared thread-local.
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_imported_and_inlined_modules_link_and_run(tmp_path, imported):
    from pcc.backend.macho_exec import link_executable
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.backend.self_backend_verify import verify_parsed_module

    user = USER
    if imported:
        user, copies = xinline.import_cross_module_definitions(USER, _table(), "user")
        assert copies == 4
        user = optimize(user, xinline.IMPORT_PASSES)
        main = user[user.index("define i32 @main()"):]
        main = main[:main.index("\n}\n")]
        assert "call void @take_lock" not in main and "call i64 @lock_depth" not in main, main
        verify_parsed_module(parse_self_backend_module(user))
    binary = tmp_path / "xinline"
    binary.write_bytes(link_executable(
        [emit_owned_object(LOCKS, "arm64-apple-darwin"), emit_owned_object(user, "arm64-apple-darwin")],
        entry="_main",
    ))
    binary.chmod(0o755)
    ran = subprocess.run([str(binary)], capture_output=True, timeout=10)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, b"", b"")


#: A process with a thread pointer over eight words of thread-local memory, which end before it.
START = """
.intel_syntax noprefix
.text
.globl _start
_start:
  lea rsi, thread_pointer[rip]
  mov qword ptr [rsi], rsi
  mov edi, 4098
  mov eax, 158
  syscall
  call main
  mov edi, eax
  mov eax, 60
  syscall
.data
.p2align 4
  .quad 0
  .quad 0
  .quad 0
  .quad 0
  .quad 0
  .quad 0
  .quad 0
  .quad 0
thread_pointer:
  .quad 0
"""


@pytest.mark.parametrize("imported", (False, True))
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64",))
def test_imported_and_inlined_modules_link_and_run_on_linux(tmp_path, imported):
    """A copy reads the thread-local variable that the other object defines."""
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.x86_64_asm_driver import assemble_file

    linux = 'target triple = "x86_64-unknown-linux-gnu"\n'
    locks, user = LOCKS.replace(TARGET, linux), USER.replace(TARGET, linux)
    if imported:
        user, copies = xinline.import_cross_module_definitions(user, xinline.cross_module_inline_table({"locks": locks}), "user")
        assert copies == 4
        user = optimize(user, xinline.IMPORT_PASSES)
    binary = tmp_path / "xinline"
    binary.write_bytes(link_static_executable([
        assemble_file(START), *(parse_relocatable(emit_owned_object(text, "x86_64-unknown-linux-gnu")) for text in (locks, user)),
    ], entry="_start"))
    binary.chmod(0o755)
    assert subprocess.run([str(binary)], capture_output=True, timeout=10).returncode == 0


GATE = '''@asked = global i64 0, align 8
@seen = internal global i64 0
define external void @note(i64 %value) {
entry:
  %on = load i64, ptr @asked, align 8
  %off = icmp eq i64 %on, 0
  br i1 %off, label %done, label %more
done:
  ret void
more:
  call void @note_slow(i64 %value)
  ret void
}
define external void @note_slow(i64 %value) {
entry:
  store i64 %value, ptr @seen, align 8
  ret void
}
define external void @reports(i64 %value) {
entry:
  %old = load i64, ptr @seen, align 8
  call void @note(i64 %old)
  call void @note(i64 %value)
  ret void
}
'''


def test_a_small_definition_that_other_modules_copy_stays_one():
    """``note`` asks one question. With ``note_slow`` in it, no other module
    could have it, and each would pay a call for that question."""
    kept, _ = inline_module(TARGET + GATE, include_definitions=True, definition_limit=96, keep_importable=True)
    whole, _ = inline_module(TARGET + GATE, include_definitions=True, definition_limit=96)
    assert "note" in xinline.cross_module_inline_table({"log": kept})
    assert "note" not in xinline.cross_module_inline_table({"log": whole})
    # A function that no other module can copy has both in it.
    reports = kept[kept.index("define external void @reports("):]
    assert "call void @note(" not in reports


def test_the_build_imports_only_into_ordinary_modules_of_the_targets_that_ran(tmp_path):
    from pcc.frontends.python import owned_runtime_build as build

    assert build.cross_module_inline_target("arm64-apple-darwin")
    assert build.cross_module_inline_target("x86_64-unknown-linux-gnu")
    assert not build.cross_module_inline_target("x86_64-pc-windows-msvc")
    assert not build.cross_module_inline_target("aarch64-unknown-linux-gnu")
    py = tmp_path / "py"
    py.mkdir()
    (py / "plain.py").write_text("x = 1\n")
    (py / "bare.py").write_text('"""doc"""\n__pcc_freestanding__ = True\n')
    assert build._imports_cross_module_definitions(str(tmp_path), "plain")
    assert not build._imports_cross_module_definitions(str(tmp_path), "bare")
    (py / "py_runtime_log.py").write_text("x = 1\n")
    assert not build._imports_cross_module_definitions(str(tmp_path), "py_runtime_log")
    assert not build._imports_cross_module_definitions(str(tmp_path), "missing")


def test_importing_modules_outline_after_the_object_phase_import(tmp_path):
    """An importing module's slow paths are outlined after its imports are
    inlined: in the object phase's IMPORT_PASSES, or alone when nothing
    was imported. Others outline in the IR phase."""
    from pcc.frontends.python import owned_runtime_build as build

    py = tmp_path / "py"
    py.mkdir()
    (py / "plain.py").write_text("x = 1\n")
    (py / "bare.py").write_text('"""doc"""\n__pcc_freestanding__ = True\n')
    passes = "mem2reg,sroa,instcombine,outline-slow-paths,dce"
    assert build._defers_outlining(str(tmp_path), "plain", "arm64-apple-darwin", passes)
    assert not build._defers_outlining(str(tmp_path), "bare", "arm64-apple-darwin", passes)
    assert not build._defers_outlining(str(tmp_path), "plain", "aarch64-unknown-linux-gnu", passes)
    assert not build._defers_outlining(str(tmp_path), "plain", "arm64-apple-darwin",
                                       "mem2reg,sroa,dce")
    assert build._without_pass(passes, build.OUTLINE_PASS) == "mem2reg,sroa,instcombine,dce"
    names = xinline.IMPORT_PASSES.split(",")
    assert names[-3:] == ["outline-slow-paths-last", "share-tls-address", "dce"]
    assert names.index("outline-slow-paths-last") > max(
        index for index, name in enumerate(names) if name.startswith("inline"))


def test_the_object_phase_drops_an_initializer_that_nothing_calls():
    """A runtime archive member's top-level function has no caller: the
    object phase emits the module without it, on every target. A module
    that refers to its initializer keeps it."""
    from pcc.frontends.python import runtime_object_step as step

    kept = "define i64 @reader() {\nentry:\n  ret i64 7\n}\n"
    top = (
        'define external void @_pcc_py_module_top_m() "no-builtins" {\nentry:\n'
        "  %x = call i64 @reader()\n  ret void\n}\n"
    )
    text = "@g = global i64 7\n\n" + top + "\n" + kept
    assert step.without_module_initializer(text) == "@g = global i64 7\n\n\n" + kept
    assert step.link_time_ir(text, "m", False, False, None) == "@g = global i64 7\n\n\n" + kept
    called = text + "define void @again() {\nentry:\n  call void @_pcc_py_module_top_m()\n  ret void\n}\n"
    assert step.without_module_initializer(called) == called
    assert step.without_module_initializer(kept) == kept
