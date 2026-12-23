"""Conversions to classes, using-declarations of operators, and class queries.

C++17 [expr.static.cast]/4, [expr.cast], [namespace.udecl], [class.dtor]/4 for
class templates, [class]/7, and the addresses of empty bases in [intro.object]/8.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)

PROGRAMS = {
    "casts-to-classes": """struct H { short x; H() = default; H(float v) : x((short)v) {} operator float() const { return x; } };
struct W { int v; explicit W(int n) : v(n) {} W(const W &o) : v(o.v + 1) {} ~W() {} };
struct E {};
int take(E, int a) { return a; }
H add(H a, int b) { return static_cast<H>(b); }
int cpp_test_entry() {
    H h = static_cast<H>(40);
    H k = (H)2;
    float f = static_cast<float>(h) + static_cast<float>(k);
    if (static_cast<W>(3).v != 3) return 1;
    const W w(5);
    if (static_cast<W>(w).v != 6) return 2;
    if ((float)add(h, 7) != 7) return 3;
    if (take(static_cast<E>(E{}), 4) != 4) return 4;
    return (int)f;
}
""",
    "using-operators": """namespace a { struct S { int v; }; inline S operator+(S x, S y) { S r; r.v = x.v + y.v; return r; }
 inline int operator<<(S x, int n) { return x.v << n; } inline bool operator==(S x, S y) { return x.v == y.v; }
 struct T { int v; }; }
namespace b { using a::operator<<; using a::operator+; using a::S; int f(S s) { return s << 1; }
 int g(S s) { return operator<<(s, 1) + operator+(s, s).v; } }
int cpp_test_entry() { a::S s; s.v = 10; return b::f(s) + b::g(s) - 18; }
""",
    "defaulted-template-destructors": """int n;
template<class T> class V { public: virtual ~V() = default; virtual const T &get() const = 0; };
template<class T> class P : public V<T> { public: P(T v) : value(v) {} const T &get() const override { return value; } ~P() override { n += 2; } private: T value; };
template<class T> struct D { T v; ~D() = default; };
struct N { ~N() { n += 10; } };
template<class T> struct Q { T v; ~Q() = default; };
int cpp_test_entry() { int r; { P<int> p(30); const V<int> &v = p; r = v.get(); } { Q<N> q; } D<int> d{0}; return r + n + d.v; }
""",
    "standard-layout": """#include <type_traits>
struct A { int x; };
struct B { int x; private: int y; };
struct C { virtual int f() { return 1; } };
struct D : A {};
struct E : A { int z; };
struct F { int &r; };
struct Em {};
struct H : Em { int n; Em e; };
struct I { B b[2]; };
struct K { private: int a; int b; public: static int s; };
union U { int a; B b; };
union V { int a; A b; };
struct W : A { static int s; };
struct X { ~X() {} short v; X(float); };
template<class T> int ask(T) { return std::is_standard_layout<T>::value; }
int cpp_test_entry() {
    int bits = 0;
#define ASK(T) bits = bits * 2 + std::is_standard_layout_v<T>
    ASK(A); ASK(B); ASK(C); ASK(D); ASK(E); ASK(F); ASK(H);
    ASK(I); ASK(K); ASK(U); ASK(V); ASK(W); ASK(X); ASK(int);
    if (bits != 0x24af) return bits >> 8;
    int more = 0;
#undef ASK
#define ASK(T) more = more * 2 + std::is_standard_layout_v<T>
    ASK(int &); ASK(void); ASK(const A); ASK(A *);
    if (more != 3) return 3;
    return ask(A()) + ask(1) == 2 ? 42 : 4;
}
""",
    "empty-bases-beside-members": """struct Em {}; struct M { int k; Em e; }; struct N : Em { M m; }; struct P : Em { virtual int f() { return 1; } }; struct R { int a; Em e; }; int cpp_test_entry() { return sizeof(N) == 8 && sizeof(R) == 8 ? 42 : 1; }
""",
}


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_owned_program(name, tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAMS[name], target_triple=TARGET)
    assert run_owned_cpp([("class.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_reference_result(name, tmp_path):
    assert run_reference_cpp([("class.cpp", PROGRAMS[name])], tmp_path) == 42


ERRORS = {
    "no-constructor": ("struct S { int v; }; S f() { return static_cast<S>(1); }", "cpp.unsupported.class-initialization"),
    "empty-class": ("struct S {}; S f() { return static_cast<S>(1); }", "cpp.unsupported.class-initialization"),
    "missing-operator": ("namespace a { struct S {}; } using a::operator+;", "cpp.undeclared"),
}
# The base would share its address with the subobject of the same type that starts the first member.
CONFLICTS = {
    "member-of-the-first-member": "struct E {}; struct M { E e; int k; }; struct N : E { M m; };",
    "union": "struct E {}; union M { E e; int k; }; struct N : E { M m; };",
    "array": "struct E {}; struct M { E e[2]; int k; }; struct N : E { M m; };",
    "base-of-the-base": "struct E {}; struct B : E {}; struct N : B { E e; int k; };",
}


@pytest.mark.parametrize("name", ERRORS)
def test_errors(name):
    text, code = ERRORS[name]
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(text)
    assert error.value.code == code


@pytest.mark.parametrize("name", CONFLICTS)
def test_empty_base_at_the_address_of_its_own_type_is_diagnosed(name):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(CONFLICTS[name])
    assert error.value.code == "cpp.unsupported.base-classes"
