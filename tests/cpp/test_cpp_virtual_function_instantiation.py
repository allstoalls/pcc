"""Virtual functions that no code calls while their classes are incomplete.

N4659 [temp.inst]/9, [class.virtual], [class.dtor].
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
    ('tables-and-destructors', 389405, r'''
int trail = 0;
struct Trace {
  int id;
  Trace(int id) : id(id) {}
  ~Trace() { trail = trail * 7 + id; }
};
struct V {
  virtual ~V() {}
  virtual int f() { return 1; }
};
struct A : V {
  Trace a{1};
  int f() override { return 2; }
};
struct B : A {
  Trace b{2};
  virtual int g() { return f() * 10; }
};
template <class T>
struct C : B {
  T t{3};
  int f() override { return t.id + helper(); }
  int helper();
};
template <class T>
int C<T>::helper() {
  return 40;
}
struct Vb : virtual V {
  Trace c{4};
  int f() override { return 5; }
};
struct Vc : Vb {
  Trace d{5};
};
template <class T>
struct Vd : virtual T {
  Trace e{6};
  int f() override { return 9; }
};
struct Ve : Vd<Vc> {
  int f() override { return Vd<Vc>::f() + 1; }
};
struct K : V {
  K();
  Trace k{3};
  int f() override;
};
K::K() {}
int K::f() { return 77; }
struct M : K {
  using K::K;
};
int kill(V *v) {
  int r = v->f();
  delete v;
  r = r * 1000 + trail % 1000;
  return r;
}
int cpp_test_entry() {
  int r = kill(new A) + kill(new B) + kill(new C<Trace>) * 3;
  r += kill(new Vb) + kill(new Vc) * 5 + kill(new Ve) * 7;
  r += kill(new K) + kill(new M);
  {
    B b;
    Vc c;
    Vd<Vb> d;
    V &v = d;
    r += b.g() + c.f() + v.f();
  }
  static const M m;
  return r + trail % 10007;
}
'''),
)
VALID = (
    'struct X; template <class T> struct P { P(); ~P() { if (p) p->Unref(); } T *p; }; struct V { virtual '
    '~V() {} }; struct D : V { D(); P<X> x; }; int g() { return 1; }',
    'struct X; template <class T> struct P { P(); ~P() { if (p) p->Unref(); } T *p; }; struct V { virtual '
    '~V() {} }; struct D : V { D(); P<X> x; virtual void key(); }; int g() { return 1; }',
    'struct X; template <class T> struct P { P(); ~P() { if (p) p->Unref(); } T *p; }; struct V { virtual '
    '~V() {} }; struct D : V { D(); P<X> x; }; struct X { void Unref(); }; int g(D *d) { d->~D(); return 1; }',
    'struct X; template <class T> struct P { P(); ~P() { if (p) p->Unref(); } T *p; }; struct V { virtual '
    '~V() {} }; struct D : V { D(); ~D() = default; P<X> x; }; int g() { return 1; }',
    'struct X; template <class T> struct P { P(); ~P() { if (p) p->Unref(); } T *p; }; struct V { virtual '
    '~V() {} }; struct D : V { D(); P<X> x; }; struct E : D { E(); int k; }; int g() { return sizeof(E); }',
)
INVALID = (
    ('struct X; template <class T> struct P { P(); ~P() { if (p) p->Unref(); } T *p; }; struct V { virtual '
     '~V() {} }; struct D : V { D(); P<X> x; }; int g(D *d) { d->~D(); return 1; }',
     'cpp.incomplete-class'),
    ('struct X; template <class T> struct P { P(); ~P() { if (p) p->Unref(); } T *p; }; struct V { virtual '
     '~V() {} }; struct D : V { D() {} P<X> x; }; int g(D *d) { return 1; }',
     'cpp.incomplete-class'),
    ('struct X; template <class T> struct P { P() {} ~P() { if (p) p->Unref(); } T *p; }; struct V { '
     'virtual ~V() {} }; struct D : V { P<X> x; }; int g() { new D; return 1; }',
     'cpp.incomplete-class'),
    ('struct X; template <class T> struct P { P(); ~P() { if (p) p->Unref(); } T *p; }; struct V { virtual '
     '~V() {} }; struct D : V { D(); P<X> x; }; struct E : D { E(); ~E() {} int k; }; int g() { return '
     'sizeof(E); }',
     'cpp.incomplete-class'),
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
