"""`__builtin_constant_p`, and GNU attributes of lambda-expressions.

GCC manual, "Other Built-in Functions Provided by GCC".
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
    ('run-time-and-constant-evaluation', 166910107, r'''
constexpr int pick(int v) { return __builtin_constant_p(v) ? v * 2 : -1; }
constexpr int touched(int v) {
  int k = v;
  return __builtin_constant_p(k++) * 10 + k;
}
static int calls;
int side() {
  ++calls;
  return 4;
}
struct Site {
  int seen = 0;
  bool on(int level) {
    if (__builtin_constant_p(level)) {
      if (level == 0) return true;
    }
    seen += 1;
    return level > 2;
  }
};
template <class T>
int gen(T v) {
  return __builtin_constant_p(v) + __builtin_constant_p(sizeof(T)) * 10;
}
template <int N>
int fixed() {
  return __builtin_constant_p(N) ? N : 0;
}
int cpp_test_entry() {
  static_assert(__builtin_constant_p(3 + 4), "");
  static_assert(pick(21) == 42, "");
  static_assert(touched(5) == 5, "");
  const int k = 7;
  int r = 5;
  int a = __builtin_constant_p(k) + __builtin_constant_p("abc") * 2 + __builtin_constant_p(1.5) * 4;
  int b = __builtin_constant_p(side()) + calls * 10;
  Site s;
  bool t = s.on(3);
  auto fn = [&]() __attribute__((always_inline)) { return r + 1; };
  auto gn = [&](int x) __attribute__((noinline)) mutable -> int {
    r += x;
    return r;
  };
  auto hn = [](int x) __attribute__((always_inline)) noexcept { return x; };
  return a + b * 10 + t * 100 + gen(3) * 1000 + fixed<9>() * 100000 + fn() * 1000000 + gn(1) * 10000000 +
         hn(1) * 100000000;
}
'''),
    ('kinds-of-operands', 1011, r'''
int global = 3;
constexpr int kind(const char *s) { return __builtin_constant_p(s); }
constexpr int null_or(const int *p) { return __builtin_constant_p(p); }
constexpr int part(double d) { return __builtin_constant_p(d) + __builtin_constant_p(d > 1); }
int cpp_test_entry() {
  static_assert(kind("abc") == 1, "");
  static_assert(null_or(nullptr) == 1, "");
  static_assert(null_or(&global) == 0, "");
  static_assert(part(2.0) == 2, "");
  static_assert(kind(&"abc"[1]) == 0, "");
  return __builtin_constant_p(1.5) + __builtin_constant_p(nullptr) * 10 + __builtin_constant_p(&global) * 100 +
         __builtin_constant_p((int *)0) * 1000 + __builtin_constant_p(global) * 10000;
}
'''),
)
VALID = (
    'int g(int); int f(int x) { return __builtin_constant_p(g(x)) + __builtin_constant_p(&x); }',
)
INVALID = (
    ('int f(int x) { return __builtin_constant_p(); }',
     'cpp.no-matching-function'),
    ('int f(int x) { return __builtin_constant_p(x, 1); }',
     'cpp.no-matching-function'),
)
GAPS = (
    ('int f(int x) { return [x]() __attribute__((bogus_attr)) { return x; }(); }',
     'cpp.unsupported.attributes'),
    ('int f(int x) { return [x]() __attribute__((weak)) { return x; }(); }',
     'cpp.unsupported.attributes'),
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
