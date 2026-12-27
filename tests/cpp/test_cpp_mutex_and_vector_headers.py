"""<mutex>, <shared_mutex> and <vector>.

N4659 [thread.mutex.class], [thread.lock], [thread.once],
[thread.sharedmutex.class], [vector]. The locks are the platform's pthread objects. A vector holds
trivially copyable elements other than bool; NumPy's stringdtype_ufuncs.cpp
keeps `unsigned char *` in one. GAPS are valid C++17 that stays diagnosed, also
where a header lacks the name; INVALID must be rejected by both compilers.
"""
import os
import subprocess

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY as LIBRARY, compile_host_cpp, unit_ir
from tests.cpp.test_cpp_owned_execution import owned_only

# This exact original was a dynamic-initialization gap. The owned mutex
# constructor is now constexpr, so a namespace definition needs static bytes
# and the platform's actual lock operations, not a startup constructor.
GLOBAL_MUTEX_ORIGINAL = '#include <mutex>\nstd::mutex m;int f(){m.lock();return 0;}'
GLOBAL_MUTEX = GLOBAL_MUTEX_ORIGINAL + r'''
#include <cstdlib>
#ifdef PCC_OWNED_CPP_MUTEX
extern "C" {
typedef void *pthread_t;
typedef void *(*start_type)(void *);
int pthread_create(pthread_t *, const void *, start_type, void *);
int pthread_join(pthread_t, void **);
}
#else
#include <pthread.h>
#endif
static void *probe(void *arg) {
    int *acquired = (int *)arg;
    if (m.try_lock()) { *acquired = 1; m.unlock(); }
    return nullptr;
}
static int other_thread() {
    pthread_t t;
    int acquired = 0;
    if (pthread_create(&t, nullptr, probe, &acquired)) std::abort();
    if (pthread_join(t, nullptr)) std::abort();
    return acquired;
}
int cpp_test_entry() {
    if (f() != 0) return 1;
    // Never try_lock a non-recursive mutex from its owning thread.
    if (other_thread() != 0) return 2;
    m.unlock();
    if (other_thread() != 1) return 3;
    { std::lock_guard<std::mutex> g(m); if (other_thread() != 0) return 4; }
    if (other_thread() != 1) return 5;
    return m.native_handle() != nullptr ? 42 : 6;
}
'''

# A non-recursive mutex may only be tested for contention by another thread.
LOCK_PROBES = r'''
#include <cstdlib>
#ifdef PCC_OWNED_CPP_MUTEX
extern "C" {
typedef void *pthread_t;
typedef void *(*start_type)(void *);
int pthread_create(pthread_t *, const void *, start_type, void *);
int pthread_join(pthread_t, void **);
}
#else
#include <pthread.h>
#endif
struct LockProbe { std::mutex *m; std::shared_mutex *s; int mode; int result; };
static void *probe_lock(void *arg) {
  LockProbe *p = (LockProbe *)arg;
  if (p->mode == 0) {
    p->result = p->m->try_lock();
    if (p->result) p->m->unlock();
  } else if (p->mode == 1) {
    p->result = p->s->try_lock();
    if (p->result) p->s->unlock();
  } else {
    std::shared_lock<std::shared_mutex> g(*p->s, std::try_to_lock);
    p->result = g.owns_lock();
  }
  return nullptr;
}
static int probe(LockProbe *p) {
  pthread_t t;
  if (pthread_create(&t, nullptr, probe_lock, p)) std::abort();
  if (pthread_join(t, nullptr)) std::abort();
  return p->result;
}
static int mutex_free(std::mutex &m) { LockProbe p = {&m, nullptr, 0, -1}; return probe(&p); }
static int shared_free(std::shared_mutex &m, int mode) { LockProbe p = {nullptr, &m, mode, -1}; return probe(&p); }
'''

