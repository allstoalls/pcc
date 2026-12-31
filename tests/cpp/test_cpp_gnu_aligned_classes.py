"""The GNU attribute `aligned` on classes.

GCC manual, "Common Type Attributes".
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
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'memset', 'strcpy', 'strlen'))

PROGRAMS = (
    ('sizes-and-offsets', 63965, r'''
#include <new>
extern "C" int printf(const char *, ...);
extern "C" void *memset(void *, int, unsigned long);
struct M {
  M() : v(5) {}
  M(int v) : v(v) {}
  M(const M &o) : v(o.v + 1) {}
  M(M &&o) : v(o.v + 10) {}
  ~M() { sum += v; }
  int v;
  static int sum;
};
int M::sum;
struct B {
  int a;
  bool b;
};
struct T {
  int a;
  char c;
};
struct N {
  int a;
  M m;
};
struct I {
  int a = 4;
  int b;
};
struct D : B {
  D() : B({}) {}
  D(int) : B({3, true}) {}
  int z;
};
struct D2 : T {
  char d;
  D2() : T({7}), d(9) {}
};
struct D3 : N {
  D3() : N({}) {}
  D3(int) : N({2, 30}) {}
};
struct D4 : I {
  D4() : I({}) {}
  D4(int) : I({8}) {}
};
struct R {
  int k = 100;
  template <class D>
  int n(const D &d, int *p) const {
    return k + d + (p ? *p : 0);
  }
  int n(const int &d, int *) const { return d; }
  template <class U>
  int only(U u, long l) {
    return k * 2 + u + l;
  }
  template <class U>
  int over(U) {
    return 1;
  }
  template <class U>
  int over(U *) {
    return 2;
  }
  template <class U>
  static int st(U, long) {
    return sizeof(U);
  }
  template <class U>
  int cq(U) {
    return 3;
  }
  template <class U>
  int cq(U) const {
    return 4;
  }
  virtual ~R() {}
};
struct R2 : R {
  using R::only;
};
int g(const R &r, int (R::*f)(const int &, int *) const) { return (r.*f)(3, nullptr); }
int gl(const R &r, int (R::*f)(const long &, int *) const) {
  int i = 6;
  return (r.*f)(3, &i);
}
class C {
  class P {
   public:
    template <class T>
    struct Q {
      Q(P *, T);
      T f(P *);
      static int n;
      T t;
      P *p;
    };
    int run();
  };

 public:
  int run() {
    P p;
    return p.run();
  }
};
template <class T>
C::P::Q<T>::Q(P *p, T t) : t(t), p(p) {}
template <class T>
T C::P::Q<T>::f(P *q) {
  return q == p ? t : T(0);
}
template <class T>
int C::P::Q<T>::n = 3;
int C::P::run() {
  Q<int> q(this, 40);
  return q.f(this) + Q<int>::n;
}
struct __attribute__((aligned(64))) G {
  int a;
};
struct G2 {
  int a;
} __attribute__((aligned(32)));
union __attribute__((__aligned__(16))) G3 {
  int a;
  char c[3];
};
typedef struct {
  int a;
} __attribute__((aligned(16))) G4;
struct G5 : B {
  int a;
} __attribute__((aligned(8))) g5;
namespace {
struct __attribute__((aligned(64))) G6 {
  char a;
};
G6 g6[2];
} // namespace
int cpp_test_entry() {
  int r = 0;
  alignas(D) unsigned char store[sizeof(D)];
  memset(store, 255, sizeof store);
  D *d = new (store) D;
  r = r * 10 + d->a + d->b;
  D e(1);
  r = r * 10 + e.a + e.b;
  D2 h;
  r = r * 10 + h.a + h.c + h.d;
  {
    D3 a, b(1);
    r = r * 10 + a.a + a.m.v + b.m.v;
  }
  r = r * 10 + M::sum;
  D4 i, j(1);
  r = r * 10 + i.a + i.b + j.a + j.b;
  R x;
  R2 y;
  int (R::*f)(int, long) = &R::only;
  int (R::*k)(int *) = &R::over;
  int (*s)(char, long) = &R::st;
  int (*s2)(short, long) = R::st;
  int (R::*c)(int) = &R::cq;
  int (R::*c2)(int) const = &R::cq;
  int (R2::*f2)(char, long) = &R2::only;
  r += g(x, &R::n) + gl(x, &R::n) * 3 + (x.*f)(1, 2) + (x.*k)(0) + s('a', 1) + s2(1, 1) * 7 + (x.*c)(1) +
       (x.*c2)(1) * 5 + (y.*f2)(5, 6);
  r += C().run() * 11 + alignof(G) + alignof(G2) + alignof(G3) + alignof(G4) + sizeof(G4) + alignof(G5) + sizeof(g6) +
       sizeof(g5) + ((unsigned long)&g6[1] % 64);
  return r;
}
'''),
)
VALID = (
    'struct B { int b; }; struct G5 : B { int a; } __attribute__((aligned(8))) g5; '
    'static_assert(alignof(G5) == 8);',
    'namespace { struct __attribute__((aligned(64))) G6 { char a; }; G6 g6[2]; } static_assert(sizeof(g6) '
    '== 128);',
    'struct B { int b; }; struct G5 : public B { int a; } __attribute__((aligned(8))); G5 g5; '
    'static_assert(alignof(G5) == 8);',
    'struct B { int b; } __attribute__((aligned(16))) b; int __attribute__((aligned(16))) c;',
    'struct B { long b; } __attribute__((aligned(4))); static_assert(alignof(B) == 8);',
    'struct __attribute__((aligned(4))) B { long b; }; static_assert(alignof(B) == 8);',
    'struct __attribute__((aligned)) B { long b; }; static_assert(alignof(B) == 16);',
    'struct __attribute__((aligned(16), unused)) B; struct B { long b; }; static_assert(alignof(B) == 8 || '
    'alignof(B) == 16);',
    'template <class T> struct __attribute__((aligned(sizeof(T) * 8))) B { T b; }; '
    'static_assert(alignof(B<int>) == 32);',
    'template <class T> struct B { T b; } __attribute__((aligned(32))); static_assert(alignof(B<int>) == 32);',
    'void f() { struct __attribute__((aligned(32))) L { int a; }; static_assert(alignof(L) == 32); L l; }',
    'struct O { struct __attribute__((aligned(32))) L { int a; }; L l; struct { int q; } '
    '__attribute__((aligned(64))) m; }; static_assert(alignof(O) == 64);',
    'struct __attribute__((visibility("default"), aligned(32))) L { int a; }; static_assert(alignof(L) == 32);',
    'class __attribute__((aligned(32))) final_ {}; class __attribute__((aligned(32))) K final {}; '
    'static_assert(alignof(K) == 32);',
    'struct O { struct Q; }; struct __attribute__((aligned(32))) O::Q { int a; }; '
    'static_assert(alignof(O::Q) == 32);',
    'typedef struct { int a; } __attribute__((aligned(16))) G4; static_assert(alignof(G4) == 16);',
    'typedef struct alignas(16) { int a; } G4; static_assert(alignof(G4) == 16);',
    'typedef struct alignas(16) N { int a; } G4; static_assert(alignof(G4) == 16);',
    'struct O { union alignas(32) { int a; char c; }; int z; }; static_assert(alignof(O) == 32);',
    'struct O { struct alignas(32) { int a; char c; } z; }; static_assert(alignof(O) == 32);',
    'struct O { struct alignas(32) N { int a; char c; } z; }; static_assert(alignof(O) == 32);',
)
INVALID = (
    ('struct S { int a; } f() { return {}; } __attribute__((aligned(16))) int q;',
     'cpp.type-definition'),
)
GAPS = (
    ('enum __attribute__((aligned(16))) E { a };',
     'cpp.unsupported.syntax'),
    ('struct __attribute__((packed)) P { char a; int b; }; static_assert(sizeof(P) == 5);',
     'cpp.unsupported.syntax'),
    ('struct P { char a; int b; } __attribute__((packed, aligned(4))); static_assert(sizeof(P) == 8);',
     'cpp.unsupported.attributes'),
    ('struct [[gnu::aligned(32)]] Q { int a; }; static_assert(alignof(Q) == 32);',
     'cpp.unsupported.arrays-or-lambdas'),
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
