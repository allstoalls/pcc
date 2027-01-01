"""Assignment from a braced list and `C::operator@(arguments)`.

N4659 [expr.ass]/9, [over.ass], [over.oper]/4. `x = {v}` initializes the parameter of
an `operator=`, or a new value of a scalar type. `Base::operator=(other)` assigns the
base subobject, also when the class or the base declares no operator. GAPS are explicit.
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
    ('bind-assignment-prvalue', 42, r'''
static int steps;
static int drops;
struct Option;
struct Key {
    int n;
    template<class T> Option operator=(T &&value) const;
};
struct Option : Key {
    Option(const Key &key, int value) : Key{key.n + value} {}
    Option(const Option &) = delete;
    ~Option() { ++drops; }
};
template<class T> Option Key::operator=(T &&value) const { return {*this, value}; }
static int value() { steps = 1; return 18; }
static Key key() { steps = steps * 10 + 2; return Key{23}; }
static int consume(const Option &v) { return drops == 0 ? v.n : 0; }
int cpp_test_entry() {
    int result = consume(key() = value());
    return steps == 12 ? result + drops : 0;
}
'''),
    ('explicit-ref-qualified-template', 42, r'''
#include <utility>
template<class T> struct Holder {
    int n;
    void operator=(const Holder &other) && { std::move(*this).operator=(other.n); }
    void operator=(const Holder &other) & { operator=(other.n); }
    template<class U> void operator=(U &&v) && { n = v + 2; }
    template<class U> void operator=(U &&v) & { n = v; }
};
int cpp_test_entry() {
    Holder<int> h{0};
    const Holder<int> from{20};
    h.operator=(from);
    int first = h.n;
    std::move(h).operator=(from);
    return first + h.n;
}
'''),
    ('braced-lists', 1936304008, r'''
#include <string>
#include <vector>
#include <initializer_list>
''' + RECORDER + r'''
struct A { int x; A(int v) { x = v; } A(int a, int b) : x(a * b) {} };
struct B { int s = 0; B &operator=(std::initializer_list<int> l) { s = 0; for (int i : l) s += i; return *this; } B &operator=(const B &) = default; };
struct C { std::string a; int b; };
template <class T> struct D { T t; D() : t(5) {} D(T v) : t(v) {} template <class U = T> D &operator=(U &&u) { t = u + 100; return *this; } };
static void program() {
  A a(1); a = {2}; printf("%d ", a.x); a = {3, 4}; printf("%d ", a.x);
  B b; b = {1, 2, 3}; printf("%d ", b.s); b = {}; printf("%d\n", b.s);
  std::vector<int> v; v = {1, 2, 3}; printf("%d ", (int)v.size()); v = {}; printf("%d\n", (int)v.size());
  std::string s = "abc"; s = {}; printf("%d ", (int)s.size()); s = 'q'; printf("%s ", s.c_str()); s = {'a', 'b'}; printf("%s\n", s.c_str());
  D<int> d; d = {7}; printf("%d ", d.t); d = 7; printf("%d\n", d.t);
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('qualified-operators', 2107045608, RECORDER + r'''
struct B { int v; B() : v(1) {} B &operator=(const B &o) { v = o.v + 1; return *this; } int operator+(int x) { return v + x; } int operator-(int x) { return v - x; } };
struct D : B { D() {} D &operator=(const D &o) { B::operator=(o); return *this; } int f() { return B::operator+(4); } int operator-(int x) { return 100 + B::operator-(x); } };
struct T { int x; }; struct U : T { U() { x = 3; } U &operator=(const U &o) { T::operator=(o); T::operator=(T{x + 1}); return *this; } };
struct M { int *p; M() : p(new int(1)) {} M(M &&o) : p(o.p) { o.p = nullptr; } M &operator=(M &&o) { delete p; p = o.p; o.p = nullptr; return *this; } ~M() { delete p; } }; struct N : M { N() {} N(N &&) = default; N &operator=(N &&o) { M::operator=(static_cast<M &&>(o)); return *this; } };
static void program() { D a, b; b.v = 6; a = b; printf("%d %d %d %d\n", a.v, a.f(), a.B::operator+(2), a - 1); a.B::operator=(b); printf("%d\n", a.v); U u, w; w.x = 9; u = w; printf("%d\n", u.x); N m, n; *n.p = 5; m = static_cast<N &&>(n); printf("%d %d\n", *m.p, n.p == nullptr); D *q = &a; q->B::operator=(b); printf("%d %d\n", a.v, q->B::operator-(1)); }
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('qualified-operators-in-templates', 1155526705, RECORDER + r'''
template <class T> struct B { T v; B() : v(1) {} B &operator=(const B &o) { v = o.v + 1; return *this; } T operator+(T x) { return v + x; } T get() { return v; } };
template <class T> struct D : B<T> { D() {} D &operator=(const D &o) { B<T>::operator=(o); return *this; } T f() { return B<T>::operator+(4) + B<T>::get(); } };
struct E : B<int> { E() {} using Base = B<int>; E &operator=(const E &o) { B<int>::operator=(o); Base::operator=(o); return *this; } };
static void program() { D<int> a, b; b.v = 6; a = b; printf("%d %d\n", a.v, a.f()); E e, f; f.v = 9; e = f; printf("%d\n", e.v); }
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('named-operator', 383459728, r'''
''' + RECORDER + r'''
template <class T> struct Pointer {
  T *p;
  Pointer(T *a) : p(a) {}
  Pointer(Pointer &&o) : p(o.p) { o.p = nullptr; }
  Pointer &operator=(Pointer &&o) & noexcept { return this->template operator=<T>(static_cast<Pointer &&>(o)); }
  template <class U> Pointer &operator=(Pointer<U> &&o) & noexcept { p = o.p; o.p = nullptr; return *this; }
};
template <class T> struct Overloaded {
  T v;
  Overloaded(T a) : v(a) {}
  Overloaded &operator=(const Overloaded &o) { v = o.v + 1; return *this; }
  Overloaded &operator=(T o) { v = o; return *this; }
};
template <class T> struct Implicit {
  T v;
  Implicit &set(const Implicit &o) { return this->operator=(o); }
  Implicit &take(Implicit &&o) { this->operator=(static_cast<Implicit &&>(o)); return *this; }
};
template <class T> struct Other {
  T v;
  template <class U> Other &operator=(const Other<U> &o) { v = T(o.v) + 1; return *this; }
};
int cpp_test_entry() {
  int a = 4, b = 5;
  Pointer<int> x(&a), y(&b);
  x = static_cast<Pointer<int> &&>(y);
  printf("%d %d\n", *x.p, y.p == nullptr);
  Overloaded<int> m(1), n(5), *q = &n;
  m.operator=(n);
  q->operator=(7);
  printf("%d %d\n", m.v, n.v);
  Implicit<int> i{1}, j{5}, *k = &j;
  i.operator=(j);
  k->operator=(Implicit<int>{7});
  printf("%d %d", i.v, j.v);
  i.set(j);
  j.take(Implicit<int>{3});
  printf(" %d %d\n", i.v, j.v);
  Other<int> o{1};
  Other<long> l{5};
  o.template operator=<long>(l);
  printf("%d", o.v);
  l.v = 8;
  o.operator=<long>(l);
  printf(" %d\n", o.v);
  return recorded();
}
'''),
    ('other-results', 2063457882, r'''
''' + RECORDER + r'''
int k = 0;
struct Void { int v; void operator=(const Void &o) { v = o.v * 2 + k; } };
struct Value { int v; Value operator=(const Value &o) { v = o.v + 1; return *this; } };
struct Const { int v; const Const &operator=(const Const &o) { v = o.v + 1; return *this; } };
struct Bool { int v; bool operator=(int o) { v = o; return o > 3; } Bool &operator=(const Bool &) = default; };
struct Holder { Void s; int w; };
template <class T> struct Template { T v; void operator=(const Template &); };
template <class T> void Template<T>::operator=(const Template &o) { v = o.v + 3; }
static void copy(Template<int> *p, Template<int> *q) { p->operator=(*q); }
Void x{1}, y{5};
static Void &left() { k = 10; return x; }
static Void &right() { k = k + 1; return y; }
static Void make() { return Void{5}; }
int cpp_test_entry() {
  left() = right();
  printf("%d", x.v);
  k = 0;
  x = make();
  y = {8};
  printf(" %d %d\n", x.v, y.v);
  Value a{1}, b{4}, c = (a = b);
  Const d{1}, e{4}, f{0};
  f = d = e;
  printf("%d %d %d %d\n", a.v, c.v, d.v, f.v);
  Bool g{1}, h{2};
  bool high = g = 4, low = g = 3;
  h = g;
  printf("%d %d %d\n", high, low, h.v);
  Holder i{{1}, 2}, j{{3}, 4};
  i = j;
  Template<int> m{1}, n{4};
  copy(&m, &n);
  printf("%d %d %d\n", i.s.v, i.w, m.v);
  return recorded();
}
'''),
    ('from-enumerations', 3540566, r'''
enum class Kind : char { a = 3, b = 5 }; enum Plain { c = 4 }; struct Tag { int k; Tag &operator=(Kind v) { k = int(v); return *this; } Tag &operator=(int v) { k = v * 10; return *this; } }; struct Holds { Kind v; Holds(Kind x) : v(x) {} }; struct From { operator Kind() const { return Kind::b; } }; struct Only { int k; Only &operator=(const Kind &v) { k = int(v) + 1; return *this; } };
int cpp_test_entry() { Tag t; int r; t = Kind::a; r = t.k; const Kind held = Kind::b; t = held; r = r * 10 + t.k; t = c; r = r * 100 + t.k; Holds h(Kind::a); h = Kind::b; r = r * 10 + int(h.v); From f; Only o; o = f; r = r * 10 + o.k; (o = Kind::a) = Kind::b; return r * 10 + o.k; }
'''),
    ('static-objects', 8216, r'''
struct S { S() noexcept; ~S() = default; S(const S &o) noexcept = default; S &operator=(const S &o) noexcept = default; S &operator=(S &&o) noexcept = default; S(S &&o) noexcept = default; S &operator=(int k) noexcept { a = k; return *this; } template <class T> static S make() { return S((unsigned short)sizeof(T)); } int twice() const { return a * 2; } private: explicit S(unsigned short k) noexcept : a(k) {} unsigned short a; };
inline S::S() noexcept : a(7) {} namespace n { static auto kept = ::S::make<int>(); static auto doubled = kept.twice(); static auto other = S::make<long>(); void set(::S s) { kept = s; doubled = kept.twice(); } const S get() { return kept; } }
int cpp_test_entry() { int r = n::doubled; n::set(S::make<char>()); r = r * 10 + n::doubled; n::set(n::other); return r * 100 + n::get().twice(); }
'''),
    ('members-of-this', 14755, r'''
struct T { int v; T(int x = 5) : v(x) {} T &operator=(T &&o) { v = o.v; o.v = 0; return *this; } T(T &&o) : v(o.v) {} }; struct A { int a, b; }; struct U { T t; A a; T *p; int n; void reset() { t = {}; a = {}; n = t.v; t = {n + 2}; a = {n, t.v}; this->t = {t.v * 2}; (*this).a = {a.b, a.a}; } };
int cpp_test_entry() { U u; u.t = {9}; u.a = {1, 2}; u.reset(); return u.t.v * 1000 + u.a.a * 100 + u.a.b * 10 + u.n; }
'''),
    ('shift-assignment-functions', 41211024, r'''
struct U { unsigned v;
U &operator<<=(int n) { v <<= n; return *this; } };
U &operator>>=(U &u, int n) { u.v >>= n; return u; }
struct W { int v; };
inline W &operator<<=(W &w, int n);
W &operator<<=(W &w, int n) { w.v += n; return w; }
template <class T> T twice(T t) { t <<= 1; t >>= 0; return t; }
int cpp_test_entry() { U u{3}; (u <<= 4) >>= 1;
W w{5}; w <<= 2; w <<= 3; operator<<=(w, 100);
int i = 3; i <<= 2; return u.v + w.v * 100 + i * 100000 + twice(U{2}).v * 10000000; }
'''),
)
# Rejected by both compilers.
INVALID = (
    ('void f(int a){a={3.5};}', 'cpp.narrowing-conversion'),
    ('void f(int a){a={1,2};}', 'cpp.too-many-initializers'),
    ('struct A{int x;explicit A(int v):x(v){}};void f(A a){a={2};}', 'cpp.explicit-copy-list'),
    ('void f(){const int a=1;a={2};}', 'cpp.const-assignment'),
    ('int a[2];void f(){a={1,2};}', 'cpp.array-not-assignable'),
    ('struct B{B&operator=(const B&)=delete;};struct D:B{void f(const D&o){B::operator=(o);}};', 'cpp.use-of-deleted-function'),
    ('struct B{};struct D:B{void f(const D&o){B::operator=(o,o);}};', 'cpp.no-viable-overload'),
    ('struct B{private:B&operator=(const B&);};struct D:B{void f(const D&o){B::operator=(o);}};', 'cpp.member-access'),
    ('struct B{};struct C{};struct D:B{void f(const D&o){C::operator=(o);}};', 'cpp.nonstatic-member-without-object'),
)
# Valid programs that are not implemented.
GAPS = (
    ('struct B{};struct D:B{void f(){B::operator=({});}};', 'cpp.unsupported.class-operators'),
    ('struct B{int v;};B&g();void f(B&b){g().B::operator=(b);}', 'cpp.unsupported.class-operators'),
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
