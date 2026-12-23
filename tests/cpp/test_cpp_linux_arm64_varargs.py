"""Linux arm64 <cstdarg>/<cstdio>: va_list is AAPCS64's record, passed by value.

N4659 [cstdarg.syn]; AAPCS64 "The va_list type". A callee that receives a list
works on a copy of the record, so the caller's position does not move. The C++
builtins reuse the existing C va owner, which already executes this ABI for C.
Executed programs run on an arm64 Linux host only; their expected value is the
program's own 42.
"""
import subprocess

import pytest

from pcc.driver.cli_core import cli_main
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.test_cpp_cstdarg import HEADER, PROGRAMS

LINUX = 'aarch64-unknown-linux-gnu'


def parse_linux(source):
    parser = CppParser(target_triple=LINUX)
    parser.parse(preprocess_cpp(source, target_triple=LINUX))
    return parser


@pytest.mark.parametrize('name,source', PROGRAMS, ids=[p[0] for p in PROGRAMS])
def test_cstdarg_originals_are_admitted_for_linux_arm64(name, source):
    parse_linux(source)


def test_the_list_is_one_record_of_the_target_abi():
    parser = parse_linux(HEADER)
    owner = parser.scope.names['__pcc_aapcs64_va_list'].dtype
    assert parser.scope.names['va_list'].dtype is owner
    assert [(member.name, str(member.dtype)) for member in owner.definition.members][-2:] == [
        ('__gr_offs', 'int'), ('__vr_offs', 'int')]
    assert '__pcc_sysv_va_list' not in parser.scope.names


@pytest.mark.parametrize('body,code', (
    ('int f(int n,...){int ap;va_start(ap,n);return 0;}', 'cpp.invalid-va-list'),
    ('int f(int n,...){char*ap=0;va_start(ap,n);return 0;}', 'cpp.invalid-va-list'),
    ('int f(int n,...){va_list ap;va_start(&ap,n);return 0;}', 'cpp.invalid-va-list'),
    ('struct S{void*a;void*b;void*c;int d;int e;};int f(int n,...){S ap;va_start(ap,n);return 0;}', 'cpp.invalid-va-list'),
    ('int f(int n){va_list ap;va_start(ap,n);return 0;}', 'cpp.invalid-va-start'),
    ('int f(int n,...){va_list ap;va_start(ap,n);return va_arg(ap,short);}', 'cpp.invalid-va-arg-type'),
))
def test_cursor_contracts_fail_before_emission(body, code):
    with pytest.raises(CppDiagnostic) as error:
        parse_linux(HEADER + body)
    assert error.value.code == code


MAIN = '\n#include <cstdio>\nint main(){std::printf("%d\\n", cpp_test_entry());return 0;}\n'
FORWARDED = (
    '#include <cstdarg>\n#include <cstdio>\n'
    'int show(const char*format,...){va_list ap,twin;va_start(ap,format);va_copy(twin,ap);'
    'int n=std::vprintf(format,ap);int first=va_arg(twin,int);va_end(twin);va_end(ap);'
    'return n*100+first;}\n'
    'int main(){int n=show("%d %s %.1f %d %d %d %d %d\\n",42,"ok",2.5,1,2,3,4,5);'
    'std::printf("%d\\n",n);return 0;}\n')
EXECUTED = (*((name, source + MAIN, '42\n') for name, source in PROGRAMS),
            ('list-forwarded-by-value', FORWARDED, '42 ok 2.5 1 2 3 4 5\n2042\n'))


@pytest.mark.pcc_gate(platforms=('linux',), machines=('aarch64', 'arm64'))
@pytest.mark.parametrize('name,source,expected', EXECUTED, ids=[row[0] for row in EXECUTED])
def test_originals_execute_through_the_cli_on_linux_arm64(name, source, expected, tmp_path):
    path = tmp_path / (name + '.cpp')
    path.write_text(source)
    output = tmp_path / name
    assert cli_main([str(path), '-o', str(output)]) == 0
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (0, expected, '')
