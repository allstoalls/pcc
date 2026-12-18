"""Comma expressions in statements, nothrow allocation, allocation functions by
name, temporaries bound by a constructor, trivial class members and calls of
noexcept and noreturn functions.

N4659 [expr.comma], [expr.new]/16, [basic.stc.dynamic], [dcl.init.ref]/5.2,
[class.base.init]/9, [dcl.attr.noreturn], [except.spec]. The owned <vector>,
<mutex> and <shared_mutex> need these forms. GAPS are valid C++17 that stays
diagnosed; INVALID must be rejected by both compilers.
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
    ('constructor-temporaries', 20033, r'''
struct V { int x; double y; V(const int &a, const double &b) : x(a), y(b) {} V(const V &o) : x(o.x + 1), y(o.y) {} };
struct W { int s; W(const V &v, const long &k) : s(v.x + (int)v.y + (int)k) {} ~W() { s = 0; } };
int calls; int count() { return ++calls; }
int cpp_test_entry() {
  V v(count(), 2.5); short sh = 7; V u(count() + 1L, sh); V w(sh, 'a'); const V c(v);
  W k(v, count()); W m(u, 9);
  int r = v.x + (int)(v.y * 2) * 3 + u.x * 5 + (int)u.y * 7 + w.x * 11 + (int)w.y * 13 + c.x * 17 + k.s * 19 + m.s * 23;
  return r * 10 + calls;
}
'''),
    ('class-template-references', 104131, r'''
template<class T> struct Box { T v; Box(T x) : v(x) {} Box(const Box &o) : v(o.v + 1) {} };
template<class T> struct Two { T v; Two(const T &x) : v(x) {} Two(const Two &o, int k) : v(o.v * k) {} void take(const Two &o) { v = v * 10 + o.v; } };
template<class T> struct Sub { T d[3]; T &at(T &n) { n += 1; return d[n % 3]; } };
struct P { int f() { return 4; } };
struct A { int x; }; struct S { A a; S(); }; S::S() { a.x = 5; }
struct R { int v; R(const int &x) : v(x) {} };
int comma(int (P::*m)()) { return m, 7; }
int cpp_test_entry() {
  Box<int> a(3); Box<int> b(a); Two<int> c(2); Two<int> d(c, 6); c.take(d);
  Sub<int> s; s.d[0] = 1; s.d[1] = 2; s.d[2] = 3; int n = 0; s.at(n) = 9;
  S z; R r = 42;
  int e = b.v; e = e * 100 + c.v; e = e * 100 + s.d[1] + n; e = e * 10 + z.a.x; e = e * 100 + r.v; e = e * 10 + comma(&P::f);
  return e % 1000003;
}
'''),
    ('allocation-functions-by-name', 2929580, r'''
#include <new>
struct T { int a, b; long c; };
struct Q { T t; T u; int k; Q() : u(), k(3) { t.a = 1; t.b = 2; t.c = 4; } Q(const T &x, int) : t(x), u(x), k(1) {} };
struct E { const T t; E(const T &x) : t(x) {} int sum() const { return t.a + t.b + (int)t.c; } };
int cpp_test_entry() {
  int *p = static_cast<int *>(::operator new(12)); p[0] = 4; p[2] = 5; int k = p[0] + p[2]; ::operator delete(p);
  p = static_cast<int *>(operator new[](8)); p[1] = 7; k = k * 10 + p[1]; operator delete[](p);
  p = static_cast<int *>(operator new(8, std::nothrow)); k += p != nullptr; ::operator delete(p, 8);
  long raw[8]; for (int i = 0; i < 8; ++i) raw[i] = -1;
  Q *q = new (raw) Q(); k = k * 31 + q->t.a + q->t.b + (int)q->t.c + q->u.a + q->u.b + (int)q->u.c + q->k;
  T x = {5, 6, 7}; Q r(x, 0); k = k * 31 + r.t.b + (int)r.u.c + r.k; E e(x); k = k * 31 + e.sum();
  return k;
}
'''),
    ('comma-and-nothrow-new', -30737, r'''
#include <new>
static int live, made;
struct T { int x; T(int k) : x(k) { ++live; ++made; } ~T() { --live; } };
int g;
int *kept;
int step(int k) { g = g * 10 + k; return k; }
int pair(int k) { return step(k), step(k + 1); }
void both() { return (void)step(5), (void)step(6); }
int cpp_test_entry() {
  T *p = new (std::nothrow) T(3); int r = p->x * 10 + live; delete p; r = r * 10 + live;
  int *a = new (std::nothrow) int[5]; a[4] = 6; r = r * 10 + a[4]; delete[] a;
  long n = -1; kept = new (std::nothrow) int[n]; r = r * 10 + (kept == nullptr);
  r += pair(1), step(3); both();
  int i = 0; while (step(i), ++i < 3); for (; step(7), i++ < 4;) step(8), step(9);
  if (step(1), i) r += g % 100003;
  return r % 1000003 + made;
}
'''),
)
# Trapping stand-ins for what the programs call outside the unit: the static Linux link has no C or C++ library.
LIBRARY = '.intel_syntax noprefix\n.text\n' + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_Znwm', '_ZnwmRKSt9nothrow_t', '_ZnamRKSt9nothrow_t', '_Znam', '_ZdlPv', '_ZdlPvm', '_ZdaPv', '_ZdaPvm',
    '_ZSt7nothrow',
))
ADMITTED = (
    'int main(){int a=1,b=2;a=3,b=4;return a+b-7;}',
    'int main(){int a=1,b=2;return a=3,b-2;}',
    'int main(){int a=1;if(a=0,a)return 1;while(a++,a<3);return a-3;}',
    'int main(){int a=0;for(;a++,a<3;);return a-3;}',
    'int f(int){return 0;}int main(){f(1),f(2);return 0;}',
    'void f(int){}int main(){f(1),f(2);return 0;}',
    'void f(int){}int main(){return f(1),0;}',
    'void f(int){}void g(){return f(1),f(2);}int main(){g();return 0;}',
    '#include <new>\nstruct T{int x;T(int k):x(k){}};int main(){T*p=new(std::nothrow)T(3);int r=p->x-3;delete p;return r;}',
    '#include <new>\nint main(){int*p=new(std::nothrow)int(3);int r=*p-3;delete p;return r;}',
    '#include <new>\nint main(){int*p=new(std::nothrow)int[3];p[1]=0;int r=p[1];delete[]p;return r;}',
    '#include <new>\nint main(){int*p=::new(std::nothrow)int();int r=*p;delete p;return r;}',
    '#include <new>\nint main(){long n=-1;int*p=new(std::nothrow)int[n];return p!=nullptr;}',
    'struct V{V(const int&a){}};int main(){V v(1);return 0;}',
    'struct V{V(const int&a){}};int main(){V v=1;return 0;}',
    'struct V{V(const V*const&a){}};int main(){V v(nullptr);return 0;}',
    "struct V{V(const char&a){}V(const int&a){}};int main(){V v('a');return 0;}",
    'template<class T>struct V{T t;V(const T&a):t(a){}};int main(){V<int>v(1);return v.t-1;}',
    '[[noreturn]] void g();int f(int k){if(k)g();return 1;}',
    '[[noreturn]] void g();int f(int k){g();}',
    'void g()noexcept;int f(int k){g();return 1;}',
    '#include <cstdlib>\nint f(int k){if(k)::abort();return 1;}',
    '#include <cstdlib>\nint f(int k){if(k)std::abort();return 1;}',
    'struct S{int x;};struct T{S s;T(){}};int f(){T t;return t.s.x;}',
    'struct S{int x;};struct T{S s;T(const S&o):s(o){}};int f(){S s;s.x=1;T t(s);return t.s.x;}',
    '#include <new>\nint f(){void*p=::operator new(4);::operator delete(p);return 0;}',
    '#include <stdio.h>\nint f(){FILE*s=fdopen(1,"w");return fileno(s);}',
)
INVALID = (
    ('#include <new>\nstruct Q{};Q q;int main(){int*p=new(q)int();return 0;}', 'cpp.unsupported.class-values'),
    ('struct V{V(int&a){}};int main(){V v(1);return 0;}', 'cpp.no-viable-overload'),
    ('struct V{V(const char&a){}V(const short&a){}};int main(){V v(1);return 0;}', 'cpp.ambiguous-overload'),
    ('struct S{int x;};struct T{const S s;T(){}};int f(){return 0;}', 'cpp.const-initializer'),
    ('struct S{int x;};struct T{S s;T():s(3){}};int f(){return 0;}', 'cpp.unsupported.constructor-subobjects'),
    ('#include <new>\nint f(){int*p=::operator new(4);return 0;}', 'cpp.invalid-conversion'),
    ('#include <new>\nint f(int*p){return ::operator delete(p);}', 'cpp.return-void-expression'),
    ('#include <stdio.h>\nint f(){FILE*s=fdopen("w",1);return 0;}', 'cpp.no-viable-overload'),
)
GAPS = (
    ('int main(){int a=0;switch(a,1){case 1:return 0;}return 1;}', 'cpp.unsupported.syntax'),
    ('struct V{V(const int&a){}};int main(){V v{1};return 0;}', 'cpp.unsupported.reference-temporaries'),
    ('struct V{V(const int&a){}};int main(){V*v=new V(1);return 0;}', 'cpp.unsupported.reference-temporaries'),
    ('int f(){void*p=::operator new(4);::operator delete(p);return 0;}', 'cpp.unsupported.allocation'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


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


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output
