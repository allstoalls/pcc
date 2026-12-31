"""`goto` and `switch` past objects, and out of the scopes of objects with destructors.

N4659 [stmt.dcl]/3, [stmt.jump]/2, [class.dtor].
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
    ('objects-of-left-scopes', 294394, r'''
int trace;
struct T {
  int id;
  explicit T(int i) : id(i) { trace = trace * 3 + i; }
  T(const T &o) : id(o.id + 1) { trace = trace * 3 + 5; }
  ~T() { trace = trace * 7 + id; }
};
struct P {
  int a, b;
};
int leave(int n) {
  int r = 0;
  T outer(1);
  for (int i = 0; i < 4; ++i) {
    T loop(i + 2);
    switch (i) {
      case 1: {
        T inner[2] = {T(6), T(7)};
        if (n == 1) goto out;
        break;
      }
      case 2: {
        const T &bound = T(8);
        r += bound.id;
        if (n == 2) goto out;
      }
      default:
        r += 10;
    }
  }
  r += 100;
out:
  T last(9);
  return r + last.id;
}
int again(int n) {
  int count = 0;
back:
  T t(count);
  if (++count < n) goto back;
  if (count == n) {
    T u(4);
    goto end;
  }
  count = 99;
end:
  return count + t.id;
}
int skip(int n) {
  int r = -1;
  if (n < 0) goto out;
  P p;
  p.a = n;
  p.b = 2;
  r = p.a * p.b;
  {
    T t(3);
    if (n > 5) goto out;
    r += t.id;
  }
out:
  return r;
}
int caught(int n) {
  int r = 0;
  try {
    T t(2);
    if (n == 0) goto done;
    try {
      T u(3);
      if (n == 1) throw 5;
      r = 4;
    } catch (int e) {
      T v(e);
      r = e;
      goto done;
    }
    r += 1;
  } catch (...) { r = 50; }
  r += 20;
done:
  return r;
}
int cpp_test_entry() {
  long total = 0;
  for (int i = 0; i < 4; ++i) {
    total = total * 31 + leave(i);
    total = total * 31 + again(i);
    total = total * 31 + skip(i * 3 - 1);
    total = total * 31 + caught(i);
    total = (total * 31 + (unsigned)trace % 10007) % 1000003;
  }
  return total;
}
'''),
    ('class-results', 139456, r'''
int live;
struct C {
  int l;
  C(int i) : l(i) { ++live; }
  C(const C &o) : l(o.l + 100) { ++live; }
  ~C() { --live; }
};
struct Big {
  long v[5];
};
C named(int t) {
  C a{1};
  if (t) goto out;
  a.l = 2;
out:
  return a;
}
C two(int t) {
  {
    C a{1};
    if (t) goto out;
    a.l += 3;
    return a;
  }
out:
  return C(9);
}
C other(int t) {
  C z(3);
  {
    C a{1};
    if (t == 1) goto out;
    if (t == 2) goto again;
    a.l += 3;
    return a;
  }
out:
  return z;
again:
  return C(t);
}
C loop(int t) {
  int n = 0;
back:
  C a{n};
  if (++n < t) goto back;
  return a;
}
Big plain(int t) {
  Big b = {{1, 2}};
  if (t) goto out;
  b.v[0] = 7;
out:
  b.v[4] = t;
  return b;
}
C early(int t) {
  if (t) goto out;
  return C(4);
out:
  C k(t + 5);
  return k;
}
int cpp_test_entry() {
  long r = 0;
  for (int i = 0; i < 4; ++i) {
    r = r * 7 + named(i).l % 100;
    r = r * 7 + two(i).l % 100;
    r = r * 7 + other(i).l % 100;
    r = r * 7 + loop(i).l % 100;
    r = r * 7 + plain(i).v[0] + plain(i).v[4];
    r = r * 7 + early(i).l % 100;
    r = (r * 7 + live * 1000) % 1000003;
  }
  return r;
}
'''),
)
VALID = (
    'struct A { int x; }; struct B { const A *a; }; struct D : B { const int *p; int k; }; static const A '
    'a1{1}; static const int z = 2; const B *f() { static const D d = {{&a1}, &z}; return &d; } int g() { '
    'return f()->a->x; }',
    'struct A { int x; }; struct B { const A *a; constexpr B(const A *b) : a(b) {} }; static const A '
    'a1{1}; const B *f() { static const B d = {&a1}; return &d; } int g() { return f()->a->x; }',
    'struct A { int x; }; struct B { const A *a; const A *c; constexpr B(const A *b, const A *e) : a(b), '
    'c(e) {} }; struct D : B { const int *p; constexpr D(const B &b, const int *q) : B(b), p(q) {} }; '
    'static const A a1{1}; static const int z = 2; const B *f() { static const D d = {{&a1, &a1}, &z}; '
    'return &d; } int g() { return f()->a->x; }',
    'struct C { const char *d; unsigned long l; }; int h(int t) { int ret = -1; if (t < 0) { goto out; } C '
    'cbs; cbs.l = t; ret = cbs.l; out: return ret; } int g() { return h(3) + h(-1); }',
    'struct C { C() = default; const char *d; unsigned long l; }; int h(int t) { int ret = -1; if (t < 0) '
    '{ goto out; } C cbs; cbs.l = t; ret = cbs.l; out: return ret; } int g() { return h(3) + h(-1); }',
    'struct C { int l; ~C() { } }; int h(int t) { int ret = -1; { C c{4}; if (t < 0) goto out; ret = c.l; '
    '} out: return ret; } int g() { return h(3) + h(-1); }',
    'struct C { int l; ~C() { } }; int h(int t) { int ret = -1; C c{4}; if (t < 0) goto out; ret = c.l; '
    'out: return ret; } int g() { return h(3) + h(-1); }',
    'struct C { int l; ~C() { } }; int h(int t) { int ret = 0; again: C c{4}; if (t++ < 0) goto again; ret '
    '= c.l; return ret + t; } int g() { return h(3) + h(-1); }',
    'struct C { int l; ~C() { } }; int h(int t) { while (1) { switch (t) { case 1: { C c{3}; if (c.l > 2) '
    'goto out; break; } case 2: t = 1; break; default: t = 2; } } out: return t; } int g() { return h(3); }',
    'struct C { int l; ~C() { } }; int h(int t) { try { C c{3}; if (t) goto out; } catch (int) { goto out; '
    '} return 0; out: return t; } int g() { return h(3); }',
    'template <class T> void f(); template <class T> void f(int); struct M { static void D(); static void '
    'D(int); void m(); void m(int); }; int g() { void (*p)(int) = &M::D; void (M::*q)(int) = &M::m; '
    'volatile auto d = p; return d != nullptr && q != nullptr; }',
    'struct M { ~M(); static void Dtor(M *); }; int g() { volatile auto dtor = &M::Dtor; auto volatile e = '
    '3; const volatile auto h = 4; return dtor != nullptr && e + h; }',
    '#include <type_traits>\n'
    'static_assert(sizeof(std::make_unsigned<wchar_t>::type) == sizeof(wchar_t) && '
    'std::is_unsigned<std::make_unsigned<wchar_t>::type>::value, ""); '
    'static_assert(std::is_same<std::make_unsigned<char16_t>::type, unsigned short>::value && '
    'std::is_same<std::make_signed_t<char32_t>, int>::value, ""); enum E : short { a }; '
    'static_assert(std::is_same<std::make_unsigned_t<E>, unsigned short>::value, ""); enum class F { b }; '
    'static_assert(std::is_same<std::make_unsigned_t<const F>, const unsigned>::value, ""); '
    'static_assert(std::is_same<std::make_signed_t<volatile wchar_t>, volatile int>::value, ""); int g() { '
    'return 0; }',
    'struct C { ~C() = default; int l; }; int h(int t) { int ret = -1; if (t < 0) { goto out; } C cbs; '
    'cbs.l = t; ret = cbs.l; out: return ret; } int g() { return h(3) + h(-1); }',
    'struct C { int l; }; int h(int t) { int ret = -1; if (t < 0) { goto out; } C cbs[3]; cbs[1].l = t; '
    'ret = cbs[1].l; out: return ret; } int g() { return h(3) + h(-1); }',
    'struct C { C() = default; int l; }; struct D : C { C m; int k[2]; }; int h(int t) { int ret = -1; if '
    '(t < 0) { goto out; } D cbs[3]; cbs[1].l = t; ret = cbs[1].l; out: return ret; } int g() { return '
    'h(3) + h(-1); }',
    'struct C { int l; }; int h(int t) { int r = 0; switch (t) { case 1: C c; c.l = 4; r = c.l; break; '
    'case 2: c.l = 5; r = c.l; } return r; } int g() { return h(1) + h(2); }',
    'struct C { C() = default; int l; }; int h(int t) { int r = 0; switch (t) { case 1: C c; c.l = 4; r = '
    'c.l; break; case 2: c.l = 5; r = c.l; } return r; } int g() { return h(1) + h(2); }',
    'struct C { int l; ~C() {} }; C mk(int t); int h(int t) { { C c{3}; { const C &r = mk(2); if (t) goto '
    'out; } t = 7; } out: return t; } int g() { return h(0); }',
    'struct C { int l; ~C() {} }; int h(int t) { C a[2]; for (int i = 0; i < 3; ++i) { C c{i}; C b[2]; if '
    '(i == t) goto out; } t = 7; out: C z{t}; return t + z.l; } int g() { return h(0); }',
    'struct C { int l; ~C() {} }; C h(int t) { C a{1}; if (t) goto out; a.l = 2; out: return a; } int g() '
    '{ return h(0).l; }',
    'struct C { int l; ~C() {} }; template <class T> int h(T t) { { C a{1}; if (t) goto out; } t = 5; out: '
    'return t; } int g() { return h(0) + h(1L); }',
    'struct P { int a, b; }; int h(int t) { P p{1, 2}; if (t) goto out; { auto [x, y] = p; t = x + y; } '
    'out: return t; } int g() { return h(0); }',
    'int h(int t) { if (t) goto out; static int s = 4; static const char *q[] = {"a"}; t = s; out: return '
    't; } int g() { return h(0); }',
    'int h(int t) { if (t) goto out; int s, *q; int k[4]; t = 4; out: return t; } int g() { return h(0); }',
    'int h(int t) { if (t) goto out; { int s = 4; t = s; } for (int i = 0; i < 3; ++i) t += i; out: return '
    't; } int g() { return h(0); }',
)
INVALID = (
    ('struct C { const char *d = 0; unsigned long l; }; int h(int t) { int ret = -1; if (t < 0) { goto '
     'out; } C cbs; cbs.l = t; ret = cbs.l; out: return ret; } int g() { return h(3) + h(-1); }',
     'cpp.jump-bypasses-initialization'),
    ('struct C { unsigned long l; ~C(); }; int h(int t) { int ret = -1; if (t < 0) { goto out; } C cbs; '
     'cbs.l = t; ret = cbs.l; out: return ret; } int g() { return h(3) + h(-1); }',
     'cpp.jump-bypasses-initialization'),
    ('#include <type_traits>\nstd::make_unsigned<bool>::type x; int g() { return 0; }',
     'cpp.incomplete-class'),
    ('#include <type_traits>\nstd::make_unsigned<double>::type x; int g() { return 0; }',
     'cpp.incomplete-class'),
    ('struct C { C(); int l; }; int h(int t) { int ret = -1; if (t < 0) { goto out; } C cbs; cbs.l = t; '
     'out: return ret; } int g() { return h(3) + h(-1); }',
     'cpp.jump-bypasses-initialization'),
    ('struct C { C(); int l; }; struct D { C c; }; int h(int t) { int ret = -1; if (t < 0) { goto out; } D '
     'cbs; ret = 2; out: return ret; } int g() { return h(3) + h(-1); }',
     'cpp.jump-bypasses-initialization'),
    ('struct C { int l; }; int h(int t) { int ret = -1; if (t < 0) { goto out; } C cbs{}; ret = cbs.l; '
     'out: return ret; } int g() { return h(3) + h(-1); }',
     'cpp.jump-bypasses-initialization'),
    ('struct C { int l; }; int h(int t) { int ret = -1; if (t < 0) { goto out; } C cbs = {3}; ret = cbs.l; '
     'out: return ret; } int g() { return h(3) + h(-1); }',
     'cpp.jump-bypasses-initialization'),
    ('struct C { virtual int f(); int l; }; int h(int t) { int ret = -1; if (t < 0) { goto out; } C cbs; '
     'ret = cbs.l; out: return ret; } int g() { return h(3) + h(-1); }',
     'cpp.jump-bypasses-initialization'),
    ('struct C { C(); int l; }; int h(int t) { int r = 0; switch (t) { case 1: C c; c.l = 4; r = c.l; '
     'break; case 2: c.l = 5; r = c.l; } return r; } int g() { return h(1) + h(2); }',
     'cpp.switch-jump-initialization'),
    ('struct C { int l; ~C(); }; int h(int t) { if (t) goto in; { C c{3}; in: t = 2; } return t; } int g() '
     '{ return h(1); }',
     'cpp.jump-bypasses-initialization'),
    ('struct C { int l; ~C(); }; int h(int t) { if (t) goto in; { C c{3}; } { C d{4}; { in: t = 2; } } '
     'return t; } int g() { return h(1); }',
     'cpp.jump-bypasses-initialization'),
    ('struct C { C() = default; C(int); int l; }; int h(int t) { if (t) goto out; const C c(3); out: '
     'return t; } int g() { return h(0); }',
     'cpp.jump-bypasses-initialization'),
    ('struct P { int a, b; }; int h(int t) { P p{1, 2}; if (t) goto out; auto [x, y] = p; t = x + y; out: '
     'return t; } int g() { return h(0); }',
     'cpp.jump-bypasses-initialization'),
    ('int h(int t) { if (t) goto out; int s = 4; out: return t; } int g() { return h(0); }',
     'cpp.jump-bypasses-initialization'),
    ('int h(int t) { if (t) goto out; for (int i = 0; i < 3; ++i) { out: t += i; } return t; } int g() { '
     'return h(0); }',
     'cpp.jump-bypasses-initialization'),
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