PROGRAMS = (
    ('global-constexpr-mutex', 42, GLOBAL_MUTEX),
    ('vector', 297649, r'''
#include <vector>
struct P { int a; double b; };
static unsigned h(unsigned s, unsigned v) { return s * 31u + v; }
unsigned ints(unsigned s) {
  std::vector<int> v;
  s = h(s, v.empty());
  for (int i = 0; i < 100; ++i) v.push_back(i * i);
  s = h(s, v.size()); s = h(s, v.empty()); s = h(s, v.capacity() >= 100);
  for (std::size_t i = 0; i < v.size(); ++i) s = h(s, v[i]);
  v[7] = -3; s = h(s, v[7]); s = h(s, v.front()); s = h(s, v.back());
  v.pop_back(); s = h(s, v.back());
  for (std::vector<int>::iterator p = v.begin(); p != v.end(); ++p) s = h(s, *p);
  v.resize(3); s = h(s, v.size()); v.resize(6, 9); s = h(s, v[5]); v.resize(7); s = h(s, v[6]);
  for (int i = 0; i < 50; ++i) v.push_back(v[0]), v.push_back(v.back());
  s = h(s, v.size()); s = h(s, v.back());
  v.clear(); s = h(s, v.size()); v.push_back(4); s = h(s, v[0]);
  return s;
}
unsigned others(unsigned s) {
  std::vector<P> v; P p = {3, 0.5};
  for (int i = 0; i < 9; ++i) { p.a += i; p.b *= 2; v.push_back(p); }
  for (std::size_t i = 0; i < v.size(); ++i) s = h(s, v[i].a + (int)v[i].b);
  unsigned char bytes[4] = {1, 2, 3, 4};
  std::vector<unsigned char *> q;
  q.reserve(2); s = h(s, q.capacity() >= 2);
  for (int i = 3; i >= 0; --i) q.push_back(bytes + i);
  const std::vector<unsigned char *> &c = q;
  for (std::size_t i = 0; i < c.size(); ++i) s = h(s, *c[i]);
  s = h(s, *c.front()); s = h(s, *c.back()); s = h(s, c.data() == &c[0]); s = h(s, c.end() - c.begin());
  std::vector<double> d(5), e(3, 1.5); s = h(s, (int)(d[4] * 8 + e[2] * 8) + d.size() + e.size());
  std::vector<long> *heap = new std::vector<long>(); heap->push_back(5); heap->push_back(6); s = h(s, (*heap)[1]); delete heap;
  return s;
}
int cpp_test_entry() { return others(ints(17)) % 1000003; }
'''),
    ('locks-and-threads', 511, r'''
#include <mutex>
#include <new>
#include <shared_mutex>
''' + LOCK_PROBES + r'''
struct Shared { std::mutex *m; std::shared_mutex *s; long a, b; int bad; };
extern "C" void *work(void *arg) {
  Shared *x = (Shared *)arg;
  for (int i = 0; i < 20000; ++i) {
    { std::mutex &m = *x->m; std::lock_guard<std::mutex> g(m); x->a += 1; x->b += 1; }
    if (i % 4 == 0) { int negative; { std::lock_guard<std::mutex> g(*x->m); negative = x->a < 0; }
      x->s->lock(); x->bad += negative; x->s->unlock(); }
    else { x->s->lock_shared(); x->s->unlock_shared(); }
  }
  return nullptr;
}
int cpp_test_entry() {
  std::mutex m; std::shared_mutex *s = new (std::nothrow) std::shared_mutex();
  if (!s) std::abort();
  Shared x = {&m, s, 0, 0, 0};
  pthread_t t[4];
  for (int i = 0; i < 4; ++i) if (pthread_create(&t[i], nullptr, work, &x)) std::abort();
  for (int i = 0; i < 4; ++i) if (pthread_join(t[i], nullptr)) std::abort();
  int r = x.a == 80000 && x.b == 80000 && !x.bad;
  m.lock(); r = r * 2 + (mutex_free(m) == 0); m.unlock(); r = r * 2 + (mutex_free(m) == 1);
  s->lock_shared(); r = r * 2 + (shared_free(*s, 1) == 0); r = r * 2 + (shared_free(*s, 2) == 1); s->unlock_shared();
  bool held = s->try_lock(); r = r * 2 + held; if (!held) { delete s; return -1; }
  r = r * 2 + (shared_free(*s, 2) == 0); s->unlock();
  { std::lock_guard<std::shared_mutex> g(*s); r = r * 2 + (shared_free(*s, 2) == 0); }
  r = r * 2 + (m.native_handle() != nullptr);
  delete s;
  return r;
}
'''),
    ('vector-results-and-copies', 42, r'''
#include <vector>
typedef long Word;
inline std::vector<Word> unused(Word m) { std::vector<Word> r; r.push_back(m); return r; }
static std::vector<Word> bits(Word mask) {
    std::vector<Word> found;
    for (; mask != 0; mask = mask & (mask - 1)) {
        Word lowest = mask & ~(mask - 1);
        found.push_back(lowest);
    }
    return found;
}
static std::vector<Word> either(int first) {
    std::vector<Word> a(2, 7);
    std::vector<Word> b(3, 9);
    if (first) return a;
    return b;
}
int cpp_test_entry() {
    std::vector<Word> v = bits(0x15);
    std::vector<Word> w(v);
    w.push_back(1);
    v = w;
    const std::vector<Word> &r = v;
    if (v.size() != 4 || v[0] != 1 || v[1] != 4 || v[2] != 16 || r[3] != 1 || w.data() == v.data()) return 1;
    v = v;
    std::vector<Word> x = either(1), y = either(0);
    return (int)(x.size() * 10 + y.size() + v.size() + x[1] + y[2] - 1);
}
'''),
    # Fold the six specified component results: 1, 1006211, 43003, 15007, 11052, 32202.
    ('lock-classes', 197131, r'''
#include <mutex>
#include <shared_mutex>
#include <initializer_list>
''' + LOCK_PROBES + r'''
struct C { int n = 0; void add(int a) { n += a; } };
static std::once_flag global;
static int recursive() {
  std::recursive_mutex m; m.lock(); m.lock(); bool again = m.try_lock(); if (again) m.unlock(); m.unlock(); m.unlock();
  std::lock_guard<std::recursive_mutex> a(m); std::lock_guard<std::recursive_mutex> b(m); return again;
}
static int unique() {
  std::mutex m; int r = 0;
  { std::unique_lock<std::mutex> g(m); r = g.owns_lock() * 10 + mutex_free(m); g.unlock(); r = r * 10 + bool(g); g.lock();
    std::unique_lock<std::mutex> h(std::move(g)); r = r * 10 + g.owns_lock() + h.owns_lock() * 2 + (h.mutex() == &m) * 4; }
  { std::unique_lock g(m, std::defer_lock); bool before = g.owns_lock(); bool acquired = g.try_lock(); r = r * 10 + before + acquired * 2;
    std::unique_lock<std::mutex> n; n = std::move(g); n.swap(g); swap(n, g); r = r * 10 + n.owns_lock(); if (n.owns_lock()) n.release()->unlock(); }
  std::unique_lock k(m, std::try_to_lock); return r * 10 + k.owns_lock();
}
static int scoped() {
  std::mutex a, b; std::recursive_mutex c; int r = 0;
  { std::scoped_lock one(a); r = mutex_free(a); }
  { std::scoped_lock two(a, b); r = r * 10 + mutex_free(a) + mutex_free(b); }
  { std::scoped_lock three(a, b, c); bool again = c.try_lock(); if (again) c.unlock();
    r = r * 10 + mutex_free(a) + mutex_free(b) * 2 + again * 4; }
  { std::scoped_lock<> none; }
  r = r * 10 + mutex_free(a) + mutex_free(b) * 2;
  std::lock(a, b);
  { std::scoped_lock held(std::adopt_lock, a, b); r = r * 10 + mutex_free(a) + mutex_free(b) * 2; }
  { a.lock(); std::lock_guard<std::mutex> held(a, std::adopt_lock); r = r * 10 + mutex_free(a); }
  return r * 10 + mutex_free(a) + mutex_free(b) * 2;
}
struct SeveralProbe { std::mutex *a, *b, *c; int result; };
static void *probe_several(void *arg) {
  SeveralProbe *p = (SeveralProbe *)arg;
  p->result = std::try_lock(*p->a, *p->b, *p->c);
  if (p->result < 0) { p->a->unlock(); p->b->unlock(); p->c->unlock(); }
  return nullptr;
}
static int several() {
  std::mutex a, b, c; std::lock(a, b, c);
  int r = mutex_free(a) + mutex_free(b) * 2 + mutex_free(c) * 4;
  c.unlock(); b.unlock(); a.unlock();
  b.lock();
  SeveralProbe p = {&a, &b, &c, -2}; pthread_t t;
  if (pthread_create(&t, nullptr, probe_several, &p)) std::abort();
  if (pthread_join(t, nullptr)) std::abort();
  r = r * 10 + p.result;  // Failure at b must release the previously acquired a.
  r = r * 10 + mutex_free(a) + mutex_free(b) * 2 + mutex_free(c) * 4;
  b.unlock();
  int got = std::try_lock(a, b, c);
  r = r * 10 + got + 1;
  if (got < 0) { r = r * 10 + mutex_free(a) + mutex_free(b) * 2 + mutex_free(c) * 4; c.unlock(); b.unlock(); a.unlock(); }
  return r * 10 + mutex_free(a) + mutex_free(b) * 2 + mutex_free(c) * 4;
}
static int once() {
  C c; std::once_flag f;
  for (int i = 0; i < 3; ++i) { std::call_once(f, &C::add, &c, 5); std::call_once(global, [&] { c.n += 100; }); }
  std::once_flag t; int tries = 0;
  for (int i = 0; i < 3; ++i) { try { std::call_once(t, [&] { if (++tries < 2) throw 1; }); } catch (int) { c.n += 1000; } }
  return c.n * 10 + tries;
}
static int shared() {
  std::shared_mutex m; int r = 0;
  { std::shared_lock<std::shared_mutex> a(m);
    r = a.owns_lock() + shared_free(m, 2) * 2 + shared_free(m, 1) * 4;
    std::shared_lock b(m, std::defer_lock);
    b = std::move(a); r = r * 10 + a.owns_lock() + b.owns_lock() * 2;
    b.unlock(); std::unique_lock w(m, std::defer_lock);
    r = r * 10 + w.try_lock() * 2; }
  { std::lock_guard<std::shared_mutex> g(m); r = r * 10 + shared_free(m, 2) + shared_free(m, 1) * 2; }
  std::shared_lock s(m, std::defer_lock); bool acquired = s.try_lock(); r = r * 10 + acquired + s.owns_lock();
  if (s.owns_lock()) s.unlock(); return r;
}
int cpp_test_entry() {
  unsigned h = 7; for (int part : {recursive(), unique(), scoped(), several(), once(), shared()}) h = h * 1009u + part; return h % 1000003u;
}
'''),
)
ADMITTED = (
    GLOBAL_MUTEX_ORIGINAL,
    '#include <vector>\nint f(){std::vector<int> v{};return v.size();}',
    '#include <initializer_list>\n#include <vector>\nint f(std::initializer_list<int> x){std::vector<int> v(x);return v.size()+x.size();}',
    '#include <vector>\nint f(){std::vector<int> v;std::vector<int> w(v);return 0;}',
    '#include <vector>\nint f(){std::vector<int> v,w;w=v;return 0;}',
    '#include <mutex>\nint f(){std::mutex m;bool b=m.try_lock();if(b)m.unlock();return b;}',
    '#include <mutex>\nint f(std::mutex *p){std::lock_guard<std::mutex> g(*p);return 0;}',
    '#include <mutex>\n#include <shared_mutex>\nint f(){std::shared_mutex m;std::lock_guard<std::shared_mutex> g(m);return 0;}',
    '#include <mutex>\nint f(std::mutex &m){std::lock_guard<std::mutex> g(m);return 0;}',
    '#include <shared_mutex>\nint f(){std::shared_mutex m;m.lock_shared();m.unlock_shared();bool b=m.try_lock();if(b)m.unlock();return b;}',
    '#include <vector>\nint f(){std::vector<int> v;v.push_back(3);return v[0]+v.size();}',
    '#include <vector>\nint f(){std::vector<const char*> v(3);return v[0]==nullptr;}',
    '#include <vector>\nstruct P{int a;double b;};int f(){std::vector<P> v;P p={1,2};v.push_back(p);return v.back().a;}',
    '#include <vector>\nint f(const std::vector<int> &v){return v[0]+v.front()+v.back()+*v.data()+*v.begin();}',
    '#include <mutex>\nstd::mutex m;int f(){m.lock();return 0;}',
    '#include <mutex>\nint f(){std::mutex m;std::lock_guard g(m);return 0;}',
    '#include <mutex>\nint f(){std::mutex m;std::unique_lock<std::mutex> g(m);return 0;}',
    '#include <mutex>\nint f(){std::mutex m;m.lock();std::lock_guard<std::mutex> g(m,std::adopt_lock);return 0;}',
    '#include <mutex>\nint f(){std::recursive_mutex m;m.lock();return 0;}',
    '#include <mutex>\nint f(){std::once_flag o;return 0;}',
    '#include <shared_mutex>\nint f(){std::shared_mutex m;std::shared_lock<std::shared_mutex> g(m);return 0;}',
)
INVALID = (
    ('#include <mutex>\nint f(){std::mutex m;std::mutex n(m);return 0;}', 'cpp.use-of-deleted-function'),
    ('#include <mutex>\nint f(){std::mutex m,n;m=n;return 0;}', 'cpp.use-of-deleted-function'),
    ('#include <mutex>\nint f(){std::mutex m;std::lock_guard<std::mutex> g(m);std::lock_guard<std::mutex> h(g);return 0;}', 'cpp.use-of-deleted-function'),
    ('#include <mutex>\nint f(){std::mutex m;std::lock_guard<std::mutex> g=m;return 0;}', 'cpp.no-viable-overload'),
    ('#include <mutex>\nint f(const std::mutex &m){m.lock();return 0;}', 'cpp.no-viable-overload'),
    ('#include <mutex>\nint f(){std::mutex m;std::unique_lock<std::mutex> g(m);std::unique_lock<std::mutex> h(g);return 0;}', 'cpp.use-of-deleted-function'),
    ('#include <mutex>\nint f(){std::mutex m;std::unique_lock<std::mutex> g=m;return 0;}', 'cpp.no-viable-overload'),
    ('#include <mutex>\nint f(){std::mutex a,b;std::scoped_lock g(a,b);std::scoped_lock<std::mutex,std::mutex> h(g);return 0;}', 'cpp.use-of-deleted-function'),
    ('#include <mutex>\nint f(){std::once_flag a;std::once_flag b(a);return 0;}', 'cpp.use-of-deleted-function'),
    ('#include <shared_mutex>\nint f(){std::shared_mutex m;std::shared_mutex n(m);return 0;}', 'cpp.use-of-deleted-function'),
    ('#include <vector>\nint f(const std::vector<int> &v){v.push_back(1);return 0;}', 'cpp.no-viable-overload'),
    ('#include <vector>\nint f(const std::vector<int> &v){v[0]=1;return 0;}', 'cpp.const-assignment'),
    ('#include <vector>\nint f(std::vector<int> *v){v->push_back("a");return 0;}', 'cpp.no-viable-overload'),
    ('#include <vector>\nint f(std::vector<int*> *v){v->push_back(3);return 0;}', 'cpp.no-viable-overload'),
)
GAPS = (
    ('#include <mutex>\nint f(){std::timed_mutex m;m.lock();return 0;}', 'cpp.undeclared'),
    ('#include <shared_mutex>\nint f(){std::shared_timed_mutex m;m.lock();return 0;}', 'cpp.undeclared'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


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


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output


def test_unused_library_members_add_no_references(owned_only):
    # pcc's own Linux C library has no pthread_rwlock functions.
    source = '#include <mutex>\n#include <shared_mutex>\n#include <vector>\nint cpp_test_entry(){return 42;}'
    from pcc.backend.elf_x86_64 import parse_relocatable
    data, = compile_host_cpp(units(source, 'x86_64-unknown-linux-gnu')).objects
    assert not [item.name for item in parse_relocatable(data).symbols if 'pthread' in item.name or 'mutex' in item.name]


def test_global_mutex_uses_static_layout_and_real_lock_operations():
    for target, words in (
        ('x86_64-unknown-linux-gnu', (0, 0, 0, 0, 0)),
        ('arm64-apple-darwin', (0x32AAABA7, 0, 0, 0, 0, 0, 0, 0)),
    ):
        ir = unit_ir(units(GLOBAL_MUTEX, target)[0][1], target)
        definition, = (line for line in ir.splitlines() if line.startswith('@m = global '))
        assert definition.endswith('{ ' + ', '.join(f'i64 {word}' for word in words) + ' }')
        assert '@llvm.global_ctors' not in ir
        assert 'call i32 (ptr) @pthread_mutex_lock(' in ir
        assert 'call i32 (ptr) @pthread_mutex_trylock(' in ir
        assert 'call i32 (ptr) @pthread_mutex_unlock(' in ir
        assert 'call void (ptr) @_ZNSt5mutex4lockEv(' in ir
        assert 'call void (ptr) @_ZNSt5mutex6unlockEv(' in ir
        assert 'call void (ptr, ptr) @_ZNSt10lock_guardISt5mutexEC1ERS0_(' in ir
        assert 'call void (ptr) @_ZNSt10lock_guardISt5mutexED1Ev(' in ir


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=('linux',), machines=('x86_64', 'amd64'),
                      probe=lambda: bool(os.environ.get('PCC_RUNTIME_ARCHIVE')))
def test_global_mutex_runs_with_owned_linux_thread_provider(tmp_path, monkeypatch):
    # The ordinary stable-artifact helper deliberately traps library calls.
    # Execute only with the strictly admitted real runtime, never a lock stub.
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from tests.owned_runtime_c_fixture import admitted_runtime
    from scripts.bootstrap_platform import dependency_receipt

    archive = admitted_runtime()
    source = GLOBAL_MUTEX + '\nint main(){return cpp_test_entry();}\n'
    path = tmp_path / 'global_mutex.cpp'
    path.write_text(source)
    executable = tmp_path / 'global_mutex'
    target = 'x86_64-unknown-linux-gnu'
    with monkeypatch.context() as guard:
        guard.setenv('PCC_RUNTIME_ARCHIVE', str(archive))
        guard.setenv('PCC_SELF_LINK', 'pcc')
        guard.setenv('PCC_SELF_OBJ', 'pcc')
        guard.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('external compile/link'))
        evaluator = CEvaluator(backend='self', target_triple=target)
        compiled = evaluator.compile_translation_units(
            [TranslationUnit(path.name, str(path), source)],
            use_system_cpp=False, use_compile_cache=False)
        evaluator.emit_executable(compiled, str(executable), link_args=[str(archive)])
    dependency_receipt(executable)
    run = subprocess.run([str(executable)], capture_output=True, timeout=10)
    assert (run.returncode, run.stdout, run.stderr) == (42, b'', b'')
