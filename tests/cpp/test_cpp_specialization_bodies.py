"""Members of class templates and member templates that need the tokens of each specialization.

N4659 [temp.inst], [temp.deduct]/8, [dcl.align], [dcl.attr.noreturn], [class.derived].
A definition that is bound once covers arithmetic, pointer and enumeration arguments. Any
other argument binds the tokens of the definition again. The rows also have `alignas` on
data members, `decltype(...)` as a base class and `[[noreturn]]` definitions. GAPS are explicit.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY as LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('class-arguments', 686529412, RECORDER + r'''
struct Plain { int v; }; struct Owner { int v; Owner() : v(3) {} Owner(int a) : v(a) {} Owner(const Owner &o) : v(o.v + 10) {} ~Owner() {} }; enum class E { a, b }; enum F { c, d };
template <class T> struct C { T v; enum { k = sizeof(T) }; struct N { int k; }; N n; T f(T a) { return a; } T *p() { return &v; } T g() { return v; } int size() { return k; } static T *q(T *a) { return a; } };
template <class T> struct R { T v; R(T a) : v(a) {} }; template <class A, class B> struct Overloads { static int s(A) { return 1; } static char s(B) { return 2; } };
struct Holder { C<Plain> c; C<int> i; }; int twice(int a) { return a * 2; }
struct Base { int b; Base() : b(4) {} static Base make(); }; Base made(); struct D : decltype(made()) { int e; D() : e(5) {} }; template <class T> struct Derived : decltype(T::make()) { int g() { return this->b; } };
static void program() {
  C<Plain> a{{1}, {2}}; printf("%d %d %d %d\n", a.f(Plain{3}).v, a.p()->v, a.g().v, a.n.k); C<Owner> o; o.n.k = 7; printf("%d %d %d %d\n", o.v.v, o.p()->v, o.size(), o.n.k); Owner w(1); printf("%d %d\n", o.f(w).v, o.q(&w)->v);
  C<E> e{E::b, {0}}; printf("%d\n", (int)e.f(E::a) + (int)e.g()); F z = d; printf("%d\n", *C<F>::q(&z)); int x = 3; R<int &> r(x); r.v = 4; printf("%d\n", x); C<int (*)(int)> t{twice, {0}}; printf("%d\n", t.v(5));
  Holder h{{{3}, {0}}, {4, {0}}}; printf("%d %d\n", h.c.g().v, h.i.g()); printf("%d %d\n", (int)sizeof(Overloads<Plain, int>::s(Plain())), (int)sizeof(Overloads<Plain, int>::s(1)));
  D y; printf("%d %d\n", y.b, y.e); Derived<Base> u; printf("%d\n", u.g());
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('member-template-operators', 1529, RECORDER + r'''
struct Q { template <class T> static bool f(const T &a, const T &b) { return a == b; } };
template <class T> struct S { T v; }; template <class T> bool operator==(const S<T> &a, const S<T> &b) { return a.v == b.v; }
static void program() { S<int> a{1}, b{1}; printf("%d\n", Q::f(a, b));
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('string-operators', 1498, r'''
#include <string>
''' + RECORDER + r'''
struct Q { template <class T> static bool f(const T &a, const T &b) { return a == b; } };
static void program() { std::string a("x"), b("y"); printf("%d\n", Q::f(a, b));
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('member-alignment', 1961737954, RECORDER + r'''
struct A { char c; alignas(8) char b[5]; char d; };
struct B { alignas(double) unsigned char bytes[8]; unsigned long index; };
struct C { char a; alignas(16) int x, y; };
struct D { A a; alignas(4) short s; };
struct E : A { char e; };
struct F : A { alignas(8) char e; };
template <class T, class U> struct Buf { alignas(alignof(T) > alignof(U) ? alignof(T) : alignof(U)) unsigned char b[sizeof(T)]; char tail; Buf() : tail('x') {} };
union U { char c; alignas(8) char d[3]; };
B by(B b, int k) { b.index += k; b.bytes[0] = 7; return b; }
struct G { alignas(0) char c; alignas(4) alignas(8) char d; alignas(16) mutable const char *p; };
int sum(int a, C c, int b) { return a + c.x + c.y + b + c.a; }
static void program() {
  printf("%d %d %d %d %d %d %d %d\n", (int)sizeof(A), (int)alignof(A), (int)sizeof(B), (int)alignof(B), (int)sizeof(C), (int)alignof(C), (int)sizeof(D), (int)alignof(D));
  printf("%d %d %d %d\n", (int)sizeof(E), (int)sizeof(F), (int)sizeof(U), (int)alignof(U));
  A a{'a', {1, 2, 3, 4, 5}, 'd'}; printf("%d %d\n", int((char *)&a.b - (char *)&a), int(&a.d - (char *)&a));
  C c{'c', 3, 4}; printf("%d %d %d\n", int((char *)&c.x - &c.a), int((char *)&c.y - &c.a), sum(1, c, 2));
  B b{{1, 2}, 5}; b = by(b, 3); printf("%d %d %d\n", b.bytes[0], b.bytes[1], (int)b.index);
  Buf<char, long> q; Buf<double, char> r; printf("%d %d %c%c\n", (int)sizeof q, (int)sizeof r, q.tail, r.tail);
  printf("%d %d\n", (int)sizeof(G), (int)alignof(G));
  D d[2]; printf("%d\n", int((char *)&d[1].s - (char *)&d[0]));
  B *h = new B(b); printf("%d %d\n", h->bytes[0], (int)((unsigned long)h % 8)); delete h;
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('substitution-failures', 1292250363, r'''
#include <utility>
''' + RECORDER + r'''
template <class...> using V = void;
struct Call { int operator()(int) const; }; class Hidden { int p; }; struct Shown { int p; }; struct None {}; struct FromInt { explicit FromInt(int); }; struct FromPointer { FromPointer(int *); };
template <class T, class U, class = void> struct Lists { static constexpr int v = 0; }; template <class T, class U> struct Lists<T, U, V<decltype(U{std::declval<T>()})>> { static constexpr int v = 1; };
template <class T, class U, class = void> struct Assigns { static constexpr int v = 0; }; template <class T, class U> struct Assigns<T, U, V<decltype(std::declval<T>() = std::declval<U>())>> { static constexpr int v = 1; };
template <class T, class = void> struct Dereferences { static constexpr int v = 0; }; template <class T> struct Dereferences<T, V<decltype(*std::declval<T>())>> { static constexpr int v = 1; };
template <class T, class = void> struct Calls { static constexpr int v = 0; }; template <class T> struct Calls<T, V<decltype(std::declval<T>()(1))>> { static constexpr int v = 1; };
template <class T, class = void> struct Member { static constexpr int v = 0; }; template <class T> struct Member<T, V<decltype(std::declval<T>().p)>> { static constexpr int v = 1; };
template <class T, class = void> struct Converts { static constexpr int v = 0; }; template <class T> struct Converts<T, V<decltype(T(1))>> { static constexpr int v = 1; };
template <class T> auto once(T t) -> decltype(t(1)) { return t(1); } int once(int) { return 4; }
template <class T, class U> auto cast(T, U u) -> decltype(static_cast<T>(u)) { return static_cast<T>(u); } int cast(None, int) { return 4; }
static void program() {
  printf("%d%d%d%d%d\n", Lists<int, long>::v, Lists<int, bool>::v, Lists<double, int>::v, Lists<int *, int>::v, Lists<char, int>::v);
  printf("%d%d%d %d%d\n", Assigns<int &, long>::v, Assigns<const int &, long>::v, Assigns<int, int>::v, Dereferences<int *>::v, Dereferences<int>::v);
  printf("%d%d%d%d %d%d%d %d%d\n", Calls<Call>::v, Calls<int>::v, Calls<int (*)(int)>::v, Calls<int (*)()>::v, Member<Hidden>::v, Member<int>::v, Member<Shown>::v, Converts<FromInt>::v, Converts<FromPointer>::v);
  printf("%d %d %d %d\n", once(3), once([](int a) { return a; }), cast(3, 4L), cast(None(), 1));
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('noreturn-definitions', 1898757567, RECORDER + r'''
template <class T> [[noreturn]] void stop(T a) { throw a; }
struct S { int v; [[noreturn]] void f() const { throw v; } template <class U> [[noreturn]] static U g(U a) { throw a + 1; } [[noreturn]] void h(); };
void S::h() { throw v * 7; }
template <class T> struct Q { [[noreturn]] static T f(T a) { throw a * 2; } };
[[noreturn]] void ends(int a) { if (a) throw 9; return; }
[[noreturn]] int result(int a) { throw a; }
inline int chosen(int x) { if (x) return 3; ends(4); }
template <class F> int caught(F f) { try { f(); } catch (int a) { return a; } return -1; }
static void program() {
  printf("%d %d %d\n", caught([] { stop(1); }), caught([] { S s{2}; s.f(); }), caught([] { S::g(2); }));
  printf("%d %d %d\n", caught([] { Q<int>::f(2); }), caught([] { ends(1); }), caught([] { result(5); }));
  printf("%d %d %d\n", caught([] { S s{2}; s.h(); }), chosen(1), caught([] { chosen(0); }));
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('static-members-in-signatures', 48618, RECORDER + r'''
template <bool B, class T> struct E {}; template <class T> struct E<true, T> { using type = T; };
template <bool V> struct BC { static constexpr bool value = V; }; template <class A> struct Is : BC<false> {}; template <> struct Is<int> : BC<true> {}; template <class A> struct Own { static constexpr bool value = true; };
namespace n { struct K { static constexpr bool ok = true; enum { yes = 1 }; }; }
template <class T> struct O { T v;
  template <class F, typename E<!(Is<T>::value && Is<F>::value), int>::type = 0> void a(F f) { v = f + 1; }
  template <class F, typename E<Own<T>::value && Own<F>::value, int>::type = 0> void b(F f) { v = f + 2; }
  template <class F, typename E<n::K::ok && Own<F>::value, int>::type = 0> void c(F f) { v = f + 3; }
  template <class F, typename E<n::K::yes && Own<F>::value, int>::type = 0> void d(F f) { v = f + 4; }
  };
template <class F, typename E<n::K::ok && Own<F>::value, int>::type = 0> int g(F f) { return f + 3; }
template <class F, typename E<Is<int>::value && Own<F>::value, int>::type = 0> int h(F f) { return f + 3; }
static void program() { O<long> o; o.a(4); o.b(5); o.c(6); o.d(7); g(4); h(5); printf("%ld\n", o.v); }
int cpp_test_entry() { program(); return recorded(); }
'''),
)
# Rejected by both compilers.
INVALID = (
    ('struct S{[[noreturn]]int x;};', 'cpp.invalid-noreturn'),
    ('[[noreturn]] static int x;', 'cpp.invalid-noreturn'),
    ('void f();[[noreturn]] void f(){throw 1;}', 'cpp.invalid-noreturn'),
    ('struct S{alignas(3) int x;};', 'cpp.invalid-alignment'),
    ('struct S{alignas(2) int x;};', 'cpp.invalid-alignment'),
    ('struct D:decltype(1){};', 'cpp.invalid-base'),
    ('template<class T>struct C{T v;};struct N{N(int);};C<N>c;', 'cpp.deleted-default-constructor'),
)
# Valid programs that are not implemented.
GAPS = (
    ('struct S{[[noreturn]] virtual void f(){throw 1;}};', 'cpp.unsupported.exceptions'),
    ('template<class T>struct C{T f(T);};template<class T>T C<T>::f(T a){return a;}', 'cpp.unsupported.template-id-declarators'),
    ('struct S{int v;S(int);~S();};[[noreturn]] S f(){throw 1;}', 'cpp.unsupported.class-result-fallthrough'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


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


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


@pytest.mark.parametrize('source', [row[0] for row in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++17')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
