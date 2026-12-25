"""Member types of template parameters in signatures and members, executed and compared with a reference compiler.

N4659 [temp.res], [temp.deduct.type]/5, [temp.deduct]/8, [class.template].
NumPy's timsort keeps its buffers in `buffer_<Tag>`, whose element is a
`typename Tag::type`, and overloads helpers on such class templates. GAPS are
valid C++17 that stays diagnosed; INVALID must be rejected by both compilers.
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
    ('tagged-buffers', 919089, '''
namespace tags {
struct Int { typedef int type; static bool less(int a, int b) { return a < b; } };
struct Byte { using type = unsigned char; static bool less(unsigned char a, unsigned char b) { return a < b; } };
struct Base { using type = short; static bool less(short a, short b) { return a > b; } };
struct Derived : Base { };
struct Text { using type = char; static bool less(const char *a, const char *b, long n) { for (long i = 0; i < n;
    i++) if (a[i] != b[i]) return a[i] < b[i]; return false; } };
}
template <typename Tag> struct buffer_ { typename Tag::type *pw; long size; };
template <typename Tag> struct string_buffer_ { typename Tag::type *pw; long size; unsigned long len; };
template <typename Tag> struct Cell { using value = typename Tag::type; value data[3]; typename Tag::type extra;
    const typename Tag::type *view; };
template <typename Tag> static inline int resize_(buffer_<Tag> *buffer, long size) {
    using type = typename Tag::type; if (size <= buffer->size) return 0; buffer->size = size;
    return (int)sizeof(type) * (int)size; }
template <typename Tag> static inline int resize_(string_buffer_<Tag> *buffer, long size) {
    if (size <= buffer->size) return 1; buffer->size = size;
    return (int)(sizeof(typename Tag::type) * size * buffer->len) + 1000; }
template <typename Tag, typename type> static long count_(type *arr, long n, const type key,
    buffer_<Tag> *buffer) { long c = 0; for (long i = 0; i < n; i++) if (Tag::less(arr[i], key)) {
    buffer->pw[c] = arr[i]; c++; } return c; }
template <typename Tag> static long find_(const typename Tag::type *arr, long n, const typename Tag::type *key,
    unsigned long len) { for (long i = 0; i < n;
    i++) if (!Tag::less(arr + i * len, key, len) && !Tag::less(key, arr + i * len, len)) return i; return -1; }
template <typename Tag> static long find_(const typename Tag::type *arr, long n, typename Tag::type key) {
    for (long i = 0; i < n; i++) if (!Tag::less(arr[i], key) && !Tag::less(key, arr[i])) return i; return -1; }
template <typename Tag> static typename Tag::type first_(typename Tag::type *items, typename Tag::type fallback) {
    return items ? items[0] : fallback; }
template <typename Tag> static int run_(void *start, long n) {
    using type = typename Tag::type;
    type *arr = (type *)start, store[8];
    buffer_<Tag> buffer;
    buffer.pw = store; buffer.size = 1;
    int total = resize_<Tag>(&buffer, 4) + resize_(&buffer, 2);
    total = total * 7 + (int)count_<Tag>(arr, n, arr[n - 1], &buffer);
    total = total * 7 + (int)count_<Tag, type>(arr, n, arr[0], &buffer) + (int)buffer.pw[0];
    total = total * 7 + (int)find_<Tag>(arr, n, arr[2]) + (int)first_<Tag>(arr, 3) + (int)first_<Tag>(nullptr,
        (type)250);
    return total;
}
int cpp_test_entry() {
    int ints[5] = {4, -2, 9, 0, 7}; unsigned char bytes[4] = {250, 3, 130, 200}; short shorts[4] = {5, 9, 1, 6};
    char text[11] = {'c','c','a','a','b','b','d','d','e','e',0};
    string_buffer_<tags::Text> strings; strings.pw = text; strings.size = 0; strings.len = 2;
    Cell<tags::Byte> cell; cell.data[2] = 255; cell.extra = 254; cell.view = &cell.extra;
    long total = run_<tags::Int>(ints, 5);
    total = total * 31 + run_<tags::Byte>(bytes, 4);
    total = total * 31 + run_<tags::Derived>(shorts, 4);
    total = total * 31 + resize_<tags::Text>(&strings, 6) + resize_(&strings, 5);
    total = total * 31 + find_<tags::Text>(text, 5, "bb", 2) * 10 + find_<tags::Text>(text, 5, "zz", 2);
    total = total * 31 + cell.data[2] + *cell.view + (int)sizeof(Cell<tags::Int>) + (int)sizeof(cell.data);
    return (int)(total % 1000003);
}
'''),
    ('external-signatures', 261, '''
struct A { typedef long type; struct In { }; using in = In; };
namespace n { struct B { using type = unsigned char; }; template <class T> struct Box { T *p; }; }
template <class T> int one(typename T::type *p, T *q) { return *p != 0; }
template <class T> inline int two(const typename T::type *p, typename T::type x, const typename T::type *r) {
    return *p == x; }
template <class T> typename T::type three(T *p, typename T::type x) { return x; }
template <class T> int four(n::Box<T> *p, n::Box<typename T::type> *q, n::Box<T> *r) { return p->p != 0; }
template <class T, class U> int five(typename U::type *a, typename T::type *b, typename U::type **c) { return 1; }
namespace n { template <class T> int six(typename T::type *p, Box<T> *q) { return 1; } }
int cpp_test_entry() { A a; n::B b; long l = 1; unsigned char c = 2; unsigned char *pc = &c; n::Box<n::B> bb;
    n::Box<A> ba; bb.p = &b; ba.p = &a;
  return one(&l, &a) + one(&c, &b) + two<A>(&l, 1, &l) + (int)three(&a, 5) + (int)three(&b, 250) + five<A,
      n::B>(&c, &l, &pc) + n::six(&c, &bb) + n::six(&l, &ba); }
'''),
    ('class-swaps', 747353, '''
#include <utility>
struct Complex { float re, im; };
struct Counted { int n; double pad; };
enum Color { red, green };
int cpp_test_entry() {
    Complex a[3]; a[0].re = 1; a[0].im = 2; a[1].re = 3; a[1].im = 4; a[2].re = 5; a[2].im = 6;
        std::swap(a[0], a[2]); Complex *p = a, *q = a + 1; std::swap(*p, *q);
    int *u, *v, x = 3, y = 4; u = &x; v = &y; std::swap(u, v); std::swap(x, y); std::swap(x, x);
    Counted c, d; c.n = 100; c.pad = 1; d.n = 200; d.pad = 2; std::swap(c, d); Color e = red, f = green;
        std::swap(e, f); using std::swap; unsigned char b = 250, g = 7; swap(b, g);
    long total = (long)(a[0].re * 1000 + a[0].im * 100 + a[1].re * 10 + a[2].im);
    total = total * 10 + *u + *v * 3; total = total * 1000 + c.n + d.n * 2;
        return (int)((total * 7 + e * 5 + f + b * 3 + g) % 1000003);
}
'''),
    ('member-type-in-a-template-id', 42, r'''
#include <string>
#include <iterator>
template<class It> struct Range { It a, b; };
template<class It, class Tr, class Al> bool same(const Range<It> &r, const std::basic_string<typename std::iterator_traits<It>::value_type, Tr, Al> &s) { return std::string(r.a, r.b) == s; }
template<class It, class Tr, class Al> bool same(const std::basic_string<typename std::iterator_traits<It>::value_type, Tr, Al> &s, const Range<It> &r) { return same(r, s); }
template<class T> struct Id { typedef T type; }; template<class T, class U> struct Two { T t; U u; };
template<class T> int f(Two<T, typename Id<T>::type>) { return 1; } template<class T, class U> int f(Two<T, U *>) {
  return 2; }
template<class T> int g(T, const Two<const typename Id<T>::type *, int> &t) { return *t.t; }
int cpp_test_entry() { const char *p = "abc"; std::string s("abc"); Range<const char *> r{p, p + 3}; int v = 30;
  return same(r, s) && same(s, r) ? f(Two<int, int>()) + f(Two<int, char *>()) + g(1, Two<const int *, int>{&v, 0}) + 9 : 0; }
'''),
    ('other-member-type', 42, r'''
template<class T> struct Id { typedef T type; }; template<class T, class U> struct Two { T t; U u; };
template<class T> int f(Two<T, typename Id<T>::type>) { return 1; } int f(Two<int, char>) { return 2; }
template<class T> int h(Two<T, typename Id<T>::type>) { return 1; }
  template<class T, class U> long h(const Two<T, U> &) { return 2; }
int cpp_test_entry() { return sizeof(h(Two<int, long>())) == sizeof(long) && f(Two<int, char>()) == 2 ? 42 : 0; }
'''),
)
ADMITTED = (
    'struct A { typedef long type; }; template <class T> int f(typename T::type *x); int g(long *p) { return f<A>(p); }',
    'struct A { typedef long type; }; template <class T> int f(typename T::type *x) { return 1; } int g(long *p) { return f<A>(p); }',
    'struct A { }; template <class T> int f(typename T::type *x) { return 1; } template <class T> int f(long *x) { return 2; } int g(long *p) { return f<A>(p); }',
    'struct A { typedef long type; }; template <class T> struct S { typename T::type *p; }; int g() { S<A> s; s.p = 0; return s.p == 0; }',
    'struct A { }; template <class T> struct S { typename T::type *p; }; int g(S<A> *p) { return p == 0; }',
    'struct A { struct In { int n; }; }; template <class T> int f(typename T::In *x) { return x->n; } int g(A::In *p) { return f<A>(p); }',
    'struct A { typedef long type; }; struct B : A { }; template <class T> struct S { using type = typename T::type; type x; }; int g() { S<B> s; s.x = 4; return s.x; }',
    'template <class T> struct buf { T *p; }; template <class T> int f(buf<T> *b, int n) { return 1; } template <class T> int f(buf<T> *b, long n) { return 2; } int g(buf<int> *b) { return f(b, 1L); }',
    'template <class T> struct H { typedef T type; }; template <class T> int f(typename H<T>::type *x) { return 1; } int g(long *p) { return f<long>(p); }',
    'template <class T> struct buf { T *p; }; template <class T> static buf<T> *f(buf<T> *b) { return b; } int g(buf<int> *b) { return f(b) == b; }',
)
INVALID = (
    ('struct A { typedef long type; }; template <class T> int f(typename T::type *x) { return 1; } int g(long *p) { return f(p); }', 'cpp.no-viable-overload'),
    ('struct A { typedef long type; }; template <class T> int f(typename T::type *x) { return 1; } int g(int *p) { return f<A>(p); }', 'cpp.no-viable-overload'),
    ('struct A { int type; }; template <class T> int f(typename T::type *x) { return 1; } int g(long *p) { return f<A>(p); }', 'cpp.no-viable-overload'),
    ('template <class T> int f(typename T::type *x) { return 1; } int g(long *p) { return f<int>(p); }', 'cpp.no-viable-overload'),
    ('struct A { typedef long type; }; template <class T> int f(typename T::type *x) { return 1; } template <class T> int f(long *x) { return 2; } int g(long *p) { return f<A>(p); }', 'cpp.ambiguous-overload'),
    ('class A { typedef long type; }; template <class T> int f(typename T::type *x) { return 1; } int g(long *p) { return f<A>(p); }', 'cpp.member-access'),
    ('struct A { typedef long type; }; template <class T> int f(T::type *x) { return 1; } int g(long *p) { return f<A>(p); }', 'cpp.unsupported.dependent-lookup'),
    ('struct A { typedef long type; }; template <class T> struct S { T::type *p; }; int g() { S<A> s; return 1; }', 'cpp.typename-required'),
    ('struct A { }; template <class T> struct S { typename T::type *p; }; int g() { S<A> s; return 1; }', 'cpp.no-member'),
    ('struct A { typedef long &type; }; template <class T> int f(typename T::type *x) { return 1; } int g(long *p) { return f<A>(p); }', 'cpp.invalid-reference-type'),
    ('template <class T> struct buf { T *p; }; template <class T> int f(buf<T> *b) { return 1; } int g(buf<int> *b) { return f<long>(b); }', 'cpp.no-viable-overload'),
)
GAPS = (
    ('struct A { template <class U> struct In { }; }; template <class T> int f(typename T::template In<int> *x) { return 1; } int g(A::In<int> *p) { return f<A>(p); }', 'cpp.unsupported.templates'),
    ('struct A { struct B { typedef int type; }; }; template <class T> int f(typename T::B::type *x) { return *x; } int g(int *p) { return f<A>(p); }', 'cpp.unsupported.templates'),
)


def units(source, target='arm64-apple-darwin'):
    if source.startswith('\n#include'):
        source = preprocess_cpp(source, target_triple=target, source_name='members.cpp')
    return (('members.cpp', source),)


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
    assert run_reference_cpp((('members.cpp', source),), tmp_path) == expected


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(source)


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects(units(source), tmp_path)
    assert rejected is not valid, output
