"""Internal thread_local scalars in a namespace ([basic.stc.thread], [basic.start.static])."""
import pytest

from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)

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
