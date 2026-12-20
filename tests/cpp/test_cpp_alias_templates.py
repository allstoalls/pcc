"""Alias templates and classes passed by value through function pointers.

N4659 [temp.alias], [dcl.type.simple]. NumPy's string_ufuncs.cpp declares its
loop signatures as `template <ENCODING enc> using buffer_method = ...`. GAPS are
valid C++17 that stays diagnosed; INVALID must be rejected by both compilers.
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
    ('alias-pack', 42, r'''
#include <type_traits>
template<class... T> struct Count { int size(){return (int)sizeof...(T);} };
template<class H, class... T> using WithHead = Count<H, T...>;
template<class... T> using Forward = WithHead<int, T...>;
template<int... N> using Words = int[sizeof...(N) + 1];
static_assert(std::is_same<std::void_t<>, void>::value, "empty");
static_assert(std::is_same<std::void_t<int, long, const char *>, void>::value, "many");
static_assert(std::is_same<Forward<int, bool>, Count<int, int, bool>>::value, "order");
int cpp_test_entry() {
    Forward<> one;
    WithHead<int, char, long> three;
    return one.size() * 10 + three.size() * 8 + sizeof(Words<5, 8>) - sizeof(Words<>);
}
'''),
    ('alias-templates', 50760, r'''
enum class E { A, B };
template <typename T> struct V { T *p; int n; explicit V(T *q, int m) { p = q; n = m; } int at(int i) { return (int)p[i] * n; } };
template <E e> struct Buf { char *p; char *q; Buf(char *a, char *b) { p = a; q = b; } int size() { return (int)(q - p) + (int)e; } };
template <typename T> using Ptr = T *;
template <typename T> using CPtr = const T *;
template <typename T, typename U = int> using Fn = U (*)(T, Ptr<T>);
template <E e> using find_function = long (*)(Buf<e>, Buf<e>, long);
template <int N> using Row = int[N];
template <typename T> using VV = V<T>;
template <E e> long find(Buf<e> a, Buf<e> b, long c) { return a.size() * 100 + b.size() + c; }
template <E e> long rfind(Buf<e> a, Buf<e> b, long c) { return a.size() * 1000 + b.size() + c; }
static int twice(int a, int *b) { *b += a; return a * 2; }
template <E e> long use(void *data, char *s) {
    find_function<e> f = *(find_function<e>)(data);
    Buf<e> a(s, s + 3), b(s, s + 5);
    return f(a, b, 7);
}
static V<int> mkv(int *p, V<int> o) { V<int> r(p, o.n + 1); return r; }
int cpp_test_entry() {
    int x = 4, y = 0; Ptr<int> p = &x; CPtr<int> c = p; Fn<int> f = twice;
    y = f(3, p) + *c;
    Row<3> r = {1, 2, 3};
    VV<int> v(r, 5);
    V<int> (*m)(int *, V<int>) = mkv;
    V<int> w = m(r, v);
    find_function<E::A> fs[] = { find<E::A>, rfind<E::A> };
    find_function<E::B> gs[] = { find<E::B>, rfind<E::B> };
    char s[8] = "abcdefg";
    long t = 0;
    for (int i = 0; i < 2; i++) t += use<E::A>((void *)fs[i], s) + use<E::B>((void *)gs[i], s) * 3;
    return (int)((t * 7 + y + v.at(2) + w.at(1) + sizeof(Row<5>) + Ptr<int>(p)[0]) % 65521);
}
'''),
)
ADMITTED = (
    'template <typename T> using P = T *; int main() { int x = 3; P<int> p = &x; return *p - 3; }',
    'template <typename T> using R = T &; int main() { int x = 1; R<int> r = x; r = 4; return x - 4; }',
    'template <typename T> using C = const T; int main() { C<int> x = 3; return x - 3; }',
    'typedef char Q; template <typename T> using P = Q; typedef int Z; int main() { P<int> x = 0; return sizeof(x) - 1; }',
    'template <typename T> using P = T[]; int main() { P<int> p = {1, 2, 3}; return sizeof(p) - 12; }',
    'template <typename T> using F = T(T); int main() { F<int> *p = 0; return p != 0; }',
    'template <typename T> struct S { typedef T type; T v; }; template <typename T> using M = typename S<T>::type; int main() { M<int> x = 2; return x - 2; }',
    'template <typename T> struct S { typedef T type; T v; }; template <typename T> using M = S<T>; int main() { M<int> x; x.v = 2; return x.v - 2; }',
    'namespace n { template <typename T> using P = T *; } int main() { int x = 1; n::P<int> p = &x; return *p - 1; }',
    'namespace n { template <typename T> using P = T *; } using n::P; int main() { int x = 1; P<int> p = &x; return *p - 1; }',
    'template <typename T> using P = T *; int main() { int x = 1; return *P<int>(&x) - 1; }',
    'template <typename T> using P = T; int main() { return P<int>(3) - 3; }',
    'template <typename T> using P = T; int main() { double d = 3.5; return (P<int>)d - 3; }',
    'enum class E { A }; template <E e> using P = int *; int main() { P<E::A> p = 0; return p != 0; }',
    'template <typename T> using P = T *; template <typename T> int f(P<T> p) { return *p; } int main() { int x = 0; return f(&x); }',
)
INVALID = (
    ('template<class... T> using Pack = int; Pack<1> x;', 'cpp.template-argument-kind'),
    ('template<int... N> using Pack = int; Pack<char> x;', 'cpp.template-argument-kind'),
    ('template<class H, class... T> using Pack = H; Pack<> x;', 'cpp.template-argument-count'),
    ('template<class T, class... T> using Pack = int;', 'cpp.redeclaration'),
    ('template <typename T> using P = T *; int main() { P<int, int> p = 0; return p != 0; }', 'cpp.template-argument-count'),
    ('template <typename T> using P = T *; int main() { P<> p = 0; return p != 0; }', 'cpp.template-argument-count'),
    ('template <typename T> using P = T *; int main() { P p = 0; return p != 0; }', 'cpp.invalid-template-name'),
    ('template <typename T> using P = T *; int main() { P<3> p = 0; return p != 0; }', 'cpp.template-argument-kind'),
    ('template <int N> using A = int[N]; int main() { A<2> a = {1, 2, 3}; return 0; }', 'cpp.too-many-initializers'),
    ('template <int N> using A = int[N]; int main() { A<int> a; return 0; }', 'cpp.template-argument-kind'),
    ('template <typename T> using P = struct Q { T x; }; int main() { return 0; }', 'cpp.invalid-alias'),
    ('template <typename T> using P = T *; template <typename T> using P = T **; int main() { return 0; }', 'cpp.redeclaration'),
    ('template <typename T> using P = T *; int P; int main() { return 0; }', 'cpp.redeclaration'),
    ('template <typename T> using P = T *; void f(int *) {} void f(P<int>) {} int main() { return 0; }', 'cpp.redefinition'),
    ('template <typename T> using C = const T; int main() { C<int> x = 3; x = 4; return 0; }', 'cpp.const-assignment'),
    ('template <typename T> using C = const T; int main() { C<int> x; return 0; }', 'cpp.const-initializer'),
    ('template <typename T> using P = Later *; struct Later {}; int main() { P<int> p = 0; return p != 0; }', 'cpp.unsupported.syntax'),
    ('namespace n { template <typename T> using P = T *; } int main() { int x = 1; P<int> p = &x; return *p - 1; }', 'cpp.undeclared'),
    ('template <typename T> using P = T *; template <> int f(); int main() { return 0; }', 'cpp.invalid-explicit-specialization'),
    ('int main() { template <typename T> using P = T *; return 0; }', 'cpp.unsupported.templates'),
    ('template <typename T> using P = T *; int main() { P<int> p; p = 5; return 0; }', 'cpp.invalid-conversion'),
    ('enum class E { A }; template <E e> using P = int *; int main() { P<0> p = 0; return p != 0; }', 'cpp.invalid-template-argument'),
)
GAPS = (
    ('struct S { template <typename T> using P = T *; }; int main() { S::P<int> p = 0; return p != 0; }', 'cpp.unsupported.alias-templates'),
    ('template <typename T> using P = T *; template <typename T> int f(T p) { P<T> q = &p; return *q; } int main() { return f(0); }', 'cpp.unsupported.class-templates'),
    ('template <typename T, typename U = T *> using P = U; int main() { int x = 0; P<int> p = &x; return *p; }', 'cpp.unsupported.pointer-templates'),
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
