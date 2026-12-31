"""Array types in the arguments of a declared template, and `__extension__`.

N4659 [temp], [dcl.array]. GCC manual, "Alternate Keywords".
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'template <class T> struct P { T *p; }; template <class T> struct P<T[]> { T *p; }; template <class T> '
    'P<T[]> mk(T *a) { P<T[]> r; r.p = a; return r; } int f(int *a) { return *mk(a).p; }',
    'template <class T> struct P { static constexpr int k = 1; }; template <class T> struct P<T[]> { '
    'static constexpr int k = 2; int z; }; template <class T> P<T[]> v; int f() { return v<int>.z; }',
    'template <class T> struct P { int a; }; template <class T> P<T[][3]> v; int f() { return v<int>.a; }',
    'template <class T> T w[3]; int f() { return w<int>[1]; }',
    'template <class T> T w[2][3]; int f() { return sizeof(w<int>); }',
    'template <class T> static T w[3] = {1, 2, 3}; int f() { return w<int>[1]; }',
    'template <class T> struct P { int a; }; template <class T> static P<T[]> mk(); template <class T> '
    'static P<T[]> mk() { return {3}; } int f() { return mk<int>().a; }',
    'template <class T> struct P { int a; }; template <class T> P<T[2]> mk(P<T[2]> (&x)[2]) { return x[0]; '
    '} int f(P<char[2]> (&x)[2]) { return mk(x).a; }',
    '__extension__ typedef signed __int128 I; __extension__ typedef unsigned __int128 U; '
    'static_assert(sizeof(I) == 16 && sizeof(U) == 16);',
    'int f() { return __extension__ (3); } struct S { __extension__ int a; __extension__ union { int b; '
    'char c; }; }; int g(S s) { return s.a + s.c; }',
    'int f(int a) { __extension__ int b = a; return __extension__ b + __extension__ 1; }',
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
