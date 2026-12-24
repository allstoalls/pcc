"""Specializations and constants of class templates that a program names before it defines them.

N4659 [temp.expl.spec]/6, [temp.class.spec.match], [class.static.data]/3, [dcl.init.aggr]/8.
A specialization that is only named gets its definition from the partial
specialization that matches when a complete class is needed.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('definitions-after-names', 2144934149, r'''
''' + RECORDER + r'''
template<class T> struct A;
template<class T, class U = A<T>> struct B;
template<class... T> struct Pack;
using Named = B<char>;
template<class T> struct Holder { A<T> *p; };
Holder<int> holder;
extern Pack<int, char> *pack;

template<class T> struct A { static const int kind = 1; };
template<> struct A<char> { static const int kind = 2; int v = 3; };
template<class T> struct A<T *> { static const int kind = 3; };
template<> struct A<int> { static const int kind = 4; int v = 5; };
template<class T, class U> struct B { U u; };
template<class T, class... U> struct Pack<T, U...> { int size = sizeof...(U); };

// A template argument that is omitted stands for the default of the class that it names.
template<class T> struct Kind { static const int value = 0; };
template<class T> struct Kind<B<T>> { static const int value = 1; };
template<class T> struct Kind<B<T *>> { static const int value = 2; };
template<class T> struct Kind<B<T, int>> { static const int value = 3; };

int cpp_test_entry() {
    Named named;
    A<int> a;
    holder.p = &a;
    Pack<int, char> own;
    printf("%d %d %d\n", named.u.v, holder.p->v, own.size);
    printf("%d %d %d %d\n", A<long>::kind, A<char>::kind, A<char *>::kind, A<int>::kind);
    printf("%d %d %d %d %d\n", Kind<B<long>>::value, Kind<B<long *>>::value, Kind<B<long, int>>::value,
           Kind<B<long, char>>::value, Kind<A<int>>::value);
  return recorded();
}
'''),
    ('constants-in-the-class', 2112104777, r'''
''' + RECORDER + r'''
struct Limits {
    enum Kind { small, large };
    static const int first = 3;
    static const unsigned char byte = 'a' + 1;
    static const bool flag = first > 2;
    static const Kind kind = large;
    char room[first + 1];
    int read() const { return first + byte; }
};
const int Limits::first;
const Limits::Kind Limits::kind;
template<class T> struct Size {
    static const unsigned long bytes = sizeof(T);
    static const bool wide = bytes > 4;
    static int twice() { return 2 * bytes; }
};
template<int N> struct Array { int items[N]; };
struct Derived : Limits { static const int first = Limits::first * 10; };
static int through(const int &r) { return r; }
int cpp_test_entry() {
    const int *p = &Limits::first;
    const Limits::Kind &k = Limits::kind;
    Limits limits;
    printf("%d %d %d %zu\n", *p, k, through(limits.first), sizeof(limits.room));
    printf("%d %d %d\n", limits.read(), Limits::flag, limits.byte);
    printf("%lu %d %d\n", Size<double>::bytes, Size<char>::wide, Size<short>::twice());
    printf("%zu %d\n", sizeof(Array<Size<long>::bytes>), Derived::first);
  return recorded();
}
'''),
    ('default-member-initializers', 1389262685, r'''
''' + RECORDER + r'''

int made;
struct A { int v = 3; int w; double d = 1.5; };
struct B { int k; A a; int z = 2; };
struct Named { const char *text = "none"; bool set = false; unsigned char tag[4] = {}; };
struct Holds { Named named; int count; };
struct Counted { int n = ++made; };
struct Two { Counted a, b; };
template<class T> struct Box { T value; T other{}; };
struct Derived : A { int own = 4; };
struct Last : Derived {};

A plain() { return {}; }
A listed() { return {5}; }
int taken(A a) { return a.v * 100 + a.w * 10 + static_cast<int>(a.d); }
void show(const B &b) { printf("%d %d %d %.1f %d\n", b.k, b.a.v, b.a.w, b.a.d, b.z); }

int cpp_test_entry() {
    A a{1};
    const A b{};
    A c{1, 2, 3};
    A d = {};
    printf("%d %d %.1f %d %d %.1f %.1f %d\n", a.v, a.w, a.d, b.v, b.w, b.d, c.d, d.v);
    show(B{1});
    show(B{1, {4}});
    show(B{1, 2, 3, 4, 5});
    show(B{});
    printf("%d %d %d %d\n", taken({}), taken({6}), taken(plain()), taken(listed()));
    Holds holds{};
    printf("%s %d %d %d\n", holds.named.text, holds.named.set, holds.named.tag[2], holds.count);
    Two two;
    Two *more = new Two;
    printf("%d %d %d %d\n", two.a.n, two.b.n, more->b.n, made);
    delete more;
    Box<Named> box{};
    Box<int> small{1};
    printf("%s %s %d %d\n", box.value.text, box.other.text, small.value, small.other);
    Last last;
    printf("%d %d\n", last.v, last.own);
  return recorded();
}
'''),
    ('assignments-from-lists', 1435070111, r'''
''' + RECORDER + r'''
struct Text {
    char data[16] = {}; int size = 0;
    Text &operator+=(char c) { data[size++] = c; return *this; }
    Text &operator+=(const Text &other) { for (int i = 0; i < other.size; ++i) *this += other.data[i]; return *this; }
};
struct Pair { int a, b; };
struct Sum { int total = 0; Sum &operator+=(Pair p) { total += p.a * p.b; return *this; } };
struct Unit {
    constexpr Unit() = default;
    constexpr Unit(const Unit &) = default;
    constexpr Unit &operator=(const Unit &) = default;
};
int cpp_test_entry() {
    Text text;
    text += 'a';
    text += 'b';
    text += Text{{'d'}, 1};
    Sum sum;
    sum += {3, 4};
    sum += {5};
    Unit unit, other(unit);
    unit = other;
    printf("%s %d %d\n", text.data, text.size, sum.total);
  return recorded();
}
'''),
    ('static-objects', 585023475, r'''
''' + RECORDER + r'''
template<class T> struct Box { T v; Box(T n = 1) : v(n) {} };
template<int N> struct Size { static const int v = N; };
struct S { int a = 1; short b[2] = {}; double c = 2.5; };
S s = {}, t{7};
struct Text { static char s[3]; static const wchar_t w[3]; };
char Text::s[3] = "ab"; const wchar_t Text::w[3] = L"cd";
struct D { D() = default; int n = 42; };
int cpp_test_entry() {
    Box<int> b, c(2);
    D d{};
    printf("%d %d %d\n", b.v, c.v, Size<(int)2.5>::v);
    printf("%d %d %.1f %d %.1f\n", s.a, s.b[1], s.c, t.a, t.c);
    printf("%s %d %d\n", Text::s, Text::w[1], d.n);
  return recorded();
}
'''),
    ('members-of-specializations', 1569560509, r'''
''' + RECORDER + r'''
template<int N> struct T { virtual int f() { return N; } };
template<class U> struct S { int f(int x) { return x; } static int f(long x) { return 1; } int g() { return f(1) + f(1L); } };
struct A { int *p = 0; int q = 6; };
template<class T, class D = T *> struct U { T a; D d; };
template<class T> struct K { static constexpr int v = 1; };
template<class T> struct K<U<T>> { static constexpr int v = 2; };
struct B { int x = 40; };
struct D : B { D() {} };
int cpp_test_entry() {
    T<1> t;
    S<int> s;
    A *a = new A(), *b = new A{};
    printf("%d %d %d %d %d\n", t.f(), s.g(), a->p == nullptr, a->q, b->q);
    printf("%d %d\n", K<U<int>>::v, K<U<int, int>>::v);
    D d;
    printf("%d\n", d.x);
    delete a;
    delete b;
  return recorded();
}
'''),
)
INVALID = (
    'template<class T> struct A {}; A<int> a; template<> struct A<int> {};',
    'struct S { static const int n = 1; }; const int S::n = 1;',
    'struct S { static int n = 1; };',
    'int f(); struct S { static const int n = f(); };',
    'struct S { int a = 1; }; S s{1, 2};',
)
GAPS = (
    ('struct S { int a = 1, b = a; }; S f() { return S{2}; }', 'cpp.unsupported.default-member-initializer-path'),
    ('struct S { int a = 1; int b = a; }; void f() { S s{2}; }', 'cpp.unsupported.default-member-initializer-path'),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
