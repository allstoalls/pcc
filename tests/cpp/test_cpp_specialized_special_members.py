"""Explicit specializations of constructors, destructors, operators and conversion functions.

N4659 [temp.expl.spec]/5, 14, [class.copy.assign].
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
    ('constructors-and-destructors', 998670, r'''
static int seen = 0;
static void note(long v) { seen = (seen * 31 + (int)v) % 1000003; }
int log_;
template <class T>
struct R {
  R();
  R(int a, int b = 3);
  explicit R(const char *) : v(9) { log_ += 1; }
  ~R();
  int f() { return v; }
  int v = 4;
  T t;
};
template <class T>
R<T>::R() : t() {
  v = 1;
}
template <class T>
R<T>::R(int a, int b) : t() {
  v = a + b;
}
template <class T>
R<T>::~R() {
  log_ += 100;
}
template <>
R<int>::R() : v(77), t(5) {
  log_ += 10;
}
template <>
inline R<int>::R(int a, int b) {
  v = a * b;
  t = 2;
}
template <>
R<int>::R(const char *s) : v(s[0]), t(6) {}
template <>
R<int>::~R() {
  log_ += 1000 + v;
}
template <class T, class U>
struct Reg {
  using Map = T;
  Reg();
  int get() const;
  Map m;
};
template <class T, class U>
struct Reg2 : Reg<T, U> {
  Reg2() { this->m += 1; }
};
namespace n {
struct In {
  int q;
};
} // namespace n
template <>
Reg<int, n::In>::Reg() : m(40) {}
template <>
int Reg<int, n::In>::get() const {
  return m + 1;
}
int cpp_test_entry() {
  {
    R<int> a;
    R<int> b(6);
    R<int> c("A");
    R<long> d;
    R<long> e(6);
    R<long> g("A");
    note(a.f());
    note(a.t);
    note(b.f());
    note(b.t);
    note(c.f());
    note(d.f());
    note(e.f());
    note(g.f());
  }
  Reg2<int, n::In> r;
  note(log_);
  note(r.get());
  return seen;
}
'''),
)
VALID = (
    'template <class T> struct A { A(); }; template <> A<int>::A() {} A<int> a;',
    'template <class T> struct A { ~A(); }; template <> A<int>::~A() {} void f() { A<int> a; }',
    'template <class T> struct A { A(T); }; template <> A<int>::A(int) {} template <> A<long>::A(long) {} '
    'A<int> a(1); A<long> b(2);',
    'template <class T> struct A { A(); }; template <> A<int>::A(); A<int> a;',
    'template <class T> struct A { ~A(); }; template <> A<int>::~A(); void f() { A<int> a; }',
    'template <class T> struct A { A(); }; template <class T> A<T>::A() {} template <> A<int>::A(); '
    'template <> A<int>::A() {} A<int> a;',
    'template <class T> struct A { A(); int f(); }; template <> int A<int>::f(); int g(A<int> &a) { return '
    'a.f(); } template <> int A<int>::f() { return 3; }',
    'template <class T> struct A { constexpr A() : v(1) {} int v; }; template <> constexpr A<int>::A() : '
    'v(2) {} constexpr A<int> a; static_assert(a.v == 2);',
    'template <class T> struct A { operator int(); }; template <> A<int>::operator int() { return 1; }',
    'template <class T> struct A { A &operator=(const A &); }; template <> A<int> &A<int>::operator=(const '
    'A<int> &) { return *this; }',
    'template <class T> struct A { A &operator=(const A &); int n; }; template <> A<int> '
    '&A<int>::operator=(const A<int> &); void f(A<int> &a, A<int> &b) { a = b; }',
    'template <class T> struct A { A &operator=(const A &); int n; }; void f(A<int> &a, A<int> &b) { a = b; }',
    'template <class T> struct A { A &operator=(const A &); int n; }; template <> A<int> '
    '&A<int>::operator=(const A<int> &o) { n = o.n; return *this; } void f(A<int> &a, A<int> &b) { a = b; }',
    'struct A { A &operator=(const A &); int n; }; void f(A &a, A &b) { a = b; }',
    'template <class T> struct A { A &operator=(const A &); operator int(); int n; }; void f(A<int> &a, '
    'A<int> &b) { a = b; }',
    'template <class T> struct A { A &operator=(const A &); ~A(); operator int(); int n; }; void f(A<int> '
    '&a, A<int> &b) { a = b; }',
    'template <class T> struct A { A(); A &operator=(const A &); int n; }; void f(A<int> &a, A<int> &b) { '
    'a = b; } template <class T> A<T> &A<T>::operator=(const A &o) { n = o.n; return *this; }',
)
INVALID = (
    ('template <class T> struct A { A(); }; template <class T> A<T>::A() {} A<int> a; template <> '
     'A<int>::A() {}',
     'cpp.specialization-after-instantiation'),
    ('template <class T> struct A { A() {} }; void f() { A<int> a; } template <> A<int>::A() {}',
     'cpp.specialization-after-instantiation'),
    ('template <class T> struct A { A(); }; template <> A<int>::A(int) {}',
     'cpp.no-matching-member'),
    ('template <class T> struct A { }; template <> A<int>::~A() {}',
     'cpp.no-matching-member'),
    ('template <class T> struct A { A(); }; template <> A<int>::A() {} template <> A<int>::A() {}',
     'cpp.redefinition'),
    ('template <class T> struct A { A(); }; namespace n { template <> A<int>::A() {} }',
     'cpp.member-definition-namespace'),
    ('template <class T> struct A { A() = default; }; template <> A<int>::A() {}',
     'cpp.specialization-after-instantiation'),
    ('template <class T> struct A { A() noexcept; }; template <> A<int>::A() {}',
     'cpp.conflicting-exception-specification'),
)
GAPS = (
    ('template <class T> struct A { template <class U> A(U); }; template <> template <> A<int>::A(int) {}',
     'cpp.unsupported.explicit-specialization'),
    ('template <class T> struct A { static int v; }; template <> int A<int>::v; int g() { return A<int>::v; }',
     'cpp.unsupported.explicit-specialization'),
    ('template <class T> struct A { struct B { B(); }; }; template <> A<int>::B::B() {}',
     'cpp.unsupported.explicit-specialization'),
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
