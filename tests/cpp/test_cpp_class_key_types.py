"""Class-keys and enumerations in the declarations of templates.

N4659 [dcl.type.elab], [temp.arg.type], [temp.expl.spec]. `struct S` in a
template names the class as it does elsewhere, so a template that starts with a
class-key is not always a class template. BoringSSL's stacks and C libraries
write their types so. The expected values come from the reference compiler.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

TRACE = '''static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
'''
PROGRAMS = (
    ('function-templates', 586534, TRACE + r'''struct S { int v; };
enum class E : int { one = 1, two };
template <class T> int read(struct S s, T t) { return s.v * 10 + (int)t; }
template <class T> struct S make(T t) { return {(int)t}; }
template <class T> struct S *same(T *t) { return t; }
template <class T> const struct S *fixed(const T *t) { return t; }
template <> struct S make<char>(char c) { return {c + 1000}; }
template <class... T> struct S count(T... t) { return {(int)sizeof...(t)}; }
template <class T> int scale(E e, T t) { return (int)e * (int)t; }
template <class T> E next(T t) { return E((int)t + 1); }
template <class T> int local(T t) {
  struct L { T v; int get() { return v * 2; } };
  struct L l{t};
  struct S *made = new struct S{(int)t};
  int r = l.get() + made->v;
  delete made;
  return r;
}
struct M {
  template <class T> struct S member(T t) { return {(int)t + 5}; }
  template <class T> static struct S *through(T *t) { return t; }
  template <class T> E kind(T, E e) { return e; }
};
int cpp_test_entry() {
  struct S s{4};
  note(read(s, 2.5)); note(make(7).v); note(make('a').v); note(same(&s)->v); note(fixed(&s)->v);
  note(count(1, 'b', 2.0).v); note(scale(E::two, 21)); note((int)next(1)); note(local(9));
  M m;
  note(m.member(3).v); note(M::through(&s)->v); note((int)m.kind(0, E::two));
  return trace;
}
'''),
    ('class-templates-and-arguments', 127857, TRACE + r'''struct S { int v; };
union U { int i; float f; };
class C { public: int c = 6; };
template <class T> struct Traits { static constexpr int id = 1; };
template <> struct Traits<struct S> { static constexpr int id = 2; };
template <> struct Traits<const struct S *> { static constexpr int id = 3; };
template <> struct Traits<union U> { static constexpr int id = 4; };
template <class T, class D = struct S> struct Box {
  struct S held;
  struct S *link;
  typedef struct S Alias;
  using Other = class C;
  D fallback;
  Box(T t) : held{(int)t}, link(&held), fallback{(int)t + 1} {}
  int total(struct S extra) const { Other o; Alias a{1}; return held.v + link->v + fallback.v + extra.v + o.c + a.v; }
};
template <class T> struct Pair { T first; };
template <class T> struct Pair<T *> { struct S first; T *second; };
template <class T> using Named = Pair<struct S>;
int cpp_test_entry() {
  note(Traits<S>::id); note(Traits<const S *>::id); note(Traits<U>::id); note(Traits<class C>::id);
  Box<int> box(10);
  note(box.total(S{100}));
  int x = 8;
  Pair<int *> pair{{3}, &x};
  Named<int> named{{5}};
  note(pair.first.v + *pair.second); note(named.first.v); note((int)sizeof(Pair<union U>));
  return trace;
}
'''),
)
INVALID = (
    ('struct S{int v;};template<class T>int f(union S s,T t);', 'cpp.class-key-mismatch'),
    ('using B=int;template<class T>int f(struct B b,T t);', 'cpp.redeclaration'),
    ('template<class T>int f(struct T t);', 'cpp.redeclaration'),
    ('template<class T>enum E:int{a};', 'cpp.unsupported.enum-templates'),
)
GAPS = (
    ('struct A{struct B{int v;};};template<class T>int f(struct T::B b){return b.v;}int g(){return f<A>({1});}', 'cpp.unsupported.dependent-lookup'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp', cpp_args=['-std=c++17'])),)


def parse(source, target='arm64-apple-darwin'):
    return CppParser(target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))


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


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(row[0], False) for row in INVALID] + [(row[0], True) for row in GAPS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
