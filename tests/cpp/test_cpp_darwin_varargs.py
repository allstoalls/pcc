"""Apple arm64 <cstdarg>/<cstdio>: va_list is the platform's char * cursor.

N4659 [cstdarg.syn]; Apple's arm64 ABI passes every variadic argument in the
stack argument area and its va_list is a char * into it. The C++ builtins
reuse the existing C va owner, which already executes this ABI for C.
Step 2 of "Command-line entry" in docs/multilanguage-roadmap.md. Executed
programs run on an arm64 Darwin host only; their CPython-free expected value
is the program's own 42. A clang++ reference is unrun on hosts whose SDK has
no libc++ headers.
"""
import platform
import sys

import pytest

from pcc.driver.cli_core import cli_main
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.test_cpp_cstdarg import HEADER, PROGRAMS

DARWIN = 'arm64-apple-darwin'
ON_DARWIN_ARM64 = sys.platform == 'darwin' and platform.machine() == 'arm64'
DARWIN_ARM64_UNAVAILABLE = (None if ON_DARWIN_ARM64
                            else 'requires an arm64 Darwin host for owned Mach-O execution')


def parse_darwin(source):
    return CppParser(target_triple=DARWIN).parse(preprocess_cpp(source, target_triple=DARWIN))


@pytest.mark.parametrize('name,source', PROGRAMS, ids=[p[0] for p in PROGRAMS])
def test_cstdarg_originals_are_admitted_for_apple_arm64(name, source):
    parse_darwin(source)


def test_apple_va_list_is_the_platform_char_pointer():
    text = preprocess_cpp(HEADER, target_triple=DARWIN)
    assert 'typedef char *va_list;' in text
    assert '__pcc_sysv_va_list' not in text


@pytest.mark.parametrize('body,code', (
    ('int f(int n,...){int ap;va_start(ap,n);return 0;}', 'cpp.invalid-va-list'),
    ('int f(int n,...){const char*ap=0;va_start(ap,n);return 0;}', 'cpp.invalid-va-list'),
    ('int f(int n,...){signed char*ap=0;va_start(ap,n);return 0;}', 'cpp.invalid-va-list'),
    ('char*g();int f(int n,...){va_start(g(),n);return 0;}', 'cpp.invalid-va-list'),
    ('int f(int n,...){const va_list ap=0;return va_arg(ap,int);}', 'cpp.unsupported.const-va-list'),
    ('int f(int n){va_list ap;va_start(ap,n);return 0;}', 'cpp.invalid-va-start'),
    ('int f(int n,...){va_list ap;va_start(ap,n);return va_arg(ap,short);}', 'cpp.invalid-va-arg-type'),
))
def test_apple_cursor_contracts_fail_before_emission(body, code):
    with pytest.raises(CppDiagnostic) as error:
        parse_darwin(HEADER + body)
    assert error.value.code == code


@pytest.mark.parametrize('target', ('x86_64-pc-windows-msvc', 'wasm64-unknown-unknown'))
def test_windows_and_wasm64_have_the_char_pointer_cursor(target):
    text = preprocess_cpp('#include <cstdarg>\nint f(int n,...){va_list ap;va_start(ap,n);return va_arg(ap,int);}', target_triple=target)
    assert CppParser(target_triple=target).parse(text).ext


MAIN = '\n#include <cstdio>\nint main(){std::printf("%d\\n", cpp_test_entry());return 0;}\n'


@pytest.mark.pcc_gate(unavailable=DARWIN_ARM64_UNAVAILABLE)
@pytest.mark.parametrize('name,source', PROGRAMS, ids=[p[0] for p in PROGRAMS])
def test_cstdarg_originals_execute_through_the_cli_on_apple_arm64(name, source, tmp_path):
    import subprocess
    path = tmp_path / (name + '.cpp')
    path.write_text(source + MAIN)
    output = tmp_path / name
    assert cli_main([str(path), '-o', str(output)]) == 0
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (0, '42\n', '')


@pytest.mark.pcc_gate(unavailable=DARWIN_ARM64_UNAVAILABLE)
def test_cstdio_printf_hello_world_executes_on_apple_arm64(tmp_path):
    import subprocess
    path = tmp_path / 'hello.cpp'
    path.write_text('#include <cstdio>\nint add(int a,int b){return a+b;}\n'
                    'int main(){std::printf("%d %s %.1f\\n",add(20,22),"ok",2.5);return 0;}\n')
    output = tmp_path / 'hello'
    assert cli_main([str(path), '-o', str(output)]) == 0
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (0, '42 ok 2.5\n', '')
