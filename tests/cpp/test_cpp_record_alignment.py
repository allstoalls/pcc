"""N4659 [dcl.align], [class] and [expr.alignof] for named record definitions."""

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.size_queries import object_layout
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TARGET
from tests.cpp.test_cpp_public_driver import compile_cpp


PROGRAM = """
struct alignas(16) Pair {
    unsigned long long lo;
    unsigned long long hi;
};
struct alignas(16) Byte { unsigned char x; };
struct alignas(16) Tag {};
struct TagChild : Tag {};
struct Payload : TagChild { int data; };
struct Frame { char tag; Pair pair; char last; };
unsigned long long address(const void *p) {
    unsigned long long n = 0;
    __builtin_memcpy(&n, &p, sizeof(p));
    return n;
}
int cpp_test_entry() {
    Frame frame;
    Byte items[3];
    Payload data;
    data.data = 2;
    if (alignof(Payload) != 16 || sizeof(Payload) != 16) return 8;
    if (address(&data) != address(&data.data) || address(&data) % 16) return 9;
    frame.pair.lo = 7;
    frame.pair.hi = 35;
    items[1].x = 2;
    if (alignof(Pair) != 16 || sizeof(Pair) != 16 || sizeof(Byte) != 16) return 1;
    if (alignof(Frame) != 16 || sizeof(Frame) != 48) return 2;
    if (address(&frame.pair) % 16 || address(&items[0]) % 16) return 3;
    if (address(&frame.pair) - address(&frame) != 16) return 4;
    if (address(&frame.last) - address(&frame) != 32) return 5;
    if (address(&items[2]) - address(&items[1]) != 16) return 6;
    if (sizeof(items) != 48 || items[1].x != 2) return 7;
    return int(frame.pair.lo + frame.pair.hi);
}
"""


@pytest.mark.parametrize("target", [
    TARGET, "aarch64-unknown-linux-gnu", "arm64-apple-darwin", "x86_64-pc-windows-msvc",
])
def test_aligned_classes_have_one_layout_for_arrays_and_nested_records(target):
    parser = CppParser(target_triple=target)
    parser.parse("""
        struct Forward;
        struct alignas(16) Forward { char v; };
        struct Forward;
        struct alignas(0) Zero { char v; };
        class alignas(unsigned long long) Empty {};
        struct Derived : Empty { int n; };
        struct alignas(2) alignas(2 * 8) Strong { int n; };
        struct Holder { char a; Strong r; char b; };
        union alignas(16) Cell { int x; char y; };
        struct alignas(16) First;
        struct alignas(16) First { int x; };
    """, "layout.cpp")
    for name, size, align in (
        ("Forward", 16, 16), ("Zero", 1, 1), ("Empty", 8, 8), ("Derived", 8, 8),
        ("Strong", 16, 16), ("Holder", 48, 16), ("Cell", 16, 16),
        ("First", 16, 16),
    ):
        dtype = parser.scope.names[name].dtype
        layout = object_layout(dtype, parser.types, dtype.coord)
        assert (layout.size, layout.alignment) == (size, align), name


@pytest.mark.parametrize("source", [
    "struct alignas(3) A { char v; };",
    "struct alignas(-1) A { char v; };",
    "struct alignas(1) A { int v; };",
    "struct alignas(16) A {}; struct alignas(8) B : A { int n; };",
    "struct alignas(0.0) A { char v; };",
    "int n; struct alignas(n) A { char v; };",
    "struct alignas(16) A; struct alignas(8) A {char v;};",
    "struct alignas(16) A; struct A {char v;};",
    "struct A {char v;}; struct alignas(16) A;",
    "struct alignas(void) A {char v;};",
])
def test_bad_record_alignment_is_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser(target_triple=TARGET).parse(source, "invalid.cpp")


def test_aligned_record_public_compilation_is_stable():
    source = PROGRAM + "\nint main() { return cpp_test_entry(); }"
    assert compile_cpp(source) == compile_cpp(source)


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_owned_addresses_member_offsets_and_array_stride(tmp_path, monkeypatch):
    assert run_owned_cpp((("layout.cpp", PROGRAM),), tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_addresses_member_offsets_and_array_stride(tmp_path):
    assert run_reference_cpp((("layout.cpp", PROGRAM),), tmp_path) == 42
