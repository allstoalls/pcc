"""Parentheses around the name that a call uses: `(f)(x)`, `(object.f)(x)`.

N4659 [expr.prim.paren]/1, [over.call.func], [basic.lookup.argdep]/1. Default
arguments and overload resolution are those of the call without parentheses,
but only ordinary lookup finds a name in them.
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
    ('functions-members-and-values', 256643, r'''
namespace far { struct T { int v; }; int pick(T t) { return t.v; } int pick(T t, int d) { return t.v + d; } }
int pick(int a, int b = 5) { return a * 10 + b; }
int pick(double d) { return (int)(d * 100); }
int only(int a, int b = 3) { return a - b; }
template <class T> T twice(T v) { return v + v; }
template <class T> T twice(T v, T w) { return v + w; }
struct Box { int n = 2; int get(int k) const { return n * k; } int get() { return n + 40; } static int make(int q) { return q + 1; } static int make(int q, int r) { return q * r; }
  int all() { return (get)(3) + (get)() + (make)(4) + (Box::make)(5, 6) + (this->get)(9); } };
struct Fn { int operator()(int v) const { return v ^ 0x55; } };
template <class T> int gen(T v) { return (pick)(v, 2) + (twice)(v) + (twice<T>)(v, v); }
int (*ptr)(int, int) = only;
static int trace; static void note(int v) { trace = (trace * 31 + v) % 1000003; }
int cpp_test_entry() {
  note((pick)(1)); note((pick)(1, 2)); note((pick)(0.5)); note((::pick)(3)); note((only)(9)); note((far::pick)(far::T{7})); note((far::pick)(far::T{7}, 1));
  note(((pick))(4)); note((twice)(5)); note((twice<int>)(6)); note((twice)(1, 2));
  Box b; note(b.all()); note((b.get)(5)); note((b.get)()); note((Box::make)(1)); Fn f; note((f)(3)); note((ptr)(8, 1)); note(gen(3));
  return trace;
}
'''),
    ('limits-and-algorithms', 1254158, r'''
#include <algorithm>
#include <limits>
template <class T> T widest() { return (std::numeric_limits<T>::max)() - (std::max)(T(1), T(2)); }
template <class T> struct Range { static T low(int k) { return T(k - 1); } T high(int k) const { return T(k + 1); }
  T span(int k) const { return (this->high)(k) - (low)(k) + (Range<T>::low)(3); } };
struct Node { Node *next; int value; int read(int scale = 2) const { return value * scale; } Node *step() { return next; } int (*hook)(int); };
static int thrice(int v) { return v * 3; }
int cpp_test_entry() {
  Node tail = {nullptr, 5, thrice}, head = {&tail, 9, thrice}, *p = &head;
  return (widest<signed char>)() * 10000 + (Range<int>().span)(4) * 1000 + (p->step()->read)() * 10 + (((head.next)->read))(3)
         + (p->hook)(7) + (*p->hook)(1) + 2 * (p->read)(1) + 1;
}
'''),
)
INVALID = (
    ('namespace n{struct T{};int f(T){return 1;}}int g(){return (f)(n::T());}', 'cpp.undeclared'),
    ('namespace n{struct T{};int f(T){return 1;}}int f(int);int g(){return (f)(n::T());}', 'cpp.no-viable-overload'),
    ('struct S{int f(int);};int g(S&s){return (s.f)();}', 'cpp.no-viable-overload'),
    ('int x;int g(){return (x)(1);}', 'cpp.not-callable'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux)
    assert artifact == compile_host_cpp(linux)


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
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message
