"""<atomic>, the __atomic builtins and checked arithmetic builtins.

N4659 [atomics.types.operations], [atomics.fences]. NumPy reads and writes
plain objects through `(std::atomic<uint8_t> *)obj` (npy_atomic.h). Every
operation is sequentially consistent, which is at least as strong as the
order a caller names. GAPS are valid C++17 that stays diagnosed; INVALID must
be rejected by both compilers.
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
    ('numpy-atomic-header-shapes', 80071, r'''
extern "C++" {
#include <atomic>
}
static inline unsigned char load8(const unsigned char *obj) { using namespace std; return (unsigned char)atomic_load((const atomic<uint8_t>*)obj); }
static inline void *loadp(const void *obj) { using namespace std; return atomic_load((const atomic<void *>*)obj); }
static inline void store8(unsigned char *obj, unsigned char v) { using namespace std; atomic_store((atomic<uint8_t>*)obj, v); }
static inline void storep(void *obj, void *v) { using namespace std; atomic_store((atomic<void *>*)obj, v); }
int cpp_test_entry() {
  unsigned char b = 200; long x = 0; void *p = &b; int s = load8(&b); store8(&b, 17); s = s * 100 + b; s = s * 2 + (loadp(&p) == &b); storep(&p, &x); return s * 2 + (p == &x);
}
'''),
    ('atomic-members', 64637, r'''
#include <atomic>
static long run() {
  long s = 0; std::atomic<int> a(7); std::atomic<bool> b(false); std::atomic<unsigned char> c(250); std::atomic<long> total(5);
  s += a.load(); a.store(9, std::memory_order_release); s = s * 10 + a.load(std::memory_order_acquire); s = s * 10 + a.exchange(3) + a.load();
  int e = 4; s = s * 2 + a.compare_exchange_strong(e, 8); s = s * 10 + e; s = s * 2 + a.compare_exchange_strong(e, 8) + a.load();
  while (!a.compare_exchange_weak(e, 20)) {} s += e * 3 + a.load(); b.store(true); s = s * 2 + b.load() + b.exchange(false) + b.load();
  s += c.fetch_add(10) + c.load() * 3; s += a.fetch_sub(5) + a.fetch_and(6) + a.fetch_or(9) + a.fetch_xor(3) + a.load();
  std::atomic_signal_fence(std::memory_order_seq_cst); std::atomic_thread_fence(std::memory_order_acquire);
  total.store(8); s += total.load() + total.fetch_add(2); s += total.load() + a.is_lock_free();
  return s;
}
int cpp_test_entry() { return (int)run(); }
'''),
    ('builtins', 33045180, r'''
static int g1 = 1, g2 = 2;
int cpp_test_entry() {
  unsigned char b = 7; bool t = false; short sh = -3; long long l = 10; int *p = &g1; unsigned u = 5;
  long s = __atomic_load_n(&b, __ATOMIC_SEQ_CST);
  __atomic_store_n(&b, 255, __ATOMIC_SEQ_CST); s = s * 10 + (__atomic_load_n(&b, __ATOMIC_ACQUIRE) == 255);
  __atomic_store_n(&t, true, __ATOMIC_RELEASE); s = s * 10 + t + __atomic_exchange_n(&t, false, 5) + t;
  s += __atomic_fetch_add(&sh, 5, __ATOMIC_RELAXED) + sh * 100; s += __atomic_fetch_sub(&l, 3, __ATOMIC_ACQ_REL) + l * 7;
  s += __atomic_fetch_or(&u, 10u, 5) * 3 + u; s += __atomic_fetch_and(&u, 6u, 5) + u; s += __atomic_fetch_xor(&u, 1u, 5) + u;
  int *e = &g2; bool ok = __atomic_compare_exchange_n(&p, &e, &g2, false, 5, 5); s = s * 10 + ok + (e == &g1) * 2 + (p == &g1) * 4;
  ok = __atomic_compare_exchange_n(&p, &e, &g2, false, 5, 5); s = s * 10 + ok + (p == &g2) * 2 + *__atomic_load_n(&p, 2);
  unsigned char x = 254; ok = __atomic_compare_exchange_n(&b, &x, 3, true, 5, 0); s = s * 10 + ok + (x == 255) * 2 + (b == 255) * 4;
  __atomic_thread_fence(5); __atomic_signal_fence(5);
  long long r; int ri; unsigned long long ur;
  s = s * 2 + __builtin_mul_overflow(l, 1LL << 62, &r); s = s * 2 + __builtin_mul_overflow(l, 3LL, &r) + r;
  s = s * 2 + __builtin_add_overflow(2147483647, 1, &ri) + (ri < 0); s = s * 2 + __builtin_sub_overflow(1ull, 2ull, &ur) + (ur == ~0ull);
  s = s * 2 + __builtin_mul_overflow(-4LL, 2LL, &r) + r;
  return (int)s;
}
'''),
    ('operators', 218226723, r'''
#include <atomic>
struct Counter { std::atomic<unsigned> version_{0}; }; std::atomic<int> g{5}; std::atomic<bool> flag{false}; std::atomic<long> *at() { static std::atomic<long> v{100}; return &v; }
int cpp_test_entry() { Counter c; Counter *p = &c; ++p->version_; p->version_++; unsigned a = p->version_--; int r = int(a) * 10 + int(p->version_); r = r * 10 + (g += 3); r = r * 10 + (g -= 6); g = 6; r = r * 10 + (g &= 3); g |= 4; r = r * 10 + g; g ^= 1; r = r * 10 + g--; flag = true; if (flag) r = r * 10 + 1; long k = (*at() = 7); return r * 10 + int(k) + int(--*at()); }
'''),
    ('object-values', 61713, r'''
#include <atomic>
#include <type_traits>
#include <utility>
struct N { std::atomic<int> n; N() : n(3) {} }; int take(int v) { return v * 2; } typedef std::atomic<int> A;
static_assert(!std::is_copy_constructible<A>::value && !std::is_copy_assignable<A>::value, ""); static_assert(std::is_same<decltype(std::declval<A &>()++), int>::value, ""); static_assert(noexcept(std::declval<A &>().load()) && noexcept(++std::declval<A &>()), "");
int cpp_test_entry() { N n; int r = take(n.n); r = r * 10 + (n.n == 3); int x = n.n + 4; r = r * 10 + x; int *q; int cells[4] = {1, 2, 3, 4}; std::atomic<int *> w{cells}; q = w; w = cells + 2; return r * 100 + *q * 10 + *w.load(); }
'''),
    ('new-values-wrap', 6331, r'''
#include <atomic>
#include <climits>
int cpp_test_entry() { std::atomic<int> i{INT_MAX}; int a = ++i; std::atomic<signed char> c{127}; signed char b = (c += 2); std::atomic<unsigned char> u{0}; unsigned char d = --u; std::atomic<short> s{SHRT_MIN}; short e = (s -= 1); std::atomic<long long> l{LLONG_MAX}; bool f = ++l == LLONG_MIN; int plain = 7; int g = __atomic_xor_fetch(&plain, 2, 5) * 10 + __atomic_or_fetch(&plain, 8, 5); return (a == INT_MIN) + (b == -127) * 2 + (d == 255) * 4 + (e == SHRT_MAX) * 8 + f * 16 + g * 100; }
'''),
    ('pointer-arithmetic', 247554567, r'''
#include <atomic>
#include <type_traits>
struct Wide { long a, b, c; }; static_assert(std::is_same<std::atomic<Wide *>::difference_type, std::ptrdiff_t>::value, ""); static int at(int *p, int *base) { return int(p - base); } static void *erase(std::atomic<void *> &v, void *n) { void *old = v; v = n; return old; }
int cpp_test_entry() { int c[10] = {}; std::atomic<int *> p{c + 2}; int r = at(p++, c); r = r * 10 + at(++p, c); r = r * 10 + at(p += 3, c); r = r * 10 + at(p -= 2, c); r = r * 10 + at(p--, c); r = r * 10 + at(--p, c); r = r * 10 + at(p.fetch_add(4), c); r = r * 10 + at(std::atomic_fetch_sub(&p, 5), c); int *seen = c; r = r * 10 + p.compare_exchange_strong(seen, c + 9) + at(seen, c); Wide w[3] = {{1, 2, 3}, {4, 5, 6}, {7, 8, 9}}; std::atomic<Wide *> q{w}; ++q; long mid = q.load()->b; q += 1; std::atomic<const int *> k{c}; ++k; std::atomic<void *> v{c}; bool same = erase(v, w) == c && v.load() == w; return r + int(mid) + int((*q).c) * 10 + (k == c + 1) * 100 + same * 1000; }
'''),
    ('extern-array', 112, r'''
#include <array>
#include <atomic>
struct Item { int k; }; extern std::array<std::atomic<const Item *>, 3> registry; struct Registrar { Registrar(int i, const Item *p) { registry[i].store(p); } }; const Item *get(int i) { auto p = registry[i].load(); return p; } std::array<std::atomic<const Item *>, 3> registry; static Item one{11}; static Registrar reg(1, &one);
int cpp_test_entry() { return get(1)->k * 10 + (get(0) == nullptr) + (get(2) == nullptr); }
'''),
    ('two-orders-and-enumerations', 51161401, r'''
#include <atomic>
struct T { int v; }; enum class E { a, b }; int cpp_test_entry() { std::atomic<T *> p{nullptr}; T x{4}, y{5};
  T *old = nullptr;
  bool a = p.compare_exchange_strong(old, &x, std::memory_order_release, std::memory_order_acquire);
  bool b = p.compare_exchange_weak(old, &y, std::memory_order_acq_rel); int r = p.load()->v;
  T *q = p.exchange(&y, std::memory_order_acq_rel); std::atomic<int> n{1}; int e = 1;
  bool c = n.compare_exchange_strong(e, 6, std::memory_order_release, std::memory_order_relaxed);
  std::atomic<E> f{E::a}; E g = E::a;
  bool d = f.compare_exchange_strong(g, E::b, std::memory_order_seq_cst, std::memory_order_acquire);
  return a + b * 10 + r * 100 + (q == &x) * 1000 + n * 10000 + c * 100000 + d * 1000000 + p.load(std::memory_order_acquire)->v * 10000000; }
'''),
    ('free-functions', 9010593, r'''
#include <atomic>
std::atomic<int> a{1}; int cpp_test_entry() { int e = 1, r = 0; r += std::atomic_compare_exchange_strong(&a, &e, 5);
  r = r * 10 + std::atomic_compare_exchange_strong_explicit(&a, &e, 6, std::memory_order_acq_rel, std::memory_order_acquire); r = r * 10 + e; while (!std::atomic_compare_exchange_weak(&a, &e, 9)) {} r = r * 10 + a.load(); while (!std::atomic_compare_exchange_weak_explicit(&a, &e, 3, std::memory_order_release, std::memory_order_relaxed)) {} return r * 10 + a + e * 1000000; }
'''),
    ('classes-and-flags', 3922892, r'''
#include <atomic>
struct P {
  unsigned long bits;
  constexpr explicit P(unsigned long b) : bits(b) {}
  int low() const { return int(bits & 7); }
};
struct S3 {
  unsigned char c[3];
};
struct S2 {
  char a, b;
};
struct F {
  float x, y;
};
union U {
  int i;
  float f;
};
enum class Kind : unsigned char { a, b };
struct S5 {
  int a;
  char b;
};
std::atomic<P> gp{P(5)};
std::atomic<Kind> gk{Kind::b};
std::atomic<int> gi{41};
std::atomic_flag flag = ATOMIC_FLAG_INIT;
int early = gp.load().low() * 10 + gi;
template <class T>
struct Holder {
  std::atomic<T> v;
  constexpr Holder(T t) : v(t) {}
};
Holder<P> hold(P(6));
int cpp_test_entry() {
  int r = early * 3 + int(gk.load()) + hold.v.load(std::memory_order_acquire).low();
  P e(5);
  r = r * 3 + gp.compare_exchange_strong(e, P(9)) + gp.load().bits;
  r = r * 3 + gp.compare_exchange_strong(e, P(1)) * 100 + int(e.bits);
  r += int(gp.exchange(P(3)).bits);
  gp = P(12);
  r += int(P(gp).bits);
  std::atomic<S3> s3{S3{{1, 2, 3}}};
  S3 x = s3.load();
  x.c[1] = 9;
  s3.store(x, std::memory_order_release);
  x = s3;
  r = r * 3 + x.c[0] + x.c[1] * 2 + x.c[2] * 3;
  std::atomic<S2> s2{S2{1, 2}};
  S2 y = s2.exchange({3, 4});
  r = r * 3 + y.a + y.b * 2 + s2.load().b;
  std::atomic<F> f{F{1.5f, 2.5f}};
  F g = f.load();
  r += int(g.x * g.y * 4);
  std::atomic<U> u{U{7}};
  r += u.load().i;
  std::atomic<S5> s5{S5{4, 5}};
  r = r * 3 + s5.load().a + s5.load().b;
  S5 z = s5.load();
  r += s5.compare_exchange_weak(z, S5{6, 7}, std::memory_order_acq_rel, std::memory_order_relaxed) ? 0 : 1;
  r = r * 2 + flag.test_and_set();
  r = r * 2 + flag.test_and_set();
  flag.clear();
  r = r * 2 + std::atomic_flag_test_and_set(&flag);
  gi += 3;
  gi++;
  r += gi.fetch_or(64) + gi;
  r += std::atomic_fetch_and(&gi, 15) + std::atomic_exchange_explicit(&gi, 8, std::memory_order_relaxed);
  r = r * 7 + sizeof(std::atomic<S3>) + sizeof(std::atomic<S2>) * 2 + sizeof(std::atomic<P>) * 3 +
      alignof(std::atomic<F>) * 5 + sizeof(std::atomic<S5>) * 11;
  return r + ATOMIC_INT_LOCK_FREE;
}
'''),
)
ADMITTED = (
    '#include <atomic>\nint f(){static std::atomic<int> g; return g.load();}',
    '#include <atomic>\nstd::atomic<int> g; int f(){return g.load();}',
    'int f(const int *p){return __atomic_load_n(p,5);}',
    'int f(int a,int b,int *r){return __builtin_mul_overflow(a,b,r);}',
    '#include <atomic>\nint f(std::atomic<int> *p){return *p;}',
    '#include <atomic>\nint f(std::atomic<int> *p){return *p=3;}',
    '#include <atomic>\nint f(std::atomic<int> *p){return ++*p;}',
    '#include <atomic>\nint *f(std::atomic<int *> *p){return ++*p;}',
)
INVALID = (
    ('#include <atomic>\nint *f(std::atomic<int *> *p){return *p+=p->load();}', 'cpp.no-viable-overload'),
    ('#include <atomic>\nbool f(std::atomic<bool> *p){return ++*p;}', 'cpp.invalid-conversion'),
    ('#include <atomic>\nint f(const std::atomic<int> *p){return ++*p;}', 'cpp.no-viable-overload'),
    ('#include <atomic>\nint f(){std::atomic<int> a(1); std::atomic<int> b=a; return b.load();}', 'cpp.use-of-deleted-function'),
    ('#include <atomic>\nint f(){std::atomic<int> a(1),b(2); a=b; return b.load();}', 'cpp.use-of-deleted-function'),
    ('#include <atomic>\nint f(){std::atomic<int> a(1); return a.__value;}', 'cpp.member-access'),
    ('#include <atomic>\nint f(){const std::atomic<int> a(1); a.store(2); return 0;}', 'cpp.no-viable-overload'),
    ('#include <atomic>\nint f(const int *p){return std::atomic_load(p);}', 'cpp.no-viable-overload'),
    ('#include <atomic>\nbool f(std::atomic<bool> *p){return p->fetch_add(true);}', 'cpp.invalid-conversion'),
    ('#include <atomic>\nint f(std::atomic<int> *p){long e=1; return p->compare_exchange_strong(e,2);}', 'cpp.no-viable-overload'),
    ('int f(const int *p){__atomic_store_n(p,1,5);return 0;}', 'cpp.const-assignment'),
    ('int f(float *p){return __atomic_load_n(p,5);}', 'cpp.unsupported.atomic-objects'),
    ('int f(int *p){return __atomic_load_n(p);}', 'cpp.no-matching-function'),
    ('int f(int p){return __atomic_load_n(p,5);}', 'cpp.invalid-conversion'),
    ('int f(void *p){return __atomic_load_n(p,5)!=0;}', 'cpp.invalid-conversion'),
    ('int f(int *p,int *q){return __atomic_exchange_n(p,q,5);}', 'cpp.invalid-conversion'),
    ('int f(int *p,short *q){return __atomic_compare_exchange_n(p,q,1,0,5,5);}', 'cpp.invalid-conversion'),
    ('int f(int a,int b,const int *r){return __builtin_mul_overflow(a,b,r);}', 'cpp.const-assignment'),
    ('int f(int a,int b,float *r){return __builtin_mul_overflow(a,b,r);}', 'cpp.invalid-conversion'),
    ('int f(int a,int b){return __builtin_mul_overflow(a,b);}', 'cpp.no-matching-function'),
    ('int f(float a,int b,int *r){return __builtin_mul_overflow(a,b,r);}', 'cpp.invalid-conversion'),
)
GAPS = (
    ('#include <atomic>\nstruct P{long a,b;};int f(std::atomic<P> *p){return p->load().a;}', 'cpp.static-assertion-failed'),
    ('int f(int a,long b,int *r){return __builtin_mul_overflow(a,b,r);}', 'cpp.unsupported.builtin-overflow'),
    ('int f(short a,short b,short *r){return __builtin_mul_overflow(a,b,r);}', 'cpp.unsupported.builtin-overflow'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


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
