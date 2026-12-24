"""Declarations in the conditions of `if`, `switch`, `while` and `for`, and init-statements.

N4659 [stmt.select], [stmt.iter]. A condition can declare one object, whose
value it tests. The object lives until the statement ends, in a loop until each
iteration ends. GAPS are explicit.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY as LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('conditions', 77972205, RECORDER + r'''
struct T { int v; T(int v) : v(v) { printf("+%d ", v); } T(const T &o) : v(o.v) { printf("c%d ", v); } ~T() { printf("-%d ", v); } explicit operator bool() const { return v != 0; } };
int next = 3; int *find(int *p, int n, int v) { for (int i = 0; i < n; i++) if (p[i] == v) return p + i; return nullptr; }
template <class U> int pick(U *p, U v) { if (U *q = p; *q == v) return 1; if (int n = 2; v == n) return n; return 0; }
int early(int k) { if (T t = k; t.v > 2) return t.v; else if (T u(k + 5); u.v == 6) return u.v; return -1; }
int loop(int k) { int s = 0; while (T t = k) { k--; if (t.v == 2) continue; if (t.v == 1) break; s += t.v; } return s; }
enum E { A, B };
static void program() {
  int a[4] = {1, 2, 3, 4};
  if (int *p = find(a, 4, 3)) printf("%d ", *p); else printf("none "); if (int *p = find(a, 4, 9)) printf("%d ", *p); else printf("none %d ", p == nullptr);
  if (auto *p = find(a, 4, 2)) printf("%d ", *p); if (const auto n = a[1]) printf("%d ", n); if (int n{4}) printf("%d ", n); if (int &r = a[2]; r > 2) r = 30; printf("%d\n", a[2]);
  if (T t = 5) printf("in%d ", t.v); else printf("out "); if (T t = 0) printf("in "); else printf("out%d ", t.v); printf("\n");
  printf("%d ", early(3)); printf("%d ", early(1)); printf("%d\n", early(2)); printf("%d\n", loop(5)); printf("%d\n", loop(0));
  while (int n = next) { printf("w%d ", n); next--; if (n == 2) continue; } printf("\n");
  for (int i = 0; int n = i < 3 ? 5 - i : 0; i++) { if (i == 1) continue; printf("f%d:%d ", i, n); } printf("\n");
  for (T o(9); T t = o.v - 7; o.v--) { printf("b%d ", t.v); } printf("\n");
  switch (int n = a[0]; n) { case 1: printf("one%d ", n); break; default: printf("other "); } switch (int n = 4) { case 4: printf("four%d ", n); }
  switch (T t(8); t.v) { case 8: printf("eight "); } switch (E e = B; e) { case A: printf("A "); break; case B: printf("B "); } printf("\n");
  if (a[0]++; a[0] == 2) printf("post "); if (; true) printf("empty "); if constexpr (int z = 1; sizeof(z) == 4) printf("ce "); int k; if ((k = 3)) printf("%d ", k);
  if (int n = 1, m = 2; n < m) { int q = n + m; printf("%d ", q); } auto l = [&](int v) { if (int w = v * 2; w > 4) return w; return 0; }; printf("%d %d\n", l(3), l(1));
  printf("%d %d\n", pick(a, 2), pick(a + 1, 2)); if (int x = 1) { if (int x = 2) printf("%d ", x); printf("%d\n", x); }
}
int cpp_test_entry() { program(); return recorded(); }
'''),
)
# Rejected by both compilers.
INVALID = (
    ('int f(){if(int x=1,y=2)return x+y;return 0;}', 'cpp.invalid-condition'),
    ('struct S{};int f(){if(S s=S())return 1;return 0;}', 'cpp.invalid-conversion'),
    ('int f(){switch(double d=1){default:return 1;}}', 'cpp.switch-condition-type'),
    ('int f(){if(int x=1){}return x;}', 'cpp.undeclared'),
    ('int f(){while(int x=0){int x;}return 0;}', 'cpp.redeclaration'),
    ('int f(){if(int x=1){}else{int x;}return 0;}', 'cpp.redeclaration'),
    ('int f(){if(int a[2]={1,2})return 1;return 0;}', 'cpp.invalid-condition'),
)
# Valid programs that are not implemented.
GAPS = (
    ('int f(){if(constexpr int x=1)return x;return 0;}', 'cpp.unsupported.condition-declaration'),
    ('int f(){for(int i=0;int n=i<3;i+=n);return 0;}', 'cpp.unsupported.condition-declaration'),
    ('int f(){if constexpr(const int x=1)return 1;return 0;}', 'cpp.unsupported.condition-declaration'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++17') == expected


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


@pytest.mark.parametrize('source', [row[0] for row in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++17')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
