"""Instruction selection, frames and calls of the typed x86-64 route."""

import re

import pytest

from pcc.backend.self_backend_x86_64_linux import emit_x86_64_linux_asm
from pcc.backend.self_backend_x86_64_windows import emit_x86_64_windows_asm

LINUX, WINDOWS = "x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"
BOTH = pytest.mark.parametrize("target", (LINUX, WINDOWS))
DECLARATIONS = """@counter = global i64 0, align 8
@local = thread_local global i64 0, align 8
declare ptr @llvm.threadlocal.address.p0(ptr)
declare void @llvm.memset.p0.i64(ptr, i8, i64, i1)
declare i64 @other(i64)
declare i64 @many(i64, i64, i64, i64, i64, i64)
"""


@pytest.fixture(autouse=True)
def _typed_route(monkeypatch):
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "1")
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT", "1")


def _body(target, function):
    """The instructions of the only function defined in ``function``."""
    emit = emit_x86_64_windows_asm if target == WINDOWS else emit_x86_64_linux_asm
    text = emit(f'target triple = "{target}"\n' + DECLARATIONS + function)
    name = re.search(r"define \w+ @(\w+)\(", function)[1]
    lines = text.splitlines()
    lines = lines[lines.index(name + ":") + 1:]
    end = next(index for index, line in enumerate(lines) if line.startswith(".size " + name))
    return [line.strip() for line in lines[:end] if line.startswith("  ") and not line.strip().startswith(".")]


@BOTH
def test_leaf_function_has_no_frame(target):
    body = _body(target, """define i64 @leaf(i64 %a, i64 %b) {
entry:
  %r = add i64 %a, %b
  ret i64 %r
}
""")
    first, second = ("rcx", "rdx") if target == WINDOWS else ("rdi", "rsi")
    assert body == [f"lea rax, [{first} + {second}]", "ret"]


@BOTH
def test_a_part_of_a_stack_cell_needs_no_register(target):
    """Its address is a constant distance from the frame pointer, also past a
    call and as an argument, so nothing keeps it (pcc/proof/frame_part.py)."""
    body = _body(target, """define i64 @parts(i64 %a) {
entry:
  %cells = alloca [4 x i64], align 8
  %second = getelementptr [4 x i64], ptr %cells, i64 0, i64 1
  %third = getelementptr i8, ptr %second, i64 8
  store i64 %a, ptr %second, align 8
  store i64 7, ptr %third, align 8
  %number = ptrtoint ptr %third to i64
  %r = call i64 @other(i64 %number)
  %x = load i64, ptr %second, align 8
  %y = load i64, ptr %third, align 8
  %s = add i64 %x, %y
  %t = add i64 %s, %r
  ret i64 %t
}
""")
    assert not [line for line in body if line.startswith("push") and line != "push rbp"], body
    stores = [line for line in body if re.match(r"mov QWORD PTR \[rbp - \d+\], ", line) and not line.endswith("], 0")]
    second, third = (int(re.search(r"rbp - (\d+)", line)[1]) for line in stores)
    assert third == second - 8
    before, after = body[:body.index("call other")], body[body.index("call other"):]
    named = [line for line in body if line.startswith("lea") and "[rbp" in line]
    assert len(named) == 1 and named[0] in before and named[0].endswith(f", [rbp - {third}]"), named
    for place in (second, third):
        assert any(f"[rbp - {place}]" in line for line in after), after


@BOTH
def test_a_part_that_is_outside_its_cell_is_computed(target):
    body = _body(target, """define i64 @outside(i64 %a) {
entry:
  %cells = alloca [2 x i64], align 8
  store i64 %a, ptr %cells, align 8
  %past = getelementptr [2 x i64], ptr %cells, i64 1
  %number = ptrtoint ptr %past to i64
  %r = call i64 @other(i64 %number)
  ret i64 %r
}
""")
    assert any(line.startswith(("lea", "add")) for line in body), body


@BOTH
def test_field_access_folds_into_the_memory_operand(target):
    body = _body(target, """define i64 @field(ptr %object) {
entry:
  %slot = getelementptr i8, ptr %object, i64 24
  %number = ptrtoint ptr %slot to i64
  %again = inttoptr i64 %number to ptr
  %value = load i32, ptr %again, align 4
  %wide = sext i32 %value to i64
  ret i64 %wide
}
""")
    base = "rcx" if target == WINDOWS else "rdi"
    assert body == [f"movsxd rax, DWORD PTR [{base} + 24]", "ret"]


@BOTH
def test_bit_test_and_loaded_comparison_need_no_scratch_value(target):
    base, low, other = ("rcx", "cl", "rdx") if target == WINDOWS else ("rdi", "dil", "rsi")
    body = _body(target, """define i64 @bit(i64 %flags) {
entry:
  %bit = and i64 %flags, 4
  %clear = icmp eq i64 %bit, 0
  br i1 %clear, label %no, label %yes
yes:
  ret i64 1
no:
  ret i64 2
}
""")
    assert body[0] == f"test {low}, 4"
    assert not any(line.startswith(("and ", "set", "cmp ")) for line in body)
    body = _body(target, """define i64 @same(ptr %object, i64 %want) {
entry:
  %have = load i64, ptr %object, align 8
  %equal = icmp eq i64 %have, %want
  br i1 %equal, label %yes, label %no
yes:
  ret i64 1
no:
  ret i64 2
}
""")
    assert body[0] == f"cmp QWORD PTR [{base}], {other}"


