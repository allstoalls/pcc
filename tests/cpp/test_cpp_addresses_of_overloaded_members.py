"""The address of an overloaded member function, chosen by its target.

N4659 [over.over], [expr.unary.op]/4.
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
    ('targets', 86467, r'''
struct Zone {
  int base;
  bool next(const long &t, int *out) const {
    *out = base + (int)t;
    return t > 2;
  }
  bool next(const short &t, int *out) const {
    *out = base - t;
    return true;
  }
  bool prev(const long &t, int *out) const {
    *out = base * (int)t;
    return t > 3;
  }
  bool prev(const short &t, int *out) const {
    *out = 1;
    return true;
  }
  int two(int a) { return base += a; }
  int two(int a) const { return base * 10 + a; }
  static int make(int a) { return a + 1; }
  static int make(int a, int b) { return a * b; }
};
struct Sub : Zone {
  int more;
};
int find(const Zone &z, bool (Zone::*f)(const long &, int *) const, long t) {
  int n = 0;
  return (z.*f)(t, &n) * 1000 + n;
}
template <class R, class T, class A>
R call(const T &t, R (T::*f)(A) const, A a) {
  return (t.*f)(a);
}
int cpp_test_entry() {
  Zone z{7};
  Sub s;
  s.base = 4;
  s.more = 1;
  int r = find(z, &Zone::next, 5) + find(z, &Zone::prev, 2);
  int (Zone::*mutating)(int) = &Zone::two;
  int (Zone::*reading)(int) const = &Zone::two;
  r = r * 3 + (z.*mutating)(2) + (z.*reading)(3);
  int (Sub::*derived)(int) const = &Sub::two;
  r = r * 3 + (s.*derived)(8);
  int (*one)(int) = &Zone::make, (*both)(int, int) = Zone::make;
  r = r * 3 + one(4) + both(5, 6);
  const Zone c{3};
  r = r * 3 + call(c, &Zone::two, 9) + call<int>(c, &Zone::two, 1);
  return r;
}
'''),
)
VALID = (
    'struct M { static void D(); static void D(int); }; int g() { void (*p)(int) = &M::D; void (*q)() = '
    'M::D; return p != nullptr && q != nullptr; }',
    'struct M { void m(); void m(int); }; int g() { void (M::*q)(int) = &M::m; return q != nullptr; }',
    'struct M { void m(); void m() const; }; int g() { void (M::*q)() = &M::m; void (M::*r)() const = '
    '&M::m; return q != nullptr && r != nullptr; }',
    'struct M { bool n(int, long *) const; bool n(const char *, long *) const; }; bool f(const M &m, bool '
    '(M::*p)(int, long *) const); bool g(const M &m) { return f(m, &M::n); }',
    'struct M { bool n(int) const; bool n(const char *) const; }; bool f(const M &m, bool (M::*p)(int) '
    'const); bool f(const M &m, bool (M::*p)(long) const); bool g(const M &m) { return f(m, &M::n); }',
    'struct M { bool n(int) const; bool n(const char *) const; }; struct D : M { }; bool g() { bool '
    '(D::*p)(int) const = &D::n; bool (D::*q)(int) const = &M::n; return p != nullptr && q == p; }',
    'class M { bool n(int) const; public: bool n(const char *) const; }; bool g() { bool (M::*p)(const '
    'char *) const = &M::n; return p != nullptr; }',
    'struct M { bool n(int) const; static bool n(const char *); }; bool g() { bool (M::*p)(int) const = '
    '&M::n; bool (*q)(const char *) = &M::n; return p != nullptr && q != nullptr; }',
    'struct M { bool n(int); bool n(const char *); }; int g() { return (static_cast<bool '
    '(M::*)(int)>(&M::n)) != nullptr; }',
    'struct M { bool n(int); bool n(const char *); }; struct H { bool (M::*p)(int); }; int g() { H h = '
    '{&M::n}; H k{&M::n}; return h.p == k.p; }',
    'struct M { template <class T> static bool n(T); static bool n(); }; int g() { bool (*p)(int) = &M::n; '
    'return p != nullptr; }',
    'struct B { int n(int); }; struct M : B { using B::n; int n(); }; int g() { int (M::*p)(int) = &M::n; '
    'int (M::*q)() = &M::n; return p != nullptr && q != nullptr; }',
    'struct M { int n() noexcept; int n(int); }; int g() { int (M::*p)() = &M::n; int (M::*q)() noexcept = '
    '&M::n; return p != nullptr && q != nullptr; }',
    'struct M { template <class T> bool n(T); bool n(int); }; int g() { bool (M::*p)(int) = &M::n; return '
    'p != nullptr; }',
    'struct M { template <class T> bool n(T); }; int g() { bool (M::*p)(int) = &M::n; return p != nullptr; }',
)
INVALID = (
    ('struct M { bool n(int) const; bool n(const char *) const; }; bool f(const M &m, bool (M::*p)(int) '
     'const); bool f(const M &m, bool (M::*p)(const char *) const); bool g(const M &m) { return f(m, &M::n); }',
     'cpp.ambiguous-overload'),
    ('struct M { bool n(int) const; bool n(const char *) const; }; bool g() { bool (M::*p)(long) const = '
     '&M::n; return p != nullptr; }',
     'cpp.no-matching-function'),
    ('class M { bool n(int) const; public: bool n(const char *) const; }; bool g() { bool (M::*p)(int) '
     'const = &M::n; return p != nullptr; }',
     'cpp.member-access'),
    ('struct M { bool n(int); bool n(const char *); }; template <class R, class T, class A> int h(R '
     '(T::*p)(A), A a) { return 1; } int g() { return h(&M::n, 3); }',
     'cpp.no-viable-overload'),
    ('struct M { bool n(int); bool n(const char *); }; int g() { auto p = &M::n; return 1; }',
     'cpp.invalid-placeholder'),
    ('struct M { int n(); int n(int); }; int g() { int (M::*q)() noexcept = &M::n; return q != nullptr; }',
     'cpp.no-matching-function'),
)
GAPS = (
    ('struct M { bool n(int); bool n(const char *); }; template <bool (M::*P)(int)> struct Q { }; int g() '
     '{ Q<&M::n> q; return sizeof(q); }',
     'cpp.unsupported.non-type-template-parameters'),
    ('struct M { bool n(int); bool n(const char *); }; bool (M::*r(int k))(int) { return k ? &M::n : '
     'nullptr; } int g() { return 1; }',
     'cpp.unsupported.function-pointers'),
    ('struct M { bool n(int); bool n(const char *); }; bool (M::*r())(int) { return &M::n; } int g() { '
     'return 1; }',
     'cpp.unsupported.function-pointers'),
    ('struct M { bool n(int); bool n(const char *); }; int g() { bool (M::*p)(int); p = &M::n; return p == '
     '&M::n; }',
     'cpp.unsupported.syntax'),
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


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code
