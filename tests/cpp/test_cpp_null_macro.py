"""`NULL` of the owned headers has the width of a pointer.

N4659 [support.types.nullptr]/2 allows any null pointer constant. GCC and Clang
define `__null`, which a variadic call passes as a whole pointer; `0` passed
four bytes of the eight. GAPS are valid C++17 that stays diagnosed; INVALID must be
rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('variadic-null', 297, r'''
#include <cstddef>
#include <cstdarg>
static int count(const char *first, ...) {
    va_list ap; int n = 0; const char *p = first;
    va_start(ap, first);
    while (p) { n++; p = va_arg(ap, const char *); if (n > 20) return -1; }
    va_end(ap); return n;
}
static void dirty(int n, ...) { va_list ap; va_start(ap, n); long s = 0; while (n--) s = s + va_arg(ap, long); va_end(ap); }
int cpp_test_entry() {
    dirty(8, -1L, -1L, -1L, -1L, -1L, -1L, -1L, -1L);
    int a = count("a", "b", NULL), b = count("a", "b", "c", "d", "e", "f", "g", "h", "i", NULL);
    int *p = NULL; int (*f)(int) = NULL;
    return a * 100 + b * 10 + (sizeof(NULL) == sizeof(void *)) + (p == NULL) * 2 + (f == NULL) * 4;
}
'''),
)
ADMITTED = (
    'int*p=0L;',
    'int*p=0LL;',
    'void f(int*);void g(){f(0L);}',
    'bool g(int*p){return p==0L&&0L!=p;}',
    'int*g(bool b,int*p){return b?p:0L;}',
    'int(*p)(int)=0L;',
    'struct S{int*p;void(*f)();};S s={0L,0L};',
    'void f(int*);void f(long);void g(){f(0L);}',
    'struct S{int*p=0L;};',
    'void f(int*p=0L);',
    'int*g(){return 0L;}',
    'template<class T>void f(T*);void g(){f<int>(0L);}',
    'void g(int*p){p=0L;if(p!=0L)p=0L;}',
    '#include <cstddef>\nvoid f(int*);void g(){f(NULL);}',
    '#include <cstdio>\nvoid f(long);void f(int*);void f(int);void g(){int x=sizeof(NULL);}',
    '#include <cstring>\nint (*p)(int)=NULL;int*q=NULL;const char*r[2]={NULL,"a"};',
    '#include <stddef.h>\n#include <string.h>\n#include <wchar.h>\nint*g(bool b,int*p){return b?p:NULL;}',
    '#include <cstdlib>\nstatic_assert(sizeof(NULL)==sizeof(void*)&&!NULL,"");',
    '#include <limits.h>\nstatic_assert(SSIZE_MAX>0&&sizeof(SSIZE_MAX)==sizeof(void*),"");',
)
INVALID = (
    ('void f(int*);void f(int);void g(){f(0L);}', 'cpp.ambiguous-overload'),
    ('int S;int S::*p=0L;', 'cpp.unsupported.member-pointers'),
    ('#include <cstddef>\nint&f(){return NULL;}', 'cpp.invalid-reference-binding'),
)
GAPS = (
    ('int*p=(int*)0L;const char*q=static_cast<const char*>(0L);', 'cpp.unsupported.static-cast'),
    ('struct S{int a;};int S::*p=0L;', 'cpp.unsupported.member-pointers'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, expected, source, tmp_path, monkeypatch):
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, expected, source, tmp_path):
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output
