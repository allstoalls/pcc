"""alignas on objects of a namespace and on static objects.

N4659 [dcl.align].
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
    ('namespace-and-static-objects', 24706, r'''
struct S {
  long v;
  S(int x) : v(x) {}
  ~S() {}
};
struct alignas(32) W {
  char c;
};
alignas(S) unsigned char buf[sizeof(S)];
alignas(64) static char one = 1;
alignas(128) int two = 2, three = 3;
namespace n {
alignas(16) const char text[] = "abc";
alignas(256) S s(5);
alignas(16) constexpr int k = 9;
alignas(64) inline int w = 4;
} // namespace n
alignas(32) extern int late;
alignas(32) int late = 6;
alignas(8) alignas(16) alignas(0) char many;
alignas(double) char d1;
extern int plain;
int plain = 3;
static bool on(const void *p, unsigned long a) { return (reinterpret_cast<unsigned long>(p) & (a - 1)) == 0; }
static char *next(int i) {
  alignas(64) static char held[3] = {1, 2, 3};
  static char skew;
  alignas(128) static S obj(i);
  return on(&obj, 128) && obj.v == 7 ? held + (&skew == nullptr) : nullptr;
}
int cpp_test_entry() {
  int r = on(buf, alignof(S)) + on(&one, 64) * 2 + on(&two, 128) * 4 + on(&three, 128) * 8 + on(n::text, 16) * 16 +
          on(&n::s, 256) * 32 + on(&n::k, 16) * 64 + on(&n::w, 64) * 128 + on(&late, 32) * 256 + on(&many, 16) * 512 +
          on(&d1, 8) * 1024;
  char *h = next(7);
  r += on(h, 64) * 2048 + (h == next(3)) * 4096 + h[1] * 8192;
  return r + one + two + three + n::text[1] + n::s.v + n::k + n::w + late + plain;
}
'''),
    ('large-alignments', 50922045, r'''
#include <new>
struct K {
  const int n;
  int &r;
  virtual int f() { return n + r; }
  K(int a, int &b) : n(a), r(b) {}
};
struct L : K {
  using K::K;
  int f() override { return n * 100 + r; }
};
int f(int);
alignas(K) unsigned char buf[sizeof(K)];
constexpr int c = 5;
static_assert(*std::launder(&c) == 5, "");
int cpp_test_entry() {
  int x = 3, y = 4;
  K *k = new (buf) K(1, x);
  int r = k->f();
  ::new (static_cast<void *>(k)) L(2, y);
  r += std::launder(k)->f() * 10;
  r += std::launder(reinterpret_cast<K *>(buf))->n * 10000;
  int a[3] = {7, 8, 9};
  r += std::launder(a)[2] * 100000;
  const int *q = std::launder(&c);
  return r + *q * 10000000 + noexcept(std::launder(a));
}
'''),
)
VALID = (
    'alignas(16) int *p, q;',
)
INVALID = (
    ('alignas(1) int x;',
     'cpp.invalid-alignment'),
    ('alignas(3) int x;',
     'cpp.invalid-alignment'),
    ('alignas(16) int f();',
     'cpp.invalid-alignment'),
    ('void f() { alignas(1) static int x; }',
     'cpp.invalid-alignment'),
    ('struct S; alignas(S) char b[4];',
     'cpp.incomplete-class'),
    ('int n = 4; alignas(n) char b[4];',
     'cpp.invalid-alignment'),
)
GAPS = (
    ('alignas(16) typedef int T;',
     'cpp.unsupported.syntax'),
    ('alignas(16) struct S { int x; };',
     'cpp.unsupported.syntax'),
    ('alignas(16) int &r = *new int;',
     'cpp.unsupported.alignment'),
    ('alignas(16) enum E { a };',
     'cpp.unsupported.syntax'),
    ('struct S { alignas(8) static int x; };',
     'cpp.unsupported.alignment'),
    ('struct alignas(8192) S { int x; };',
     'cpp.unsupported.extended-alignment'),
    ('struct S { alignas(8192) int x; };',
     'cpp.unsupported.extended-alignment'),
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
