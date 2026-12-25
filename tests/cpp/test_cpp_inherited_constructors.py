"""Constructors that a using-declaration takes from the base, N4659 [class.inhctor.init], [namespace.udecl].

The programs count the copies of class parameters: an inherited constructor makes none.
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
    ('constructors-of-the-base', 2042894974, r'''
#include <exception>
#include <memory>
#include <string>
''' + RECORDER + r'''
struct Loud { int n; Loud(int k) : n(k) { printf("+%d ", n); } Loud(const Loud &o) : n(o.n) { printf("copy "); } Loud(Loud &&o) : n(o.n) { printf("move "); } ~Loud() { printf("-%d ", n); } };
struct Tag {};
class Base {
  public:
    int a; std::string text;
    Base() : a(-1) {}
    Base(int n, std::string s = "none") : a(n), text(std::move(s)) {}
    explicit Base(const char *s, Tag, double d = 2.5) : a(int(d * 2)), text(s) {}
    Base(Loud loud, Loud &other, int &&last) : a(loud.n + other.n + last) {}
    Base(long, long) = delete;
    virtual ~Base() { printf("~Base "); }
    virtual const char *name() const { return "Base"; }
  protected:
    Base(int, int, int) : a(3) {}
};
class Derived : public Base {
    using Base::Base;
  public:
    int extra = 7; std::unique_ptr<int> p = std::make_unique<int>(5); Loud member{9};
    Derived(int n, int m) : Base(n), extra(m) {}
    const char *name() const override { return "Derived"; }
    static int three() { return Derived(1, 2, 3).a; }
};
struct Third : Derived { using Derived::Derived; int last = extra + 1; };
template <class T> struct Box { T value; Box(T v) : value(v) {} Box(T v, int n) : value(v + n) {} };
template <class T> struct Named : Box<T> { using Box<T>::Box; T twice() { return this->value * 2; } };
struct Alias : Base { using Super = Base; using Super::Super; };
struct Error : std::exception { std::string what_; Error(std::string s) : what_(std::move(s)) {} const char *what() const noexcept override { return what_.c_str(); } };
struct IndexError : Error { using Error::Error; };
void take(const Derived &d) { printf("[%s %d %s %d %d] ", d.name(), d.a, d.text.c_str(), d.extra, *d.p); }
int cpp_test_entry() {
    { Derived d(4); take(d); Derived e(4, std::string("text")); take(e); Derived f("tag", Tag()); take(f); printf("\n"); }
    { Derived g(4, 5); take(g); Derived h; take(h); take(8); printf("%d\n", Derived::three()); }
    { Loud o(20); Derived i(Loud(10), o, 30); take(i); printf("\n"); }
    { Third t(6, "third"); printf("%d %d %s %s ", t.last, t.a, t.text.c_str(), t.name()); Third u("x", Tag{}, 4); printf("%d\n", u.a); }
    Named<int> n(4), m(4, 3); printf("%d %d %d\n", n.twice(), m.twice(), Alias(3, "alias").a);
    try { throw IndexError("out"); } catch (const Error &e) { printf("%s\n", e.what()); }
    Base *b = new Third(12, "made"); printf("%s %d\n", b->name(), b->a); delete b;
  return recorded();
}
'''),
    ('other-bases-and-constants', 1874365746, r'''
''' + RECORDER + r'''
struct Plain { int m; constexpr Plain() : m(1) {} };
struct Value { int n; constexpr Value(int k) noexcept : n(k) {} };
struct First : Value, Plain { using Value::Value; };
struct Second : Plain, Value { using Value::Value; int z = 5; };
struct Third : First { using First::First; };
constexpr Second constant(4);
static_assert(constant.n + constant.m + constant.z == 10, "");
struct Loud { int e; Loud() : e(2) { printf("loud\n"); } ~Loud() { printf("quiet\n"); } };
struct Mixed : Loud, Value { using Value::Value; };
int cpp_test_entry() {
  First a(4);
  Second b(6);
  Third c(8);
  const First d(9);
  printf("%d %d %d %d %d %d %d %d\n", a.n, a.m, b.n, b.m, b.z, c.n, c.m, d.n);
  {
    Mixed e(3);
    printf("%d %d %d\n", e.e, e.n, int(noexcept(First(1))));
  }
  printf("%d\n", constant.n);
  return recorded();
}
'''),
)
INVALID = (
    'struct A { A(int); }; struct B : A {}; struct C : B { using A::A; };',
    'struct A { explicit A(int); }; struct B : A { using A::A; }; void f(B); void g() { f(1); }',
    'struct A { A(int) = delete; }; struct B : A { using A::A; }; B b(1);',
    'struct A { A(int); }; struct B : A { using A::A; int &r; }; void f() { B b(1); }',
    'class A { A(int); }; struct B : A { using A::A; }; void f() { B b(1); }',
    'struct A { A(int); }; struct B : A { using A::A; B(int) = delete; }; void f() { B b(1); }',
    'struct A { A(int); }; struct B : A { using A::A; }; void f(const A &a) { B b(a); }',
)
GAPS = (
    ('struct A { int n; A(int k, ...) : n(k) {} }; struct B : A { using A::A; }; void f() { B b(4, 5); }', 'cpp.unsupported.variadic-functions'),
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
