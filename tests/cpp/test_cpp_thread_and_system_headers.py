"""std::thread, std::condition_variable, and POSIX headers: <signal.h>, <dirent.h>, <dlfcn.h>, <sys/time.h>.

N4659 [thread.threads], [thread.condition], [csignal.syn]. The C library of the target defines the functions.
"""
import sys

import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    'gethostname', 'pthread_equal', 'pthread_kill', 'strlen', 'usleep'))
PROGRAMS = (
    ('first-look', 741552866, r'''
#include <csignal>
#include <condition_variable>
#include <mutex>
#include <queue>
#include <thread>
''' + RECORDER + r'''
volatile std::sig_atomic_t seen;
void note(int number) { seen = number; }
int cpp_test_entry() {
  std::mutex mutex;
  std::condition_variable ready;
  std::queue<int> items;
  int total = 0;
  std::thread worker([&] {
    for (int item = 1; item; total += item) {
      std::unique_lock<std::mutex> lock(mutex);
      ready.wait(lock, [&] { return !items.empty(); });
      item = items.front();
      items.pop();
    }
  });
  for (int item : {5, 6, 7, 0}) {
    { std::lock_guard<std::mutex> lock(mutex); items.push(item); }
    ready.notify_one();
  }
  worker.join();
  printf("%d %d\n", total, int(worker.joinable()));
  std::signal(SIGTERM, note);
  std::raise(SIGTERM);
  printf("%d %d\n", int(seen), int(std::signal(SIGTERM, SIG_DFL) == note));
  return recorded();
}
'''),
    ('thread-basic', 51506030, r'''
#include <functional>
#include <thread>
#include <mutex>
#include <vector>
#include <atomic>
#include <memory>
#include <system_error>
std::atomic<int> n{0}; int total; std::mutex m; void add(int a, int &b) { std::lock_guard<std::mutex> g(m);
  total += a; b += a; } struct W { int k = 0; void run(int x) { k = x * 2; } };
int cpp_test_entry() { std::vector<std::thread> all; int sums[4] = {};
  for (int i = 0; i < 4; i++) all.emplace_back([i] { for (int k = 0; k < 1000; k++) n += i; });
  for (int i = 0; i < 4; i++) all.push_back(std::thread(add, i + 1, std::ref(sums[i]))); W w;
  std::thread t(&W::run, &w, 21); auto u = std::make_unique<int>(5); int got = 0;
  std::thread v([&got](std::unique_ptr<int> p) { got = *p; }, std::move(u)); std::thread moved = std::move(t);
  bool j = t.joinable(); for (auto &x : all) x.join(); moved.join(); v.join(); int thrown = 0; try { t.join(); }
  catch (const std::system_error &e) { thrown = e.code() == std::errc::invalid_argument; } std::thread::id none;
  return n + total * 10000 + sums[3] * 100000 + (w.k == 42) * 1000000 + got * 10000000 + j + thrown * 2 + (std::this_thread::get_id() != none) * 4 + (std::thread::hardware_concurrency() > 0) * 8 + (moved.get_id() == none) * 16; }
'''),
    ('condition-variable', 1110210, r'''
#include <condition_variable>
#include <thread>
#include <queue>
#include <chrono>
std::mutex m; std::condition_variable ready, done; std::queue<int> jobs; bool stop; int sum, finished;
int cpp_test_entry() { using namespace std::chrono_literals; std::vector<std::thread> pool;
  for (int i = 0; i < 3; i++) pool.emplace_back([] { std::unique_lock<std::mutex> l(m); while (true) { ready.wait(l, [] { return stop || !jobs.empty(); }); if (jobs.empty()) return; int j = jobs.front(); jobs.pop(); l.unlock(); std::this_thread::sleep_for(std::chrono::microseconds(j)); l.lock(); sum += j; if (++finished == 20) done.notify_all(); } }); { std::lock_guard<std::mutex> g(m); for (int i = 1; i <= 20; i++) jobs.push(i); } ready.notify_all(); { std::unique_lock<std::mutex> l(m); done.wait(l, [] { return finished == 20; }); stop = true; } ready.notify_all(); for (auto &t : pool) t.join(); std::unique_lock<std::mutex> l(m); auto a = std::chrono::steady_clock::now(); bool late = done.wait_for(l, 20ms, [] { return false; }); auto took = std::chrono::steady_clock::now() - a; auto st = done.wait_until(l, std::chrono::system_clock::now() + 5ms); bool there = done.wait_for(l, 1h, [] { return true; }); return sum + late * 1000 + (took >= 20ms && took < 5s) * 10000 + (st == std::cv_status::timeout || st == std::cv_status::no_timeout) * 100000 + there * 1000000; }
'''),
    ('signals', 21210493, r'''
#include <csignal>
#include <signal.h>
volatile std::sig_atomic_t got; void on(int s) { got = got * 100 + s; } void info(int s, siginfo_t *i, void *) {
  got = got * 100 + s + i->si_signo; }
int cpp_test_entry() { auto old = std::signal(SIGINT, on); std::raise(SIGINT); std::signal(SIGINT, SIG_IGN);
  std::raise(SIGINT); int r = got * 10 + (old == SIG_DFL); got = 0;
struct sigaction sa{}, before; sa.sa_handler = &on; sa.sa_flags = SA_RESTART; sigfillset(&sa.sa_mask);
  r = r * 10 + (sigaction(SIGHUP, &sa, &before) == 0) + (before.sa_handler == SIG_DFL); raise(SIGHUP);
  struct sigaction sb; sb.sa_sigaction = info; sb.sa_flags = SA_SIGINFO; sigemptyset(&sb.sa_mask);
  sigaddset(&sb.sa_mask, SIGUSR1);
  r = r * 10 + sigismember(&sb.sa_mask, SIGUSR1) + sigismember(&sb.sa_mask, SIGUSR2);
  sigaction(SIGUSR2, &sb, nullptr); raise(SIGUSR2); r = r * 10000 + got; sigset_t block, now; sigemptyset(&block);
  sigaddset(&block, SIGHUP); sigprocmask(SIG_BLOCK, &block, nullptr); raise(SIGHUP); int kept = got;
  sigpending(&now); r += sigismember(&now, SIGHUP); sigprocmask(SIG_UNBLOCK, &block, nullptr);
  return r + (kept != got) * 2 + sizeof(struct sigaction) + sizeof(siginfo_t) * 3; }
'''),
    ('directory', 1169, r'''
#include <dirent.h>
#include <string>
int cpp_test_entry() { DIR *d = opendir("/usr"); if (!d) return -1; int r = 0;
  while (struct dirent *e = readdir(d)) { std::string n = e->d_name; if (n == "bin") r += e->d_type == DT_DIR;
  if (n == "." || n == "..") r += 10; } r += closedir(d);
  return r + (opendir("/no/such") == nullptr) * 100 + sizeof(struct dirent); }
'''),
    ('floating-point-atomics', 6535000, r'''
#include <atomic>
#include <thread>
#include <vector>
struct Config { std::atomic<double> part{0.25}; std::atomic<float> f{}; }; std::atomic<double> total{0};
  static_assert(sizeof(std::atomic<double>) == 8 && sizeof(std::atomic<float>) == 4);
int cpp_test_entry() { Config c; double p = c.part; c.part = 0.75; c.f = 2.0f; std::vector<std::thread> t;
  for (int i = 1; i <= 4; i++) t.emplace_back([i] { for (int k = 0; k < 500; k++) total += i; });
  for (auto &x : t) x.join(); double want = -0.0; std::atomic<double> z(0.0);
  bool same = z.compare_exchange_strong(want, 1); std::atomic_store(&z, 4.5);
  double e = c.f.exchange(3) + std::atomic_load(&z);
  return int(total) + (p == 0.25) * 10000 + (c.part.load() == 0.75) * 20000 + same * 40000 + int(e * 10) * 100000; }
'''),
    ('floating-point-exchange', 9726, r'''
#include <atomic>
int cpp_test_entry() { std::atomic<double> d{1.5}; std::atomic<float> f(2); d.store(2.5, std::memory_order_release);
  double o = d.exchange(4); double want = 4; bool c = d.compare_exchange_strong(want, 7.25); float w = 0;
  bool n = f.compare_exchange_weak(w, 3); d = 8; d.fetch_add(1.5);
  return o * 10 + c + n * 2 + w * 100 + d.load() * 1000; }
'''),
    ('terminate-handlers', 12, r'''
#include <exception>
#include <cstdlib>
void last() { std::_Exit(0); } void f() noexcept { throw 1; }
int cpp_test_entry() { std::terminate_handler old = std::set_terminate(last); int r = std::get_terminate() == last;
  std::set_terminate(old); r += std::get_terminate() == old; r += 10 * (std::set_terminate(nullptr) == old);
  return r; }
'''),
    ('signals-to-threads', 935714436, r'''
#include <signal.h>
#include <unistd.h>
#include <pthread.h>
#include <csignal>
#include <cstring>
#include <cerrno>
''' + RECORDER + r'''
static volatile sig_atomic_t hits; static pthread_t seen; static volatile int go;
static void on(int) { hits = hits + 1; seen = pthread_self(); }
static void *wait(void *main) { int r = pthread_kill(*static_cast<pthread_t *>(main), SIGUSR2); while (!go) usleep(1000); return reinterpret_cast<void *>(static_cast<long>(r)); }
int cpp_test_entry() {
  struct sigaction a; memset(&a, 0, sizeof a); a.sa_handler = on; sigaction(SIGUSR1, &a, nullptr); sigaction(SIGUSR2, &a, nullptr);
  pthread_t self = pthread_self(), other; int own = pthread_kill(self, SIGUSR1); bool here = hits == 1 && pthread_equal(seen, self);
  pthread_create(&other, nullptr, wait, &self); while (hits < 2) usleep(1000); bool main = pthread_equal(seen, self);
  int sent = pthread_kill(other, SIGUSR1); while (hits < 3) usleep(1000); bool there = pthread_equal(seen, other);
  int bad = pthread_kill(self, 1000) == EINVAL, probe = pthread_kill(other, 0); go = 1; void *result; pthread_join(other, &result);
  char name[256], cut[2]; int got = gethostname(name, sizeof name); bool filled = strlen(name) > 0;
  printf("%d %d %d %d %d %d %d %d %d %d\n", own, here, main, sent, there, bad, probe, result == nullptr, got, filled); return recorded(); }
'''),
)

# Signal numbers and the sizes of the system's records differ from macOS.
LINUX = {'signals': 21210663, 'directory': 401}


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
    if sys.platform.startswith('linux'):
        expected = LINUX.get(name, expected)
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected
