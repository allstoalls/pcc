"""Owned string scanner: exact ABI, bounded fields and native C execution."""
from pathlib import Path
import re
import subprocess

import pytest

from pcc.frontends.python.pipeline_freestanding import freestanding_allowed_external_symbols
from tests.owned_runtime_c_fixture import runtime_ir, link_c_harness, runtime_member, object_symbols

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "pcc/runtime/py/freestanding_scan.py"


@pytest.mark.parametrize("target", (
    "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
    "arm64-apple-darwin", "x86_64-pc-windows-msvc",
))
def test_scan_exact_variadic_and_borrowed_cursor_abi(tmp_path, target):
    text = runtime_ir(SOURCE, tmp_path/"scan.ll", target).read_text()
    for symbol, expected in (("sscanf", ["ptr", "ptr", "..."]),
                             ("vsscanf", ["ptr", "ptr", "ptr"])):
        match = re.search(r"^define (?:external )?i32 @" + symbol + r"\(([^\n]*)\)", text, re.M)
        assert match, symbol
        assert [arg.strip().split()[0] for arg in match[1].split(",")] == expected
    assert "@pcc_strtoint_parse" in text and "@pcc_numeric_scan_double" in text
    from pcc.frontends.python.runtime_object_step import emit_runtime_object
    obj = tmp_path / "scan.o"
    obj.write_bytes(emit_runtime_object(text, target, SOURCE.stem))
    names = object_symbols(obj).stdout.splitlines()
    for symbol in ("sscanf", "vsscanf"):
        assert any(line.endswith(" T " + symbol) or line.endswith(" T _" + symbol) for line in names)


def test_scan_private_abi_is_exact():
    source=SOURCE.read_text()
    allowed=freestanding_allowed_external_symbols(source)
    assert {"pcc_strtoint_parse", "pcc_numeric_scan_double"} <= allowed
    wrong=source.replace('(c_ptr, c_ptr, c_int64, c_int64, c_int64), c_int64',
                         '(c_ptr, c_ptr, c_int32, c_int64, c_int64), c_int64')
    assert "pcc_strtoint_parse" not in freestanding_allowed_external_symbols(wrong)
    public=source.replace('"pcc_numeric_scan_double"', '"strtod"')
    assert "strtod" not in freestanding_allowed_external_symbols(public)


PROGRAM = r'''
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <stdint.h>
extern int vsscanf(const char *, const char *, va_list);
static int scan(const char *text, const char *format, ...) {
    va_list args;
    va_start(args, format);
    int count = vsscanf(text, format, args);
    va_end(args);
    return count;
}
int main(void) {
    int a = 77, b = 88, n = -1;
    unsigned u = 0;
    unsigned long long big = 0;
    long long signed_big = 0;
    float f = 0;
    double d = 0;
    char string[4] = {'?', '?', '?', '?'};
    char chars[3] = {'?', '?', '?'};
    signed char small = 0;
    unsigned short wide = 0;
    long abi_long = 0;
    void *p = 0;
    if (sscanf(" \t-42 0xff 4294967295", "%d %i %u", &a, &b, &u) != 3 ||
        a != -42 || b != 255 || u != 4294967295U) return 1;
    if (scan("18446744073709551615/-4294967297", "%llu/%lld", &big, &signed_big) != 2 ||
        big != 18446744073709551615ULL || signed_big != -4294967297LL) return 2;
    if (sscanf("1.25 -0.0625", "%f %lf", &f, &d) != 2 || f != 1.25f || d != -0.0625) return 3;
    if (sscanf(" 12345", "%3d%d%n", &a, &b, &n) != 2 || a != 123 || b != 45 || n != 6) return 4;
    if (sscanf("10% 20", "%*d%% %d", &a) != 1 || a != 20) return 5;
    if (sscanf("  abc xy", "%3s %2c", string, chars) != 2 ||
        strcmp(string, "abc") || chars[0] != 'x' || chars[1] != 'y' || chars[2] != '?') return 6;
    if (sscanf("-7 65535 -42", "%hhd %hu %ld", &small, &wide, &abi_long) != 3 ||
        small != -7 || wide != 65535 || abi_long != -42) return 7;
    if (sscanf("0x0", "%p%n", &p, &n) != 1 || p != 0 || n != 3) return 8;
    a = 77; b = 88;
    if (sscanf("", "%d", &a) != EOF || a != 77) return 9;
    if (sscanf("x", "%d", &a) != 0 || a != 77) return 10;
    if (sscanf("42 x", "%d %d", &a, &b) != 1 || a != 42 || b != 88) return 11;
    if (sizeof(long double) == sizeof(double)) {
        long double extended = 0;
        if (sscanf("6.25tail", "%4Lf%n", &extended, &n) != 1 || extended != 6.25L || n != 4) return 14;
    }
    if (sscanf("6.25tail", "%4lf%n", &d, &n) != 1 || d != 6.25 || n != 4) return 12;
    if (sscanf("1234567890123", "%12llx", &big) != 1 || big != 0x123456789012ULL) return 13;
    return 0;
}
'''


@pytest.mark.integration
def test_owned_scan_numeric_and_bounded_fields(tmp_path, pcc_runtime_archive):
    member=runtime_member(tmp_path, "freestanding_scan")
    defined=object_symbols(member).stdout
    assert any(line.endswith(" T sscanf") or line.endswith(" T _sscanf") for line in defined.splitlines())
    source=tmp_path/"scan.c"
    source.write_text(PROGRAM)
    output=tmp_path/"scan"
    link_c_harness(source, output, runtime_archive=pcc_runtime_archive)
    run=subprocess.run([str(output)], capture_output=True, timeout=30)
    assert run.returncode == 0, (run.returncode, run.stdout, run.stderr)


@pytest.mark.parametrize("system,machine,same", (
    ("darwin", "arm64", 1), ("ios", "arm64", 1), ("win32", "AMD64", 1), ("linux", "wasm64", 1),
    ("linux", "x86_64", 0), ("linux", "aarch64", 0),
))
def test_long_double_of_each_target(system, machine, same):
    """Table 2 of AAPCS64 with Apple's exception, and the Windows and WebAssembly C ABIs."""
    function = SOURCE.read_text().split('@c_abi_export("pcc_stdio_long_double_is_double")\n')[1].split("\n\n\n")[0]
    scope = {"i64": int, "load_i8": lambda text, at: ord(text[at]), "target_sys_platform": lambda: system,
             "target_platform_machine": lambda: machine}
    exec(function, scope)
    assert scope["long_double_is_double"]() == same