@BOTH
def test_load_is_not_moved_across_a_call_or_store(target):
    body = _body(target, """define i64 @reload(ptr %object, i64 %want) {
entry:
  %have = load i64, ptr %object, align 8
  %ignored = call i64 @other(i64 %want)
  %equal = icmp eq i64 %have, %want
  br i1 %equal, label %yes, label %no
yes:
  ret i64 1
no:
  ret i64 2
}
""")
    call = body.index("call other")
    loads = [index for index, line in enumerate(body) if re.fullmatch(r"mov r\w+, QWORD PTR \[r(cx|di|bx|si|1\d)\]", line)]
    assert loads and loads[0] < call
    body = _body(target, """define i64 @stored(ptr %object, ptr %alias, i64 %want) {
entry:
  %have = load i64, ptr %object, align 8
  store i64 %want, ptr %alias, align 8
  %equal = icmp eq i64 %have, %want
  %result = zext i1 %equal to i64
  ret i64 %result
}
""")
    store = next(index for index, line in enumerate(body) if line.startswith("mov QWORD PTR ["))
    assert any(re.match(r"mov r\w+, QWORD PTR \[", line) for line in body[:store])


@BOTH
def test_call_in_return_position_is_a_jump(target):
    body = _body(target, """define i64 @forward(i64 %a, i64 %b) {
entry:
  %sum = add i64 %a, %b
  %result = call i64 @other(i64 %sum)
  ret i64 %result
}
""")
    assert body[-1] == "jmp other"
    assert not any(line.startswith(("call ", "push ", "sub rsp")) for line in body)


def test_call_with_stack_arguments_keeps_its_frame_on_windows():
    function = """define i64 @spread(i64 %a) {
entry:
  %result = call i64 @many(i64 %a, i64 1, i64 2, i64 3, i64 4, i64 5)
  ret i64 %result
}
"""
    # Six register arguments on Linux; two of them are on the stack on Windows,
    # above the 32 bytes of home space the caller owns.
    assert _body(LINUX, function)[-1] == "jmp many"
    body = _body(WINDOWS, function)
    assert "call many" in body and body[-1] == "ret"
    assert "mov QWORD PTR [rsp + 32], 4" in body and "mov QWORD PTR [rsp + 40], 5" in body


@BOTH
def test_thread_local_address_needs_no_extra_register(target):
    body = _body(target, """define i64 @bump() {
entry:
  %cell = call ptr @llvm.threadlocal.address.p0(ptr @local)
  %old = load i64, ptr %cell, align 8
  %new = add i64 %old, 1
  store i64 %new, ptr %cell, align 8
  ret i64 %new
}
""")
    assert not any("rsp" in line or "rbp" in line for line in body), body
    if target == WINDOWS:
        assert sum("gs:88" in line for line in body) == 1
    else:
        # The two instructions name the word (tests/python/test_x86_thread_words.py).
        assert body == ["mov rax, QWORD PTR fs:local@TPOFF", "add rax, 1", "mov QWORD PTR fs:local@TPOFF, rax", "ret"]


@BOTH
def test_unused_atomic_result_becomes_a_locked_instruction(target):
    body = _body(target, """define i64 @count(i64 %by) {
entry:
  %old = atomicrmw add ptr @counter, i64 %by seq_cst
  ret i64 0
}
""")
    register = "rcx" if target == WINDOWS else "rdi"
    assert f"lock add QWORD PTR counter[rip], {register}" in body
    assert not any("xadd" in line for line in body)


@BOTH
def test_only_used_registers_are_saved(target):
    body = _body(target, """define i64 @across(i64 %a) {
entry:
  %one = call i64 @other(i64 %a)
  %two = add i64 %one, %a
  ret i64 %two
}
""")
    saved = {match[1] for line in body
             if (match := re.fullmatch(r"mov QWORD PTR \[rsp \+ \d+\], (r\w+)", line))}
    saved |= {match[1] for line in body if (match := re.fullmatch(r"push (r\w+)", line))} - {"rbp"}
    assert len(saved) == 1


@BOTH
def test_narrowed_constant_keeps_its_low_bits(target):
    body = _body(target, """define i64 @narrow(i64 %a) {
entry:
  %byte = trunc i64 25116 to i8
  %wide = zext i8 %byte to i64
  %half = trunc i64 6993130488659209257 to i16
  %more = sext i16 %half to i64
  %sum = add i64 %wide, %more
  ret i64 %sum
}
""")
    assert not any("25116" in line or "6993130488659209257" in line for line in body)


