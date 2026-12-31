"""The `__sync_` functions.

GCC manual, "Legacy __sync Built-in Functions for Atomic Memory Access".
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
    ('operations', 366168, r'''
enum Kind { none, some };
struct Node {
  Node *next;
  int k;
};
template <class T>
long use(T *p, T v) {
  long r = 0;
  r = r * 5 + (long)__sync_fetch_and_add(p, v);
  r = r * 5 + (long)__sync_add_and_fetch(p, v);
  r = r * 5 + (long)__sync_fetch_and_sub(p, 1);
  r = r * 5 + (long)__sync_sub_and_fetch(p, 2);
  r = r * 5 + (long)__sync_fetch_and_or(p, 9);
  r = r * 5 + (long)__sync_or_and_fetch(p, 4);
  r = r * 5 + (long)__sync_fetch_and_and(p, 13);
  r = r * 5 + (long)__sync_and_and_fetch(p, 7);
  r = r * 5 + (long)__sync_fetch_and_xor(p, 3);
  r = r * 5 + (long)__sync_xor_and_fetch(p, 5);
  r = r * 5 + __sync_bool_compare_and_swap(p, *p, 40);
  r = r * 5 + __sync_bool_compare_and_swap(p, 41, 50);
  r = r * 5 + (long)__sync_val_compare_and_swap(p, 40, 60);
  r = r * 5 + (long)__sync_lock_test_and_set(p, 21);
  r = r * 5 + (long)*p;
  __sync_synchronize();
  __sync_lock_release(p);
  return r % 1000003 + (long)*p;
}
static_assert(noexcept(__sync_synchronize()), "");
int cpp_test_entry() {
  int a = 3;
  unsigned char b = 200;
  long long c = -7;
  unsigned short d = 65000;
  bool e = false;
  Kind k = none;
  volatile int f = 2;
  long r = use(&a, 5) + use(&b, (unsigned char)100) * 3 + use(&c, 11ll) * 7 + use(&d, (unsigned short)900) * 11;
  r = r * 3 % 1000003 + __sync_lock_test_and_set(&e, true) + e * 2;
  __sync_lock_release(&e);
  r += e;
  r = r * 3 % 1000003 + __sync_bool_compare_and_swap(&k, none, some) + k * 5 + __sync_fetch_and_add(&f, 3) + f;
  Node x = {nullptr, 1}, y = {nullptr, 2}, *head = &x;
  Node *old = __sync_val_compare_and_swap(&head, &x, &y);
  r = r * 3 % 1000003 + old->k * 10 + head->k + __sync_bool_compare_and_swap(&head, &x, nullptr) +
      __sync_lock_test_and_set(&head, nullptr)->k + (head == nullptr);
  return (int)r;
}
'''),
)
VALID = (
    'int g(int *p) { __sync_synchronize(); return __sync_lock_test_and_set(p, 3, p); }',
    'int g(int **p) { return __sync_lock_test_and_set(p, nullptr) == nullptr; }',
)
INVALID = (
    ('int g(const int *p) { return __sync_fetch_and_add(p, 1); }',
     'cpp.const-assignment'),
    ('int g(int p) { __sync_lock_release(p); return 1; }',
     'cpp.invalid-conversion'),
    ('int g(int *p) { return __sync_fetch_and_add(p); }',
     'cpp.no-matching-function'),
)
GAPS = (
    ('int g(double *p) { __sync_fetch_and_add(p, 1); return 1; }',
     'cpp.unsupported.atomic-objects'),
    ('int g() { __sync_synchronize(); static_assert(__has_builtin(__sync_synchronize) && '
     '__has_builtin(__sync_val_compare_and_swap), ""); return 1; }',
     'cpp.unsupported.syntax'),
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
