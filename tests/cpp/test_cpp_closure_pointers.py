"""The conversion of a closure to a pointer to function, N4659 [expr.prim.lambda.closure]/6.

Only a closure without captures has it. The function calls the body with no object.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('first-look', 1880241204, r'''
''' + RECORDER + r'''
struct Command { const char *name; int (*run)(int, int); };
static const Command commands[] = {
  {"add", [](int a, int b) { return a + b; }},
  {"power", [](int a, int b) { int r = 1; while (b-- > 0) r *= a; return r; }},
};
template <class R> R twice(R (*call)(R), R value) { return call(call(value)); }
void sort(int *first, int count, bool (*before)(int, int)) {
  for (int i = 1; i < count; i++)
    for (int k = i; k > 0 && before(first[k], first[k - 1]); k--) {
      int moved = first[k];
      first[k] = first[k - 1];
      first[k - 1] = moved;
    }
}
int cpp_test_entry() {
  for (const Command &command : commands) printf("%s %d\n", command.name, command.run(3, 4));
  int numbers[] = {5, 2, 9, 1};
  sort(numbers, 4, [](int a, int b) { return a > b; });
  for (int number : numbers) printf("%d ", number);
  printf("%d\n", twice(+[](int v) { return v * 5 + 1; }, 2));
  void (*report)(const char *) = [](const char *text) { printf("<%s>\n", text); };
  report("done");
  return recorded();
}
'''),
    ('implicit', 521412, r'''
using F = int (*)(int); int apply(F f, int v) { return f(v); } struct H { F f; int k; H(F f) : f(f), k(2) {} };
  int over(F f) { return f(1); } int over(void *) { return 99; } int cpp_test_entry() { F f = [](int v) {
  return v + 1; }; int r = apply([](int v) { return v * 7; }, 3); auto l = [](int v) { return v - 1; }; f = l;
  r = r * 10 + f(5); H h = H([](int v) { return v; });
  return r * 100 + h.f(6) * h.k + over([](int) { return 5; }) * 100000; }
'''),
    ('results', 10303074, r'''
struct Big { int a[20]; Big(int v) { a[19] = v; } Big(const Big &o) { a[19] = o.a[19] + 1; } ~Big() {} }; struct P {
  int x, y; }; struct N { int v; N(int v) : v(v) {} N(const N &o) : v(o.v + 10) {} ~N() {} }; int cpp_test_entry() {
  Big (*b)(int) = [](int v) { return Big(v); }; P (*p)(int, int) = [](int, int y) { return P{y, y + 1}; };
  int (*n)(N, const N &) = [](N a, const N &c) { return a.v * 100 + c.v; }; int &(*r)(int &) = [](int &v) -> int & {
  return v; }; void (*w)(int *) = [](int *q) { *q = 8; }; N m(3); int q = 0; w(&q); r(q) += 1;
  return b(4).a[19] + p(5, 6).y * 10 + n(m, m) * 1000 + q * 1000000; }
'''),
    ('noexcept-static', 461, r'''
int cpp_test_entry() { auto l = [](int v) noexcept { static int k = 0; return k += v; }; int (*f)(int) = l;
  int (*g)(int) = l; f(1); g(2); l(3); int (*m)() = []() mutable { return 4; };
  return f(0) * 10 + (f == g) + m() * 100; }
'''),
    ('cast', 3321, r'''
using V = void (*)(); int seen; int cpp_test_entry() { auto a = static_cast<int (*)(int)>([](int v) { return v; });
  auto b = (int (*)(int))[](int v) { return v * 2; }; auto c = +[] { seen = 3; }; c();
  void *raw = reinterpret_cast<void *>(+[](int v) { return v * 3; });
  return a(1) + b(1) * 10 + reinterpret_cast<int (*)(int)>(raw)(1) * 100 + seen * 1000; }
'''),
    ('table', 10182, r'''
struct Op { const char *name; int (*run)(int, int); }; static const Op ops[] = {{"a", [](int a, int b) {
  return a + b; }}, {"m", [](int a, int b) { return a * b; }}}; static int (*global)(int) = [](int v) {
  return v + 100; }; int cpp_test_entry() { int r = global(1); for (const Op &o : ops) r = r * 10 + o.run(3, 4);
  return r; }
'''),
    ('function-and-pointer', 142, r'''
#include <functional>
#include <type_traits>
#include <string>
int cpp_test_entry() { std::function<int(int)> f = [](int v) { return v + 1; };
  int (*p)(const std::string &) = [](const std::string &s) { return (int)s.size(); }; auto l = [] { return 1; };
  int k = 2; auto c = [k] { return k; };
  return f(1) + p("four") * 10 + std::is_convertible<decltype(l), int (*)()>::value * 100 + std::is_convertible<decltype(c), int (*)()>::value * 1000 + std::is_convertible<decltype(l), long (*)()>::value * 10000; }
'''),
    ('truth', 3, r'''
int cpp_test_entry() { auto l = [] { return 1; }; int r = 0; if (l) r = 1; bool b = l; return r + b * 2 + !l * 4; }
'''),
    ('throws', 11, r'''
int cpp_test_entry() { int (*f)(int) = [](int v) { if (v > 2) throw v * 2; return v; }; int r = f(1); try { f(5); }
  catch (int e) { r += e; } return r; }
'''),
    ('member', 1118, r'''
struct S { int (*f)(int) = [](int v) { return v + 4; }; static int run(int (*g)(int)) { return g(3); } int go() {
  return run([](int v) { return v * 2; }) + f(1); } }; template<class T> T twice(T (*f)(T), T v) { return f(f(v)); }
  int cpp_test_entry() { S s; return s.go() * 100 + twice<int>([](int v) { return v * 3; }, 2); }
'''),
)
INVALID = (
    'int k;void f(){int n=0;int(*p)()=[n]{return n;};}',
    'void f(){int n=0;int(*p)()=[&]{return n;};}',
    'void f(){int(*p)(int)=[](long v){return 1;};}',
    'void f(){long(*p)()=[]{return 1;};}',
    'void f(){int(*p)()noexcept=[]{return 1;};}',
    'void f(){auto l=[]{return 1;};void*p=l;}',
    'void f(){auto l=[](int a,int b=2){return a+b;};int(*p)(int)=l;}',
    'template<class R>R g(R(*)());int f(){return g([]{return 1;});}',
    'void f(){auto l=[]{return 1;};auto x=l+0;}',
    'void f(){auto l=[]{return 1;};auto x=-l;}',
    'void f(){int(&r)()=[]{return 1;};}',
    'void f(){int(*&r)()=[]{return 1;};}',
    'void f(){auto l=[]{return 1;};auto q=reinterpret_cast<int(*)()>(l);}',
)
GAPS = (
    ('void f(){int(*p)(int)=[](auto v){return int(v);};}', 'cpp.unsupported.class-values'),
    ('void f(bool b){int(*p)()=b?[]{return 1;}:nullptr;}', 'cpp.invalid-operands'),
    ('void f(){int(*p)()noexcept=[]()noexcept{return 1;};}', 'cpp.unsupported.exceptions'),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
