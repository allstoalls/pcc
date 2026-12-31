"""Functions and names of the C library that the owned headers declare.

[cmath.syn]. POSIX.1-2017 <string.h> and <unistd.h>.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'bzero', 'erf', 'erfc', 'fdimf', 'free', 'ilogb', 'llrintf',
    'llround', 'logbf', 'lrint', 'lround', 'lroundf', 'malloc', 'memmem', 'remainder', 'scalblnf', 'scalbn', 'stpcpy',
    'stpncpy', 'strcasecmp', 'strcasestr', 'strcpy', 'strdup', 'strlcat', 'strlcpy', 'strlen', 'strncasecmp',
    'strndup', 'strnlen', 'strsep', 'strtok_r'))

PROGRAMS = (
    ('functions-of-cmath', -1992270, r'''
#include <cmath>
#include <type_traits>
template <class A, class B>
struct same {
  static const bool value = std::is_same<A, B>::value;
};
int cpp_test_entry() {
  static_assert(
      same<decltype(std::lround(1.5f)), long>::value && same<decltype(std::lround(3)), long>::value &&
          same<decltype(llround(2.5)), long long>::value && same<decltype(std::ilogb(1.0)), int>::value &&
          same<decltype(std::fdim(1.f, 2.f)), float>::value && same<decltype(std::fdim(1, 2.f)), double>::value &&
          same<decltype(std::scalbn(1.f, 2)), float>::value && same<decltype(std::scalbln(1, 2L)), double>::value,
      "");
  int r = (int)std::lround(2.5) + (int)lround(-2.5f) * 10 + (int)std::llround(7);
  r = r * 100 + (int)std::lrint(2.5) + (int)std::llrint(3.5f);
  r = r * 10 + std::ilogb(20.0) + (int)std::logb(9.0f);
  r = r * 100 + (int)std::remainder(7.0, 4.0) + (int)std::fdim(9.0f, 2.0f) + (int)std::scalbn(1.0, 3) +
      (int)std::scalbln(1.f, 4L);
  return r + (int)(std::erf(0.0) + std::erfc(0.0) * 1000);
}
'''),
    ('functions-of-string-h', 231973, r'''
#include <string.h>
#include <stdlib.h>
int cpp_test_entry() {
  int r = 0;
  char b[40] = "alpha;beta,;gamma", c[8];
  r = r * 31 + (int)strnlen(b, 5) + (int)strnlen(b, 100);
  char *d = strdup(b), *e = strndup(b, 5);
  r = r * 31 + (int)strlen(d) + (int)strlen(e) + e[4];
  free(e);
  char *rest = b, *part;
  while ((part = strsep(&rest, ";,"))) r = r * 31 + (int)strlen(part);
  char *state;
  for (char *p = strtok_r(d, ";,", &state); p; p = strtok_r(nullptr, ";,", &state)) r = (r * 31 + p[0]) % 1000003;
  free(d);
  r = r * 31 % 1000003 + (int)(stpcpy(c, "abc") - c) + (int)(stpncpy(c, "xy", 6) - c) + c[5];
  const char *t = "Hello World";
  r = r * 31 % 1000003 + (int)(strcasestr(t, "WORLD") - t) + (int)((const char *)memmem(t, 11, "o W", 3) - t);
  r = r * 31 % 1000003 + (int)strlcpy(c, "0123456789", sizeof c) + c[6] + c[7] + (int)strlcat(c, "z", sizeof c) +
      (strcasecmp("AbC", "aBc") == 0) + strncasecmp("abx", "ABy", 2);
  bzero(c, 8);
  return r + c[0] + ffs(8);
}
'''),
    ('names-of-sysconf', 83396, r'''
#include <unistd.h>
#include <cmath>
int cpp_test_entry() {
  return _SC_ARG_MAX + 3 * _SC_CHILD_MAX + 5 * _SC_CLK_TCK + 7 * _SC_NGROUPS_MAX + 11 * _SC_OPEN_MAX +
         13 * _SC_VERSION + 17 * _SC_LINE_MAX + 19 * _SC_STREAM_MAX + 23 * _SC_PAGESIZE + 29 * _SC_SEM_VALUE_MAX +
         31 * _SC_IOV_MAX + 37 * _SC_NPROCESSORS_CONF + 41 * _SC_NPROCESSORS_ONLN + 43 * _SC_GETGR_R_SIZE_MAX +
         47 * _SC_GETPW_R_SIZE_MAX + 53 * _SC_HOST_NAME_MAX + 59 * _SC_LOGIN_NAME_MAX + 61 * _SC_MONOTONIC_CLOCK +
         67 * _SC_THREAD_KEYS_MAX + 71 * _SC_THREAD_STACK_MIN + 73 * _SC_THREADS + 79 * _SC_TTY_NAME_MAX +
         83 * _SC_SYMLOOP_MAX + 89 * _SC_PHYS_PAGES + (sysconf(_SC_THREAD_STACK_MIN) > 0) +
         (sysconf(_SC_HOST_NAME_MAX) > 0);
}
'''),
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
