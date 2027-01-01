"""Assignment of class objects from other classes and braced lists.

N4659 [expr.ass], [over.ass], [class.copy].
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
    ('pointer-reference-assignment', 42, r'''
#include <algorithm>
#include <iterator>
#include <vector>
struct Sink {
    int n;
    Sink &operator=(int *&&p) { n = *p; p = nullptr; return *this; }
};
int cpp_test_entry() {
    int a = 21, b = 13;
    int *items[] = {&a, &b};
    std::vector<int *> out;
    std::move(items, items + 2, std::back_inserter(out));
    Sink s{0};
    s = std::move(items[0]);
    if (items[0] != nullptr || out[1] != &b) return 1;
    return *out[0] + s.n;
}
'''),
    ('order-of-operands', 140458483, r'''
#include <algorithm>
#include <iterator>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <vector>
int trail = 0;
int step(int n) {
  trail = trail * 7 + n;
  return n;
}
struct P {
  int a;
  P(int a, int b) : a(a * 10 + b) { step(1); }
  P(P &&o) : a(o.a) { step(2); }
  ~P() { step(3); }
  P &operator=(P &&o) {
    a = o.a + 1;
    step(4);
    return *this;
  }
};
P box(1, 2);
P &at(int k) {
  step(5);
  box.a += k;
  return box;
}
struct A {
  int a, b;
  ~A() { step(6); }
};
struct B {
  int k;
  B &operator=(const A &o) {
    k = o.a * 3 + o.b;
    step(1);
    return *this;
  }
  B &operator=(int n) {
    k = n;
    step(2);
    return *this;
  }
};
B held;
B &hold(int k) {
  step(k);
  return held;
}
struct W {
  std::unique_ptr<int> w;
  std::optional<std::string> r, i;
};
int cpp_test_entry() {
  trail = 0;
  at(3) = {step(4), step(6)};
  int r = box.a;
  hold(3) = {step(2), step(4)};
  r = r * 3 + held.k;
  hold(5) = A{step(3), 1};
  r = r * 3 + held.k;
  A local{4, 5};
  hold(1) = local;
  r = r * 3 + held.k;
  std::map<int *, W> m;
  std::unique_ptr<int> p(new int(5));
  int *q = p.get();
  std::optional<std::string> name("abcd");
  m[q] = {std::move(p), name, std::nullopt};
  r = r * 3 + *m[q].w + (int)m[q].r->size() + m[q].i.has_value();
  std::map<int, std::vector<int>> v;
  v[v.size()] = {step(1), 2, 3};
  r = r * 3 + (int)v.begin()->first + (int)v.begin()->second.size();
  std::vector<std::string> words = {"one", "two"}, out;
  std::copy(words.begin(), words.end(), std::back_inserter(out));
  std::move(words.begin(), words.end(), std::back_inserter(out));
  for (auto &w : out) r += (int)w.size() * w[0];
  return (r % 100000) * 10000 + trail % 9973;
}
'''),
)
VALID = (
    '#include <string>\n'
    '#include <vector>\n'
    '#include <iterator>\n'
    '#include <algorithm>\n'
    'int g(std::vector<std::string> &v, const std::vector<std::string> &w) { std::copy(w.begin(), w.end(), '
    'std::back_inserter(v)); return 1; }',
    '#include <string>\n'
    '#include <vector>\n'
    '#include <iterator>\n'
    '#include <algorithm>\n'
    'int g(std::vector<std::string> &v, std::string *a, std::string *b) { std::copy(a, b, '
    'std::back_inserter(v)); return 1; }',
    '#include <string>\n'
    '#include <vector>\n'
    '#include <iterator>\n'
    'int g(std::vector<std::string> &v, std::string &a) { auto i = std::back_inserter(v); *i = a; return 1; }',
    '#include <string>\n'
    '#include <vector>\n'
    '#include <iterator>\n'
    'int g(std::vector<std::string> &v, const std::string &a) { auto i = std::back_inserter(v); *i = a; *i '
    '= std::string("x"); return 1; }',
    '#include <string>\n'
    '#include <vector>\n'
    '#include <iterator>\n'
    'template <class A, class B> void f(A a, B b) { *b = *a; } int g(std::vector<std::string> &v, '
    'std::string *a) { f(a, std::back_inserter(v)); return 1; }',
    'struct V { V &operator=(const V &); ~V(); int k; }; struct I { I &operator=(const V &); I '
    '&operator=(V &&); I &operator*(); V *p; }; int g(I i, V &v) { *i = v; return 1; }',
    'struct V { V &operator=(const V &); ~V(); int k; }; struct I { explicit I(V &); I &operator=(const V '
    '&); I &operator=(V &&); I &operator*(); V *p; }; template <class A, class B> void f(A a, B b) { *b = '
    '*a; } int g(I i, V &v) { f(&v, i); return 1; }',
    'struct P { P(int, int); ~P(); P(P &&); P &operator=(P &&); P &operator=(const P &); int a; }; P '
    '&at(int); int g(int k) { at(k) = {k, 2}; return at(k).a; }',
    'struct A { int a, b; ~A(); }; struct B { B &operator=(const A &); B &operator=(int); int k; }; B '
    '&at(int); int g(int k) { at(k) = {k, 2}; at(k) = {k}; at(k) = {}; return at(k).k; }',
    '#include <map>\n'
    '#include <memory>\n'
    '#include <optional>\n'
    '#include <string>\n'
    'struct W { std::unique_ptr<int> w; std::optional<std::string> r, i; }; int g(std::map<int *, W> &m, '
    'std::unique_ptr<int> p, const std::optional<std::string> &r) { int *q = p.get(); m[q] = '
    '{std::move(p), r, r}; m[q] = {}; return 1; }',
    '#include <map>\n'
    '#include <string>\n'
    '#include <vector>\n'
    '#include <utility>\n'
    'int g(std::map<int, std::vector<int>> &m, std::map<int, std::pair<int, std::string>> &n, '
    'std::map<int, std::string> &s, int k) { m[k] = {k, 2, 3}; n[k] = {1, "x"}; s[k] = {"abc"}; s[k] = '
    "{'a', 'b'}; return m[k][1]; }",
    '#include <optional>\n'
    '#include <memory>\n'
    '#include <map>\n'
    'int g(std::map<int, std::optional<int>> &m, std::map<int, std::unique_ptr<int>> &u, int k) { m[k] = '
    '{}; m[k] = {3}; u[k] = {}; return 1; }',
)
INVALID = (
    ('struct E { explicit E(int); ~E(); int k; }; E &at(int); int g(int k) { at(k) = {k}; return 1; }',
     'cpp.explicit-copy-list'),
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
