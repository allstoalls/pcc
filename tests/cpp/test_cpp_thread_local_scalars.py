"""thread_local objects in a namespace ([basic.stc.thread], [basic.start.static]), also shared by units."""
import pytest

from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

THREADS = """
struct _opaque_pthread_t; typedef _opaque_pthread_t *pthread_t;
extern "C" int pthread_create(pthread_t *, const void *, void *(*)(void *), void *);
extern "C" int pthread_join(pthread_t, void **);
namespace n {
thread_local static bool flag = false;
static thread_local int count;
static thread_local const char *text = nullptr;
thread_local static double ratio = 1.5;
static constinit thread_local long big = 1L << 40;
}
namespace { thread_local int *where; constinit thread_local int *zero = 0; }
static int seen;
static void *other(void *main_count) {
  if (n::flag || n::count || n::text || n::ratio != 1.5 || n::big != (1L << 40) || where || zero) return 0;
  if (&n::count == main_count) return 0;
  n::count = 7; seen = n::count; return &seen;
}
int cpp_test_entry() {
  n::flag = true; n::count = 35; n::text = "x"; n::ratio = 2; n::big = 0; where = &n::count;
  pthread_t t; void *result = 0;
  if (pthread_create(&t, 0, other, &n::count) || pthread_join(t, &result) || result != &seen) return 1;
  return n::flag && *where == 35 && n::text[0] == 'x' ? n::count + seen : 2;
}
"""

SHARED = """
struct Key { long a, b; int sum() const { return a + b; } };
struct Made { int a; long b; constexpr Made(int x = 4) : a(x), b(x * 2) {} };
extern thread_local int count, limit;
extern __attribute__((visibility("default"))) thread_local Key key;
extern "C" thread_local double ratio;
extern thread_local Made made;
extern thread_local Key keys[];
namespace n { extern thread_local const char *text; }
inline Key held() { return key; }
int step();
"""
UNITS = (
    ('objects.cpp', SHARED + """
thread_local int count = 5, limit;
thread_local Key key;
extern "C" { thread_local double ratio = 1.5; }
thread_local Made made;
thread_local Key keys[2] = {{1, 2}, {3}};
namespace n { thread_local const char *text; }
static thread_local Key inside = {6, 7};
int step() { key.a += 2; ++limit; ++inside.a; return ++count + inside.sum(); }
"""),
    ('threads.cpp', SHARED + """
struct _opaque_pthread_t; typedef _opaque_pthread_t *pthread_t;
extern "C" int pthread_create(pthread_t *, const void *, void *(*)(void *), void *);
extern "C" int pthread_join(pthread_t, void **);
static int state() {
  return count + limit * 10 + held().sum() * 100 + int(ratio * 2) * 1000 + int(made.a + made.b) * 10000
    + (keys[0].sum() + keys[1].sum()) * 1000000 + !n::text * 100000000;
}
static int first, second;
static void *other(void *main_key) {
  first = state(); if (main_key == &key) return 0;
  step(); keys[1].b = 9; made.b = 1; second = state(); return &second;
}
int cpp_test_entry() {
  int before = state(), stepped = step() + step(); n::text = "x"; ratio = 4; key.b = 1;
  pthread_t t; void *result = 0; int here = state();
  if (pthread_create(&t, 0, other, &key) || pthread_join(t, &result) || result != &second) return 1;
  if (first != before || here != state()) return 2;
  return ((before % 1000003 * 7 + stepped) * 7 + here % 1000003) * 3 + second % 1000003;
}
"""),
)

SHARED_RESULT = 18474269


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_units_share_the_objects_of_each_thread(tmp_path, monkeypatch):
    assert run_owned_cpp(UNITS, tmp_path, monkeypatch) == SHARED_RESULT


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_shares_the_objects_of_each_thread(tmp_path):
    assert run_reference_cpp(UNITS, tmp_path) == SHARED_RESULT


def test_linux_units_compile_to_stable_artifacts(owned_only):
    units = (*UNITS[:1], ('entry.cpp', SHARED + 'int cpp_test_entry() { return step() + made.a + keys[1].sum(); }\n'))
    artifact = compile_host_cpp(units)
    assert artifact == compile_host_cpp(units)
    # A unit that only declares the variables calls the functions that give their addresses.
    assert 'external thread_local' not in artifact.ir[1] and 'call' in artifact.ir[1] and '_ZTW' in artifact.ir[1]
    assert 'llvm.global_ctors' not in ''.join(artifact.ir)


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_every_thread_starts_with_the_initial_values(tmp_path, monkeypatch):
    assert run_owned_cpp([("threads.cpp", THREADS)], tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_result(tmp_path):
    source = THREADS.replace("constinit ", "")  # a C++20 specifier
    assert run_reference_cpp([("threads.cpp", source)], tmp_path) == 42
