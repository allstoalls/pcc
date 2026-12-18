"""Pointer templates whose bodies depend on their arguments, executed and compared with a reference compiler.

N4659 [temp.res], [temp.deduct.call]. NumPy's sort kernels deduce element types
from pointers, call comparisons through a tag argument and name member types.
Such a body keeps its tokens and is bound for each specialization. ADMITTED
includes sources that other modules used to pin as gaps. GAPS are valid C++17
that stays diagnosed; INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('pointer-templates', 987111, '''
typedef unsigned char Byte;
namespace sizes { template <class T> struct Of { using type = long; }; template <> struct Of<char> {
    using type = short; }; }
struct Less { using type = int; static bool before(int a, int b) { return a < b; } };
struct More { using type = double; static bool before(double a, double b) { return a > b; } };
template <class T, class U> U key(U x) { if (((T)-1) < (T)0) return x ^ ((U)1 << (sizeof(U) * 8 - 1)); return x; }
template <class Order, class T> void insertion(T *items, long count) {
    for (T *i = items + 1; i < items + count; ++i) { T v = *i; T *j = i;
        while (j > items && Order::before(v, *(j - 1))) { *j = *(j - 1); --j; } *j = v; }
}
template <class T> T *largest(T *items, int count) { T *best = items; for (int i = 1; i < count;
    i++) if (*best < items[i]) best = items + i; return best; }
template <class T> int length(const T *items) { int n = 0; while (items[n]) n++; return n; }
template <class T> long through(T x) { typename sizes::Of<T>::type wide = x;
    typedef typename sizes::Of<T>::type Wide; using Again = typename sizes::Of<T>::type;
    return wide * (long)sizeof(T) + (long)sizeof(Wide) + (long)sizeof(Again); }
template <class T> static int table(T seed) { long counts[sizeof(T)][1 << 4] = {{0}}; counts[0][seed & 15]++;
    int n = 0; for (unsigned long i = 0; i < sizeof(T); i++) for (int j = 0; j < 16;
    j++) n += counts[i][j] ? j + 1 : 0; return n * 10 + (int)sizeof(T); }
template <class T> T recursive(T *items, int n) {
    return n == 0 ? (T)0 : (T)(items[0] + recursive(items + 1, n - 1)); }
template <class T> T swap_and_sum(T *a, T *b) { T t = *a; *a = *b; *b = t; return *a * 2 + *b; }
int cpp_test_entry() {
    int ints[5] = {4, -2, 9, 0, 7}; double reals[4] = {0.5, 2.5, -1.0, 2.25}; Byte bytes[4] = {250, 3, 130, 0};
    insertion<Less>(ints, 5); insertion<More>(reals, 4);
    long total = ints[0] * 10000L + ints[1] * 1000 + ints[2] * 100 + ints[3] * 10 + ints[4];
    total = total * 7 + (long)(reals[0] * 1000 + reals[1] * 100 + reals[2] * 10 + reals[3]);
    total = total * 7 + key<signed char>(bytes[0]) + key<Byte>(bytes[0]) * 3 + (long)(key<int>(5u) >> 8);
    total = total * 7 + *largest(bytes, 3) + (largest(ints, 5) - ints) + length(bytes) + length("four");
    total = total * 7 + through('c') + through(12); total = total * 7 + table((short)37) + table(5);
    total = total * 7 + recursive(bytes, 3) + recursive(ints, 5) + (long)(recursive(reals, 4) * 4);
    total = total * 7 + swap_and_sum(ints, ints + 4) + swap_and_sum(bytes, bytes + 1);
    typename sizes::Of<char>::type plain = 5;
    return (int)((total + plain) % 1000003);
}
'''),
)
ADMITTED = (
    'template <class T> void f(T *x); int g(int *p) { f(p); return 0; }',
    'template <class T> T f(T *p) { return *p; } int g(int *p) { return f(p); }',
    'struct A { static int value; }; template <class T> int f(T *x) { return T::value; } int g(A *p) { return f(p); }',
    'struct A { typedef long type; }; template <class T> int f(T *x) { typename T::type y = 1; return y; } int g(A *p) { return f(p); }',
    'template <class T> int f(T x) { return static_cast<int>(x); } int g(double p) { return f(p); }',
    'template <class T> int f(T *x) { return *reinterpret_cast<int *>(x); } int g(float *p) { return f(p); }',
    'template <class T> int f(const T *x) { return *const_cast<T *>(x); } int g(int *p) { return f(p); }',
    'template <class T> int f(T **x) { return **x; } int g(int **p) { return f(p); }',
    'template <class T> int f(T *x) { return 1; } int f(int *x) { return 2; } int g(int *p) { return f(p); }',
    'namespace n { struct S { int a; }; } int f() { typename n::S s; s.a = 1; return s.a; }',
    'struct A { typedef long type; }; template <class T> int f(T *x) { return (int)sizeof(typename T::type); } int g(A *p) { return f(p); }',
    'struct A { typedef long type; }; template <class T> int f(T *x) { struct A a; A::type y = 1; return y; } int g(A *p) { return f(p); }',
    'struct A { static int type; }; template <class T> int f(T *x) { int y = 2; return T::type * y; } int g(A *p) { return f(p); }',
    'template<class T>T*f(T*x){return x;}int main(){return 0;}',
    'template<class T>T f(T x){return static_cast<T>(x);}',
    'template<class T>T*choose(bool c,T*a,T*b){return c?a:b;}',
    'template<class T>int*f(T x){return const_cast<int*>(x);}',
    'using P=int*;template<class T>int f(T x){const_cast<P>(x);return 0;}',
    'template<class T>void*f(T*p){return (void*)p;}',
    'template<class T>void*f(int*p){return (void*)p;}',
    'struct S{void operator=(int);};template<class T>int f(S*p){p->operator=(1);return 0;}',
    'namespace A{template<class T>T*f(T*x){return x;}}int cpp_test_entry(){int x=42;return *A::f(&x);}',
    'template<class T>int f(T x){return T::g(x);}',
    'template<class T>T *f(T *p){return p;}',
    'template<class T>void f(int*p){reinterpret_cast<T*>(p);}',
    'using P=char*;template<class T>void f(T x){reinterpret_cast<P>(x);}',
    'template<class T>void f(void*p){static_cast<T*>(p);}',
)
INVALID = (
    ('template <class T> T f(T *p) { return p; } int g(int *p) { return f(p); }', 'cpp.invalid-conversion'),
    ('template <class T> T f(T *p) { return *p; } int g(int p) { return f(p); }', 'cpp.no-viable-overload'),
    ('template <class T> T f(T *a, T *b) { return *a; } int g(int *p, long *q) { return f(p, q); }', 'cpp.no-viable-overload'),
    ('template <class T> T f(T x) { return T::value; } int g(int p) { return f(p); }', 'cpp.not-a-namespace'),
    ('struct A { typedef long type; }; template <class T> int f(T *x) { typename T::none y = 1; return y; } int g(A *p) { return f(p); }', 'cpp.unsupported.templates'),
    ('struct A { static int type; }; template <class T> int f(T *x) { typename T::type y = 1; return y; } int g(A *p) { return f(p); }', 'cpp.unsupported.templates'),
    ('struct A { typedef long type; }; template <class T> int f(T *x) { T::type y = 1; return y; } int g(A *p) { return f(p); }', 'cpp.typename-required'),
    ('struct A { typedef long type; }; template <class T> int f(T *x) { T::type *y = 0; return 1; } int g(A *p) { return f(p); }', 'cpp.typename-required'),
    ('template <class T> int f(const T *x) { return *static_cast<T *>(x); } int g(int *p) { return f(p); }', 'cpp.unsupported.static-cast'),
)
GAPS = (
    ('template <class T> int f(T *x) { return 1; } template <class T> int f(T x) { return 2; } int g(int *p) { return f(p); }', 'cpp.unsupported.pointer-templates'),
)


def units(source):
    return (('%s.cpp', source),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    assert compile_host_cpp(units(source)) == compile_host_cpp(units(source))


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
    assert run_reference_cpp(units(source), tmp_path) == expected


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(source)


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects(units(source), tmp_path)
    assert rejected is not valid, output
