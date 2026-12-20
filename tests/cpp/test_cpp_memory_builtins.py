"""GNU memory builtins with the C++17 [cstring.syn] conversions and results."""

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TARGET
from tests.cpp.test_cpp_public_driver import compile_cpp


PROGRAM = """
int dst_calls;
int src_calls;
int size_calls;
unsigned char *out(unsigned char *p) { ++dst_calls; return p; }
const unsigned char *in(const unsigned char *p) { ++src_calls; return p; }
unsigned long count() { ++size_calls; return 4; }
void copy_bytes(const void *__restrict__ from, void *__restrict__ to, unsigned long n) {
    __builtin_memcpy(to, from, n);
}
int cpp_test_entry() {
    // A user local cannot shadow an explicitly selected builtin.
    int memcpy = 1;
    unsigned char src[4] = {42, 255, 3, 4};
    unsigned char dst[6] = {0, 0, 0, 0, 0, 0};
    if (__builtin_memcpy(out(dst), in(src), count()) != dst) return 1;
    if (dst_calls != 1 || src_calls != 1 || size_calls != 1) return 2;
    if (__builtin_memcmp(dst, src, 4) != 0) return 3;
    if (__builtin_memmove(dst + 1, dst, count()) != dst + 1) return 4;
    if (dst[2] != 255 || dst[1] != 42 || dst[4] != 4) return 5;
    if (__builtin_memset(dst + 2, 511, 2) != dst + 2) return 6;
    if (dst[3] != 255 || dst[4] != 4 || size_calls != 2) return 7;
    if (__builtin_memcmp(dst + 2, src, 1) <= 0) return 8;
    copy_bytes(src, dst + 2, 4);
    return dst[2] + memcpy - 1;
}
"""


@pytest.mark.parametrize("call", [
    "__builtin_memcpy(p, q)",
    "__builtin_memmove(q, p, 4)",
    "__builtin_memset(p, q, 4)",
    "__builtin_memcpy(p, 42, 4)",
    "__builtin_memcmp(q, q, p)",
    "__builtin_memcmp(q, q, 2, 4)",
])
def test_invalid_memory_builtin_calls_are_rejected_before_emission(call):
    with pytest.raises(CppDiagnostic) as exc:
        CppParser(target_triple=TARGET).parse(
            "void f(void *p, const void *q) { " + call + "; }", "bad.cpp"
        )
    assert exc.value.code in {"cpp.no-matching-function", "cpp.invalid-conversion"}


@pytest.mark.parametrize("header", ["", "#include <cstring>\n", "#include <string.h>\n"])
def test_memory_builtins_do_not_require_an_implicit_return_type(header):
    unit = header + """
const void *read_back(void *p, const void *q, unsigned long n) {
    return __builtin_memcpy(p, q, n);
}
int compare(const void *p, const void *q, unsigned long n) {
    return __builtin_memcmp(p, q, n);
}
"""
    ir = compile_cpp(unit, "raw.cpp")[0][1]
    assert "__builtin_mem" not in ir
    assert "call ptr " in ir and "@memcpy(" in ir
    assert "call i32 " in ir and "@memcmp(" in ir


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_memory_builtins_execute_on_the_owned_toolchain(tmp_path, monkeypatch):
    assert run_owned_cpp((("memory.cpp", PROGRAM),), tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_memory_builtins_execute_on_the_reference(tmp_path):
    assert run_reference_cpp((("memory.cpp", PROGRAM),), tmp_path) == 42
