"""Functions declared with a class that is defined later, N4659 [dcl.fct]/9, [expr.call]/4,7.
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
    ('declared-before-the-class', 1088390029, r'''
#include <string>
''' + RECORDER + r'''
struct Later; struct Tiny; template <class T> struct Box;
Later make(int k); Later twice(int k); Later twice(int k); Later never(Later, int);
struct Uses {
    int k;
    Later to() const; int take(Later l) const; static Later fixed(); Later own(Uses b) const; Uses with(Later l) const;
    Tiny tiny() const; Box<Later> boxed() const; Later operator+(const Uses &o) const; operator Later() const; operator int() const { return k; }
    friend Later befriended(Uses b);
    int now() const;
};
struct Tiny { short s; };
Later both(Later l, Tiny t);
template <class T> struct Wraps { T t; Later to() const; static int take(Later l); };
struct Later { std::string s; Later(int n) : s(std::to_string(n)) { printf("+%s ", s.c_str()); } Later(const Later &o) : s(o.s) { printf("copy "); } ~Later() { printf("-%s ", s.c_str()); } };
template <class T> struct Box { T t; int n; };
namespace n { struct Inner; Inner in(int k); inline namespace m { struct Q; Q q(Inner, Inner); } struct Inner { int v; }; inline namespace m { struct Q { short s; ~Q() {} }; } }
Later make(int k) { return Later(k + 1); }
Later twice(int k) { return Later(k * 2); }
Later Uses::to() const { return Later(k); }
int Uses::take(Later l) const { return int(l.s.size()) + k; }
Later Uses::fixed() { return Later(77); }
Later Uses::own(Uses b) const { return Later(b.k * k); }
Uses Uses::with(Later l) const { return Uses{k + int(l.s.size())}; }
Tiny Uses::tiny() const { return Tiny{short(k + 1)}; }
Box<Later> Uses::boxed() const { return Box<Later>{Later(k), 3}; }
Later Uses::operator+(const Uses &o) const { return Later(k + o.k); }
Uses::operator Later() const { return Later(k * 100); }
Later befriended(Uses b) { return Later(b.k); }
inline int Uses::now() const { return int(to().s.size()); }
Later both(Later l, Tiny t) { return Later(int(l.s.size()) * 10 + t.s); }
template <class T> Later Wraps<T>::to() const { return Later(t); }
template <class T> int Wraps<T>::take(Later l) { return int(l.s.size()); }
n::Inner n::in(int k) { return n::Inner{k}; }
n::Q n::q(n::Inner a, n::Inner b) { return n::Q{short(a.v + b.v)}; }
int cpp_test_entry() {
    Uses u{4};
    printf("%s\n", make(3).s.c_str()); printf("%s\n", twice(3).s.c_str()); printf("%s\n", u.to().s.c_str());
    printf("%d\n", u.take(Later(123))); printf("%s\n", Uses::fixed().s.c_str()); printf("%s\n", u.own(Uses{5}).s.c_str());
    printf("%d\n", u.with(Later(12)).k); printf("%d %d\n", u.tiny().s, u.boxed().n);
    { Later l = u; printf("%s %d\n", l.s.c_str(), int(u)); } printf("%s\n", (u + u).s.c_str()); printf("%s\n", befriended(u).s.c_str());
    printf("%d\n", u.now()); printf("%s\n", both(Later(55), Tiny{6}).s.c_str());
    Wraps<int> w{5}; printf("%s\n", w.to().s.c_str()); printf("%d\n", Wraps<int>::take(Later(9)));
    printf("%d\n", n::q(n::in(3), n::in(4)).s);
  return recorded();
}
'''),
    ('own-class', 2019117109, r'''
''' + RECORDER + r'''
struct Step {
  int v;
  Step next();
  Step twice() { return next().next(); }
  static Step from(Step s, int by);
};
Step Step::next() { return Step{v + 1}; }
Step Step::from(Step s, int by) { return Step{s.v * by}; }
int cpp_test_entry() {
  printf("%d %d %d\n", Step{3}.next().v, Step{3}.twice().v, Step::from(Step{4}, 5).v);
  return recorded();
}
'''),
)
INVALID = (
    'struct I; I to(int); int f() { to(3); return 1; }',
    'struct I; int take(I); int f(I &i) { return take(i); }',
    'struct I; I to(int k) { throw 1; }',
    'struct I; int take(I i) { return 1; }',
    'struct I; struct B { operator I() const { throw 1; } };',
    'template<class T> struct P; P<int> to(int); int f() { to(3); return 1; }',
    'struct I; I to(int); struct I { int v; I(const I &) = delete; }; I to(int); int to(int);',
)
GAPS = (
    ('struct I; struct B { virtual I to() const; };', 'cpp.unsupported.virtual-functions'),
    ('struct I; I to(int); I (*p)(int) = to;', 'cpp.unsupported.function-pointers'),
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
