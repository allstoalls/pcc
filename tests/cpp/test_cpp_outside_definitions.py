"""Member types and special members that are defined after their class, N4659 [class.nest], [dcl.enum],
[dcl.fct.def.default].

`struct A::B { ... };` and `enum class A::E { ... };` complete what the class,
or a namespace, declares. A special member that is defaulted after its class
is user-provided, and its definition is the implicit one.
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
    ('first-look', 1385105337, r'''
#include <memory>
''' + RECORDER + r'''
class Counter {
public:
  Counter();
  Counter(const Counter &) = delete;
  ~Counter();
  int add(int n);
  enum class Mode : int;
  Mode mode() const;
private:
  struct State;
  std::unique_ptr<State> state;
};
enum class Counter::Mode : int { idle, busy = 4 };
struct Counter::State {
  int total = 0;
  Mode mode = Mode::idle;
  ~State() { printf("~State %d\n", total); }
};
Counter::Counter() : state(new State) {}
Counter::~Counter() = default;
int Counter::add(int n) {
  state->mode = Mode::busy;
  return state->total += n;
}
Counter::Mode Counter::mode() const { return state->mode; }
int cpp_test_entry() {
  Counter counter;
  printf("%d\n", int(counter.mode()));
  counter.add(3);
  printf("%d %d\n", counter.add(4), int(counter.mode()));
  return recorded();
}
'''),
    ('pimpl', 53074, r'''
#include <memory>
#include <string>
class W { public: explicit W(std::string s); ~W(); int size() const; struct In; private: struct Impl;
  std::unique_ptr<Impl> p; class Deep { public: struct Leaf; int k; }; static int leaf(Deep::Leaf *); };
  struct W::Impl { std::string s; int extra = 2; int total() const { return (int)s.size() + extra; }
  Impl(std::string t) : s(std::move(t)) {} }; struct W::Deep::Leaf { int v; }; struct W::In { int w;
  static int seen; }; int W::In::seen = 5; int W::leaf(Deep::Leaf *l) { return l->v; }
W::W(std::string s) : p(std::make_unique<Impl>(std::move(s))) {} W::~W() = default; int W::size() const {
  Deep::Leaf l{4}; return p->total() * 10 + leaf(&l); }
int cpp_test_entry() { W w("hello"); W::In i{3}; return w.size() + i.w * 1000 + W::In::seen * 10000; }
'''),
    ('pimpl-namespace', 317, r'''
namespace n { struct A { struct B; union U; enum class E : int; B *b; static int f(B *); }; } struct n::A::B {
  int v; B(int x) : v(x) {} virtual int g() { return v; } virtual ~B() {} }; namespace n { union A::U { int i;
  char c[4]; }; int A::f(B *b) { return b->g(); } } enum class n::A::E : int { x = 3 }; int cpp_test_entry() {
  n::A::B b(7); n::A a{&b}; n::A::U u; u.i = 1; return n::A::f(a.b) + u.c[0] * 10 + (int)n::A::E::x * 100; }
'''),
    ('default-outside', 422205, r'''
#include <vector>
int trace = 0; struct M { ~M() { trace += 1; } M() {} M(const M &) { trace += 100; } M &operator=(const M &) {
  trace += 1000; return *this; } }; struct V { virtual ~V(); virtual int f() { return 1; } }; V::~V() = default;
  struct D : V { M m; ~D() override; int f() override { return 2; } }; D::~D() = default;
struct C { M m; int k; C(); C(const C &); C(C &&); C &operator=(const C &); C &operator=(C &&); ~C(); };
  C::C() = default; C::C(const C &) = default; C::C(C &&) = default; C &C::operator=(const C &) = default;
  C &C::operator=(C &&) = default; C::~C() = default;
int cpp_test_entry() { { D d; V *v = new D; int k = v->f(); delete v; trace += k * 10000; } { C a; a.k = 4; C b(a);
  C c(static_cast<C &&>(b)); a = c; a = static_cast<C &&>(b); trace += a.k * 100000; } return trace; }
'''),
    ('defaulted-in-template', 435, r'''
template<class T> struct Slot { T held; int uses; Slot(); Slot(T held) : held(held), uses(1) {} ~Slot(); };
struct Tally { static int made; static int gone; int id; Tally() : id(++made) {} ~Tally() { gone += id; } };
  int Tally::made; int Tally::gone;
template<class T> Slot<T>::Slot() = default; template<class T> Slot<T>::~Slot() = default;
int cpp_test_entry() { { Slot<Tally> a, b; a.uses = 3; Tally::made += a.uses; } Slot<long> c(4);
  return Tally::made + Tally::gone * 10 + c.held * 100; }
'''),
)
INVALID = (
    'struct S{S(int);};S::S(int)=default;',
    'struct S{~S();};S::~S()=default;S::~S(){}',
    'struct S{~S()=default;};S::~S()=default;',
    'struct D{D(const D&)=delete;D(){}};struct S{D d;S();S(const S&);};S::S(const S&)=default;',
    'struct S{const int k;S();};S::S()=default;',
    'struct S{int&r;S&operator=(const S&);};S&S::operator=(const S&)=default;',
    'struct S{void operator=(const S&);};void S::operator=(const S&)=default;',
    'struct S{S&operator=(int);};S&S::operator=(int)=default;',
    'struct S{int f();};int S::f()=default;',
    'int f()=default;',
    'struct S{S();};S::S()=default',
    'struct S{S()noexcept;};S::S()=default;',
    'class S{~S();};S::~S()=default;int f(){S*s=nullptr;delete s;return 0;}',
    'struct A{};struct A::B{int v;};',
    'struct A{struct B;};struct A::B;',
    'struct A{struct B{};};struct A::B{};',
    'struct A{struct B;};struct A::B{};struct A::B{};',
    'struct A{struct B;};union A::B{int v;};',
    'class A{struct B;};struct A::B{int v;};A::B*x;',
    'struct A{typedef int B;};struct A::B{};',
    'namespace n{struct A;}namespace m{struct n::A{int v;};}',
    'struct A{int k;struct B;};struct A::B{int g(){return k;}};',
    'struct A{struct B;};struct A::B final{int v;};struct D:A::B{};',
    'struct A{enum class E;};enum class A::E{x=2};enum class A::E{x=2};',
    'struct A{enum class E;};enum A::E{x=2};',
    'struct A{};enum class A::E{x=2};',
    'struct A{enum E:int;};enum A::E:long{x};',
    'struct A{struct B;B b;};',
)
GAPS = (
    ('enum class E:char;enum class ::E:char{x};', 'cpp.enum-name-required'),
    ('int f(){struct A{struct B;};struct A::B{int v;};return 0;}', 'cpp.unsupported.classes'),
    ('template<class T>struct S{S(const S&);S();T t;};template<class T>S<T>::S(const S&)=default;S<int> f(S<int>&a){return S<int>(a);}', 'cpp.unsupported.class-initialization'),
    ('template<class T>struct S{struct B;B*b;};template<class T>struct S<T>::B{T t;};', 'cpp.unsupported.class-templates'),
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
