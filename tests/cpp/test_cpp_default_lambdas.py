"""Lambda-expressions in default arguments and the objects they name.

N4659 [expr.prim.lambda.capture], [dcl.fct.default], [class.mem]/6.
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
    ('defaults-with-lambdas', 7975, r'''
struct Any {
  int (*call)(const void *, int);
  long store[2];
  const void *data() const { return store; }
  template <class F>
  Any(F f) {
    new (store) F(f);
    call = [](const void *p, int a) { return (*static_cast<const F *>(p))(a); };
  }
  static void *operator new(unsigned long, void *p) { return p; }
  int operator()(int a) const { return call(store, a); }
};
inline void *operator new(unsigned long, long *p) noexcept { return p; }
int offset = 5;
int apply(int v, Any f = [](int a) { return a + offset; }) { return f(v); }
int count(int v = [] {
  static int n = 0;
  return ++n;
}()) {
  return v;
}
template <class T>
T twice(
    T v, T w = [] {
      static T n = T(10);
      n += 1;
      return n;
    }()) {
  return v * 2 + w;
}
struct S {
  int k = 2;
  int v = [this] { return k + 3; }();
  int w = [&] {
    int s = 0;
    for (int i = 0; i < k; ++i) s += i + v;
    return s;
  }();
  Any f = [](int a) { return a * 7; };
  S() {}
  explicit S(int n) : k(n) {}
  int run(int a, Any g = [](int b) { return b - 1; }) const { return f(a) + g(a); }
};
int sizes(long i) {
  return [] {
    decltype(i) j = 9;
    return int(sizeof i + sizeof(j) + j);
  }();
}
int cpp_test_entry() {
  int r = apply(3) + apply(4, [](int a) { return a * a; });
  offset = 6;
  r = r * 3 + apply(1);
  r = r * 3 + count() * 10 + count();
  r = r * 3 + twice(3) + twice(3) * 2 + int(twice(4L));
  S s, t(4);
  r = r * 3 + s.v + s.w + t.v + t.w + s.run(2) + t.run(3, [](int) { return 100; });
  return r * 3 + sizes(1);
}
'''),
)
VALID = (
    'struct M { int n; }; struct S { M v; int f() const { return [this]() { const M &m = v; return m.n; '
    '}(); } };',
    'struct M { int n; }; struct S { M v[3]; int f() const { return [this]() { const M &m = v[1]; return '
    'm.n; }(); } };',
    'struct M { int n; }; struct S { M v[3]; int f() const { return [this]() { auto &m = v; return m[0].n; '
    '}(); } };',
    'struct M { int n; }; struct S { M v[3]; int f() const { return [this]() { const auto *m = v; return '
    'm[0].n; }(); } };',
    'struct M { int n; }; struct S { M v[3]; int f() const { return [this]() { int s = 0; for (const auto '
    '&m : v) s += m.n; return s; }(); } };',
    'struct S { int v[3]; int f() const { return [this]() { int s = 0; for (const auto &m : v) s += m; '
    'return s; }(); } };',
    'struct S { int v[3]; int f() const { int s = 0; for (int m : v) s += m; return s; } };',
    'struct S { int v[3]; int f() const { return [this]() { int s = 0; for (int m : v) s += m; return s; '
    '}(); } };',
    'int f(const int &i) { return [] { decltype((i)) j = 3; return j; }(); }',
    'int f(int *p) { return [] { return sizeof p[0] + sizeof(*p); }(); }',
    'struct S { int a; int m() const; }; int f(S &s) { return [] { decltype(s.m()) j = 4; return j + '
    'sizeof s.a; }(); }',
    'struct S { int k; int f() const { return [] { static_assert(sizeof(this->k) == 4, ""); return 1; }(); } };',
    'template <class T> bool same(T, T); int f(long i) { auto g = [](decltype(i) j) { return j; }; long '
    '(*p)(long) = g; return p(3); }',
    'int f(int i) { auto g = [](auto x) { return sizeof(x + i); }; return g(3L); }',
    'template <class T> int f(T i) { auto g = [] { return sizeof(i); }; return g(); } int h() { return '
    "f('c') + f(3); }",
    'struct S { int k; int f() const { return [] { return [] { static_assert(sizeof(this->k) == 4, ""); '
    'return 1; }(); }(); } };',
    'template <class A, class B> struct same { static constexpr bool value = false; }; template <class A> '
    'struct same<A, A> { static constexpr bool value = true; }; struct S { int k; int f() const { return '
    '[] { static_assert(same<decltype((k)), const int &>::value, ""); static_assert(same<decltype(this), '
    'const S *>::value, ""); return 1; }(); } };',
    'constexpr int k = [] { return 4; }(); static_assert(k == 4, "");',
)
INVALID = (
    ('struct S { int v; int f() const { return [this]() { v = 3; return v; }(); } };',
     'cpp.const-assignment'),
    ('struct S { int v; int f() const { auto g = [this]() { return &v; }; int *p = g(); return *p; } };',
     'cpp.invalid-conversion'),
    ('int f(int i) { return [] { auto j = i; return j; }(); }',
     'cpp.lambda-uncaptured'),
    ('struct S { int k; int f() const { return [] { auto p = this; return p->k; }(); } };',
     'cpp.lambda-uncaptured'),
    ('struct S { int k; int f() const { return [] { auto &p = k; return p; }(); } };',
     'cpp.lambda-uncaptured'),
    ('int x = sizeof([] { return 1; }());',
     'cpp.lambda-unevaluated'),
    ('decltype([] { return 1; }()) x = 3;',
     'cpp.lambda-unevaluated'),
    ('int f() { return sizeof([] { return 1; }()); }',
     'cpp.lambda-unevaluated'),
    ('int f() { decltype([] { return 1; }()) x = 3; return x; }',
     'cpp.lambda-unevaluated'),
    ('typedef decltype([] { return 1; }()) T;',
     'cpp.lambda-unevaluated'),
    ('int f() { return noexcept([] { return 1; }()); }',
     'cpp.lambda-unevaluated'),
    ('template <class T> int g() { return sizeof([] { return T(); }()); } int h() { return g<int>(); }',
     'cpp.lambda-unevaluated'),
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
