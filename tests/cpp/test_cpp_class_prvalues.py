"""Values of classes that are copied as C aggregates.

N4659 [class.temporary], [expr.cond]/6, [expr.ass]/9, [over.match.class.deduct],
[class.base.init]/13, [over.oper]/4. A class with constructors is returned as
a C aggregate when its copies and destructor are trivial. GAPS are valid C++17
that stays diagnosed; INVALID must be rejected by both compilers.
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
    ('class-results', 8, r'''
struct B { int p; int q; B(int a, int b) { p = a; q = b; } };
B mk(int s) { return B(s, s); }
int cpp_test_entry() { B b = mk(8); return b.p; }
'''),
    ('uses-of-temporaries', 22033, r'''
struct B { char *p; char *end; B() { p = end = nullptr; } B(char *a, char *b) { p = a; end = b; }
  B operator+(long n) { return B(p + n, end); } B &operator++() { ++p; return *this; } char operator*() const { return p < end ? *p : '?'; } char operator[](int i) const { return p[i]; }
  char &at(int i) { return p[i]; } B *self() { return this; } B &me() { return *this; } long operator-(B o) { return p - o.p; } const char *data() const { return p; } };
B mk(char *s, int n) { return B(s, s + n); }
static int depth(char *s, int n) { if (n == 0) return *(mk(s, 5) + 1); int r = *((mk(s, 5) + n) + 1); return r + depth(s, n - 1) * 2 + *(mk(s, 5) + n); }
int cpp_test_entry() { char s[] = "abcdefgh"; B b = mk(s, 8); int r = 0;
  r += *(b + 1 + 2 + 3); (b + 2).at(1) = 'Z'; r = r * 3 + s[3]; (mk(s, 8) + 4).me().at(0) = 'Y'; r = r * 3 + s[4]; r = r * 3 + (b + 1).self()->p[1];
  for (int i = 0; i < 4; i++) { B c = b + i + 1; r = r * 5 % 100003 + *c + *++(c + 1).me() + (c + i)[1]; }
  while ((b + 1 + 1) - b > r % 3 + 3) r++;
  if ((b + 3).data()[0] == 'Z') r += 7;
  r += (b + 1 + 1).p - b.p; r += depth(s, 4); const B &k = b; r += *k; return r; }
'''),
    ('conditional-and-discarded-values', 31774, r'''
struct P { int a; long b; P(int x, long y) { a = x; b = y; } P() { a = 1; b = 2; } int sum() const { return a * 10 + (int)b; } };
struct Q { int a, b, c, d, e; };
static int n; P make(int k) { n++; return P(k, k + 1); } Q q(int k) { Q r = {k, 2, 3, 4, k * 5}; n += 2; return r; }
int cpp_test_entry() { P p(7, 8); Q z = {1, 2, 3, 4, 5}; int r = 0;
 for (int i = 0; i < 4; i++) { P t = i & 1 ? make(i) : p; P u = i & 2 ? p : make(i * 3); r = r * 3 + t.sum() + u.sum(); r += (i == 2 ? make(5) : P()).sum(); Q w = i > 1 ? z : q(i); r += w.a * w.e; r += (i ? q(9) : z).e; }
 int k = 0; for (P s(0, 0); k < 5; k++, make(k)) r += k; for (int i = 0; i < 2; make(1), i++) r++;
 return (r * 7 + n) % 65521; }
'''),
    ('operator-functions-by-name', 1255, r'''
struct I { int v; I(int a) { v = a; }
  I &operator++() { v += 3; return *this; } I operator++(int) { I o = *this; operator++(); return o; }
  I &operator+=(int k) { v += k; return *this; } int operator()(int k) { return v * k; }
  int go() { operator+=(4); return operator()(2) + this->operator()(3); } bool operator==(I o) { return v == o.v; } };
namespace n { struct Q { int q; }; int operator+(Q a, Q b) { return a.q * 10 + b.q; } int operator-(Q a) { return -a.q; } }
I operator-(I a, I b) { return I(a.v - b.v); }
int cpp_test_entry() { I i(5); I j = i++; ++i; int r = i.v * 100 + j.v; r += i.go(); n::Q a = {3}, b = {4}; r += operator+(a, b) * 2 + operator-(a); r += operator-(i, j).v; return r; }
'''),
)
ADMITTED = (
    'struct A { int x, y; }; int f() { A a; a = {1, 2}; return a.x; }',
    'struct A { int x; A &operator++() { x++; return *this; } void g() { operator++(); } }; int f() { A a = {1}; a.g(); return a.x; }',
    'struct A { int x; }; int operator+(A a, int b) { return a.x + b; } int f() { A a = {1}; return operator+(a, 2); }',
    'template <typename T> struct P { T v; explicit P(T a) { v = a; } }; int f() { P<int> p(1); P q = p; return q.v; }',
    'struct A { int x; }; A g() { A a = {3}; return a; } int f(int c) { A a = {1}; A b = c ? g() : a; return b.x; }',
    'struct A { int x; }; A g() { A a = {3}; return a; } int f(int c) { A a = {1}; (c ? a : a).x = 2; return a.x; }',
    'struct A { int x; }; A g() { A a = {3}; return a; } int f() { int r = 0; for (int i = 0; i < 3; i++, g()) r++; return r; }',
    'enum class E { A, B }; template <E e> int t(int x) { return x + (int)e; } template <> int t<E::A>(int x) { return x * 2; } int f() { return t<E::A>(4) + t<E::B>(4); }',
    'struct A { int x; A() { x = 4; } int g() { return x; } }; struct B { A a; int k; }; int f() { B b; b.k = 1; return b.a.g() + b.k; }',
    'struct A { int x; A(int v) { x = v; } A next() { return A(x + 1); } int *p() { return &x; } }; int f() { return *A(3).next().p(); }',
    'struct A { int x; A(int v) { x = v; } const A &self() const { return *this; } }; int f() { return A(3).self().x; }',
)
INVALID = (
    ('struct A { int x, y; }; int f() { A a; a = {1, 2, 3}; return a.x; }', 'cpp.too-many-initializers'),
    ('struct A { int x, y; }; int f() { const A a = {1, 2}; a = {3, 4}; return a.x; }', 'cpp.const-assignment'),
    ('struct A { int x, y; }; int f() { A a; a = {1.5, 2}; return a.x; }', 'cpp.narrowing-conversion'),
    ('int f() { int a; a = {3.5}; return a; }', 'cpp.unsupported.list-assignment'),
    ('int f() { int a; a = {1, 2}; return a; }', 'cpp.unsupported.list-assignment'),
    ('struct A { int x; void g() { operator++(); } }; int f() { A a = {1}; a.g(); return a.x; }', 'cpp.undeclared'),
    ('struct A { int x; A operator++(int) { A o = *this; x++; return o; } void g() { operator++(); } }; int f() { A a = {1}; a.g(); return a.x; }', 'cpp.no-viable-overload'),
    ('struct A { int x; }; int operator+(A a, int b) { return a.x + b; } int f() { A a = {1}; return operator+(a); }', 'cpp.no-viable-overload'),
    ('struct A { int x; }; int f() { A a = {1}; return operator+(a, 2); }', 'cpp.undeclared'),
    ('int f() { return operator+(1, 2); }', 'cpp.undeclared'),
    ('template <typename T> struct P { T v; explicit P(T a) { v = a; } }; int f() { P q = 3; return 0; }', 'cpp.unsupported.placeholder-types'),
    ('template <typename T> struct P { T v; explicit P(T a) { v = a; } }; template <typename T> struct Q { T v; explicit Q(T a) { v = a; } }; int f() { Q<int> p(1); P q = p; return 0; }', 'cpp.unsupported.placeholder-types'),
    ('template <typename T> struct P { T v; explicit P(T a) { v = a; } }; int f() { P<int> p(1); const P q = p; q.v = 2; return q.v; }', 'cpp.const-assignment'),
    ('template <typename T> struct P { T v; explicit P(T a) { v = a; } }; int f() { P q = q; return 0; }', 'cpp.invalid-placeholder'),
    ('template <typename T> struct P { T v; explicit P(T a) { v = a; } }; int f() { P q; return 0; }', 'cpp.unsupported.class-templates'),
    ('struct A { int x; }; struct B { int x; }; A g() { A a = {3}; return a; } int f(int c) { B a = {1}; A b = c ? g() : a; return b.x; }', 'cpp.unsupported.class-conversions'),
    ('struct A { int x; }; A g() { A a = {3}; return a; } int f(int c) { A a = {1}; (c ? g() : a).x = 2; return a.x; }', 'cpp.not-lvalue'),
    ('struct A { int x; }; A g() { A a = {3}; return a; } int f(int c) { A b = c ? g() : 3; return b.x; }', 'cpp.unsupported.class-conversions'),
    ('struct A { int x; A(int v) { x = v; } }; struct B { A a; int k; }; int f() { B b; b.k = 1; return b.k; }', 'cpp.deleted-default-constructor'),
    ('struct A { private: int x; A() { x = 4; } }; struct B { A a; int k; }; int f() { B b; b.k = 1; return b.k; }', 'cpp.deleted-default-constructor'),
    ('struct A { int x; A(int v) { x = v; } A &self() { return *this; } }; int f() { A &r = A(3); return r.x; }', 'cpp.invalid-reference-binding'),
)
GAPS = (
    ('struct A { int x; A(int v) { x = v; } }; int f() { A a(1); a = {2}; return a.x; }', 'cpp.unsupported.list-assignment'),
    ('int f() { int a; a = {3}; return a; }', 'cpp.unsupported.list-assignment'),
    ('struct A { int x; }; A g() { A a = {3}; return a; } int f(int c) { const A a = {1}; A b = c ? g() : a; return b.x; }', 'cpp.unsupported.class-conversions'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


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
