"""Member function templates and explicit function template specializations.

N4659 [temp.mem], [temp.expl.spec], [class.mfct.non-static]/3. Member templates of a class
template, and those with enumeration parameters, are bound per instance, so
the body of one that no call instantiates is not checked ([temp.res]/8). GAPS
are valid C++17 that stays diagnosed; INVALID must be rejected by both
compilers.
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
    ('member-templates', 1027, r'''
enum class F { X, Y, Z }; enum class E { A, B };
template <F f, E e, typename T> struct caller;
template <E e> struct Buf {
  char *p; int n;
  Buf(char *a, int b) { p = a; n = b; }
  template <F f> inline bool loop() { for (int i = 0; i < n; i++) { bool r; caller<f, e, bool> c; r = c(*this, i); if (!r) return false; } return n > 0; }
  template <typename T, int K> T pick(T a, const int i) const { return a * K + p[i] + (T)e; }
  template <F f> static int stat(int a) { return a * 3 + (int)f + (int)e; }
  bool x() { return loop<F::X>(); } bool y() { return loop<F::Y>(); } bool z() { return this->loop<F::Z>(); }
};
template <F f, E e, typename T> struct caller { T operator()(Buf<e> b, int i) { switch (f) { case F::X: return b.p[i] == 'a'; case F::Y: return b.p[i] >= 'a'; case F::Z: return b.p[i] == 'z' || e == E::B; } } };
struct Plain { int v; template <F f> int get(int a) { return v * a + (int)f; } template <F f> int go() { return get<f>(3) + get<F::Z>(1); } };
int cpp_test_entry() {
  char s[4] = "abc"; Buf<E::A> a(s, 3); Buf<E::B> b(s, 1);
  int r = a.x() + 2 * a.y() + 4 * a.z() + 8 * b.x() + 16 * b.y() + 32 * b.z();
  r += a.pick<int, 5>(7, 1) * 3 + (int)b.pick<long, 2>(9, 2) + (int)b.pick<double, 2>(1.5, 0);
  r += b.stat<F::Y>(4) * 11 + a.stat<F::Z>(2);
  Plain p = {6}; r += p.go<F::Y>() * 7;
  return r % 65521;
}
'''),
    ('explicit-specializations-and-callbacks', 99175, r'''
enum class E { A, B, C }; typedef long (*binop)(long, long);
template <E e> struct Tag { static constexpr int value = (int)e + 1; };
template <E e, typename T> T scale(T x) { return x * Tag<e>::value; }
template <> int scale<E::B, int>(int x) { return x - 1; }
template <> double scale<E::B>(double x) { return x / 2; }
template <> long scale<E::C, long>(long);
template <> long scale<E::C, long>(long x) { return -x; }
template <E e> int fold(binop op, const long *v, int n) { long r = (long)e; for (int i = 0; i < n; i++) r = op(r, v[i]); return (int)r; }
static long add(long a, long b) { return a + b; } static long mix(long a, long b) { return a * 3 + b; }
template <E e> long shift(long a, long b) { return (a << (int)e) + b; }
template <E e> binop choose(bool first) { if (first) return shift<e>; return &mix; }
struct Pair { int a; long b; }; struct Nest { Pair p; int k[2]; };
struct Acc { int total; Acc() { total = 5; } void put(int x) { total += x; } };
struct Holder { Acc acc; int tag; Acc more; };
static int calls; static Pair pair(int x) { calls++; Pair p = {x, x * 2}; return p; }
int cpp_test_entry() {
    long v[4] = {1, 2, 3, 4}; int r = scale<E::A>(7) + scale<E::B>(7) * 10 + (int)scale<E::B>(9.0) * 100 + (int)scale<E::C>(3L) + scale<E::C>(2);
    r = r * 7 + fold<E::B>(add, v, 4) + fold<E::C>(&mix, v, 4) + fold<E::C>(choose<E::B>(true), v, 3) + fold<E::A>(choose<E::B>(false), v, 4);
    Pair p = {1, 2}; p = {3, 4}; r += p.a * (int)p.b; p = {}; r += p.a + (int)p.b; Nest n = {{1, 2}, {3, 4}}; n = {{5, 6}, {7}}; r += n.p.a * n.k[0] + n.k[1]; n.p = pair(n.k[0]); r += (int)n.p.b;
    for (int i = 0; i < 3; i++) { Holder h; h.tag = i; h.acc.put(i); h.more.put(h.acc.total); r = r * 3 + h.more.total + h.tag; }
    p = {8, 9}; p = pair(p.a); r += p.a + (int)p.b + calls;
    return r % 1000003;
}
'''),
    ('numpy-string-buffer-shapes', 399274, r'''
typedef unsigned int ucs4; typedef unsigned long size_t; typedef long npy_intp;
enum class ENCODING { ASCII, UTF32, UTF8 };
enum class FN { ISALPHA, ISDIGIT };
enum class STRIP { LEFT, RIGHT, BOTH };
template <ENCODING enc> inline ucs4 getchar(const unsigned char *buf, int *bytes);
template <> inline ucs4 getchar<ENCODING::ASCII>(const unsigned char *buf, int *bytes) { *bytes = 1; return (ucs4)*buf; }
template <> inline ucs4 getchar<ENCODING::UTF32>(const unsigned char *buf, int *bytes) { *bytes = 4; return *(ucs4 *)buf; }
template <ENCODING enc> inline bool isalpha_(ucs4 c);
template <> inline bool isalpha_<ENCODING::ASCII>(ucs4 c) { return (c | 32) >= 'a' && (c | 32) <= 'z'; }
template <> inline bool isalpha_<ENCODING::UTF32>(ucs4 c) { return (c | 32) >= 'a' && (c | 32) <= 'z' || c > 127; }
template <FN f, ENCODING enc, typename T> struct call_member;
template <ENCODING enc> struct Buffer {
    char *buf; char *after;
    inline Buffer() { buf = after = nullptr; }
    inline Buffer(char *b, long n) { buf = b; after = b + n; }
    inline size_t num_codepoints() {
        Buffer tmp(after, 0); size_t n;
        switch (enc) {
            case ENCODING::ASCII:
            case ENCODING::UTF32: { tmp--; while (tmp >= *this && *tmp == '\0') { tmp--; } n = (size_t)(tmp - *this + 1); break; }
            case ENCODING::UTF8: { n = 0; }
        }
        return n;
    }
    inline Buffer<enc> &operator+=(long rhs) { switch (enc) { case ENCODING::ASCII: buf += rhs; break; case ENCODING::UTF32: buf += rhs * sizeof(ucs4); break; case ENCODING::UTF8: for (int i = 0; i < rhs; i++) buf++; break; } return *this; }
    inline Buffer<enc> &operator-=(long rhs) { switch (enc) { case ENCODING::ASCII: buf -= rhs; break; default: buf -= rhs * sizeof(ucs4); } return *this; }
    inline Buffer<enc> &operator++() { *this += 1; return *this; }
    inline Buffer<enc> operator++(int) { Buffer<enc> old = *this; operator++(); return old; }
    inline Buffer<enc> &operator--() { *this -= 1; return *this; }
    inline Buffer<enc> operator--(int) { Buffer<enc> old = *this; operator--(); return old; }
    inline ucs4 operator*() { int bytes; return getchar<enc>((unsigned char *)buf, &bytes); }
    template <FN f> inline bool unary_loop() {
        size_t len = num_codepoints(); if (len == 0) { return false; }
        Buffer<enc> tmp = *this;
        for (size_t i = 0; i < len; i++) { bool result; call_member<f, enc, bool> cbmf; result = cbmf(tmp); if (!result) { return false; } tmp++; }
        return true;
    }
    inline bool isalpha() { return unary_loop<FN::ISALPHA>(); }
    inline bool isdigit() { return unary_loop<FN::ISDIGIT>(); }
    inline bool first_space() { return **this == ' '; }
    inline Buffer<enc> rstrip() { Buffer<enc> tmp(after, 0); tmp--; while (tmp >= *this && (*tmp == '\0' || *tmp == ' ')) { tmp--; } tmp++; after = tmp.buf; return *this; }
    inline int strcmp(Buffer<enc> other, bool rstrip) {
        Buffer tmp1 = rstrip ? this->rstrip() : *this;
        Buffer tmp2 = rstrip ? other.rstrip() : other;
        while (tmp1.buf < tmp1.after && tmp2.buf < tmp2.after) { if (*tmp1 < *tmp2) { return -1; } if (*tmp1 > *tmp2) { return 1; } tmp1++; tmp2++; }
        while (tmp1.buf < tmp1.after) { if (*tmp1) { return 1; } tmp1++; }
        while (tmp2.buf < tmp2.after) { if (*tmp2) { return -1; } tmp2++; }
        return 0;
    }
    inline int strcmp(Buffer<enc> other) { return strcmp(other, false); }
};
template <FN f, ENCODING enc, typename T> struct call_member { T operator()(Buffer<enc> buf) { switch (f) { case FN::ISALPHA: return isalpha_<enc>(*buf); case FN::ISDIGIT: return *buf >= '0' && *buf <= '9'; } } };
template <ENCODING enc> inline Buffer<enc> operator+(Buffer<enc> lhs, long rhs) { switch (enc) { case ENCODING::ASCII: return Buffer<enc>(lhs.buf + rhs, lhs.after - lhs.buf - rhs); case ENCODING::UTF32: return Buffer<enc>(lhs.buf + rhs * sizeof(ucs4), lhs.after - lhs.buf - rhs * sizeof(ucs4)); case ENCODING::UTF8: char *buf = lhs.buf; for (int i = 0; i < rhs; i++) { buf++; } return Buffer<enc>(buf, (long)(lhs.after - buf)); } }
template <ENCODING enc> inline long operator-(Buffer<enc> lhs, Buffer<enc> rhs) { switch (enc) { case ENCODING::ASCII: case ENCODING::UTF8: return lhs.buf - rhs.buf; case ENCODING::UTF32: return (lhs.buf - rhs.buf) / (long)sizeof(ucs4); } }
template <ENCODING enc> inline bool operator<(Buffer<enc> lhs, Buffer<enc> rhs) { return lhs.buf < rhs.buf; }
template <ENCODING enc> inline bool operator>=(Buffer<enc> lhs, Buffer<enc> rhs) { return !(lhs < rhs); }
template <ENCODING enc> static inline size_t lstrip(Buffer<enc> buf, Buffer<enc> out, STRIP type) {
    size_t len = buf.num_codepoints(), start = 0, moved = 0;
    Buffer traverse = Buffer<enc>(buf.buf, buf.after - buf.buf);
    if (type != STRIP::RIGHT) { for (; start < len; traverse++) { if (!traverse.first_space()) { break; } start++; } }
    Buffer from = buf + start; Buffer to = out;
    for (size_t i = start; i < len; i++, from++, to++) { to.buf[0] = from.buf[0]; moved += *from; }
    return moved * 10 + start;
}
template <ENCODING enc> static inline npy_intp find(Buffer<enc> a, Buffer<enc> b, long start) {
    size_t n = b.num_codepoints(), len = a.num_codepoints();
    if (n == 1) {
        switch (enc) { case ENCODING::UTF8: { if (n > 0) { goto slow; } } case ENCODING::ASCII: { char ch = *b; for (size_t i = start; i < len; i++) if (*(a + i) == (ucs4)ch) return i; break; } case ENCODING::UTF32: { ucs4 ch = *b; for (size_t i = start; i < len; i++) if (*(a + i) == ch) return i; break; } }
        return -1;
    }
slow:
    npy_intp pos = -1;
    for (size_t i = start; i + n <= len && pos < 0; i++) { size_t k = 0; while (k < n && *(a + i + k) == *(b + k)) k++; if (k == n) pos = i; }
    return pos;
}
template <ENCODING enc> using method = bool (Buffer<enc>::*)();
template <ENCODING enc> using findlike = npy_intp (*)(Buffer<enc>, Buffer<enc>, long);
template <ENCODING enc> static npy_intp first(Buffer<enc> a, Buffer<enc> b, long) { return *a == *b; }
template <ENCODING enc> static int loop(char **data, int n, void *method_data) { method<enc> m = *(method<enc> *)method_data; int r = 0; for (int i = 0; i < n; i++) { Buffer<enc> b(data[i], enc == ENCODING::ASCII ? 8 : 32); r = r * 2 + (int)(b.*m)(); } return r; }
template <ENCODING enc> int run(char **data, int n, void *table) {
    method<enc> *methods = (method<enc> *)table;
    findlike<enc> finds[] = {find<enc>, first<enc>};
    long size = enc == ENCODING::ASCII ? 8 : 32; int r = 0;
    for (int i = 0; i < 2; i++) r = r * 100 + loop<enc>(data, n, &methods[i]);
    for (int i = 0; i < n; i++) for (int j = 0; j < n; j++) { Buffer<enc> a(data[i], size), b(data[j], size); r = (r * 7 + a.strcmp(b) + 3 * a.strcmp(b, true) + (int)finds[j & 1](a, b + 1, 0) + (int)find(a, b, 1)) % 1000003; }
    char out[40]; for (int i = 0; i < n; i++) { Buffer<enc> a(data[i], size), o(out, size); r = (r * 31 + (int)lstrip(a, o, i == 2 ? STRIP::RIGHT : STRIP::LEFT) + out[0]) % 1000003; }
    return r;
}
int cpp_test_entry() {
    char a[5][8] = {"abcd", "123", "  bc ", "ab ", {0}}; ucs4 w[5][8] = {{'a', 'b', 900}, {'1', '2'}, {' ', ' ', 'b'}, {'b', ' '}, {0}};
    char *p[5], *q[5]; for (int i = 0; i < 5; i++) { p[i] = a[i]; q[i] = (char *)w[i]; }
    static method<ENCODING::ASCII> ascii[] = {&Buffer<ENCODING::ASCII>::isalpha, &Buffer<ENCODING::ASCII>::isdigit};
    static method<ENCODING::UTF32> utf32[] = {&Buffer<ENCODING::UTF32>::isalpha, &Buffer<ENCODING::UTF32>::isdigit};
    return (run<ENCODING::ASCII>(p, 5, ascii) * 3 + run<ENCODING::UTF32>(q, 5, utf32)) % 1000003;
}
'''),
    ('member-calls-through-a-template-id', 589, r'''
template <typename T> struct Box { T v; int n; explicit Box(T a) { v = a; n = 0; } void clear() { v = 0; } int get() const { return v; } ~Box() { Box<T>::clear(); }
  int both() { Box<T>::bump(2); return Box<T>::get() * 10 + n; } void bump(int k) { n += k; } template <typename U> static int id(U x) { return (int)x + 1; } template <typename U> int plus(U x) { return Box<T>::id(x) + Box<T>::template_free(x); } int template_free(int x) { return v + x; } };
struct Base { virtual int f() { return 1; } int tag; }; 
template <int N> struct V { typedef int I; int k; virtual int f() { return N; } int g() { return V<N>::f() * 10 + f(); } };
int cpp_test_entry() { Box<int> b(4); int r = b.both(); r = r * 10 + b.plus(2.5); r += Box<int>::id<long>(6) + Box<int>::id('a'); V<5> v; v.k = 0; return r + v.g(); }
'''),
)
MEMBER_USE = (
    'enum class E { A, B }; struct S { template <E f, typename T> T g(T a) { return a; } int v; }; '
    'int f() { S s; return s.g<E::A>(1); }'
)
ADMITTED = (
    'enum class E { A, B }; template <E e> struct S { int v; template <E f> int g() { return (int)f + v; } int h() { return g<E::B>(); } }; int f() { S<E::A> s = {1}; return s.h(); }',
    MEMBER_USE,
    'enum class E { A, B }; struct S { int v; template <E f> int g() { return h<f>() + 1; } template <E f> int h() { return (int)f; } }; int f() { S s; return s.g<E::B>(); }',
    'template <typename T> struct S { T v; template <typename U> U g(U a) { return a + v; } }; int f() { S<int> s = {2}; return s.g(3) + (int)s.g(2.5); }',
    'enum class E { A, B }; template <E e> int t(int x); template <> int t<E::A>(int x); int f() { return 1; } template <> int t<E::A>(int x) { return x; }',
    'enum class E { A, B }; template <E e> int t(int (*g)(int)) { return g((int)e); } int d(int x) { return x * 2; } int f() { return t<E::B>(d) + t<E::B>(&d); }',
    'enum class E { A, B }; typedef int (*cb)(int); template <E e> int one(int x) { return x + (int)e; } template <E e> cb pick(int k) { return k ? one<e> : one<E::A>; } int f() { return pick<E::B>(1)(5) * pick<E::B>(0)(5); }',
    'enum class E { A, B }; typedef int (*cb)(int); template <E e> int one(int x) { return x + (int)e; } int two(int x) { return 2; } template <E e> cb pick(E q) { switch (q) { case E::A: return one<e>; case E::B: return two; default: return 0; } } int f() { return pick<E::B>(E::A)(5); }',
    'template <typename T> struct Box { T v; explicit Box(T a) { v = a; } int get() { return v; } static int get(int x) { return x; } }; int f() { return Box<int>::get(3); }',
    "template <typename T> struct Box { T v; explicit Box(T a) { v = a; } template <typename U> static int get(U x) { return 1; } }; int f() { return Box<int>::get<int>(2) + Box<int>::get('a'); }",
    'template <typename T> class Box { T v; int get() { return v; } public: explicit Box(T a) { v = a; } int h() { return Box<T>::get(); } }; int f() { Box<int> b(1); return b.h(); }',
)
INVALID = (
    ('enum class E { A, B }; template <E e> struct S { int v; template <E f> int g() { return (int)f + v; } int h() { return g<3>(); } }; int f() { S<E::A> s = {1}; return s.h(); }', 'cpp.invalid-template-argument'),
    ('enum class E { A, B }; template <E e> struct S { int v; template <E f> int g() { return (int)f + v; } int h() { return g(); } }; int f() { S<E::A> s = {1}; return s.h(); }', 'cpp.no-viable-overload'),
    ('enum class E { A, B }; struct S { int v; template <E f> int g() const { v = 1; return (int)f; } }; int f() { S s = {1}; return s.g<E::A>(); }', 'cpp.const-assignment'),
    ('enum class E { A, B }; struct S { int v; template <E f> int g() { return (int)f; } }; int f() { const S s = {1}; return s.g<E::A>(); }', 'cpp.no-viable-overload'),
    ('enum class E { A, B }; struct S { int v; template <E f> int g() { return (int)f; } template <E f> int g() { return 2; } }; int f() { S s = {1}; return s.v; }', 'cpp.redeclaration'),
    ('enum class E { A, B }; class S { int v; template <E f> int g() { return (int)f; } }; int f() { S s; return s.g<E::A>(); }', 'cpp.member-access'),
    ('enum class E { A, B }; struct S { int v; template <E f> int g(int f) { return f; } }; int f() { S s; return s.g<E::A>(1); }', 'cpp.template-parameter-shadowing'),
    ('enum class E { A, B }; struct S { int v; template <E f> int g(int a) { int a = 1; return a; } }; int f() { S s; return s.g<E::A>(1); }', 'cpp.redeclaration'),
    ('enum class E { A, B }; struct S { int v; template <E f> static int g() { return v; } }; int f() { return S().g<E::A>(); }', 'cpp.nonstatic-member-without-object'),
    ('template <typename T> struct S { T v; template <typename U> U g(U a) { return a + w; } }; int f() { S<int> s = {2}; return s.g(3); }', 'cpp.undeclared'),
    ('template <typename T> struct S { T v; template <typename U> U g(U a) { return a; } }; int f() { S<int> s = {2}; return s.g<int, int>(3); }', 'cpp.template-argument-count'),
    ('enum class E { A, B }; template <E e> int t(int x) { return x + (int)e; } template <> int t<E::A>(long x) { return 2; } int f() { return t<E::A>(4); }', 'cpp.no-matching-function'),
    ('enum class E { A, B }; template <E e> int t(int x) { return x + (int)e; } int g() { return t<E::A>(1); } template <> int t<E::A>(int x) { return x * 2; } int f() { return t<E::A>(4); }', 'cpp.specialization-after-instantiation'),
    ('enum class E { A, B }; template <E e> int t(int x); template <> int t<E::A>(int x) { return x * 2; } template <> int t<E::A>(int x) { return x * 3; } int f() { return t<E::A>(4); }', 'cpp.redefinition'),
    ('enum class E { A, B }; template <> int t<E::A>(int x) { return x * 2; } int f() { return 1; }', 'cpp.invalid-explicit-specialization'),
    ('enum class E { A, B }; template <E e> int t(int (*g)(int)) { return g((int)e); } long d(long x) { return x * 2; } int f() { return t<E::B>(d); }', 'cpp.no-viable-overload'),
    ('template <typename T> struct Box { T v; explicit Box(T a) { v = a; } int get() { return v; } }; int f() { return Box<int>::get(); }', 'cpp.nonstatic-member-without-object'),
    ('template <typename T> struct Box { T v; explicit Box(T a) { v = a; } int get() { return v; } int h() const { return Box<T>::get(); } }; int f() { Box<int> b(1); return b.h(); }', 'cpp.no-viable-overload'),
    ('template <typename T> struct Box { T v; explicit Box(T a) { v = a; } int get() { return v; } static int h() { return Box<T>::get(); } }; int f() { return Box<int>::h(); }', 'cpp.nonstatic-member-without-object'),
    ('template <typename T> struct Box { T v; explicit Box(T a) { v = a; } int get() { return v; } static int get(int x) { return x; } }; int f() { return Box<int>::get(); }', 'cpp.nonstatic-member-without-object'),
    ('template <typename T> struct Box { T v; explicit Box(T a) { v = a; } int get() { return v; } int h() { return Box<long>::get(); } }; int f() { Box<int> b(1); return b.h(); }', 'cpp.nonstatic-member-without-object'),
    ('template <typename T> struct Box { T v; explicit Box(T a) { v = a; } template <typename U> int get(U x) { return v; } }; int f() { return Box<int>::get<int>(2); }', 'cpp.nonstatic-member-without-object'),
    ('template <typename T> class Box { T v; static int get() { return 1; } public: explicit Box(T a) { v = a; } }; int f() { return Box<int>::get(); }', 'cpp.member-access'),
)
GAPS = (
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
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        with pytest.raises(CppDiagnostic) as error:
            CppParser(target_triple=target).parse(units(source, target)[0][1])
        assert error.value.code == code, source


def test_linux_arm64_admits_the_same_external_member_call():
    target = 'aarch64-unknown-linux-gnu'
    CppParser(target_triple=target).parse(units(MEMBER_USE, target)[0][1])


# COFF still needs its own external-ODR representation.
@pytest.mark.parametrize('target,source,code', [
    ('arm64-apple-darwin', source, code) for source, code in GAPS
] + [
    (target, MEMBER_USE, 'cpp.unsupported.external-odr')
    for target in ('x86_64-pc-windows-msvc',)
])
def test_unimplemented_forms_stay_diagnosed(target, source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple=target).parse(units(source, target)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output
