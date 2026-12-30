"""`return {...};`, `__func__`, arrays of classes as parameters and floating
conversions in lists.

N4659 [stmt.return]/2, [dcl.init.list]/3,7, [dcl.fct.def.general]/8, [dcl.fct]/5.
Every use of `__func__` in one function names the same array. GAPS are valid C++17 that stays diagnosed; INVALID must be
rejected by both compilers.
"""
import sys

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('lists-names-and-tables', 582432, r'''
static long hash = 7;
static void note(const char *text) { for (; *text; ++text) hash = (hash * 31 + *text) % 1000003; }
static void note(long value) { hash = (hash * 31 + value) % 1000003; }
struct Pair { int a; long b; };
struct Box { float v[2]; Pair p; };
static Pair pair(int x) { return {x, 2}; }
static Pair none() { return {}; }
static Box box(float x) { return {{x, 1}, {3, 4}}; }
static int scalar(short s) { return {s}; }
static double zero() { return {}; }
static const char *text() { return {"text"}; }
static float rounded() { return {0.1}; }
static const Pair *nowhere() { return {}; }
template <class T> static T made(T x) { if (sizeof(const char *) < 8 && __func__[0] == 0) return {}; return {x}; }
template <class T> static Pair both(T x) { if (sizeof(T) == 1) return {}; return {(int)x, (long)sizeof(x)}; }
template <class T> static Pair first(Pair p[], T) { return {p[0].a, p[1].b}; }
template <class T> T plain(T x) { note(__func__); return x; }
template <class T> static int sized(T) { return sizeof(__func__) + sizeof __FUNCTION__; }
namespace N { int inner(int) { note(__FUNCTION__); return 1; } }
extern "C" int c_name(void) { note(__func__); return 1; }
struct S {
    int k;
    S(int x) : k(x) { note(__func__); note((long)sizeof __func__); }
    ~S() { note(__func__); }
    int member() const { note(__func__); note(__FUNCTION__); return k; }
    static int shared() { note(__func__); return 2; }
    S &operator+=(int x) { note(__func__); k += x; return *this; }
    int later();
    Pair list() const { return {k, __func__[0]}; }
};
int S::later() { note(__func__); return k; }
template <class T> struct Q { T v; T get() { note(__func__); return v; } };
static long total(Pair table[], int n) { long s = 0; for (int i = 0; i < n; ++i) s += table[i].a * 10 + table[i].b; return s; }
static float corner(Box grid[2][3]) { return grid[1][2].v[1]; }
int cpp_test_entry() {
    note(__func__);
    note((long)sizeof(__FUNCTION__));
    Pair p = pair(7), z = none();
    Box b = box(1.5f);
    note(p.a + p.b * 3 + z.a + z.b);
    note((long)(b.v[0] * 2 + b.v[1] * 3) + b.p.a * 5 + b.p.b * 7);
    note(scalar(5) + (long)zero() + (nowhere() == nullptr) + (rounded() == 0.1f));
    note(text());
    note(made(4) + both(2.5).a * 3 + both('x').b * 5 + both(2L).b);
    const char *name = __func__;
    const char *same = __func__;
    Pair table[3] = {{1, 2}, {3, 4}, {5, 6}};
    Box grid[2][3] = {};
    grid[1][2].v[1] = 9;
    note(total(table, 3) + (long)corner(grid) + first(table, 1.5f).b);
    {
        S s(3);
        s += 4;
        note(s.member() + S::shared() + s.later() + s.list().b);
    }
    Q<double> q = {2.5};
    note(N::inner(0) + plain(1) + c_name() + sized(1) + (long)(q.get() * 2) + name[2] + (name == same));
    return (int)hash;
}
'''),
    ('names-as-template-arguments', 817, r'''
template <class T> int pointer(T) { return sizeof(T); }
template <class T> int array(const T &) { return sizeof(T); }
template <class T> const char *kept(T const name) { return name; }
int cpp_test_entry() {
    const char *name = kept(__func__);
    return pointer(__func__) * 100 + array(__func__) + (name == __func__) + (name[4] == 't');
}
'''),
    ('pretty-names-in-constants', 42, r'''
#include <string_view>
#include <cstdint>
#include <vector>
#include <string>
namespace c { struct Tensor{}; template<class T> struct Ptr{};
template <typename T> inline constexpr std::string_view type_name() {
  constexpr std::string_view fun_sig = __PRETTY_FUNCTION__; constexpr std::string_view prefix = "T = ";
    constexpr std::string_view suffix = "]";
  constexpr auto prefix_pos = fun_sig.find(prefix); constexpr auto start = prefix_pos + prefix.size();
    constexpr auto end = fun_sig.size() - suffix.size();
  static_assert(prefix_pos != std::string_view::npos); static_assert(fun_sig.substr(end) == suffix);
  return std::string_view(fun_sig.data() + start, end - start); }
constexpr uint64_t hash(const char *s, std::size_t n) { uint64_t h = 1469598103934665603ull;
  for (std::size_t i = 0; i < n; ++i) h = (h ^ (unsigned char)s[i]) * 1099511628211ull; return h; }
template<class T> constexpr uint64_t type_index() { return hash(__PRETTY_FUNCTION__, sizeof(__PRETTY_FUNCTION__)); }
template<uint64_t N> struct K { static constexpr uint64_t v = N; }; }
static_assert(c::type_name<int>() == "int"); static_assert(c::type_index<int>() != c::type_index<long>());
int cpp_test_entry() {
  if (c::type_name<c::Ptr<c::Tensor>>() != "c::Ptr<c::Tensor>") return 1;
  if (c::type_name<std::vector<std::string>>() != "std::vector<std::string>") return 2;
  constexpr auto n = c::type_name<const c::Tensor *>(); static_assert(n == "const c::Tensor *");
  if (c::K<c::type_index<unsigned>()>::v != c::type_index<unsigned>()) return 3;
  return 42; }
'''),
    ('func-in-constants', 42, r'''
constexpr int len(const char *p) { int n = 0; while (p[n]) ++n; return n; }
constexpr int f() { return len(__func__); } static_assert(f() == 1);
struct S { constexpr const char *name() const { return __FUNCTION__; } };
constexpr char g() { return S().name()[2]; } static_assert(g() == 'm');
int cpp_test_entry() { return f() == 1 && g() == 'm' ? 42 : 0; }
'''),
    ('one-array-per-function', 42, r'''
template<class T> const char *p() { return __PRETTY_FUNCTION__; } inline const char *q() {
  static const char *s = __PRETTY_FUNCTION__; return s == __PRETTY_FUNCTION__ ? s : nullptr; }
int cpp_test_entry() {
  return p<int>() == p<int>() && p<int>() != p<char>() && q() && sizeof(__PRETTY_FUNCTION__) == 21 ? 42 : (int)sizeof(__PRETTY_FUNCTION__); }
'''),
    ('pretty-name-as-an-array', 42, r'''
int cpp_test_entry() { auto &a = __PRETTY_FUNCTION__; const char (&b)[21] = __PRETTY_FUNCTION__;
  static_assert(sizeof(a) == 21); return a[4] == 'c' && &a == &b ? 42 : 0; }
'''),
    ('conversion-function-names', 42, r'''
#include <string_view>
struct P { int x; };
struct S { constexpr operator const char *() const { return __func__; } explicit operator bool() const {
  return std::string_view(__func__) == "operator bool"; }
  operator P *() { return std::string_view(__FUNCTION__) == "operator P *" ? nullptr : new P{1}; } };
template<class T> struct C { operator T() const { return sizeof(__func__); } };
int cpp_test_entry() { constexpr S s; constexpr const char *n = s;
  static_assert(std::string_view(n) == "operator const char *"); S t; P *p = t;
  return (bool)s && !p ? (int)C<unsigned long>() + 19 : 0; }
'''),
)
ADMITTED = (
    'struct E{};\nE f(){return {};}',
    'struct A{};A f(){return {};}',
    'const char*f(){return __func__+1;}',
    'int __func__x;int f(){return __func__x;}',
    'struct A{int a;long b;};A f(int x){return {x,2};}',
    'struct A{int a[2];struct{int c;}d;};A f(int x){return {{x,2},{3}};}',
    'struct A{int a;};A f(const A&x){return {x.a};}',
    'struct A{int a;};const A f(){return {1};}',
    'int f(){return {};}',
    'int*f(){return {nullptr};}',
    'int*f(){return {};}',
    'const char*f(){return {"a"};}',
    'char f(){return {65};}',
    'enum E{A};E f(){return {A};}',
    'enum class E{A};E f(){return {};}',
    'int f(){return {1,};}',
    'struct C{float r,i;};int f(C a[],C*b){return a[1].r+b->i;}int g(){C x[2]={{1,2},{3,4}};return f(x,x);}',
    'struct C{float r,i;};int f(C a[2]);int f(C*a){return a->r;}',
    'struct C{float r,i;};int f(C a[2][3]){return a[1][2].r;}int g(){C x[2][3]={};return f(x);}',
    'struct C;int f(C a[]);',
    'struct C;int f(C a[2]){return 0;}',
    'struct C{~C();int a;};int f(C a[]){return a[1].a;}',
    'struct C{C(int);int a;};int f(const C a[]){return a[1].a;}',
    'struct C{int a;};extern "C" int f(C a[],int n);int g(C*c){return f(c,1);}',
    'struct C{int a;};int(*p)(C a[]);int f(C*);void g(){p=f;}',
    'struct C{int a;};struct S{int f(C a[]){return a[0].a;}S(C a[]){}};int g(C*c){S s(c);return s.f(c);}',
    'void f(){static_assert(sizeof(__func__)==2,"");}',
    'void f(){static_assert(sizeof(__FUNCTION__)==2,"");}',
    'void f(){auto p=__func__;}',
    'void f(){const char*p=&__func__[0];const char(*q)[2]=&__func__;}',
    'struct S{~S(){const char*p=__func__;}};',
    'template<class T>struct S{S(){const char*p=__func__;}void f(){const char*p=__func__;}};void g(){S<int> s;s.f();}',
    'const char*f(){return true?__func__:"a";}',
    'struct C;int f(C a[]);struct C{int x;};int f(C*a){return a[1].x;}',
    'struct C;int f(C a[2]){return a==0;}',
    'constexpr double d=0.1;struct S{float x;};S s={d};',
    'struct S{double x;};S f(float d){S s={d};return s;}',
    'struct S{float x;};S s={(double)3};S t={-0.0};S u={1e-50};',
    'struct S{float x;};S s={3.4028235e38};S t={3.40282356e38};',
    'struct S{float x;};S f(double d){S s={(float)d};S t={1.5*2};return s;}',
    'struct C{float r,i;};constexpr double k=2;const C c={k,k*2};',
    'inline const char*f(){return __func__;}',
    'inline const char*f(){return __func__;}const char*g(){return f();}',
    'void f(){const char*p=__func__;p=__func__+1;bool b=__func__==p;b=!__func__;}',
    'void f(const char*);void g(){f(__func__);}',
    'void f(){const char*p=__func__;const char(&r)[2]=__func__;}',
    'template<int N>int f(const char(&)[N]){return N;}int g(){return f(__func__);}',
    'template<class T>int f(T){return sizeof(T);}int g(){return f(__func__);}',
)
INVALID = (
    ('struct A{int a;};\nA f(){return {1,2};}', 'cpp.too-many-initializers'),
    ('struct A{int a;};\nA f(){return {1.5};}', 'cpp.narrowing-conversion'),
    ('int f(){return {1.5};}', 'cpp.narrowing-conversion'),
    ('int f(){return {1,2};}', 'cpp.too-many-initializers'),
    ('int f(long x){return {x};}', 'cpp.narrowing-conversion'),
    ('void f(){return {};}', 'cpp.return-value-in-void'),
    ('struct A{explicit A(int);int a;};\nA f(){return {1};}', 'cpp.explicit-copy-list'),
    ('struct A{int a;};\nstruct B{int b;};\nA f(B b){return {b};}', 'cpp.unsupported.class-initialization'),
    ('void f(){char a[8]=__func__;}', 'cpp.invalid-array-initializer'),
    ('void f(){struct{char a[8];}x={__func__};}', 'cpp.invalid-conversion'),
    ('struct A{int a,b;};A f(int x){return {x,2,3};}', 'cpp.too-many-initializers'),
    ('struct A{int a;};A f(long x){return {x};}', 'cpp.narrowing-conversion'),
    ('int f(){return {{1}};}', 'cpp.invalid-scalar-initializer'),
    ('int f(){return {{}};}', 'cpp.invalid-scalar-initializer'),
    ('char f(){return {300};}', 'cpp.narrowing-conversion'),
    ('float f(double x){return {x};}', 'cpp.narrowing-conversion'),
    ('bool f(int*p){return {p};}', 'cpp.narrowing-conversion'),
    ('void f(){return {};}', 'cpp.return-value-in-void'),
    ('struct A{int a;};struct B{operator A();};A f(B b){return {b};}', 'cpp.unsupported.class-initialization'),
    ('auto f(){return {1};}', 'cpp.invalid-placeholder'),
    ('struct V{V(int){return {};}};', 'cpp.return-value-in-void'),
    ('int f(){return {,};}', 'cpp.unsupported.syntax'),
    ('struct C{int a;};int f(C a[0]);', 'cpp.invalid-array-bound'),
    ('struct C{int a;};int f(C a[-1]);', 'cpp.invalid-array-bound'),
    ("void f(){__func__[0]='a';}", 'cpp.const-assignment'),
    ('void f(){const char a[]=__func__;}', 'cpp.unsupported.array-bound-deduction'),
    ('void f(){const char*p=__func__ "x";}', 'cpp.unsupported.syntax'),
    ('namespace n{void f(){const char*p=n::__func__;}}', 'cpp.undeclared'),
    ('void f(){const char*p=::__func__;}', 'cpp.undeclared'),
    ('struct C;int f(C a[2]){return a[1].x;}', 'cpp.incomplete-class'),
    ('struct C;int f(C a[2][3]){return a[1]==a[0];}', 'cpp.incomplete-class'),
    ('struct C;void f(){C a[2];}', 'cpp.incomplete-class'),
    ('struct S{float x;};S s={1e40};', 'cpp.narrowing-conversion'),
    ('struct S{float x;};S f(double d){S s={d};return s;}', 'cpp.narrowing-conversion'),
    ('struct S{double x;};S f(int d){S s={d};return s;}', 'cpp.narrowing-conversion'),
    ('struct S{double x;};S s={3};S t={3.0f};S u={9007199254740993};', 'cpp.narrowing-conversion'),
    ('struct S{float x;};S s={3.4028236e38};', 'cpp.narrowing-conversion'),
    ('struct S{float x;};double d();S f(){S s={d()};return s;}', 'cpp.narrowing-conversion'),
    ('struct S{float x;};S f(){const double d=1.5;S s={d};return s;}', 'cpp.narrowing-conversion'),
    ('float f(double d){float c[2]={d,2};return c[0];}', 'cpp.narrowing-conversion'),
    ('void f(){__func__="a";}', 'cpp.array-not-assignable'),
    ('void f(){char*p=__func__;}', 'cpp.invalid-conversion'),
)
GAPS = (
    ('int&f(int&x){return {x};}', 'cpp.unsupported.returned-lists'),
    ('const char*p=__func__;', 'cpp.unsupported.function-names'),
    ('int&f(int&x){return {x};}', 'cpp.unsupported.returned-lists'),
    ('const int&f(){return {1};}', 'cpp.unsupported.returned-lists'),
    ('struct C{int a;};template<class T>int f(T a[]){return a[0].a;}int g(C*c){return f(c);}', 'cpp.unsupported.array-templates'),
    ('struct S{const char*p=__func__;};', 'cpp.unsupported.function-names'),
    ('void f(const char*p=__func__){}', 'cpp.unsupported.function-names'),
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
    if sys.platform != 'darwin':  # libstdc++ has other names for its own types than libc++
        source = ''.join(line for line in source.splitlines(True) if '"std::vector<std::string>"' not in line)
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