@BOTH
def test_item_of_a_global_is_reached_from_the_instruction(target):
    body = _body(target, """@items = external global [512 x i64]
define i64 @third() {
entry:
  %value = load i64, ptr getelementptr inbounds ([512 x i64], ptr @items, i64 0, i64 2), align 8
  store i64 9, ptr getelementptr inbounds ([512 x i64], ptr @items, i64 0, i64 300), align 8
  ret i64 %value
}
""")
    assert body == ["mov rax, QWORD PTR items[rip + 16]", "mov QWORD PTR items[rip + 2400], 9", "ret"]


@BOTH
def test_store_right_before_another_of_the_same_place_is_left_out(target):
    def stores(first, second, between=""):
        body = _body(target, f"""define void @set(ptr %object, i8 %value) {{
entry:
  store {first}
{between}  store {second}
  ret void
}}
""")
        return [line for line in body if "[" in line]

    base, low = ("rcx", "dl") if target == WINDOWS else ("rdi", "sil")
    place = f"BYTE PTR [{base}]"
    assert stores("i8 0, ptr %object", "i8 1, ptr %object") == [f"mov {place}, 1"]
    assert stores("i8 0, ptr %object", "i8 %value, ptr %object") == [f"mov {place}, {low}"]
    # Another width, another place, a volatile store or a read keeps both.
    assert len(stores("i8 0, ptr %object", "i32 1, ptr %object, align 1")) == 2
    assert len(stores("volatile i8 0, ptr %object", "i8 1, ptr %object")) == 2
    assert len(stores("i8 0, ptr %object", "volatile i8 1, ptr %object")) == 2
    assert len(stores("i8 0, ptr %object", "i8 1, ptr %object",
                      "  %seen = load i8, ptr %object\n  store i8 %seen, ptr @counter\n")) == 4


@BOTH
def test_a_dead_pointer_is_cleared_without_touching_flags_that_are_read(target):
    body = _body(target, """define i64 @lost(ptr %left, ptr %right) {
entry:
  %first = call i64 @other(i64 1)
  %same = icmp eq ptr %left, %right
  br i1 %same, label %yes, label %no
yes:
  %again = call i64 @other(i64 2)
  ret i64 %again
no:
  %last = call i64 @other(i64 0)
  ret i64 %last
}
""")
    tests = [index for index, line in enumerate(body) if line.startswith("cmp ")]
    assert len(tests) == 1
    branch = next(index for index in range(tests[0], len(body)) if body[index].startswith("j"))
    # Between the test and its branch the pointers are cleared by moves.
    assert all(line.startswith("mov ") for line in body[tests[0] + 1:branch]), body
    # The argument 0 of the last call takes the shorter form.
    argument = "ecx" if target == WINDOWS else "edi"
    assert f"xor {argument}, {argument}" in body, body


@BOTH
def test_an_address_computes_its_index(target):
    # [object + index * 8 + 104], read, changed and written back by one instruction.
    body = _body(target, """define void @count(ptr %object, i64 %index) {
entry:
  %scaled = shl i64 %index, 3
  %offset = add i64 %scaled, 104
  %place = getelementptr i8, ptr %object, i64 %offset
  %old = load i64, ptr %place, align 8
  %new = add i64 %old, 1
  %again = getelementptr i8, ptr %object, i64 %offset
  store i64 %new, ptr %again, align 8
  ret void
}
""")
    base, index = ("rcx", "rdx") if target == WINDOWS else ("rdi", "rsi")
    assert body == [f"add QWORD PTR [{base} + {index}*8 + 104], 1", "ret"]


@BOTH
def test_a_word_is_not_changed_in_place_across_a_store(target):
    body = _body(target, """define void @between(ptr %object, ptr %other) {
entry:
  %old = load i64, ptr %object, align 8
  %new = add i64 %old, 1
  store i64 7, ptr %other, align 8
  store i64 %new, ptr %object, align 8
  ret void
}
""")
    assert not any(line.startswith("add QWORD PTR") for line in body), body
    assert [line.split(" ")[0] for line in body] == ["mov", "add", "mov", "mov", "ret"], body


@BOTH
def test_a_number_that_is_also_widened_is_read_wide(target):
    body = _body(target, """define i64 @tag(ptr %object) {
entry:
  %tag = load i32, ptr %object, align 4
  %wide = sext i32 %tag to i64
  %known = icmp eq i32 %tag, 32
  %bit = zext i1 %known to i64
  %sum = add i64 %wide, %bit
  ret i64 %sum
}
""")
    reads = [line for line in body if "[" in line]
    assert len(reads) == 1 and reads[0].startswith("movsxd "), body
    assert not any(line.startswith("movsxd") and "[" not in line for line in body), body


@BOTH
def test_a_number_with_a_reader_elsewhere_keeps_its_own_register(target):
    body = _body(target, """define i32 @tag(ptr %object, i64 %limit) {
entry:
  %tag = load i32, ptr %object, align 4
  %wide = sext i32 %tag to i64
  %above = icmp sgt i64 %wide, %limit
  br i1 %above, label %yes, label %no
yes:
  ret i32 %tag
no:
  ret i32 0
}
""")
    assert any(re.match(r"mov (e\w+|r\d+d), DWORD PTR", line) for line in body), body
    assert "ret" in body
