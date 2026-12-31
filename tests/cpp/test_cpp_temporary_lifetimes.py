"""Temporaries that live as long as the reference bound to a part of them.

N4659 [class.temporary]/6, [expr.ref], [expr.sub], [expr.mptr.oper], [expr.comma].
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
    ('member-of-a-temporary', 930, r'''
#define PART 0
int n = 0;
struct D {
  int b = 2;
  D() {}
  D(int k) : b(k) {}
  ~D() { n = n * 3 + b; }
};
struct W {
  D d;
  int k = 4;
};
struct E : D {
  int e = 8;
  E() : D(5) {}
};
int cpp_test_entry() {
  int r = 0;
#define STEP(decl) \
  {                \
    decl;          \
    (void)x;       \
    n = n * 2 + 1; \
  }                \
  r = r * 5 + n;   \
  n = 0;
#if PART == 0
  STEP(const D &x = (D(3)))
  STEP(const int &x = D(3).b) STEP(const D &x = W().d) STEP(const int &x = W().d.b)
#elif PART == 1
  bool c = r == 0;
  STEP(const D &x = c ? D(3) : D(4))
  STEP(const D &x = (n = 3, D(5)))
#elif PART == 2
  STEP(D &&x = static_cast<D &&>(D(3)))
  STEP(auto &&x = static_cast<D &&>(D(2))) STEP(const D &x = (const D &)D(6))
      STEP(const D &x = static_cast<const D &>(5)) STEP(const D &x = static_cast<const D &>(E()))
#elif PART == 3
  STEP(D &&x = static_cast<E &&>(E()))
  STEP(const int &x = static_cast<const D &>(D(7)).b) STEP(const int &x = static_cast<const int &>(D(7).b))
#elif PART == 4
  long q = 77;
  STEP(const int &x = static_cast<const int &>(q); q = 5; r += x) typedef const D &R;
  STEP(const D &x = R(D(3)))
#elif PART == 5
  STEP(const D &x = static_cast<const D &&>(static_cast<D &&>(D(3))))
  STEP(auto &x = static_cast<const D &>(D(4)))
#endif
      return r;
}
'''),
    ('nested-member', 56, r'''
#define PART 1
int n = 0;
struct D {
  int b = 2;
  D() {}
  D(int k) : b(k) {}
  ~D() { n = n * 3 + b; }
};
struct W {
  D d;
  int k = 4;
};
struct E : D {
  int e = 8;
  E() : D(5) {}
};
int cpp_test_entry() {
  int r = 0;
#define STEP(decl) \
  {                \
    decl;          \
    (void)x;       \
    n = n * 2 + 1; \
  }                \
  r = r * 5 + n;   \
  n = 0;
#if PART == 0
  STEP(const D &x = (D(3)))
  STEP(const int &x = D(3).b) STEP(const D &x = W().d) STEP(const int &x = W().d.b)
#elif PART == 1
  bool c = r == 0;
  STEP(const D &x = c ? D(3) : D(4))
  STEP(const D &x = (n = 3, D(5)))
#elif PART == 2
  STEP(D &&x = static_cast<D &&>(D(3)))
  STEP(auto &&x = static_cast<D &&>(D(2))) STEP(const D &x = (const D &)D(6))
      STEP(const D &x = static_cast<const D &>(5)) STEP(const D &x = static_cast<const D &>(E()))
#elif PART == 3
  STEP(D &&x = static_cast<E &&>(E()))
  STEP(const int &x = static_cast<const D &>(D(7)).b) STEP(const int &x = static_cast<const int &>(D(7).b))
#elif PART == 4
  long q = 77;
  STEP(const int &x = static_cast<const int &>(q); q = 5; r += x) typedef const D &R;
  STEP(const D &x = R(D(3)))
#elif PART == 5
  STEP(const D &x = static_cast<const D &&>(static_cast<D &&>(D(3))))
  STEP(auto &x = static_cast<const D &>(D(4)))
#endif
      return r;
}
'''),
    ('array-element', 4648, r'''
#define PART 2
int n = 0;
struct D {
  int b = 2;
  D() {}
  D(int k) : b(k) {}
  ~D() { n = n * 3 + b; }
};
struct W {
  D d;
  int k = 4;
};
struct E : D {
  int e = 8;
  E() : D(5) {}
};
int cpp_test_entry() {
  int r = 0;
#define STEP(decl) \
  {                \
    decl;          \
    (void)x;       \
    n = n * 2 + 1; \
  }                \
  r = r * 5 + n;   \
  n = 0;
#if PART == 0
  STEP(const D &x = (D(3)))
  STEP(const int &x = D(3).b) STEP(const D &x = W().d) STEP(const int &x = W().d.b)
#elif PART == 1
  bool c = r == 0;
  STEP(const D &x = c ? D(3) : D(4))
  STEP(const D &x = (n = 3, D(5)))
#elif PART == 2
  STEP(D &&x = static_cast<D &&>(D(3)))
  STEP(auto &&x = static_cast<D &&>(D(2))) STEP(const D &x = (const D &)D(6))
      STEP(const D &x = static_cast<const D &>(5)) STEP(const D &x = static_cast<const D &>(E()))
#elif PART == 3
  STEP(D &&x = static_cast<E &&>(E()))
  STEP(const int &x = static_cast<const D &>(D(7)).b) STEP(const int &x = static_cast<const int &>(D(7).b))
#elif PART == 4
  long q = 77;
  STEP(const int &x = static_cast<const int &>(q); q = 5; r += x) typedef const D &R;
  STEP(const D &x = R(D(3)))
#elif PART == 5
  STEP(const D &x = static_cast<const D &&>(static_cast<D &&>(D(3))))
  STEP(auto &x = static_cast<const D &>(D(4)))
#endif
      return r;
}
'''),
    ('member-pointer', 260, r'''
#define PART 3
int n = 0;
struct D {
  int b = 2;
  D() {}
  D(int k) : b(k) {}
  ~D() { n = n * 3 + b; }
};
struct W {
  D d;
  int k = 4;
};
struct E : D {
  int e = 8;
  E() : D(5) {}
};
int cpp_test_entry() {
  int r = 0;
#define STEP(decl) \
  {                \
    decl;          \
    (void)x;       \
    n = n * 2 + 1; \
  }                \
  r = r * 5 + n;   \
  n = 0;
#if PART == 0
  STEP(const D &x = (D(3)))
  STEP(const int &x = D(3).b) STEP(const D &x = W().d) STEP(const int &x = W().d.b)
#elif PART == 1
  bool c = r == 0;
  STEP(const D &x = c ? D(3) : D(4))
  STEP(const D &x = (n = 3, D(5)))
#elif PART == 2
  STEP(D &&x = static_cast<D &&>(D(3)))
  STEP(auto &&x = static_cast<D &&>(D(2))) STEP(const D &x = (const D &)D(6))
      STEP(const D &x = static_cast<const D &>(5)) STEP(const D &x = static_cast<const D &>(E()))
#elif PART == 3
  STEP(D &&x = static_cast<E &&>(E()))
  STEP(const int &x = static_cast<const D &>(D(7)).b) STEP(const int &x = static_cast<const int &>(D(7).b))
#elif PART == 4
  long q = 77;
  STEP(const int &x = static_cast<const int &>(q); q = 5; r += x) typedef const D &R;
  STEP(const D &x = R(D(3)))
#elif PART == 5
  STEP(const D &x = static_cast<const D &&>(static_cast<D &&>(D(3))))
  STEP(auto &x = static_cast<const D &>(D(4)))
#endif
      return r;
}
'''),
    ('comma', 1936, r'''
#define PART 4
int n = 0;
struct D {
  int b = 2;
  D() {}
  D(int k) : b(k) {}
  ~D() { n = n * 3 + b; }
};
struct W {
  D d;
  int k = 4;
};
struct E : D {
  int e = 8;
  E() : D(5) {}
};
int cpp_test_entry() {
  int r = 0;
#define STEP(decl) \
  {                \
    decl;          \
    (void)x;       \
    n = n * 2 + 1; \
  }                \
  r = r * 5 + n;   \
  n = 0;
#if PART == 0
  STEP(const D &x = (D(3)))
  STEP(const int &x = D(3).b) STEP(const D &x = W().d) STEP(const int &x = W().d.b)
#elif PART == 1
  bool c = r == 0;
  STEP(const D &x = c ? D(3) : D(4))
  STEP(const D &x = (n = 3, D(5)))
#elif PART == 2
  STEP(D &&x = static_cast<D &&>(D(3)))
  STEP(auto &&x = static_cast<D &&>(D(2))) STEP(const D &x = (const D &)D(6))
      STEP(const D &x = static_cast<const D &>(5)) STEP(const D &x = static_cast<const D &>(E()))
#elif PART == 3
  STEP(D &&x = static_cast<E &&>(E()))
  STEP(const int &x = static_cast<const D &>(D(7)).b) STEP(const int &x = static_cast<const int &>(D(7).b))
#elif PART == 4
  long q = 77;
  STEP(const int &x = static_cast<const int &>(q); q = 5; r += x) typedef const D &R;
  STEP(const D &x = R(D(3)))
#elif PART == 5
  STEP(const D &x = static_cast<const D &&>(static_cast<D &&>(D(3))))
  STEP(auto &x = static_cast<const D &>(D(4)))
#endif
      return r;
}
'''),
    ('conditional', 37, r'''
#define PART 5
int n = 0;
struct D {
  int b = 2;
  D() {}
  D(int k) : b(k) {}
  ~D() { n = n * 3 + b; }
};
struct W {
  D d;
  int k = 4;
};
struct E : D {
  int e = 8;
  E() : D(5) {}
};
int cpp_test_entry() {
  int r = 0;
#define STEP(decl) \
  {                \
    decl;          \
    (void)x;       \
    n = n * 2 + 1; \
  }                \
  r = r * 5 + n;   \
  n = 0;
#if PART == 0
  STEP(const D &x = (D(3)))
  STEP(const int &x = D(3).b) STEP(const D &x = W().d) STEP(const int &x = W().d.b)
#elif PART == 1
  bool c = r == 0;
  STEP(const D &x = c ? D(3) : D(4))
  STEP(const D &x = (n = 3, D(5)))
#elif PART == 2
  STEP(D &&x = static_cast<D &&>(D(3)))
  STEP(auto &&x = static_cast<D &&>(D(2))) STEP(const D &x = (const D &)D(6))
      STEP(const D &x = static_cast<const D &>(5)) STEP(const D &x = static_cast<const D &>(E()))
#elif PART == 3
  STEP(D &&x = static_cast<E &&>(E()))
  STEP(const int &x = static_cast<const D &>(D(7)).b) STEP(const int &x = static_cast<const int &>(D(7).b))
#elif PART == 4
  long q = 77;
  STEP(const int &x = static_cast<const int &>(q); q = 5; r += x) typedef const D &R;
  STEP(const D &x = R(D(3)))
#elif PART == 5
  STEP(const D &x = static_cast<const D &&>(static_cast<D &&>(D(3))))
  STEP(auto &x = static_cast<const D &>(D(4)))
#endif
      return r;
}
'''),
    ('reference-cast', 6, r'''
#define PART 0
int n = 0;
struct D {
  int b = 2;
  int arr[3] = {1, 2, 3};
  D() {}
  D(int k) : b(k) {}
  ~D() { n = n * 3 + b; }
  D &self() { return *this; }
  int &r() { return b; }
};
struct W {
  D d;
  int k = 4;
  D ds[2] = {D(3), D(4)};
};
struct R {
  D &d;
  int b;
};
struct P {
  D *operator->() { return &d; }
  D d;
};
D make(int k) { return D(k); }
int cpp_test_entry() {
  int r = 0;
#define STEP(...)  \
  {                \
    __VA_ARGS__;   \
    (void)x;       \
    n = n * 2 + 1; \
  }                \
  r = r * 5 + n;   \
  n = 0;
#if PART == 0
  STEP(const int &x = D(3).arr[1])
#elif PART == 1
  STEP(const int &x = W().ds[1].b)
#elif PART == 2
  STEP(int &x = D(3).self().b)
  STEP(int &x = D(4).r()) STEP(int &x = P()->b)
#elif PART == 3
  D q(9);
  STEP(const D &x = (R{q, 3}).d)
  STEP(const int &x = (R{q, 4}).b)
#elif PART == 4
  STEP(auto &&x = make(3).arr)
  STEP(int &&x = make(4).b; x += 3; r += x)
#elif PART == 5
  bool c = r == 0;
  STEP(const D &x = c ? W().d : D(4))
  STEP(const D &x = (n = 3, W().d)) STEP(const int &x = (D(3)).b) STEP(const int &x = c ? D(3).b : D(4).b)
#elif PART == 6
  STEP(const int &x = D(3).*(&D::b))
  STEP(int x = D(3).b)
#endif
  return r;
}
'''),
    ('derived-to-base', 74, r'''
#define PART 1
int n = 0;
struct D {
  int b = 2;
  int arr[3] = {1, 2, 3};
  D() {}
  D(int k) : b(k) {}
  ~D() { n = n * 3 + b; }
  D &self() { return *this; }
  int &r() { return b; }
};
struct W {
  D d;
  int k = 4;
  D ds[2] = {D(3), D(4)};
};
struct R {
  D &d;
  int b;
};
struct P {
  D *operator->() { return &d; }
  D d;
};
D make(int k) { return D(k); }
int cpp_test_entry() {
  int r = 0;
#define STEP(...)  \
  {                \
    __VA_ARGS__;   \
    (void)x;       \
    n = n * 2 + 1; \
  }                \
  r = r * 5 + n;   \
  n = 0;
#if PART == 0
  STEP(const int &x = D(3).arr[1])
#elif PART == 1
  STEP(const int &x = W().ds[1].b)
#elif PART == 2
  STEP(int &x = D(3).self().b)
  STEP(int &x = D(4).r()) STEP(int &x = P()->b)
#elif PART == 3
  D q(9);
  STEP(const D &x = (R{q, 3}).d)
  STEP(const int &x = (R{q, 4}).b)
#elif PART == 4
  STEP(auto &&x = make(3).arr)
  STEP(int &&x = make(4).b; x += 3; r += x)
#elif PART == 5
  bool c = r == 0;
  STEP(const D &x = c ? W().d : D(4))
  STEP(const D &x = (n = 3, W().d)) STEP(const int &x = (D(3)).b) STEP(const int &x = c ? D(3).b : D(4).b)
#elif PART == 6
  STEP(const int &x = D(3).*(&D::b))
  STEP(int x = D(3).b)
#endif
  return r;
}
'''),
    ('const-cast', 225, r'''
#define PART 2
int n = 0;
struct D {
  int b = 2;
  int arr[3] = {1, 2, 3};
  D() {}
  D(int k) : b(k) {}
  ~D() { n = n * 3 + b; }
  D &self() { return *this; }
  int &r() { return b; }
};
struct W {
  D d;
  int k = 4;
  D ds[2] = {D(3), D(4)};
};
struct R {
  D &d;
  int b;
};
struct P {
  D *operator->() { return &d; }
  D d;
};
D make(int k) { return D(k); }
int cpp_test_entry() {
  int r = 0;
#define STEP(...)  \
  {                \
    __VA_ARGS__;   \
    (void)x;       \
    n = n * 2 + 1; \
  }                \
  r = r * 5 + n;   \
  n = 0;
#if PART == 0
  STEP(const int &x = D(3).arr[1])
#elif PART == 1
  STEP(const int &x = W().ds[1].b)
#elif PART == 2
  STEP(int &x = D(3).self().b)
  STEP(int &x = D(4).r()) STEP(int &x = P()->b)
#elif PART == 3
  D q(9);
  STEP(const D &x = (R{q, 3}).d)
  STEP(const int &x = (R{q, 4}).b)
#elif PART == 4
  STEP(auto &&x = make(3).arr)
  STEP(int &&x = make(4).b; x += 3; r += x)
#elif PART == 5
  bool c = r == 0;
  STEP(const D &x = c ? W().d : D(4))
  STEP(const D &x = (n = 3, W().d)) STEP(const int &x = (D(3)).b) STEP(const int &x = c ? D(3).b : D(4).b)
#elif PART == 6
  STEP(const int &x = D(3).*(&D::b))
  STEP(int x = D(3).b)
#endif
  return r;
}
'''),
    ('braces', 75, r'''
#define PART 4
int n = 0;
struct D {
  int b = 2;
  int arr[3] = {1, 2, 3};
  D() {}
  D(int k) : b(k) {}
  ~D() { n = n * 3 + b; }
  D &self() { return *this; }
  int &r() { return b; }
};
struct W {
  D d;
  int k = 4;
  D ds[2] = {D(3), D(4)};
};
struct R {
  D &d;
  int b;
};
struct P {
  D *operator->() { return &d; }
  D d;
};
D make(int k) { return D(k); }
int cpp_test_entry() {
  int r = 0;
#define STEP(...)  \
  {                \
    __VA_ARGS__;   \
    (void)x;       \
    n = n * 2 + 1; \
  }                \
  r = r * 5 + n;   \
  n = 0;
#if PART == 0
  STEP(const int &x = D(3).arr[1])
#elif PART == 1
  STEP(const int &x = W().ds[1].b)
#elif PART == 2
  STEP(int &x = D(3).self().b)
  STEP(int &x = D(4).r()) STEP(int &x = P()->b)
#elif PART == 3
  D q(9);
  STEP(const D &x = (R{q, 3}).d)
  STEP(const int &x = (R{q, 4}).b)
#elif PART == 4
  STEP(auto &&x = make(3).arr)
  STEP(int &&x = make(4).b; x += 3; r += x)
#elif PART == 5
  bool c = r == 0;
  STEP(const D &x = c ? W().d : D(4))
  STEP(const D &x = (n = 3, W().d)) STEP(const int &x = (D(3)).b) STEP(const int &x = c ? D(3).b : D(4).b)
#elif PART == 6
  STEP(const int &x = D(3).*(&D::b))
  STEP(int x = D(3).b)
#endif
  return r;
}
'''),
    ('conditional-operands', 41812, r'''
#define PART 5
int n = 0;
struct D {
  int b = 2;
  int arr[3] = {1, 2, 3};
  D() {}
  D(int k) : b(k) {}
  ~D() { n = n * 3 + b; }
  D &self() { return *this; }
  int &r() { return b; }
};
struct W {
  D d;
  int k = 4;
  D ds[2] = {D(3), D(4)};
};
struct R {
  D &d;
  int b;
};
struct P {
  D *operator->() { return &d; }
  D d;
};
D make(int k) { return D(k); }
int cpp_test_entry() {
  int r = 0;
#define STEP(...)  \
  {                \
    __VA_ARGS__;   \
    (void)x;       \
    n = n * 2 + 1; \
  }                \
  r = r * 5 + n;   \
  n = 0;
#if PART == 0
  STEP(const int &x = D(3).arr[1])
#elif PART == 1
  STEP(const int &x = W().ds[1].b)
#elif PART == 2
  STEP(int &x = D(3).self().b)
  STEP(int &x = D(4).r()) STEP(int &x = P()->b)
#elif PART == 3
  D q(9);
  STEP(const D &x = (R{q, 3}).d)
  STEP(const int &x = (R{q, 4}).b)
#elif PART == 4
  STEP(auto &&x = make(3).arr)
  STEP(int &&x = make(4).b; x += 3; r += x)
#elif PART == 5
  bool c = r == 0;
  STEP(const D &x = c ? W().d : D(4))
  STEP(const D &x = (n = 3, W().d)) STEP(const int &x = (D(3)).b) STEP(const int &x = D(4).b)
#elif PART == 6
  STEP(const int &x = D(3).*(&D::b))
  STEP(int x = D(3).b)
#endif
  return r;
}
'''),
)
VALID = (
    'int n; struct D { int b; ~D() { ++n; } }; struct W { D d; int k; }; int f() { const D &x = (D()); '
    'return x.b; }',
    'int n; struct D { int b; ~D() { ++n; } }; struct W { D d; int k; }; int f() { const int &x = D().b; '
    'return x; }',
    'int n; struct D { int b; ~D() { ++n; } }; struct W { D d; int k; }; int f() { const D &x = W().d; '
    'return x.b; }',
    'int n; struct D { int b; ~D() { ++n; } }; struct W { D d; int k; }; int f(bool c) { const D &x = c ? '
    'D() : D{3}; return x.b; }',
    'int n; struct D { int b; ~D() { ++n; } }; struct W { D d; int k; }; int f() { const D &x = (n = 3, '
    'D()); return x.b; }',
    'int n; struct D { int b; ~D() { ++n; } }; struct W { D d; int k; }; int f() { D &&x = static_cast<D '
    '&&>(D()); return x.b; }',
    'int n; struct D { int b; ~D() { ++n; } }; struct W { D d; int k; }; int f() { auto &&x = '
    'static_cast<D &&>(D()); return x.b; }',
    'int n; struct D { int b; ~D() { ++n; } }; struct W { D d; int k; }; int f() { const D &x = (const D '
    '&)D(); return x.b; }',
    'int n; struct D { int b; ~D() { ++n; } }; struct W { D d; int k; }; int f() { const D &x = '
    'const_cast<const D &&>(D()); return x.b; }',
    'int n; struct D { int b; ~D() { ++n; } }; struct W { D d; int k; }; D &&id(D &&d); int f() { const D '
    '&x = id(D()); return x.b; }',
    'int n; struct D { int b; ~D() { ++n; } }; int f(bool c) { int x = c ? D().b : D{3}.b; return x; }',
    'int n; struct D { int b; ~D() { ++n; } }; int g(const int &); int f(bool c) { return g(c ? D().b : '
    'D{3}.b); }',
    'int n; struct D { int b; ~D() { ++n; } }; int f(bool c) { const int &x = c ? D().b : 4; return x; }',
    'int n; struct D { int b; ~D() { ++n; } }; int f(bool c) { auto x = const_cast<D &&>(D()).b; return x; }',
    'struct A { int n[3]; }; A g(); int h(const int (&)[3]); int f() { auto &&x = g().n; return h(g().n) + '
    'x[1]; }',
    'struct A { int n[3]; }; A g(); template <class T> int h(T &&); int f() { return h(g().n); }',
    'struct A { int n[3]; }; A &g(); template <class T> int h(T &&); int f() { return h(static_cast<A '
    '&&>(g()).n); }',
    'struct A { int n[3]; }; int f(A &&a) { int s = 0; for (int i : static_cast<A &&>(a).n) s += i; return s; }',
)
INVALID = (
    ('int f() { return const_cast<int &&>(5); }',
     'cpp.invalid-const-cast'),
    ('struct A { int n[3]; }; A g(); template <class T> int h(T &); int f() { return h(g().n); }',
     'cpp.no-viable-overload'),
)
GAPS = (
    ('int n; struct D { int b; ~D() { ++n; } }; int f(bool c) { const int &x = c ? D().b : D{3}.b; return x; }',
     'cpp.unsupported.class-temporaries'),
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
