"""<mutex>, <shared_mutex> and <vector>.

N4659 [thread.mutex.class], [thread.lock.guard], [thread.sharedmutex.class],
[vector]. The locks are the platform's pthread objects. A vector holds
trivially copyable elements other than bool; NumPy's stringdtype_ufuncs.cpp
keeps `unsigned char *` in one. GAPS are valid C++17 that stays diagnosed, also
where a header lacks the name; INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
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
#ifdef __clang__  // The reference compiler has the system header.
#include <pthread.h>
#else
extern "C" {
typedef void *pthread_t;
typedef void *(*start_type)(void *);
int pthread_create(pthread_t *, const void *, start_type, void *);
int pthread_join(pthread_t, void **);
}
#endif
struct Shared { std::mutex *m; std::shared_mutex *s; long a, b; int bad; };
extern "C" void *work(void *arg) {
  Shared *x = (Shared *)arg;
  for (int i = 0; i < 20000; ++i) {
    { std::mutex &m = *x->m; std::lock_guard<std::mutex> g(m); x->a += 1; x->b += 1; }
    if (i % 4 == 0) { x->s->lock(); x->bad += x->a < 0; x->s->unlock(); }
    else { x->s->lock_shared(); x->s->unlock_shared(); }
  }
  return nullptr;
}
int cpp_test_entry() {
  std::mutex m; std::shared_mutex *s = new (std::nothrow) std::shared_mutex();
  Shared x = {&m, s, 0, 0, 0};
  pthread_t t[4];
  for (int i = 0; i < 4; ++i) pthread_create(&t[i], nullptr, work, &x);
  for (int i = 0; i < 4; ++i) pthread_join(t[i], nullptr);
  int r = x.a == 80000 && x.b == 80000 && !x.bad;
  m.lock(); r = r * 2 + !m.try_lock(); m.unlock(); r = r * 2 + m.try_lock(); m.unlock();
  s->lock_shared(); r = r * 2 + !s->try_lock(); r = r * 2 + s->try_lock_shared(); s->unlock_shared(); s->unlock_shared();
  r = r * 2 + s->try_lock(); r = r * 2 + !s->try_lock_shared(); s->unlock();
  { std::lock_guard<std::shared_mutex> g(*s); r = r * 2 + !s->try_lock_shared(); }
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
)
# Trapping stand-ins for what the programs call outside the unit: the static Linux link has no C or C++ library.
LIBRARY = '.intel_syntax noprefix\n.text\n' + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_Znwm', '_ZnwmRKSt9nothrow_t', '_ZnamRKSt9nothrow_t', '_Znam', '_ZdlPv', '_ZdlPvm', '_ZdaPv', '_ZdaPvm',
    '_ZSt7nothrow', 'abort', 'pthread_create', 'pthread_join', 'pthread_mutex_destroy', 'pthread_mutex_lock',
    'pthread_mutex_trylock', 'pthread_mutex_unlock', 'pthread_rwlock_destroy', 'pthread_rwlock_rdlock',
    'pthread_rwlock_tryrdlock', 'pthread_rwlock_trywrlock', 'pthread_rwlock_unlock', 'pthread_rwlock_wrlock',
))
ADMITTED = (
    '#include <vector>\nint f(){std::vector<int> v{};return v.size();}',
    '#include <initializer_list>\n#include <vector>\nint f(std::initializer_list<int> x){std::vector<int> v(x);return v.size()+x.size();}',
    '#include <vector>\nint f(){std::vector<int> v;std::vector<int> w(v);return 0;}',
    '#include <vector>\nint f(){std::vector<int> v,w;w=v;return 0;}',
    '#include <mutex>\nint f(){std::mutex m;m.lock();bool b=m.try_lock();m.unlock();return b;}',
    '#include <mutex>\nint f(std::mutex *p){std::lock_guard<std::mutex> g(*p);return 0;}',
    '#include <mutex>\n#include <shared_mutex>\nint f(){std::shared_mutex m;std::lock_guard<std::shared_mutex> g(m);return 0;}',
    '#include <mutex>\nint f(std::mutex &m){std::lock_guard<std::mutex> g(m);return 0;}',
    '#include <shared_mutex>\nint f(){std::shared_mutex m;m.lock_shared();m.unlock_shared();return m.try_lock();}',
    '#include <vector>\nint f(){std::vector<int> v;v.push_back(3);return v[0]+v.size();}',
    '#include <vector>\nint f(){std::vector<const char*> v(3);return v[0]==nullptr;}',
    '#include <vector>\nstruct P{int a;double b;};int f(){std::vector<P> v;P p={1,2};v.push_back(p);return v.back().a;}',
    '#include <vector>\nint f(const std::vector<int> &v){return v[0]+v.front()+v.back()+*v.data()+*v.begin();}',
)
INVALID = (
    ('#include <mutex>\nint f(){std::mutex m;std::mutex n(m);return 0;}', 'cpp.use-of-deleted-function'),
    ('#include <mutex>\nint f(){std::mutex m,n;m=n;return 0;}', 'cpp.unsupported.class-assignment'),
    ('#include <mutex>\nint f(){std::mutex m;std::lock_guard<std::mutex> g(m);std::lock_guard<std::mutex> h(g);return 0;}', 'cpp.use-of-deleted-function'),
    ('#include <mutex>\nint f(){std::mutex m;std::lock_guard<std::mutex> g=m;return 0;}', 'cpp.unsupported.class-initialization'),
    ('#include <mutex>\nint f(const std::mutex &m){m.lock();return 0;}', 'cpp.no-viable-overload'),
    ('#include <shared_mutex>\nint f(){std::shared_mutex m;std::shared_mutex n(m);return 0;}', 'cpp.use-of-deleted-function'),
    ('#include <vector>\nint f(const std::vector<int> &v){v.push_back(1);return 0;}', 'cpp.no-viable-overload'),
    ('#include <vector>\nint f(const std::vector<int> &v){v[0]=1;return 0;}', 'cpp.const-assignment'),
    ('#include <vector>\nint f(std::vector<int> *v){v->push_back("a");return 0;}', 'cpp.no-viable-overload'),
    ('#include <vector>\nint f(std::vector<int*> *v){v->push_back(3);return 0;}', 'cpp.no-viable-overload'),
)
GAPS = (
    ('#include <mutex>\nstd::mutex m;int f(){m.lock();return 0;}', 'cpp.unsupported.static-class-lifetime'),
    ('#include <mutex>\nint f(){static std::mutex m;m.lock();return 0;}', 'cpp.unsupported.static-initialization-analysis'),
    ('#include <mutex>\nint f(){std::mutex m;std::unique_lock<std::mutex> g(m);return 0;}', 'cpp.undeclared'),
    ('#include <mutex>\nint f(){std::mutex m;std::lock_guard g(m);return 0;}', 'cpp.unsupported.class-templates'),
    ('#include <mutex>\nint f(){std::mutex m;m.lock();std::lock_guard<std::mutex> g(m,std::adopt_lock);return 0;}', 'cpp.undeclared'),
    ('#include <mutex>\nint f(){std::recursive_mutex m;m.lock();return 0;}', 'cpp.undeclared'),
    ('#include <mutex>\nint f(){std::once_flag o;return 0;}', 'cpp.undeclared'),
    ('#include <shared_mutex>\nint f(){std::shared_mutex m;std::shared_lock<std::shared_mutex> g(m);return 0;}', 'cpp.undeclared'),
    ('#include <vector>\nint f(){std::vector<bool> v;return 0;}', 'cpp.static-assertion-failed'),
    ('#include <vector>\nstruct D{~D(){}};int f(){std::vector<D> v;return 0;}', 'cpp.static-assertion-failed'),
    ('#include <vector>\nint f(){std::vector<int> v{3};return v[0];}', 'cpp.unsupported.constructor-list-initialization'),
    ('#include <string>\nint f(){std::string s{"ab",1};return s[0];}', 'cpp.unsupported.constructor-list-initialization'),
    ('#include <vector>\nint f(){std::vector<int> v={1,2};return v[0];}', 'cpp.unsupported.constructor-list-initialization'),
    ('#include <vector>\nint f(){std::vector<int> v;v.emplace_back(1);return v[0];}', 'cpp.no-member'),
    ('#include <vector>\nint f(){std::vector<int> v(3);v.insert(v.begin(),1);return v[0];}', 'cpp.no-member'),
    ('#include <vector>\nint f(){std::vector<int> v(3);for(int x:v)return x;return 0;}', 'cpp.unsupported.range-for'),
    ('#include <vector>\nint f(){std::vector<int> v(3);return v.at(1);}', 'cpp.no-member'),
    ('#include <vector>\nstd::vector<int> v;int f(){return v.size();}', 'cpp.unsupported.static-class-lifetime'),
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
