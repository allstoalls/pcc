"""Values of empty classes that are converted, moved and copied.

N4659 [class.copy], [dcl.init]/17, [expr.static.cast]/4.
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
    ('conversions-of-empty-classes', 5502289, r'''
static int seen = 0;
struct E {};
struct D : E {
  int k;
};
struct C {
  int n;
  operator E() const {
    seen += n;
    return {};
  }
};
template <class T>
T &&mv(T &t) {
  return static_cast<T &&>(t);
}
E mk() {
  seen += 100;
  return E();
}
int u(E, int k) { return k; }
struct H {
  E e;
  int k;
};
struct K : E {
  int k;
  K(E e, int k) : E(e), k(k) {}
};
template <class R, class A>
R as(A &a) {
  return R(mv(a));
}
int cpp_test_entry() {
  E e;
  const E ce{};
  D d;
  d.k = 3;
  C c{7};
  int r = u(E(e), 1) + u(E(ce), 2) + u(E(mv(e)), 3) + u(E(mk()), 4) + u(E(d), 5) + u(E(c), 6) + u(E{d}, 7);
  r += u((E)e, 8) + u(static_cast<E>(c), 9) + u((E)d, 10);
  E x = E(E(E(e)));
  const E &y = E(d);
  H h{E(e), 4};
  K k(E(d), 5);
  (void)x;
  (void)y;
  (void)E(mk());
  as<E>(e);
  as<E>(d);
  as<E>(c);
  e = E(d);
  e = E(c);
  return r * 100000 + seen * 10 + h.k + k.k;
}
'''),
)
VALID = (
    'struct E {}; template <class T> T &&mv(T &t) { return static_cast<T &&>(t); } E f(E e) { return '
    'E(mv(e)); } int g() { E e; E a = E(e); E b(E(mv(a))); return sizeof(E(b)); }',
    'struct E {}; const E ce{}; E f() { return E(ce); } template <class T> T h(T *p) { using R = T; return '
    'R(static_cast<T &&>(*p)); } int g() { E e; h(&e); return 0; }',
    'struct E {}; struct D : E {}; E f() { D d; return E(d); } int g() { return 0; }',
    'struct E {}; struct D { operator E() const { return {}; } }; E f() { D d; return E(d); } int g() { '
    'return 0; }',
    'struct E {}; struct D : E {}; E f() { D d; return E{d}; } int g() { return 0; }',
    'struct E {}; struct F { operator int() const { return 3; } }; int g() { F e; return int(e); }',
    'struct E {}; E mk(); void u(E); void g() { u(E(mk())); u(E(E())); u(E{E{}}); u(E{mk()}); }',
    'struct E { E() = default; E(const E &) = default; }; E mk(); void u(E); void g() { E e; u(E(e)); '
    'u(E(mk())); E x = E(e); }',
    'struct E { E() = default; E(E &&) = default; }; void u(E); void g() { E e; u(E(static_cast<E &&>(e))); }',
    'struct P {}; struct F : P { template <class T> F(T &&) {} F() = default; }; struct E {}; void g() { E '
    'e; const E &r = E(e); F f = F(3); }',
    'template <class... T> struct V {}; struct E : V<int, char> {}; void g() { V<int, char> v; V<int, '
    'char> w = V<int, char>(v); E e; w = V<int, char>(e); }',
    'struct E { E(int); }; void u(E); int g() { E e(3); u(E(e)); u(E{e}); E x = E(e); E y{e}; return 0; }',
    'struct E { template <class T> E(T); }; void u(E); int g() { E e(3); u(E(e)); u(E{e}); E x = E(e); E '
    'y{e}; return 0; }',
    'struct E {}; struct D : private E { void f(); }; void u(const E &); void D::f() { u(E(*this)); }',
    'struct E {}; struct C { operator E &(); operator const E &() const; }; void u(const E &); int g() { C '
    'c; const C k{}; u(E(c)); u(E(k)); u((E)c); return 0; }',
    'struct E {}; constexpr E e{}; constexpr E f = E(e); constexpr int k(E) { return 3; } '
    'static_assert(k(E(e)) + k(E(E())) == 6, ""); int g() { return 0; }',
    'struct E { E() = default; E(E &&) = default; }; void u(E); void g() { E e; u(static_cast<E &&>(e)); }',
    'struct E { E() = default; E(E &&) = default; E(const E &) = delete; }; void u(E); void g() { E e; '
    'u(static_cast<E &&>(e)); u(E()); u(E(static_cast<E &&>(e))); }',
    'struct E { E() = default; E(E &&) = default; }; struct D : E {}; void u(E); void g() { D d; '
    'u(static_cast<D &&>(d)); u(static_cast<E &&>(d)); }',
    'struct E { E() = default; E(E &&) = default; }; struct C { E &&m(); }; void u(E); void g() { C c; '
    'u(c.m()); u(E(c.m())); }',
    'struct E { E() = default; E(E &&) = default; }; struct D : E {}; D mk(); void u(E); void g() { '
    'u(mk()); u(D()); }',
)
INVALID = (
    ('struct E {}; int g() { return sizeof(E(3)); }',
     'cpp.no-viable-overload'),
    ('struct E {}; int g() { E e; E x = E(e, e); return 0; }',
     'cpp.no-viable-overload'),
    ('struct E { E() = default; E(E &&) = default; }; void u(E); void g() { E e; u(E(e)); }',
     'cpp.use-of-deleted-function'),
    ('struct E { E() = default; E(const E &) = delete; }; void u(const E &); int g() { E e; u(E(e)); '
     'return 0; }',
     'cpp.use-of-deleted-function'),
    ('struct E {}; struct D : private E { void f(); }; void u(const E &); int g() { D d; u(E(d)); return 0; }',
     'cpp.inaccessible-base'),
    ('struct E { E() = default; E(E &&) = default; }; void u(E); void g() { E e; u(e); }',
     'cpp.use-of-deleted-function'),
    ('struct E { E() = default; E(E &&) = default; E(const E &) = delete; }; void u(E); void g() { E e; u(e); }',
     'cpp.use-of-deleted-function'),
    ('struct E { E() = default; E(E &&) = default; }; struct D : E {}; void u(E); void g() { D d; u(d); }',
     'cpp.use-of-deleted-function'),
    ('struct E { E(const E &) = default; E() = default; E(E &&) = delete; }; void u(E); void g() { E e; '
     'u(static_cast<E &&>(e)); }',
     'cpp.use-of-deleted-function'),
    ('struct E { E() = default; E(const E &) = default; E(E &&) = delete; }; struct D : E { D(); D(const D '
     '&); }; D mk(); void u(E); void g() { u(mk()); }',
     'cpp.use-of-deleted-function'),
    ('struct E { E() = default; E(E &&) = default; }; void u(E); void g() { const E e{}; '
     'u(static_cast<const E &&>(e)); }',
     'cpp.use-of-deleted-function'),
)
GAPS = (
    ('struct E {}; struct D { operator E() const { return {}; } }; E f() { D d; return E{d}; } int g() { '
     'return 0; }',
     'cpp.unsupported.class-initialization'),
    ('struct E { explicit E(const E &) = default; E() = default; }; void u(const E &); int g() { E e; '
     'u(E(e)); E x(e); return 0; }',
     'cpp.unsupported.class-initialization'),
    ('struct E {}; void u(const E &); int g() { volatile E d; u(E(d)); return 0; }',
     'cpp.unsupported.volatile'),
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
