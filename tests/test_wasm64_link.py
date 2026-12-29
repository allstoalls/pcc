"""The owned wasm64 linker: symbols, archives, tables, constructors and errors.

Reference: WebAssembly Core 3.0 for modules, the tool conventions' "Linking"
document for relocatable objects.
"""

import pytest

from pcc.backend.ar_writer import write_archive
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.wasm64_link import CONSTRUCTORS, WasmLinkError, archive_definitions, link_wasm64
from tests.wasm64_host import UNAVAILABLE, call_exports

TARGET = "wasm64-unknown-unknown"
needs_engine = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)


def compiled(name, text):
    return name, emit_owned_object(f'target triple = "{TARGET}"\n' + text, TARGET)


@needs_engine
def test_objects_share_functions_and_data(tmp_path):
    module = link_wasm64([
        compiled("a", """
@shared = external global i64
declare i64 @twice(i64)
define i64 @main(i64 %x) {
  %y = call i64 @twice(i64 %x)
  %old = load i64, ptr @shared
  %new = add i64 %old, %y
  store i64 %new, ptr @shared
  ret i64 %new
}
"""),
        compiled("b", """
@shared = global i64 100
@hidden = internal global i64 7
define internal i64 @helper(i64 %x) {
  %h = load i64, ptr @hidden
  %r = add i64 %x, %h
  ret i64 %r
}
define i64 @twice(i64 %x) {
  %t = call i64 @helper(i64 %x)
  %r = add i64 %t, %x
  ret i64 %r
}
"""),
        # Local names do not meet across objects.
        compiled("c", """
@hidden = internal global i64 9
define internal i64 @helper(i64 %x) {
  ret i64 %x
}
define i64 @other() {
  %a = call i64 @helper(i64 1)
  %h = load i64, ptr @hidden
  %r = add i64 %a, %h
  ret i64 %r
}
""")], ["main", "other"])
    assert call_exports(module, [("main", [5]), ("main", [1]), ("other", [])], tmp_path) == [117, 126, 10]


@needs_engine
def test_function_pointers_in_data_name_table_entries(tmp_path):
    module = link_wasm64([compiled("a", """
@table = constant [2 x ptr] [ptr @plus, ptr @minus]
@null = global ptr null
define internal i64 @plus(i64 %a, i64 %b) {
  %r = add i64 %a, %b
  ret i64 %r
}
define internal i64 @minus(i64 %a, i64 %b) {
  %r = sub i64 %a, %b
  ret i64 %r
}
define i64 @call(i64 %which, i64 %a, i64 %b) {
  %slot = getelementptr [2 x ptr], ptr @table, i64 0, i64 %which
  %f = load ptr, ptr %slot
  %r = call i64 %f(i64 %a, i64 %b)
  ret i64 %r
}
define i64 @null_call() {
  %f = load ptr, ptr @null
  %r = call i64 %f(i64 1, i64 2)
  ret i64 %r
}
""")], ["call", "null_call"])
    plus, minus, null = call_exports(module, [("call", [0, 9, 4]), ("call", [1, 9, 4]), ("null_call", [])], tmp_path)
    assert (plus, minus) == (13, 5)
    # Entry 0 stays empty, so that calling a null pointer ends the program.
    assert isinstance(null, str) and null.startswith("trap")


@needs_engine
def test_archive_members_load_on_demand(tmp_path):
    needed = compiled("needed.o", "define i64 @wanted() {\n  ret i64 41\n}\n")
    # This one would clash with the program and lacks a function of its own.
    unused = compiled("unused.o", """
declare void @nowhere()
define i64 @main() {
  call void @nowhere()
  ret i64 0
}
define i64 @unwanted() {
  ret i64 0
}
""")
    archive = write_archive([needed, unused])
    definitions = archive_definitions(archive)
    assert {name: member for name, (member, _) in definitions.items()} == {
        "wanted": "needed.o", "main": "unused.o", "unwanted": "unused.o"}
    program = compiled("a", """
declare i64 @wanted()
define i64 @main() {
  %v = call i64 @wanted()
  %r = add i64 %v, 1
  ret i64 %r
}
""")
    module = link_wasm64([program], ["main"], archive=definitions, host_functions=frozenset())
    assert call_exports(module, [("main", [])], tmp_path) == [42]


@needs_engine
def test_constructors_run_by_priority(tmp_path):
    text = """
@log = global i64 0
define internal void @note(i64 %digit) {
  %old = load i64, ptr @log
  %shifted = mul i64 %old, 10
  %new = add i64 %shifted, %digit
  store i64 %new, ptr @log
  ret void
}
define internal void @late() {
  call void @note(i64 2)
  ret void
}
define internal void @early() {
  call void @note(i64 1)
  ret void
}
@llvm.global_ctors = appending global [2 x { i32, ptr, ptr }] [{ i32, ptr, ptr } { i32 65535, ptr @late, ptr null }, { i32, ptr, ptr } { i32 101, ptr @early, ptr null }]
define i64 @read() {
  %v = load i64, ptr @log
  ret i64 %v
}
"""
    module = link_wasm64([compiled("a", text)], ["read", CONSTRUCTORS])
    assert call_exports(module, [("read", []), (CONSTRUCTORS, []), ("read", [])], tmp_path)[2] == 12


def test_a_weak_definition_gives_way(tmp_path):
    weak = compiled("weak", "define weak i64 @f() {\n  ret i64 1\n}\n")
    strong = compiled("strong", "define i64 @f() {\n  ret i64 2\n}\n")
    for order in ([weak, strong], [strong, weak]):
        module = link_wasm64(order, ["f"], names=False)
        # i64.const 2; the weak body is not in the module at all.
        assert b"\x42\x02" in module and b"\x42\x01\x0b" not in module.split(b"__indirect_function_table")[1]


def test_unused_functions_and_data_are_left_out():
    text = """
@used = constant [4 x i8] c"used"
@dead = constant [4 x i8] c"dead"
define ptr @kept() {
  ret ptr @used
}
define ptr @dropped() {
  ret ptr @dead
}
"""
    module = link_wasm64([compiled("a", text)], ["kept"])
    assert b"used" in module and b"dead" not in module and b"dropped" not in module


@pytest.mark.parametrize("text, wanted", [
    ("declare void @gone()\ndefine void @main() {\n  call void @gone()\n  ret void\n}\n", "undefined functions: gone"),
    ("@gone = external global i64\ndefine i64 @main() {\n  %v = load i64, ptr @gone\n  ret i64 %v\n}\n",
     "undefined data symbols: gone"),
    ("define void @other() {\n  ret void\n}\n", "exported function main is undefined"),
])
def test_what_is_missing_has_a_name(text, wanted):
    with pytest.raises(WasmLinkError, match=wanted):
        link_wasm64([compiled("a", text)], ["main"], host_functions=frozenset(("pcc_host_syscall",)))


def test_two_definitions_are_an_error():
    text = "define void @main() {\n  ret void\n}\n"
    with pytest.raises(WasmLinkError, match="main"):
        link_wasm64([compiled("a", text), compiled("b", text)], ["main"])
