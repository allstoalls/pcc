"""POSIX headers for macOS and Linux: <fcntl.h>, <unistd.h>, <pthread.h>, <sched.h>, <sys/mman.h>, <execinfo.h>.

The declarations have the types and constants of the platform, and the functions are those of its C library.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + '.globl access\naccess:\n  ud2\n.globl backtrace\nbacktrace:\n  ud2\n.globl backtrace_symbols\nbacktrace_symbols:\n  ud2\n.globl close\nclose:\n  ud2\n.globl dup\ndup:\n  ud2\n.globl fcntl\nfcntl:\n  ud2\n.globl ftruncate\nftruncate:\n  ud2\n.globl geteuid\ngeteuid:\n  ud2\n.globl getpagesize\ngetpagesize:\n  ud2\n.globl getpid\ngetpid:\n  ud2\n.globl getppid\ngetppid:\n  ud2\n.globl getuid\ngetuid:\n  ud2\n.globl isatty\nisatty:\n  ud2\n.globl lseek\nlseek:\n  ud2\n.globl madvise\nmadvise:\n  ud2\n.globl mkstemp\nmkstemp:\n  ud2\n.globl mmap\nmmap:\n  ud2\n.globl mprotect\nmprotect:\n  ud2\n.globl munmap\nmunmap:\n  ud2\n.globl open\nopen:\n  ud2\n.globl pipe\npipe:\n  ud2\n.globl pthread_equal\npthread_equal:\n  ud2\n.globl pthread_getname_np\npthread_getname_np:\n  ud2\n.globl pthread_getspecific\npthread_getspecific:\n  ud2\n.globl pthread_key_create\npthread_key_create:\n  ud2\n.globl pthread_key_delete\npthread_key_delete:\n  ud2\n.globl pthread_once\npthread_once:\n  ud2\n.globl pthread_rwlock_init\npthread_rwlock_init:\n  ud2\n.globl pthread_setname_np\npthread_setname_np:\n  ud2\n.globl pthread_setspecific\npthread_setspecific:\n  ud2\n.globl read\nread:\n  ud2\n.globl unlink\nunlink:\n  ud2\n.globl usleep\nusleep:\n  ud2\n.globl write\nwrite:\n  ud2\n.globl free\nfree:\n  ud2\n.globl strcmp\nstrcmp:\n  ud2\n.globl strcpy\nstrcpy:\n  ud2\n.globl strstr\nstrstr:\n  ud2\n'
PROGRAMS = (
    ('first-look', 377953170, r'''
#include <fcntl.h>
#include <unistd.h>
#include <stdlib.h>
''' + RECORDER + r'''
struct File {
  int number;
  explicit File(int n) : number(n) {}
  File(const File &) = delete;
  ~File() { if (number >= 0) close(number); }
};
int cpp_test_entry() {
  char name[] = "/tmp/pcc_posix_XXXXXX";
  {
    File file(mkstemp(name));
    if (file.number < 0) return 1;
    write(file.number, "twelve bytes", 12);
    printf("%lld\n", (long long)lseek(file.number, 0, SEEK_END));
  }
  File again(open(name, O_RDONLY));
  char text[7] = {};
  long count = read(again.number, text, 6);
  unlink(name);
  printf("%ld %s %d\n", count, text, access(name, F_OK));
  return recorded();
}
'''),
    ('files', 316415, r'''
#include <fcntl.h>
#include <unistd.h>
#include <stdlib.h>
#include <string>
int cpp_test_entry() { char name[] = "/tmp/pcc_cpp_XXXXXX"; int fd = mkstemp(name); if (fd < 0) return 1;
  int r = write(fd, "hello", 5); r += lseek(fd, 1, SEEK_SET) * 10; char b[8] = {}; r += read(fd, b, 7) * 100;
  close(fd); int again = open(name, O_WRONLY | O_APPEND | O_CLOEXEC); write(again, "!", 1);
  bool closing = fcntl(again, F_GETFD) & FD_CLOEXEC; bool appends = fcntl(again, F_GETFL) & O_APPEND; close(again);
  fd = open(name, O_RDONLY); r += read(fd, b, 7) * 1000; ftruncate(fd, 0); int copy = dup(fd); close(copy);
  close(fd); int fresh = open(name, O_CREAT | O_EXCL | O_RDWR, 0600); bool none = access(name, R_OK | W_OK) == 0;
  unlink(name); bool gone = access(name, F_OK) != 0; fresh = fresh == -1;
  return b[5] == '!' ? r + closing * 10000 + appends * 20000 + none * 40000 + gone * 80000 + fresh * 160000 : 2; }
'''),
    ('process', 131741, r'''
#include <unistd.h>
#include <sys/mman.h>
#include <sched.h>
int cpp_test_entry() { long page = sysconf(_SC_PAGESIZE);
  int r = getpid() > 1 && getppid() > 0 && getuid() == geteuid() && page == getpagesize() && sysconf(_SC_NPROCESSORS_ONLN) > 0 && sysconf(_SC_OPEN_MAX) > 0 && sysconf(_SC_PHYS_PAGES) > 1000; void *p = mmap(nullptr, 2 * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0); if (p == MAP_FAILED) return 1; int *v = static_cast<int *>(p); v[5] = 40; r += v[5] + v[6]; r += (madvise(p, page, MADV_WILLNEED) == 0) * 100; r += (mprotect(p, page, PROT_READ) == 0) * 200; r += (munmap(p, 2 * page) == 0) * 400; r += (sched_yield() == 0) * 1000; int ends[2]; if (pipe(ends)) return 2; write(ends[1], "xyz", 3); char b[4] = {}; r += read(ends[0], b, 4) * 10000; close(ends[0]); close(ends[1]); r += (isatty(ends[0]) == 0) * 100000; usleep(1); return r; }
'''),
    ('thread-data', 177, r'''
#include <pthread.h>
#include <cstring>
static pthread_key_t key; static pthread_mutex_t guard = PTHREAD_MUTEX_INITIALIZER; static int gone;
  static void done(void *p) { pthread_mutex_lock(&guard); gone += *static_cast<int *>(p);
  pthread_mutex_unlock(&guard); delete static_cast<int *>(p); } static void *body(void *p) {
  pthread_setspecific(key, new int(*static_cast<int *>(p))); return pthread_getspecific(key) ? p : nullptr; }
  int cpp_test_entry() { pthread_key_create(&key, done); int v[2] = {3, 4}; pthread_t t[2];
  for (int i = 0; i < 2; i++) pthread_create(&t[i], nullptr, body, &v[i]); void *r[2];
  for (int i = 0; i < 2; i++) pthread_join(t[i], &r[i]); char name[32] = {};
#if defined(__APPLE__)
pthread_setname_np("worker");
#else
pthread_setname_np(pthread_self(), "worker");
#endif
pthread_getname_np(pthread_self(), name, sizeof name); int k = std::strcmp(name, "worker") == 0;
  k += 2 * (pthread_getspecific(key) == nullptr); k += 4 * (pthread_equal(pthread_self(), pthread_self()) != 0);
  pthread_key_delete(key); return gone * 10 + k + (r[0] == &v[0] && r[1] == &v[1]) * 100; }
'''),
    ('locks-attributes-and-one-time-initialization', 280587, r'''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
#include <pthread.h>
static pthread_once_t guard = PTHREAD_ONCE_INIT;
static int made, finished;
static void make() { made++; }
static pthread_mutex_t lock;
static pthread_cond_t ready;
static void *work(void *argument) {
  pthread_once(&guard, make);
  pthread_mutex_lock(&lock);
  finished += *static_cast<int *>(argument);
  pthread_cond_signal(&ready);
  pthread_mutex_unlock(&lock);
  return argument;
}
static int prepared, resumed;
static void before() { prepared++; }
static void after() { resumed++; }
int cpp_test_entry() {
  note(pthread_mutex_init(&lock, nullptr)); note(pthread_cond_init(&ready, nullptr));
  pthread_rwlock_t shared; note(pthread_rwlock_init(&shared, nullptr));
  note(pthread_rwlock_rdlock(&shared)); note(pthread_rwlock_tryrdlock(&shared)); note(pthread_rwlock_unlock(&shared));
  note(pthread_rwlock_unlock(&shared)); note(pthread_rwlock_destroy(&shared));
  int values[3] = {1, 10, 100};
  pthread_t threads[3];
  pthread_attr_t *attributes = nullptr;
#if defined(__APPLE__)
  pthread_attr_t own;
  note(pthread_attr_init(&own)); note(pthread_attr_setstacksize(&own, 1 << 20));
  note(pthread_attr_setdetachstate(&own, PTHREAD_CREATE_JOINABLE)); attributes = &own;
  note(pthread_atfork(before, after, nullptr));
#endif
  for (int i = 0; i < 3; i++) note(pthread_create(&threads[i], attributes, work, &values[i]));
  pthread_mutex_lock(&lock);
  while (finished != 111) pthread_cond_wait(&ready, &lock);
  pthread_mutex_unlock(&lock);
  for (int i = 0; i < 3; i++) { void *result; pthread_join(threads[i], &result); note(result == &values[i]); }
  note(made); note(finished); note(prepared + resumed); note(pthread_once(&guard, make)); note(made);
#if defined(__APPLE__)
  int policy = -1; sched_param parameters{};
  note(pthread_getschedparam(pthread_self(), &policy, &parameters)); note(policy == SCHED_OTHER);
  note(parameters.sched_priority >= sched_get_priority_min(policy));
  note(parameters.sched_priority <= sched_get_priority_max(policy));
  const timespec brief = {0, 1000}; pthread_mutex_lock(&lock);
  note(pthread_cond_timedwait_relative_np(&ready, &lock, &brief)); pthread_mutex_unlock(&lock);
  note(pthread_attr_destroy(attributes));
#endif
  note(pthread_cond_destroy(&ready)); note(pthread_mutex_destroy(&lock));
  return trace;
}
'''),
    ('frames', 11, r'''
#include <execinfo.h>
#include <stdlib.h>
#include <cstring>
int inner(char *text) { void *frames[16]; int n = backtrace(frames, 16);
  char **names = backtrace_symbols(frames, n);
  for (int i = 0; i < n; i++) if (std::strstr(names[i], "outer_name")) { std::strcpy(text, "found"); } free(names);
  return n; } extern "C" int outer_name(char *text) { int n = inner(text); return n + 1; } int cpp_test_entry() {
  char text[16] = "none"; int n = outer_name(text); return (n > 3) + 10 * (std::strcmp(text, "found") == 0); }
'''),
)
INVALID = (
    '#include <unistd.h>\nint f(){return getpid(1);}',
    '#include <fcntl.h>\nint f(){return open(3,O_RDONLY);}',
)
GAPS = (
    ('#include <unistd.h>\nint f(){return vfork();}', 'cpp.undeclared'),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20',
                             export_executable_symbols=name == 'frames') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
