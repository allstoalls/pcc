"""A small definition that gives a pointer from several places is inlined if no root can get lost.

The precise stack map names one root for a managed pointer. A pointer that is
one of two, of which a root of the frame holds one, has none, and the compiler
refuses it. The caller may have loaded an argument from such a root, so only
pointers of the callee that no root holds may meet after it is inlined, or one
pointer with itself. What a call gives has no root for the compiler either, so
the other exits of a definition meet as words, and the result is a pointer made
of that.
"""

from __future__ import annotations

import subprocess

import pytest

from pcc.ir.optimization.inline import JOINED_POINTER_LIMIT, inline_module

HEAD = '@table = global [4 x ptr] zeroinitializer, align 8\n@empty = global i64 7, align 8\ndeclare ptr @make(i64)\n'
CALLER = '''
define ptr @caller(ptr %object, i64 %n) {
entry:
  %found = call ptr @look(ptr %object, i64 %n)
  %gone = icmp eq ptr %found, null
  br i1 %gone, label %none, label %some
none:
  ret ptr @empty
some:
  ret ptr %found
}
'''


def look(first, second, before="", after=""):
    return f'''
define internal ptr @look(ptr %object, i64 %n) {{
entry:
{before}  %small = icmp slt i64 %n, 4
  br i1 %small, label %yes, label %no
yes:
{after}  ret ptr {first}
no:
  ret ptr {second}
}}
'''


ITEMS = "  %place = getelementptr i8, ptr %object, i64 24\n  %items = load ptr, ptr %place, align 8\n"
LOADED = "  %at = getelementptr ptr, ptr %items, i64 %n\n  %item = load ptr, ptr %at, align 8\n"


def inlined(callee):
    text, _changed = inline_module(HEAD + callee + CALLER, include_definitions=True)
    return "@look(ptr %object" not in text.split("define ptr @caller", 1)[1]


@pytest.mark.parametrize("callee", [
    # What is loaded from memory that a loaded pointer points to.
    look("%item", "null", ITEMS, LOADED),
    look("%item", "@empty", ITEMS, LOADED),
    look("%item", "null", "", "  %at = getelementptr [4 x ptr], ptr @table, i64 0, i64 %n\n  %item = load ptr, ptr %at, align 8\n"),
    # One pointer from both, whatever it is.
    look("%object", "%object"),
    look("%items", "%items", ITEMS),
], ids=["loaded or null", "loaded or global", "from a global or null", "the argument", "one load"])
def test_pointers_without_a_root_may_meet(callee):
    assert inlined(callee)


@pytest.mark.parametrize("callee", [
    # A root of the caller's frame may hold the argument, or be at its address.
    look("%object", "null"),
    look("%items", "null", ITEMS),
    look("%inside", "null", "", "  %inside = getelementptr i8, ptr %object, i64 8\n"),
], ids=["the argument", "loaded from the argument", "inside the argument"])
def test_a_pointer_that_a_root_may_hold_meets_others_as_a_word(callee):
    text, _changed = inline_module(HEAD + callee + CALLER, include_definitions=True)
    body = text.split("define ptr @caller", 1)[1]
    assert "call ptr @look" not in body and "phi ptr" not in body
    assert "phi i64" in body and "%found = inttoptr i64" in body


def test_a_definition_that_calls_or_is_large_is_inlined_if_one_place_calls_it():
    calls = look("%made", "null", "", "  %made = call ptr @make(i64 %n)\n")
    more = "".join(f"  %w{index} = add i64 %n, {index}\n" for index in range(JOINED_POINTER_LIMIT))
    large = look("%item", "null", ITEMS + more, LOADED)
    twice = CALLER.replace("@caller", "@other")
    for callee in (calls, large):
        assert not inlined(callee + twice)
    assert inlined(calls)
    assert not inlined(large)  # over the general limit
    assert "call ptr @look" not in inline_module(HEAD + large + CALLER, include_definitions=True, definition_limit=96)[0]
    assert inlined((large + twice).replace("i64 %n) {", "i64 %n) alwaysinline {", 1))


def test_a_phi_of_the_callee_follows_the_same_rule():
    callee = '''
define internal ptr @look(ptr %object, i64 %n) {
entry:
  %place = getelementptr i8, ptr %object, i64 24
  %items = load ptr, ptr %place, align 8
  %small = icmp slt i64 %n, 4
  br i1 %small, label %yes, label %both
yes:
  %item = load ptr, ptr %items, align 8
  br label %both
both:
  %either = phi ptr [ OTHER, %entry ], [ %item, %yes ]
  ret ptr %either
}
'''
    assert inlined(callee.replace("OTHER", "null"))
    assert not inlined(callee.replace("OTHER", "%object"))


PROGRAM = """target triple = "x86_64-unknown-linux-gnu"
@first = global i64 30, align 8
@second = global i64 12, align 8
@items = global [2 x ptr] [ptr @first, ptr @second], align 8
@object = global [4 x ptr] [ptr null, ptr null, ptr null, ptr @items], align 8
define i64 @value(i64 %n) noinline {
entry:
  %found = call ptr @look(ptr @object, i64 %n)
  %gone = icmp eq ptr %found, null
  br i1 %gone, label %none, label %some
none:
  ret i64 100
some:
  %v = load i64, ptr %found, align 8
  ret i64 %v
}
define i32 @main() {
entry:
  %a = call i64 @value(i64 0)
  %b = call i64 @value(i64 1)
  %c = call i64 @value(i64 5)
  %ab = add i64 %a, %b
  %abc = add i64 %ab, %c
  %status = trunc i64 %abc to i32
  ret i32 %status
}
"""
START = """
.intel_syntax noprefix
.text
.globl _start
_start:
  call main
  mov edi, eax
  mov eax, 60
  syscall
"""


@pytest.mark.parametrize("copied", (False, True))
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64",))
def test_the_program_gives_the_same_with_the_copy(tmp_path, copied):
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.x86_64_asm_driver import assemble_file

    text = PROGRAM + look("%item", "null", ITEMS, LOADED)
    if copied:
        text, _changed = inline_module(text, include_definitions=True)
        assert "call ptr @look" not in text
    binary = tmp_path / "joined"
    binary.write_bytes(link_static_executable([
        assemble_file(START), parse_relocatable(emit_owned_object(text, "x86_64-unknown-linux-gnu")),
    ], entry="_start"))
    binary.chmod(0o755)
    assert subprocess.run([str(binary)], capture_output=True, timeout=10).returncode == 142
