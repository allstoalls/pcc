"""C++17 [cinttypes.syn], [depr.c.headers], C11 7.8 and 7.27."""

import pytest

from pcc.frontends.cpp import CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE,
    TARGET,
    UNAVAILABLE,
    run_owned_cpp,
    run_reference_cpp,
)


LINUX = "x86_64-unknown-linux-gnu"
ARM_LINUX = "aarch64-unknown-linux-gnu"
WIN64 = "x86_64-pc-windows-msvc"


@pytest.mark.parametrize("target", [LINUX, ARM_LINUX, TARGET, WIN64])
@pytest.mark.parametrize("header", ["inttypes.h", "cinttypes"])
def test_integer_format_macros_follow_the_target_typedefs(target, header):
    exact = "ll" if target in (TARGET, WIN64) else "l"
    widest = "ll" if target == WIN64 else "l"
    source = [f"#include <{header}>", f"#include <{header}>"]
    expected = {}
    for family, conversions in (("PRI", "diouxX"), ("SCN", "dioux")):
        prefixes = {"8": "", "16": "", "32": "", "64": exact}
        if family == "SCN":
            prefixes.update({"8": "hh", "16": "h"})
        groups = {kind + bits: prefix for kind in ("", "LEAST", "FAST")
                  for bits, prefix in prefixes.items()}
        if target in (LINUX, ARM_LINUX):
            groups.update({"FAST16": "l", "FAST32": "l"})  # glibc's types are the machine word
        groups.update({"PTR": widest, "MAX": widest})
        for conversion in conversions:
            for group, prefix in groups.items():
                name = family + conversion + group
                source.append("check_" + name + " " + name)
                expected["check_" + name] = prefix + conversion
    text = preprocess_cpp("\n".join(source) + "\n", target_triple=target)
    actual = {}
    for line in text.splitlines():
        if line.startswith("check_"):
            key, value = line.split(maxsplit=1)
            actual[key] = value.replace('"', "").replace(" ", "")
    assert actual == expected


@pytest.mark.parametrize("target", [LINUX, ARM_LINUX, TARGET, WIN64])
def test_intmax_c_library_names_refer_to_one_declaration(target):
    source = "#include <inttypes.h>\n#include <cinttypes>\n#include <cstdlib>\n"
    parser = CppParser(target_triple=target)
    parser.parse(preprocess_cpp(source, target_triple=target), "names.cpp")
    names = parser.scope.names
    standard = names["std"].namespace_scope.names
    for name in ("imaxabs", "imaxdiv", "strtoimax", "strtoumax", "wcstoimax", "wcstoumax"):
        symbol = names[name].overloads[0]
        assert standard[name].overloads[0] is symbol
        assert symbol.c_name == name and symbol.language_linkage == "C"
        assert not symbol.defined
    assert names["imaxdiv_t"].dtype == standard["imaxdiv_t"].dtype


@pytest.mark.parametrize("target", [LINUX, ARM_LINUX, TARGET])
@pytest.mark.parametrize("first,second", [("time.h", "ctime"), ("ctime", "time.h")])
def test_time_header_shares_the_same_types_and_functions(target, first, second):
    source = f"#include <{first}>\n#include <{second}>\n#include <{first}>\n"
    parser = CppParser(target_triple=target)
    parser.parse(preprocess_cpp(source, target_triple=target), "time.cpp")
    names = parser.scope.names
    standard = names["std"].namespace_scope.names
    for name in ("time_t", "clock_t", "tm", "timespec"):
        assert names[name].dtype == standard[name].dtype
    for name in ("time", "clock", "mktime", "strftime"):
        assert names[name].overloads[0] is standard[name].overloads[0]


PROGRAM = r"""
#include <time.h>
#include <inttypes.h>
#include <cinttypes>
#include <cstdio>
#include <cstring>
int cpp_test_entry() {
    char text[80];
    int64_t value = -4294967297LL;
    std::uintmax_t mask = 0x123456789ULL;
    int count = std::snprintf(text, sizeof(text), "%" PRId64 "/%" PRIxMAX, value, mask);
    if (count != 21 || std::strcmp(text, "-4294967297/123456789")) return 1;
    int64_t read_value = 0;
    uintmax_t read_mask = 0;
    if (std::sscanf(text, "%" SCNd64 "/%" SCNxMAX, &read_value, &read_mask) != 2) return 2;
    if (value != read_value || mask != read_mask) return 3;
    time_t seconds = 9;
    return int(seconds + 33);
}
"""


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_integer_formats_execute_with_the_owned_toolchain(tmp_path, monkeypatch):
    text = preprocess_cpp(PROGRAM, target_triple=TARGET, source_name="formats.cpp")
    assert run_owned_cpp((("formats.cpp", text),), tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_integer_formats_execute_with_the_cpp17_reference(tmp_path):
    assert run_reference_cpp((("formats.cpp", PROGRAM),), tmp_path) == 42
