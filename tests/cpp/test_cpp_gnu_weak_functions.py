"""Functions and objects with the GNU attribute `weak`.

GCC manual, "Common Function Attributes".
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
    ('declarations-and-definitions', 1266375, r'''
struct R {
  int a, b, c, d, e, f;
  ~R();
  int sum() const { return a + f; }
};
R::~R() {}
struct S {
  int v;
};
extern "C" __attribute__((weak)) int hook(const S &);
extern "C" int hook(const S &s) { return s.v + 1; }
__attribute__((weak)) R make(int k) { return R{k, 0, 0, 0, 0, 7}; }
namespace n {
int late(int) __attribute__((weak));
int __attribute__((__weak__)) mid(int x) { return x * 3; }
int late(int x) { return x + 5; }
} // namespace n
extern "C" __attribute__((weak)) void unused_and_undefined(const S &);
inline __attribute__((weak)) int inl() { return 2; }
int strong(int x) { return x; }
int cpp_test_entry() {
  S s{4};
  return hook(s) + make(30).sum() * 10 + n::late(1) * 1000 + n::mid(2) * 10000 + inl() * 100000 +
         (hook != nullptr) * 1000000 + strong(0);
}
'''),
    ('objects', 5423, r'''
typedef int (*Hook)(int);
struct Pair {
  int a, b;
};
static int twice(int x) { return 2 * x; }
namespace n {
Hook hook __attribute__((weak)) = twice;
int __attribute__((__weak__)) count = 3;
} // namespace n
__attribute__((weak, unused)) const char *text = "abc";
Pair pair __attribute__((weak)) = {4, 5};
extern "C" int table[2] __attribute__((weak)) = {100, 200};
int cpp_test_entry() {
  n::count++;
  int before = table[1] + n::hook(n::count) + text[2] - 'a' + pair.b;
  table[0] = 5000;
  return table[0] + before + pair.a * 50 + 8;
}
'''),
)
# The definition without the attribute wins, whatever the order of the units.
WEAK_UNIT = r'''
int one(int x) { return x; }
int other(int x);
typedef int (*Hook)(int);
Hook hook __attribute__((weak)) = one;
__attribute__((weak)) int kept = 7;
int weak_hook() { return hook(3) + kept; }
'''
STRONG_UNIT = r'''
int other(int x) { return x * 100; }
extern int (*hook)(int);
int (*hook)(int) = other;
__attribute__((weak)) int kept = 7;
int weak_hook();
int cpp_test_entry() { return weak_hook() + hook(4) * 10 + kept; }
'''
VALID = (
    '__attribute__((weak)) int f(); int f() { return 1; } int g() { return f(); }',
    'extern "C" __attribute__((weak)) void f(int); extern "C" { __attribute__((weak)) void g() {} void h() '
    '__attribute__((weak, cold)); } void (*p)() = g;',
    '__attribute__((weak)) int v = 3, w = 4; int *p = &v; static int s; int *q __attribute__((weak)) = &s;',
)
INVALID = (
    ('static __attribute__((weak)) int f() { return 1; }',
     'cpp.invalid-attribute'),
    ('namespace { __attribute__((weak)) int f() { return 1; } } int g() { return f(); }',
     'cpp.invalid-attribute'),
    ('__attribute__((weak)) int f() { return 1; } __attribute__((weak)) int f() { return 2; }',
     'cpp.redefinition'),
    ('__attribute__((weak)) int v = 1; int v = 2;',
     'cpp.redefinition'),
)
GAPS = (
    ('extern const int v; __attribute__((weak)) const int v = 3;',
     'cpp.unsupported.attributes'),
    ('int v __attribute__((weak)) = 3, w = 4;',
     'cpp.unsupported.attributes'),
    ('int (*p)(int) __attribute__((weak)) = nullptr;',
     'cpp.unsupported.attributes'),
    ('extern __attribute__((weak)) int v; int *p = &v;',
     'cpp.unsupported.attributes'),
    ('int f(); __attribute__((weak)) int v = f();',
     'cpp.unsupported.attributes'),
    ('__attribute__((weak)) thread_local int v = 3;',
     'cpp.unsupported.attributes'),
    ('int f(); int f() { return 1; } __attribute__((weak)) int f();',
     'cpp.unsupported.attributes'),
    ('__attribute__((weak)) struct S { int a; }; int f() { return S{1}.a; }',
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


TWO_UNITS = (('weak.cpp', WEAK_UNIT), ('strong.cpp', STRONG_UNIT))


@pytest.mark.parametrize('order', (1, -1), ids=('weak-first', 'strong-first'))
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_an_ordinary_definition_replaces_a_weak_one(order, tmp_path, monkeypatch):
    assert run_owned_cpp(TWO_UNITS[::order], tmp_path, monkeypatch) == 4314


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_replaces_the_weak_definition(tmp_path):
    assert run_reference_cpp(TWO_UNITS, tmp_path) == 4314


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
