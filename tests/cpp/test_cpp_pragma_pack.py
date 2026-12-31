"""#pragma pack limits the alignment of the members of the classes defined after it (GCC manual, "Structure-Layout Pragmas")."""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('classes', 1314252440, r'''
#include <stdio.h>
#include <stddef.h>
''' + RECORDER + r'''
#pragma pack(push, 1)
struct One { char c; int i; };
class Priv { char c; double d; public: Priv() : c(1), d(2.5) {} double get() const { return d + c; } };
template <class T> struct Tmpl { char c; T t; };
template <class T> struct Lazy { char c; struct In { char d; T t; } in; T t; };
struct Derived : One { char d; long l; };
struct Virt { char c; virtual int f() { return 3; } int i; virtual ~Virt() {} };
#pragma pack(pop)
struct Virt2 : Virt { int f() override { return 4 + i; } };
struct Uses { char c; Tmpl<int> t; Lazy<double> l; };
#pragma pack(push, 4)
struct Al { alignas(16) char c; long l; };
struct alignas(16) Al2 { char c; long l; };
struct Vb : virtual Derived { char x; double y; };
struct Lm { char c; long l = 7; One one{1, 2}; };
#pragma pack(pop)
struct Normal { char c; long l; };
#define S(t) (int)sizeof(t), (int)alignof(t)
static_assert(sizeof(One) == 5 && offsetof(One, i) == 1, "");
constexpr One k{2, 300};
static_assert(k.i == 300, "");
int cpp_test_entry() {
    printf("%d %d %d %d %d %d %d %d\n", S(One), S(Priv), S(Tmpl<long>), S(Lazy<double>));
    printf("%d %d %d %d %d %d %d %d\n", S(Derived), S(Virt), S(Virt2), S(Uses));
    printf("%d %d %d %d %d %d %d %d %d %d\n", S(Al), S(Al2), S(Vb), S(Lm), S(Normal));
    Virt2 v; v.i = 38; Virt *b = &v; Priv p; Lm m; Vb w; w.l = 9; w.y = 1.5; Derived *d = &w;
    auto f = [k = 5L, c = 'x'] { return k + c; };
    printf("%d %g %ld %d %ld %ld\n", b->f(), p.get(), m.l, m.one.i, d->l, f());
    Lazy<double> z{1, {2, 3.5}, 4.5}, y = z;
    printf("%g %g %d\n", y.in.t, y.t, (int)offsetof(Lazy<double>, t));
    return recorded();
}
'''),
    ('templates', 1022152529, r'''
#include <stdio.h>
#include <tuple>
''' + RECORDER + r'''
template <class... T> struct Va;
template <class T, int N> struct Pa { char c; T t; };
template <class T> struct Normal { char c; T t; };
#pragma pack(push, 1)
template <class... T> struct Va { char c; long l; };
template <class T> struct Pa<T, 1> { char c; T t; short s; };
template <> struct Pa<double, 7> { char c; double d; };
template <class T> union Un { T t; char c[5]; };
struct Outer { template <class T> struct Inner { char c; T t; }; char x; };
template <class T> struct Mem { struct N { char c; T t; }; N n; T v; T get() const { return n.t + v; } };
template <class T> T twice(T v) { struct L { char c; T t; } l{1, v}; return l.t * (T)sizeof(L); }
#pragma pack(pop)
template <class T> struct Holder { Normal<T> a; Pa<T, 1> b; Outer::Inner<T> c; };
#define S(...) (int)sizeof(__VA_ARGS__), (int)alignof(__VA_ARGS__)
int cpp_test_entry() {
    printf("%d %d %d %d %d %d\n", S(Va<int, char>), S(Va<>), S(Pa<int, 1>));
    printf("%d %d %d %d %d %d\n", S(Pa<int, 2>), S(Pa<double, 7>), S(Un<int>));
    printf("%d %d %d %d %d %d %d %d\n", S(Outer::Inner<long>), S(Mem<double>), S(Normal<long>), S(Holder<long>));
    Mem<double> m; m.n.t = 1.25; m.v = 2; Mem<double> k = m;
    printf("%g %ld\n", k.get(), twice(5L));
    return recorded();
}
'''),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp', cpp_args=['-std=c++17'])),)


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++17') == expected


def test_a_malformed_pack_value_is_an_error():
    with pytest.raises(Exception, match='malformed #pragma pack'):
        CppParser('arm64-apple-darwin').parse(units('#pragma pack(3)\nstruct S { char c; int i; };')[0][1])


@pytest.mark.parametrize('declaration', ('struct S { char c; long l; }', 'template <class T> struct P { char c; T l; }; using S = P<long>'))
@pytest.mark.parametrize('pragma,size', (('pack(1)', 9), ('pack(4)', 12), ('pack(16)', 16), ('pack()', 16)))
def test_the_value_at_the_definition_counts(declaration, pragma, size):
    source = '#pragma ' + pragma + '\n' + declaration + ';\n#pragma pack(2)\nstatic_assert(sizeof(S) == %d, "");'
    CppParser('arm64-apple-darwin').parse(units(source % size)[0][1])
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source % (size + 1))[0][1])
