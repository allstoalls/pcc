"""The 128-bit integers of GCC and Clang in C++.

GCC manual, "128-bit Integers"; Itanium C++ ABI 5.1.5.2 (`n` and `o`).
`__int128` is an extended integer type whose rank is above that of `long long`.
The expected values come from the reference compiler.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

TRACE = '''static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
'''
PROGRAMS = (
    ('arithmetic', 190474, TRACE + r'''using U = unsigned __int128;
using I = __int128;
static int fold(U v) {
  unsigned long long h = (unsigned long long)(v >> 64), l = (unsigned long long)v;
  return (int)((h * 31 + l * 17 + (h >> 32) + (l >> 32)) % 100003);
}

int cpp_test_entry() {
  volatile unsigned long long a = ~0ULL, b = 0x123456789abcdefULL;
  U x = (U)a * b, y = x + a;
  y += x; y -= 3; y *= 7; y ^= x; y |= 1; y &= ~(U)16;
  note(fold(y)); note(fold(y / b)); note(fold(y % b)); note(fold(y << 5)); note(fold(y >> 70));
  note(fold(~y)); note(fold(-y)); note(!y); note(y ? 1 : 2);
  volatile long long s = -70000000001LL;
  I n = s;
  n *= 1000000007; n *= 1000000009;
  note(n < 0); note((n >> 100) == -1); note(fold(n / 13)); note(fold(n % 1000003)); note(fold(-n));
  I i = -1;
  U u = 0;
  u--; i++;
  note(u == ~(U)0); note(i-- == 0); note(i == -1);
  unsigned long long high = 3, low = 5;
  note((int)((unsigned long long)(((U)high << 64 | low) >> 1) >> 60));
  return trace;
}
'''),
    ('calls', 7012, TRACE + r'''using U = unsigned __int128;
using I = __int128;
static int fold(U v) {
  unsigned long long h = (unsigned long long)(v >> 64), l = (unsigned long long)v;
  return (int)((h * 31 + l * 17 + (h >> 32) + (l >> 32)) % 100003);
}

int f(int) { return 1; }
int f(long) { return 2; }
int f(I) { return 3; }
int f(U) { return 4; }
int f(double) { return 5; }
struct P { U v; };
struct Q { int a; U v; };
P make(U a) { return {a + 1}; }
Q make(int a, U v) { return {a, v}; }
int use(int a, P p, int b, Q q) { return a + fold(p.v) + b + q.a + fold(q.v); }
int many(int a, U x, int b, I y, int c, int d, U z, int e, U w) {
  return a + fold(x) * 2 + b + fold(y) * 3 + c + d * 5 + fold(z) * 7 + e + fold(w) * 11;
}
extern "C" int _Z1gnPoRKn(I, U *, const I &);
int g(I a, U *b, const I &c) { return (int)(a + (I)*b + c); }
int cpp_test_entry() {
  I i = 1; U u = 1;
  note(f(i)); note(f(u)); note(f(i + 1)); note(f(u + i)); note(f(i + 1L)); note(f(i + 1.0));
  U v = ((U)7 << 80) + 9;
  note(use(1, make(v), 2, make(3, v * v)));
  note(many(1, v, 2, -(I)v, 3, 4, v * 3, 5, v * 5));
  note(_Z1gnPoRKn(20, &u, 21));
  return trace;
}
'''),
    ('constants', 624176, TRACE + r'''using U = unsigned __int128;
using I = __int128;
static int fold(U v) {
  unsigned long long h = (unsigned long long)(v >> 64), l = (unsigned long long)v;
  return (int)((h * 31 + l * 17 + (h >> 32) + (l >> 32)) % 100003);
}

constexpr U big = ((U)0x0123456789abcdefULL << 64) | 0xfedcba9876543210ULL;
constexpr U square(U x) { return x * x + 1; }
constexpr U s = square(big);
constexpr I negative = -(I)big;
struct K { U v; I w; int t; };
constexpr K k{s, negative, 3};
static const U table[3] = {big, s, (U)negative};
template <U N> struct Holds { static int get() { return fold(N); } };
enum class E : I { a = 1 };
static_assert(s != big && negative < 0 && (big >> 64) == 0x0123456789abcdefULL);
int cpp_test_entry() {
  note(fold(big)); note(fold(s)); note(fold(negative)); note(fold(k.v)); note(fold(k.w)); note(k.t);
  for (U x : table) note(fold(x));
  note(Holds<big>::get()); note(sizeof(E) + (int)E::a);
  U a = ((U)1 << 64) + 2;
  switch (a) {
    case 2: note(1); break;
    case ((U)1 << 64) + 2: note(2); break;
    default: note(3);
  }
  return trace;
}
'''),
    ('templates', 264504, TRACE + r'''using U = unsigned __int128;
using I = __int128;
static int fold(U v) {
  unsigned long long h = (unsigned long long)(v >> 64), l = (unsigned long long)v;
  return (int)((h * 31 + l * 17 + (h >> 32) + (l >> 32)) % 100003);
}

template <class T> struct W { T v; T twice() const { return v + v; } };
template <class T> T add(T a, T b) { return a + b; }
template <class T> int bits() { return sizeof(T) * 8; }
template <> int bits<U>() { return 7; }
template <class T> struct Is { static constexpr int value = 0; };
template <> struct Is<I> { static constexpr int value = 5; };
template <class T> auto word(T v) -> decltype(v >> 64) { return v >> 64; }
int cpp_test_entry() {
  W<U> w{(U)3 << 100};
  note(fold(add(w.twice(), (U)4))); note(bits<U>()); note(bits<I>()); note(Is<I>::value); note(Is<U>::value);
  note((int)(word(w.v) >> 36));
  return trace;
}
'''),
    ('names-and-casts', 203532, TRACE + r'''using U = unsigned __int128;
using I = __int128;
static int fold(U v) {
  unsigned long long h = (unsigned long long)(v >> 64), l = (unsigned long long)v;
  return (int)((h * 31 + l * 17 + (h >> 32) + (l >> 32)) % 100003);
}

#include <cstdint>
typedef __uint128_t uint128;
int cpp_test_entry() {
  __uint128_t a = __uint128_t(5) << 65;
  __int128_t b(-3);
  auto c = static_cast<uint128>(b);
  const __int128_t &r = b;
  unsigned __int128 *p = &a;
  signed __int128 d = b;
  *p += static_cast<uint64_t>(r + 4);
  note((int)(a >> 65)); note((int)(uint64_t)a); note(c > a); note(d == b); note(sizeof(__int128_t)); note(alignof(U));
  bool any = a;
  I t = true;
  note(any); note((int)t);
  return trace;
}
'''),
    ('floating', 59809, TRACE + r'''using U = unsigned __int128;
using I = __int128;
static int fold(U v) {
  unsigned long long h = (unsigned long long)(v >> 64), l = (unsigned long long)v;
  return (int)((h * 31 + l * 17 + (h >> 32) + (l >> 32)) % 100003);
}

int cpp_test_entry() {
  volatile double d = 1.5e30;
  U u = (U)d;
  I n = (I)-d;
  double back = (double)u;
  float f = (float)n;
  note(fold(u)); note(fold(n)); note(back == 1.5e30); note(f < -1e29f);
  U m = ~(U)0;
  note((double)m > 3.4e38); note((int)(long double)(U)12); note((bool)(m << 127));
  I a = 3;
  auto s = a + 1.5f;
  auto t = a * 2.5;
  note((int)s); note((int)t); note(sizeof(s)); note(sizeof(t));
  return trace;
}
'''),
    ('checked-operations', 874150, TRACE + r'''using U = unsigned __int128;
using I = __int128;
static int fold(U v) {
  unsigned long long h = (unsigned long long)(v >> 64), l = (unsigned long long)v;
  return (int)((h * 31 + l * 17 + (h >> 32) + (l >> 32)) % 100003);
}

int cpp_test_entry() {
  U a = ~(U)0, r;
  I s;
  unsigned long long o;
  note(__builtin_add_overflow(a, (U)1, &r)); note(r == 0);
  note(__builtin_mul_overflow((I)a, (I)5, &s)); note(s == -5);
  note(__builtin_mul_overflow(a, (U)2, &r)); note(fold(r));
  note(__builtin_sub_overflow((U)1, (U)2, &r)); note(fold(r));
  note(__builtin_sub_overflow((I)((U)1 << 127), (I)1, &s)); note(fold(s));
  note(__builtin_add_overflow(~0ULL, 1ULL, &o)); note((int)o);
  return trace;
}
'''),
    ('library', 926092, TRACE + r'''using U = unsigned __int128;
using I = __int128;
static int fold(U v) {
  unsigned long long h = (unsigned long long)(v >> 64), l = (unsigned long long)v;
  return (int)((h * 31 + l * 17 + (h >> 32) + (l >> 32)) % 100003);
}

#include <algorithm>
#include <functional>
#include <limits>
#include <type_traits>
#include <vector>
static_assert(std::is_integral<I>::value && std::is_unsigned<U>::value && std::is_signed<I>::value);
static_assert(!std::is_signed<U>::value && std::is_same<std::make_unsigned<I>::type, U>::value);
static_assert(std::is_same<std::make_signed<const U>::type, const I>::value && std::is_arithmetic<U>::value);
static_assert(std::numeric_limits<U>::max() == ~(U)0 && std::numeric_limits<I>::min() < 0);
int cpp_test_entry() {
  note((int)(std::numeric_limits<U>::max() >> 123)); note((int)((U)std::numeric_limits<I>::min() >> 125));
  note(std::numeric_limits<U>::digits10); note(std::numeric_limits<I>::digits); note(std::numeric_limits<U>::is_modulo);
  std::vector<U> v;
  for (int i = 0; i < 9; ++i) v.push_back((U)(i * 7 % 9) << 70);
  std::sort(v.begin(), v.end());
  note((int)(v[5] >> 70)); note(std::hash<I>()(5) == std::hash<I>()(5));
  return trace;
}
'''),
)
INVALID = (
    ('unsigned long __int128 x;', 'cpp.invalid-type'),
    ('int f(__int128); int f(__int128) { return 1; } int f(signed __int128) { return 2; }', 'cpp.redefinition'),
    ('__int128 x = 1; unsigned long long y{x};', 'cpp.narrowing-conversion'),
)
GAPS = (
    ('struct B { unsigned __int128 a : 70; };', 'cpp.unsupported.classes'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp', cpp_args=['-std=c++17'])),)


def parse(source, target='arm64-apple-darwin'):
    return CppParser(target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))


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


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(row[0], False) for row in INVALID] + [(row[0], True) for row in GAPS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
