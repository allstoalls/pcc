"""Statements that declare arrays of pointers to functions and to arrays.

N4659 [stmt.ambig], [dcl.ambig.res], [dcl.ptr].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('tables-of-functions-and-rows', 245228, r'''
int one(int x) { return x + 1; }
int two(int x) { return x * 2; }
void none(void) {}
struct Table {
  int (*const *entries)(int);
  int count;
};
int sum(Table table) {
  int total = 0;
  for (int i = 0; i < table.count; i++) total = total * 10 + table.entries[i](i + 1);
  return total;
}
int terminated() {
  void (*const names[])(void) = {(void (*)(void))&one, (void (*)(void))&two, &none, (void (*)(void))0};
  void (*const *next)(void) = names;
  int count = 0, first = 0;
  while (*next) {
    if (count == 1) first = ((int (*)(int))*next)(21);
    ++next;
    ++count;
  }
  return first * 10 + count;
}
template <class T>
T apply(T (*f)(T), T value) {
  T (*steps[2])(T) = {f, 0};
  T (*const again[])(T) = {steps[0], f, f};
  for (int i = 0; again[i] && i < 2; i++) value = again[i](value);
  return value;
}
int rows() {
  int values[2][3] = {{1, 2, 3}, {4, 5, 6}};
  int (*lines[2])[3] = {&values[1], &values[0]}, extra = 7;
  int (*const fixed[])[3] = {lines[1], lines[0]};
  return (*lines[0])[2] * 100 + (*fixed[0])[1] * 10 + extra;
}
int changed(int **p) {
  int value = 5, *held[1] = {&value};
  {
    int(*p[1]) = {held[0]};
    *p[0] += 3;
  }
  return value * 10 + *p[0];
}
int cpp_test_entry() {
  int (*const local[3])(int) = {one, two, one};
  int nine = 9, *holder = &nine;
  return sum({local, 3}) * 1000 + terminated() + apply(two, 3) * 7 + apply<int>(one, 3) + rows() + changed(&holder);
}
'''),
)
VALID = (
    'int a(); int b(); int (*const t[])() = {a, b}; int f() { int (*const *p)() = t; return (*p)() + p[1](); }',
    'void a(); int f() { void (*const t[])(void) = {(void (*)(void))&a, (void (*)(void)) 0}; void (*const '
    '*p)(void) = t; int n = 0; while (*p) { n++; ++p; } return n; }',
    'int a(); int (*q)() = a; int (**pp)() = &q; int (***ppp)() = &pp; int f() { return (***ppp)(); }',
    'int a(); int (*q)() = a; int (*const *const pp)() = &q; int f() { return (*pp)(); }',
    'int a(); int (*q)() = a; int (*volatile *pp)() = 0;',
    'int a(); int (*q)() = a; int (*const *pp)() = &q; void f() { ++pp; pp = &q; }',
    'struct S { int (*const *p)(int); }; int g(int x) { return x; } int (*const t[2])(int) = {g, g}; S s = '
    '{t}; int f() { return s.p[1](3); }',
    'int g(int (*const *p)(int), int n) { return p[n](1); }',
    'int g(int (*const *)(int), int);',
    'int (*const *g())(int); int f() { return g()[0](1); }',
    'template <class T> T g(T (*const *p)(T), T n) { return p[0](n); } int h(int x) { return x; } int '
    '(*const t[1])(int) = {h}; int f() { return g(t, 4); }',
    'typedef int (*const *P)(int); int g(P p) { return p[0](1); }',
    'using P = int (*const *)(int); int g(P p) { return p[0](1); }',
    'int a[3]; int (*const p)[3] = &a; int (*const *q)[3] = &p; int f() { return (**q)[1]; }',
    'int f(int (*const *)[3]);',
    'int g(const int x) { return x; } int (*const *const *q)(int) = 0;',
    'int f(void *v) { return (*(int (*const *)(int))v)(3); }',
    'int f(void *v) { return (*static_cast<int (*const *)(int)>(v))(3); }',
    'int f() { return sizeof(int (*const *)(int)); }',
    'template <class T> struct X { static const int v = 0; }; template <> struct X<int (*const *)(int)> { '
    'static const int v = 1; }; static_assert(X<int (*const *)(int)>::v == 1 && X<int (**)(int)>::v == 0, "");',
    'int a(); int f() { int (*t[])() = {a, a}; return (*t[0])(); }',
    'int a(); int f() { int (*t[2])(); t[0] = a; return t[0](); }',
    'int a(); int f() { int (*const t[])() = {a, a}; return t[0](); }',
    'int a(); int f() { int (*const t[2])() = {a, a}; return t[0](); }',
    'void a(); int f() { void (*const t[])(void) = {(void (*)(void))&a, (void (*)(void)) nullptr}; return '
    'sizeof t; }',
    'int f() { int x[2] = {1, 2}; int (*const p)[2] = &x; return (*p)[1]; }',
    'int f() { int x[2] = {1, 2}; int (*p)[2] = &x; int (*const q[])[2] = {p}; return (*q[0])[1]; }',
    'int f() { int x = 2; int(*p) = &x; int(*const q) = &x; return *p + *q; }',
    'int f() { int *q = 0; return sizeof(int(*q)); }',
    'int f(int **q) { int(*q[1]) + 2; return 0; }',
    'int f(int (**q)()) { { int(*q[1])(); } return 0; }',
    'template <class T> int f(T a) { T (*const t[])(T) = {0, 0}; return sizeof t; } int k = f(3);',
    'int f() { int(*t[2])[3] = {0, 0}; return t[0] == t[1]; }',
    'int g(int); int f(int (*p)(int)) { int (*t[2])(int) = {g, p}, k = 3; return t[1](k); }',
    'struct T { T(int); int v; }; int f(int **p) { return T(*p[0]).v; }',
    'struct T { T(int); T operator[](int); int v; }; int f(int **p) { T(*p[0])[2].v; return 0; }',
    'int f() { for (int (*t[1])() = {0}; !t[0]; ) return 1; return 0; }',
)
INVALID = (
    ('int a(); int (*const q)() = a; int (**pp)() = &q;',
     'cpp.invalid-conversion'),
    ('int a(); int (*const q)() = a; int (*const *pp)() = &q; void f() { *pp = a; }',
     'cpp.const-assignment'),
    ('int f() { int x[2] = {1, 2}; int *p = x; int(*p); return 0; }',
     'cpp.redeclaration'),
    ('int f(int *q) { int (*q[1]); return 0; }',
     'cpp.redeclaration'),
    ('int f(int *q) { { int(*q)[1]; } int(*q); return 0; }',
     'cpp.redeclaration'),
    ('struct S { int operator()(); }; struct T { T(S); int operator()(); }; int f(S *q) { T(*q)(); return 0; }',
     'cpp.redeclaration'),
    ('struct S { int operator()(); }; struct T { T(S); int operator()(); }; int f(S **q) { T(*q[1])(); '
     'return 0; }',
     'cpp.redeclaration'),
    ('int g(int); int f(int (*p)(int), int a) { int(*p)(a); return 0; }',
     'cpp.redeclaration'),
    ('int f(int **p) { int(*p[0]), k = 4; return k; }',
     'cpp.invalid-array-bound'),
    ('struct T { T(int); T operator[](int); int v; }; int f(int **p) { T(*p[0])[2]; return 0; }',
     'cpp.invalid-array-bound'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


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


def test_valid_forms_are_accepted():
    refused = []
    for source in VALID:
        try:
            parse(source)
        except CppDiagnostic as error:
            refused.append((str(error), source))
    assert not refused


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_accepts_the_same_forms(tmp_path):
    forms = [(str(index) + '.cpp', source) for index, source in enumerate(VALID)]
    rejected, message = reference_rejects(forms, tmp_path)
    assert not rejected, message


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message
