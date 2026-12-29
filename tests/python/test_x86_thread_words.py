"""A thread-local of the program itself is named by the instruction that
reads or writes it on x86-64 Linux: ``fs:name@TPOFF``."""

import re

import pytest

from pcc.backend.elf_x86_64 import R_X86_64_TPOFF32
from pcc.backend.owned_elf_link import assemble
from pcc.backend.self_backend_x86_64_linux import emit_x86_64_linux_asm

LINUX = 'target triple = "x86_64-unknown-linux-gnu"\n\n'
GLOBALS = (
    "@own = thread_local global i64 5\n"
    "@small = thread_local global i32 -7\n"
    "@block = thread_local global [8 x i64] zeroinitializer\n"
    "@image = external dso_local thread_local global i64\n"
    "@library = external thread_local global i64\n"
    "declare ptr @llvm.threadlocal.address.p0(ptr)\n"
    "declare void @work(ptr)\n\n"
)


def _find(name, symbol="own"):
    return f"  %{name} = call ptr (ptr) @llvm.threadlocal.address.p0(ptr @{symbol})\n"


def _body(body, arguments="", returned="i64"):
    text = LINUX + GLOBALS + f"define {returned} @f({arguments}) {{\nentry:\n{body}}}\n"
    assembly = emit_x86_64_linux_asm(text)
    lines = assembly[assembly.index("\nf:"):].splitlines()[2:]
    return [" ".join(line.split()) for line in lines if line.startswith("  ") and not line.lstrip().startswith(".")]


def _thread(lines):
    return [line for line in lines if "fs:" in line or "TPOFF" in line.upper()]


@pytest.mark.parametrize("symbol", ("own", "image"))
def test_a_load_and_a_store_name_the_word(symbol):
    lines = _body(_find("p", symbol) + "  %a = load i64, ptr %p\n" + "  store i64 %x, ptr %p\n  ret i64 %a\n", "i64 %x")
    assert _thread(lines) == [f"mov rax, QWORD PTR fs:{symbol}@TPOFF", f"mov QWORD PTR fs:{symbol}@TPOFF, rdi"]


def test_a_word_of_a_library_is_found_through_the_got():
    lines = _body(_find("p", "library") + "  %a = load i64, ptr %p\n  ret i64 %a\n")
    assert any("library@gottpoff[rip]" in line for line in lines)
    assert not any("library@TPOFF" in line for line in lines)


def test_the_word_is_named_across_blocks_and_calls():
    lines = _body(
        _find("p") + "  %a = load i64, ptr %p\n  %c = icmp eq i64 %a, 0\n  br i1 %c, label %no, label %yes\n"
        "yes:\n  call void @work(ptr null)\n  %b = load i64, ptr %p\n  ret i64 %b\n"
        "no:\n  store i64 1, ptr %p\n  ret i64 0\n")
    assert len(_thread(lines)) == 3 and all("fs:own@TPOFF" in line for line in _thread(lines))
    # No register has to outlast the call.
    assert not any(re.search(r"push r(bx|1[2-5])", line) for line in lines)


def test_an_address_that_is_passed_on_is_computed_once():
    lines = _body(_find("p") + "  %a = load i64, ptr %p\n  call void @work(ptr %p)\n  ret i64 %a\n")
    assert [line for line in lines if "TPOFF" in line] == [
        line for line in lines if re.fullmatch(r"add r\w+, OFFSET FLAT:own@TPOFF", line)]
    assert sum("fs:0" in line for line in lines) == 1


def test_an_address_that_is_stored_is_a_value():
    lines = _body(_find("p") + "  store ptr %p, ptr %p\n  ret i64 0\n")
    assert not any("fs:own" in line for line in lines)


def test_a_word_is_changed_in_its_place():
    lines = _body(_find("p") + "  %a = load i64, ptr %p\n  %b = add i64 %a, 1\n" + _find("q")
                  + "  store i64 %b, ptr %q\n  ret i64 0\n")
    assert _thread(lines) == ["add QWORD PTR fs:own@TPOFF, 1"]


def test_a_constant_step_from_the_name_is_an_address():
    lines = _body("  %p = getelementptr ptr, ptr @own, i64 0\n  %a = load i64, ptr %p\n"
                  "  %q = getelementptr i8, ptr @block, i64 24\n  store i64 %a, ptr %q\n"
                  "  %r = getelementptr i64, ptr @block, i64 -1\n  store i32 7, ptr %r\n  ret i64 0\n")
    assert _thread(lines) == [
        "mov rax, QWORD PTR fs:own@TPOFF", "mov QWORD PTR fs:block@TPOFF + 24, rax",
        "mov DWORD PTR fs:block@TPOFF - 8, 7"]


def test_two_words_are_not_taken_for_one():
    lines = _body(_find("p") + "  %a = load i64, ptr %p\n  %b = add i64 %a, 1\n" + _find("q", "image")
                  + "  store i64 %b, ptr %q\n  ret i64 0\n")
    assert _thread(lines) == ["mov rax, QWORD PTR fs:own@TPOFF", "mov QWORD PTR fs:image@TPOFF, rax"]


def test_relocations():
    text = (LINUX + GLOBALS + "define i64 @f() {\nentry:\n" + _find("p") + "  %a = load i64, ptr %p\n"
            "  %q = getelementptr i8, ptr @block, i64 24\n  store i64 %a, ptr %q\n  ret i64 %a\n}\n")
    text_section, = [section for section in assemble(emit_x86_64_linux_asm(text), "x86_64-unknown-linux-gnu").sections
                     if section.name == ".text"]
    assert [(item.type, item.addend) for item in text_section.relocations] == [
        (R_X86_64_TPOFF32, 0), (R_X86_64_TPOFF32, 24)]
