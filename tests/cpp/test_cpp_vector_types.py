"""The vector types of GCC and Clang in C++.

GCC manual, "Using Vector Instructions through Built-in Functions". A typedef or
alias with `vector_size` names a vector of integers or floating-point numbers,
whose operators act on each element. BoringSSL writes its constant-time copies
and two-way Keccak so. The expected values come from the reference compiler.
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
    ('operators', 267329, TRACE + r'''#define VECTOR(name, type, bytes) typedef type name __attribute__((vector_size(bytes)))
VECTOR(sc, signed char, 16); VECTOR(uc, unsigned char, 16); VECTOR(ss, short, 16); VECTOR(us, unsigned short, 16);
VECTOR(si, int, 16); VECTOR(ui, unsigned, 16); VECTOR(sl, long long, 16); VECTOR(ul, unsigned long long, 32);
VECTOR(vf, float, 16); VECTOR(vd, double, 16);
template <class V> void show(const V &v) {
  const unsigned char *p = reinterpret_cast<const unsigned char *>(&v);
  for (unsigned i = 0; i < sizeof(v); i++) note(p[i]);
}
template <class V> void integers() {
  V a, b;
  const int n = sizeof(V) / sizeof(a[0]);
  for (int i = 0; i < n; i++) { a[i] = (i - 3) * 77; b[i] = i % 5 + 1; }
  show(a + b); show(a - b); show(a * b); show(a / b); show(a % b); show(a << b); show(a >> b);
  show((a & b) | (a ^ ~b)); show(-a); show(+a);
  show(2 * a + 1);
  a += b; a <<= 1; a ^= b; a |= 2; a &= ~b; a -= 1; a *= b; a /= b; a %= 7; a >>= 1;
  show(a);
  show(a < b); show(a <= b); show(a > b); show(a >= b); show(a == b); show(a != b);
}
template <class V> void floats() {
  V a = {1.5, -2.25}, b = {0.5, 4};
  show(a + b); show(a - b * 2); show(a / b); show(-a); show(a < b); show(a != a);
  a *= b; a[1] += 0.5; show(a);
}
int cpp_test_entry() {
  integers<sc>(); integers<uc>(); integers<ss>(); integers<us>(); integers<si>(); integers<ui>(); integers<sl>();
  integers<ul>();
  floats<vf>(); floats<vd>();
  note(sizeof(ul)); note(alignof(si)); note(sizeof(sc) / sizeof(char));
  return trace;
}
'''),
    ('values', 493034, TRACE + r'''typedef int v4 __attribute__((vector_size(16)));
using u4 = unsigned __attribute__((vector_size(16)));
typedef long long v2 __attribute__((__vector_size__(16)));
static int fold(v4 v) { return v[0] + 3 * v[1] + 5 * v[2] + 7 * v[3]; }
static v4 twice(v4 v) { return v + v; }
v4 global = {1, 2, 3};
static const v4 table[2] = {{4, 5}, {6, 7, 8, 9}};
struct Pair { char tag; v4 v; v4 w = {9, 8, 7, 6}; int sum() const { return fold(v) + fold(w); } };
struct Box { v4 v; explicit Box(v4 x) : v(x) {} Box(const Box &) = default; Box &operator=(const Box &) = default; };
static int which(v4) { return 1; }
static int which(u4) { return 2; }
static int which(v2) { return 3; }
static int which(int) { return 4; }
template <class T> struct Name { static const int value = 0; };
template <> struct Name<v4> { static const int value = 1; };
template <> struct Name<v2> { static const int value = 2; };
template <class T> int deduced(T *) { return Name<T>::value; }
static int next(int k) { static int n; return n += k; }
v4 late = twice(global), later = {next(3), 4, next(5)};
struct Holder { static const v4 shared; };
const v4 Holder::shared = {3, 1, 4, 1};
int cpp_test_entry() {
  v4 empty = {}, some{1, 2}, copy = some, made = (v4){5, 6, 7, 8};
  note(fold(empty)); note(fold(some)); note(fold(copy)); note(fold(made)); note(fold(v4{3})); note(fold(v4()));
  note(fold(global)); global = twice(global); note(fold(global)); note(fold(table[0])); note(fold(table[1]));
  Pair p{'x', {1, 2, 3, 4}}; note(sizeof(Pair)); note(p.sum()); p.w[2] = 40; p.v = p.w; note(p.sum());
  Box b(made), c(b); c.v[0]++; b = c; note(fold(b.v)); note(b.v[0]--); note(fold(b.v));
  v4 *q = new v4{1, 1, 1, 1}; (*q)[3] = 11; *q += 1; note(fold(*q)); delete q; q = new v4(); note(fold(*q)); delete q; q = new v4(made); note(fold(*q)); delete q;
  const v4 fixed = {2, 4, 6, 8}; int i = 1; note(fixed[i++]); note(fixed[i]); note(twice(fixed)[3]);
  u4 u = (u4)fixed; note(which(fixed)); note(which(u)); note(which((v2)u)); note(which(u[0])); note(which(fixed < 5));
  v2 wide = (v2)fixed; note((int)(wide[0] >> 32)); note(fold((v4)wide)); note(fold(static_cast<v4>(u)));
  note(deduced(&made)); note(deduced(&wide)); note(deduced(&i));
  v4 &r = made; r[0] = 100; note(made[0]); v4 picked = i > 1 ? made : empty; note(fold(picked));
  int plain[4] = {1, 2, 3, 4}; v4 loaded; __builtin_memcpy(&loaded, plain, 16); note(fold(loaded));
  auto lambda = [made](int k) { return made[k]; }; note(lambda(2));
  v4 four = {b.v}; note(fold(four)); static const v4 kept = {i, 2}; note(fold(kept)); static v4 none; note(fold(none));
  note(fold(late)); note(fold(later)); note(fold(Holder::shared));
  return trace;
}
'''),
    ('unaligned', 741847, TRACE + r'''typedef unsigned char uint8_t;
typedef unsigned long size_t;
typedef unsigned long long v2u64 __attribute__((vector_size(16)));
static inline void rotate(unsigned long long *x, int shift) { *x = (*x << shift) | (*x >> ((-shift) & 63)); }
static inline void rotate_two(v2u64 *x, int shift) { *x = (*x << shift) | (*x >> ((-shift) & 63)); }
template <typename U64, void (*rotl)(U64 *value, int shift)>
static inline void mix(U64 state[5], int rounds = 3) {
  static const unsigned long long constants[3] = {0x8000000080008081, 0x8082, 0x800000000000808a};
  for (int round = 0; round < rounds; round++) {
    U64 c[5];
    for (int x = 0; x < 5; x++) c[x] = state[x] ^ state[(x + 2) % 5];
    for (int x = 0; x < 5; x++) {
      U64 next = c[(x + 1) % 5];
      rotl(&next, 1 + x);
      const U64 d = c[(x + 4) % 5] ^ next;
      state[x] ^= ~d & state[(x + 1) % 5];
    }
    state[0] ^= constants[round];
  }
}
inline void conditional_xor(void *dst, const void *src, size_t n, size_t mask) {
  uint8_t *out = (uint8_t *)dst;
  const uint8_t *in = (const uint8_t *)src;
  typedef uint8_t v32u8 __attribute__((vector_size(32), aligned(1), may_alias));
  size_t n_vec = n & ~(size_t)31;
  v32u8 masks = ((uint8_t)mask - (v32u8){});
  for (size_t i = 0; i < n_vec; i += 32) {
    *(v32u8 *)&out[i] ^= masks & *(v32u8 *)&in[i];
  }
  in += n_vec; out += n_vec; n -= n_vec;
  for (size_t i = 0; i < n; i++) out[i] ^= mask & in[i];
  note(alignof(v32u8)); note(sizeof(v32u8));
}
int cpp_test_entry() {
  uint8_t to[80], from[80];
  for (int i = 0; i < 80; i++) { to[i] = i * 7; from[i] = i * 13 + 5; }
  conditional_xor(to + 3, from + 1, 71, ~(size_t)0);
  for (int i = 0; i < 80; i++) note(to[i]);
  conditional_xor(to + 1, from + 5, 70, 0);
  for (int i = 0; i < 80; i++) note(to[i]);
  unsigned long long one[2][5];
  v2u64 both[5];
  for (int i = 0; i < 5; i++) {
    one[0][i] = 0x0123456789abcdefULL * (i + 1); one[1][i] = 0xfedcba9876543210ULL ^ i;
    both[i] = (v2u64){one[0][i], one[1][i]};
  }
  mix<unsigned long long, rotate>(one[0]); mix<unsigned long long, rotate>(one[1]); mix<v2u64, rotate_two>(both);
  for (int i = 0; i < 5; i++) { note(both[i][0] == one[0][i]); note(both[i][1] == one[1][i]); note((int)(one[0][i] % 9973)); }
  return trace;
}
'''),
)
INVALID = (
    ('typedef int t __attribute__((vector_size(15)));', 'cpp.invalid-vector-type'),
    ('struct S { int a; }; typedef S t __attribute__((vector_size(16)));', 'cpp.invalid-vector-type'),
    ('typedef bool t __attribute__((vector_size(16)));', 'cpp.invalid-vector-type'),
    ('typedef int v4 __attribute__((vector_size(16))); v4 f(v4 a) { return a + 1.5; }', 'cpp.invalid-operands'),
    ('typedef int v4 __attribute__((vector_size(16))); v4 f(v4 a) { return a + (1LL << 40); }', 'cpp.invalid-operands'),
    ('typedef int v4 __attribute__((vector_size(16))); v4 f(v4 a, int *p) { return a + p; }', 'cpp.invalid-operands'),
    ('typedef int v4 __attribute__((vector_size(16))); v4 f(v4 a) { a++; return a; }', 'cpp.invalid-operands'),
    ('typedef float t __attribute__((vector_size(16))); t f(t a) { return a % a; }', 'cpp.invalid-operands'),
    ('typedef float t __attribute__((vector_size(16))); t f(t a) { return ~a; }', 'cpp.invalid-operands'),
    ('typedef int v4 __attribute__((vector_size(16))); int f(v4 a) { if (a) return 1; return 0; }', 'cpp.invalid-conversion'),
    ('typedef int v4 __attribute__((vector_size(16))); v4 f(int x) { return x; }', 'cpp.invalid-conversion'),
    ('typedef int v4 __attribute__((vector_size(16))); v4 f(int x) { return (v4)x; }', 'cpp.invalid-conversion'),
    ('typedef int v4 __attribute__((vector_size(16))); v4 a = {1, 2, 3, 4, 5};', 'cpp.too-many-initializers'),
    ('typedef int v4 __attribute__((vector_size(16))); v4 a{1LL << 40};', 'cpp.narrowing-conversion'),
    ('typedef int v4 __attribute__((vector_size(16))); int f(v4 a) { return a[1.0]; }', 'cpp.invalid-subscript'),
)
GAPS = (
    ('typedef int t __attribute__((vector_size(16), aligned(4))); struct S { char c; t v[2]; };', 'cpp.unsupported.vector-types'),
    ('typedef int v4 __attribute__((vector_size(16))); v4 f(v4 a, v4 b) { return a && b; }', 'cpp.unsupported.vector-types'),
    ('typedef int v4 __attribute__((vector_size(16))); v4 f(v4 a) { return !a; }', 'cpp.unsupported.vector-types'),
    ('typedef unsigned u4 __attribute__((vector_size(16))); typedef int v4 __attribute__((vector_size(16))); u4 f(v4 a, u4 b) { return a + b; }', 'cpp.unsupported.vector-types'),
    ('int x __attribute__((vector_size(16)));', 'cpp.unsupported.attributes'),
    ('typedef int v4 __attribute__((vector_size(16))); constexpr v4 a = {1, 2, 3, 4};', 'cpp.unsupported.constexpr-objects'),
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
