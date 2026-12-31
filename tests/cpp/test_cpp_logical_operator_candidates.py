"""Built-in logical operators beside visible operator functions, and constructors beside inherited ones.

N4659 [over.match.oper]/3, [over.built]/25, [conv]/4, [over.match.best]/1.8.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('functions-and-built-in-operators', 1841481, r'''
struct Wide {
  long a;
  Wide(long v) : a(v) {}
};
int operator&&(Wide x, Wide y) { return 100 + x.a + y.a; }
int operator!(Wide x) { return 200 + x.a; }
struct Flag {
  bool on;
  explicit operator bool() const { return on; }
};
struct Number {
  int n;
  operator int() const { return n; }
};
struct Mixed {
  int n;
  explicit operator bool() const { return n; }
};
int operator&&(Mixed m, int k) { return 300 + m.n + k; }
struct Own {
  int n;
  explicit operator bool() const { return n; }
  int operator!() { return 400 + n; }
};
struct Base {
  int k;
  Base(const char *t = nullptr, int r = 1) : k(t ? 10 + r : r) {}
};
struct Derived : Base {
  using Base::Base;
};
struct Last : Derived {
  using Derived::Derived;
  Last(const char *t) : Derived(t, 7) {}
};
template <class A, class B>
struct Two {
  A a;
  B b;
  Two(A x, B y) : a(x), b(y) {}
};
template <int K>
int bound(int n) {
  const auto [f, count] = Two([](int v) { return v * K; }, n + 1);
  auto &&[g, c] = Two([n](int v) { return v + n; }, 2);
  return f(count) * 10 + g(c);
}
int cpp_test_entry() {
  Flag t{true}, f{false};
  Number z{0}, one{1};
  Mixed m{2};
  Own own{3};
  const Own fixed{0};
  int r = !t + 2 * !f + 4 * (t && f) + 8 * (t && t) + 16 * (f || t) + 32 * (one && t) + 64 * !z;
  r = r * 1000 + (m && 5) + (m && m) + !own + !fixed;
  Derived d;
  Derived named("a");
  Last last;
  Last text("b");
  r = r * 3 + d.k + named.k * 10 + last.k + text.k;
  return r * 5 + bound<3>(4);
}
'''),
)
VALID = (
    'struct V { V(int); }; int operator&&(V, V); struct O { explicit operator bool() const { return true; '
    '} }; int g() { O o; return o && o; }',
    'struct V { V(int); }; int operator&&(V, V); struct O { explicit operator bool() const { return true; '
    '} }; int g(int *p) { O o; return (o && p) + (p || o) + (1 && o); }',
    'struct V { V(int); }; int operator&&(V, V); struct O { operator int() const { return true; } }; int '
    'g(int *p) { O o; return o && o; }',
    'struct O { explicit operator bool() const { return true; } }; int operator&&(O, int); int g() { O o; '
    'return o && 1; }',
    'struct O { explicit operator bool() const { return true; } }; int operator&&(O, long); int g() { O o; '
    'return o && 1; }',
    'struct O { explicit operator bool() const { return true; } }; int operator&&(O, bool); int g() { O o; '
    'return o && 1; }',
    'struct O { explicit operator bool() const { return true; } }; struct Q {}; int operator&&(const Q &, '
    'int); int g() { O o; return o && true; }',
    'struct O { explicit operator bool() const { return true; } int operator!() { return 2; } }; int g() { '
    'const O o{}; return !o; }',
    'struct O { explicit operator bool() const { return true; } int operator!() { return 2; } }; int g() { '
    'O o{}; return !o; }',
    'struct O { operator int() const { return true; } }; struct Q { Q(int); }; int operator!(Q); int g() { '
    'O o{}; return !o; }',
    'enum class E { a }; struct O { explicit operator bool() const { return true; } }; struct Q { Q(E); }; '
    'int operator&&(O, Q); int g() { O o{}; return o && E::a; }',
)
INVALID = (
    ('struct O { operator bool() const { return true; } }; struct P { P(O); }; int operator!(P); int g() { '
     'O o{}; return !o; }',
     'cpp.ambiguous-overload'),
    ('struct O { operator bool() const { return true; } }; int operator!(bool); int g() { O o{}; return !o; }',
     'cpp.invalid-operator-function'),
    ('struct O { explicit operator int() const { return true; } }; struct Q { Q(int); }; int operator!(Q); '
     'int g() { O o{}; return !o; }',
     'cpp.invalid-conversion'),
    ('enum class E { a }; struct O { explicit operator bool() const { return true; } }; struct Q { }; int '
     'operator&&(O, Q); int g() { O o{}; return o && E::a; }',
     'cpp.no-viable-overload'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


def test_valid_forms_are_accepted():
    refused = []
    for source in VALID:
        try:
            parse(source)
        except CppDiagnostic as error:
            refused.append((str(error), source))
    assert not refused


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_accepts_the_same_forms(tmp_path):
    forms = [(str(index) + '.cpp', source) for index, source in enumerate(VALID)]
    rejected, message = reference_rejects(forms, tmp_path)
    assert not rejected, message


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message
