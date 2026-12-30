"""Functions of a specialization that use a class whose definition is being read.

N4659 [temp.inst]/2,3, [dcl.fct]/9. Completing a class template specialization
declares its member and friend functions and does not define them, so a base can
take or return values of the class that derives from it. BoringSSL's Span has
its comparisons in such a base. The expected values come from the reference
compiler.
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
    ('span-with-comparisons-in-a-base', 161085, TRACE + r'''namespace b {
template <class T, unsigned long N = ~0ul> class Span;
namespace internal {
template <class T> class Base {
  friend bool operator==(Span<T> l, Span<T> r) { return l.size() == r.size() && l.data()[0] == r.data()[0]; }
  friend bool operator!=(Span<T> l, Span<T> r) { return !(l == r); }
};
template <class T, unsigned long N> class Storage : private Base<const T> {
 public:
  constexpr Storage(T *data, unsigned long) : data_(data) {}
  constexpr T *data() const { return data_; }
  constexpr unsigned long size() const { return N; }
 private:
  T *data_;
};
template <class T> class Storage<T, ~0ul> : private Base<const T> {
 public:
  constexpr Storage(T *data, unsigned long size) : data_(data), size_(size) {}
  constexpr T *data() const { return data_; }
  constexpr unsigned long size() const { return size_; }
 private:
  T *data_;
  unsigned long size_;
};
}
template <class T, unsigned long N> class Span : public internal::Storage<T, N> {
 public:
  constexpr Span(T *data, unsigned long size) : internal::Storage<T, N>(data, size) {}
  operator Span<const T>() const { return Span<const T>(this->data(), this->size()); }
};
}
int cpp_test_entry() {
  int x = 1, y = 1, z = 2;
  b::Span<const int> s(&x, 1), t(&y, 1), u(&z, 1), v(&x, 2);
  b::Span<int> w(&x, 1), k(&z, 1);
  b::Span<const int, 1> fixed(&x, 1);
  note(s == t); note(s != u); note(s == v); note(w == w); note(w != k); note((int)sizeof(fixed)); note((int)fixed.size());
  return trace;
}
'''),
    ('members-friends-and-nested-classes', 64153, TRACE + r'''template <class T> struct Late;
template <class T> struct Early {
  T read(Late<T> l) { return *l.p; }
  Late<T> again() { Late<T> r(p0(Late<T>(&seed))); return r; }
  static T *p0(Late<T> l) { return l.p; }
  friend Late<T> twin(Late<T> l) { return l; }
  friend int count(Late<T> l) { return *l.p + 100; }
  T seed = 5;
};
template <class T> struct Late : Early<T> {
  T *p;
  Late(T *q) : p(q) {}
  Late(const Late &o) : Early<T>(o), p(o.p) { note(1); }
  ~Late() { note(2); }
};
template <class T> struct A;
template <class T> struct B;
template <class T> struct Both { friend int sum(A<T> a, B<T> b) { return a.v * b.v; } };
template <class T> struct B : Both<T> { int v = 2; };
template <class T> struct A : B<T> { int v = 21; };
template <class T> struct Outer {
  struct Inner { T get(Outer o) { return o.x; } Outer wrap(T t) { Outer o; o.x = t; return o; } };
  T x;
};
int cpp_test_entry() {
  int x = 7;
  Late<int> l(&x);
  note(l.read(l)); note(*l.again().p); note(count(twin(l)));
  A<int> a;
  B<int> b;
  note(sum(a, b));
  Outer<int>::Inner inner;
  note(inner.get(inner.wrap(9)));
  return trace;
}
'''),
)
INVALID = (
    ('template<class T>struct S;template<class T>struct B{S<T>x;};template<class T>struct S:B<T>{T*p;};int f(){S<int>s;return 0;}', 'cpp.incomplete-class'),
    ('template<class T>struct S;template<class T>struct B{static_assert(sizeof(S<T>)>0,"");};template<class T>struct S:B<T>{T*p;};int f(){S<int>s;return 0;}', 'cpp.incomplete-class'),
    ('struct S;struct B{int f(S s){return 0;}};', 'cpp.unsupported.class-value-abi'),
)
GAPS = (
    ('template<class T>struct S;template<class T>struct B{virtual int f(S<T>s){return 0;}};template<class T>struct S:B<T>{T*p;};int f(){S<int>s;return 0;}', 'cpp.unsupported.virtual-functions'),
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
