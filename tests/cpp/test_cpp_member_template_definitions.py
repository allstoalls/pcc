"""Member templates of ordinary classes, and static locals of templates.

N4659 [temp.mem], [temp.expl.spec], [temp.explicit], [except.spec], [stmt.dcl]/4. A
declaration in the class can have an exception specification or a type that
depends on the parameters, and a definition or an explicit specialization can
follow the class. Each specialization has its own static objects.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('static-locals', 562449452, r'''
''' + RECORDER + r'''
struct Log { const char *n; Log(const char *s) : n(s) { printf("+%s ", n); } ~Log() {} };
template <class T, int N> T &at(int i) { static T table[N]; return table[i]; }
template <class T> int count() { thread_local int n = 4; static Log log(sizeof(T) == 4 ? "int" : "char"); static constexpr int step = sizeof(T); return n += step; }
template <class T> struct Box { static int calls() { static int n; return ++n; } template <class U> int both(U) { static int n; n += sizeof(U) + sizeof(T); return n; } };
struct Member { template <class T> static int next(T a) { static int n; return ++n + a; } template <class T> T first(T a) const { static const T kept = a; return kept; } };
inline int same() { static int n = 2; return n++; }
int cpp_test_entry() {
    at<int, 3>(1) = 5; at<int, 4>(1) = 6; at<long, 3>(2) = 7; printf("%d %d %ld\n", at<int, 3>(1), at<int, 4>(1), at<long, 3>(2));
    printf("%d ", count<int>()); printf("%d ", count<int>()); printf("%d\n", count<char>());
    Box<int>::calls(); printf("%d %d\n", Box<int>::calls(), Box<char>::calls());
    Box<int> b; b.both(1); printf("%d %d %d\n", b.both(2), b.both('a'), same() + same());
    Member m; Member::next(1); printf("%d %d %d %d\n", Member::next(1), Member::next(1L), m.first(3), m.first(4));
  return recorded();
}
'''),
    ('member-declared', 2756, r'''
struct M { template <class T> static int f() noexcept; template <class T> static int g(T a); static int h(); };
template <> int M::f<int>() noexcept { return 5; } template <> int M::f<char>() noexcept { return 6; } template <class T> int M::g(T a) { return sizeof(T) + a; } int M::h() { return f<int>() + g(4L); }
int cpp_test_entry() { return M::f<int>() * 10 + M::f<char>() + M::h() * 100 + noexcept(M::f<int>()) * 1000 + noexcept(M::g(1)); }
'''),
    ('member-declared-attribute', 59, r'''
class M { public: static int h(); private: template <class T> __attribute__((visibility("default"))) static unsigned short f() noexcept; };
template <> unsigned short M::f<int>() noexcept { return 5; } template <> __attribute__((visibility("default"))) unsigned short M::f<long>() noexcept { return 9; }
int M::h() { return f<int>() * 10 + f<long>(); } int cpp_test_entry() { return M::h(); }
'''),
    ('member-defined-outside', 1815, r'''
class M { public: template <class T> static T twice(T a) noexcept; template <class T> T thrice(T a) const noexcept; int k = 3; };
template <class T> T M::twice(T a) noexcept { return a * 2; } template <class T> T M::thrice(T a) const noexcept { return a * k; }
int cpp_test_entry() { return M::twice(4) * 100 + M().thrice(5) + noexcept(M::twice(1)) * 1000; }
'''),
    ('member-declared-forms', 158754, r'''
template <class T, bool B> struct If {}; template <class T> struct If<T, true> { typedef T type; }; struct V { int v; };
struct M { int k; template <class T> typename If<T, sizeof(T) == 4>::type four(T a) const; template <class T> V boxed(T a); template <class T> int moved(T &&a); template <class T> int call(T (*f)(T), T a) const; };
template <class T> typename If<T, sizeof(T) == 4>::type M::four(T a) const { return a + k; } template <class T> V M::boxed(T a) { return V{int(a) + k}; } template <class T> int M::moved(T &&a) { return a + k; } template <class T> int M::call(T (*f)(T), T a) const { return f(a) + k; }
int twice(int a) { return a * 2; } int cpp_test_entry() { M m{3}; int i = 4; return m.four(1) + m.boxed(2L).v * 10 + m.moved(i) * 100 + m.moved(5) * 1000 + m.call(twice, 6) * 10000; }
'''),
    ('overloaded-exception', 121, r'''
struct M { template <class T> int f(T) noexcept; template <class T> int f(T *) noexcept(false); int g(int *p) { return f(p) * 10 + f(1) + noexcept(f(1)) * 100 + noexcept(f(p)) * 1000; } }; template <class T> int M::f(T) noexcept { return 1; } template <class T> int M::f(T *) noexcept(false) { return 2; } int cpp_test_entry() { return M().g(nullptr); }
'''),
    ('member-defined-forms', 2133617, r'''
struct Any { int k; template <class T> int size(T a); template <class T> int sum(T a, T b) const; template <class T = int> int zero() const; int plain(); };
template <class T> int Any::size(T a) { auto copy = a; if constexpr (sizeof(T) == 1) return 1; else return sizeof(copy) + k; }
template <class T> int Any::sum(T a, T b) const { auto f = [&](T c) { return c + b + k; }; return f(a); } template <class T> int Any::zero() const { return sizeof(T) * k; } int Any::plain() { return size('a') + zero(); }
namespace n { struct In { struct Deep { template <class T> static int f(const T &a) noexcept; }; }; template <class T> int In::Deep::f(const T &a) noexcept { return a + 1; } } template <class T> static int away(T a) { return n::In::Deep::f(a); }
int cpp_test_entry() { Any a{3}; return a.size(1) + a.size('c') * 10 + a.sum(1, 2) * 100 + a.zero<char>() * 1000 + a.plain() * 10000 + away(1) * 1000000; }
'''),
    ('member-specialized-forms', 7451951, r'''
struct M { typedef int I; int k; template <class T> int f(T a) { return 1; } template <class T> int f(T a) const { return 2; } template <class T> static T g() = delete; template <class T, int N> T &h(T &a) { return a; } private: template <class T> int p(T, I) { return 4; } public: int q(); };
template <> inline int M::f<long>(long a) { return a + k; } template <> int M::f(char) const { return I(7) + k; } template <> int M::g<int>() { return 5; } template <> int &M::h<int, 3>(int &a) { a += k; return a; } template <> int M::p(char, I b) { return b + k * 2; } int M::q() { return p('a', 1); }
int cpp_test_entry() { M m{3}; const M c{2}; int i = 1; m.h<int, 3>(i); m.h<int, 2>(i); return m.f(1) + m.f(2L) * 10 + c.f('a') * 100 + m.f('a') * 1000 + M::g<int>() * 10000 + i * 100000 + m.q() * 1000000; }
'''),
    ('member-specialized-declared', 108115, r'''
namespace n { class C { public: template <class T> static const char *name() noexcept; template <class T> int size(T a) const; int b = 4; }; template <> const char *C::name<int>() noexcept; template <> int C::size(int) const; int early() { return C::name<int>()[1] + C().size(1); } }
template <> const char *n::C::name<long>() noexcept { return "long"; } template <> const char *n::C::name<int>() noexcept { return "int"; } template <> int n::C::size(int a) const { return a + b; }
int cpp_test_entry() { return n::early() + n::C::name<long>()[0] * 1000; }
'''),
    ('free-specialized-deleted', 41, r'''
template <class T> int f(T) = delete; template <> int f(int a) { return a; } template <> int f<long>(long a) { return a * 2; } template <class T> auto has(T a) -> decltype(f(a)) { return 1; } int cpp_test_entry() { return f(1) + f(2L) * 10; }
'''),
    ('member-instantiation', 512126, r'''
struct M { int k; template <class T> static unsigned short add() { static int n; return ++n + sizeof(T); } template <class T> int size(T a) const noexcept { return sizeof(T) * a + k; } template <class T> int size(T a); typedef long L; template <class T> L wide(T, L b) { return b; } };
template <class T> int M::size(T a) { return a; }
extern template unsigned short M::add<int>(); template unsigned short M::add<char>(); template unsigned short M::add<int>(); template int M::size<int>(int) const noexcept; template int M::size(long); namespace { struct Q { int a; }; } template long M::wide(char, L);
int cpp_test_entry() { M m{3}; const M c{4}; M::add<int>(); return M::add<int>() + M::add<char>() * 10 + m.size(1) * 100 + c.size(2) * 1000 + m.wide(1, 5) * 100000; }
'''),
    ('type-meta', 28105, r'''
#include <memory>
#include <mutex>
#include <string>
class Meta { public: template <class T> static unsigned short index() { return tag<T>(); } unsigned short id; private: template <class T> __attribute__((visibility("default"))) static unsigned short tag() noexcept; template <class T> static unsigned short add() { static const unsigned short next = ++count; return next * 10 + sizeof(T); } static unsigned short count; };
unsigned short Meta::count = 1; extern template unsigned short Meta::add<char>(); namespace detail { extern const unsigned short string_index; } template <> inline __attribute__((always_inline)) unsigned short Meta::tag<std::string>() noexcept { return detail::string_index; }
template <> unsigned short Meta::tag<int *>() noexcept { static const unsigned short index = add<int *>(); return index; } template unsigned short Meta::add<std::unique_ptr<std::mutex>>(); namespace detail { const unsigned short string_index = 77; }
int cpp_test_entry() { return Meta::index<int *>() * 1000 + Meta::index<std::string>() + Meta::index<int *>(); }
'''),
    ('static-in-unused-template', 42, r'''
template<class T>int f(T x){static int n=0;return n;}
template<class T>int g(T x){static int n=40;return ++n+x;}
int cpp_test_entry(){return g(1);}
'''),
    ('rebind-base', 16, r'''
#include <memory>
#include <utility>
template<class T, class A> struct Tab : private A { using value = typename std::allocator_traits<A>::value_type;
  int n = sizeof(value); T t{}; };
  template<class K, class A = std::allocator<K>> struct Map : Tab<K, typename std::allocator_traits<A>::template rebind_alloc<std::pair<K, long>>> { using Table = Tab<K, typename std::allocator_traits<A>::template rebind_alloc<std::pair<K, long>>>; int size() { return this->n; } }; int cpp_test_entry() { Map<int> m; return m.size(); }
'''),
    ('overloaded-predicate', 6, r'''
struct L { void wait(int &l) { l++; } template<class P> void wait(int &l, P ready) { while (!ready()) this->wait(l);
  } }; int cpp_test_entry() { L l; int n = 0; l.wait(n, [&] { return n > 5; }); return n; }
'''),
    ('forwarded-predicate', 6, r'''
struct L { void wait(int &l) { l++; } template<class P> void wait(int &l, P &&ready) { while (!ready()) wait(l); }
  }; int cpp_test_entry() { L l; int n = 0; l.wait(n, [&] { return n > 5; }); return n; }
'''),
    ('nested-default', 3, r'''
template<class T> struct A {}; template<class T, class Al = A<T>> class D { public: int v = 3; };
  template<class T, class C = D<T>> struct Q { C c; }; int cpp_test_entry() { Q<int> q; return q.c.v; }
'''),
    ('nested-default-of-declaration', 3, r'''
template<class T> struct A {}; template<class T, class Al> class D; template<class T, class Al = A<T>> class D {
  public: int v = 3; }; template<class T, class C = D<T>> struct Q { C c; }; int cpp_test_entry() { Q<int> q;
  return q.c.v; }
'''),
    ('member-subscript', 61163, r'''
#include <vector>
#include <string>
std::vector<int> table{5, 6, 7}; class Bag { std::vector<int> v; std::string s;
  public: Bag() : v{1, 2, 3}, s("abc") {} template<class T> void copy(T out) const {
  for (unsigned i = 0; i < v.size(); ++i, ++out) *out = v[i]; } template<class T> T pick(T i) { v[i] += 10;
  return v[i] + s[i] + table[i]; } }; template<class T> T global(T i) { return table[i] + 1; }
  int cpp_test_entry() { Bag b; int t[3]; b.copy(t); return t[2] + b.pick(1) * 10 + global(0) * 10000; }
'''),
)
INVALID = (
    'struct M{template<class T>int f(T);};template<>int M::f<int>(int){return 1;}template<>int M::f<int>(int){return 2;}',
    'struct M{template<class T>static int f(T){return 1;}};int g(){return M::f(1);}template<>int M::f(int){return 2;}',
    'struct M{template<class T>int f(T);};template<>int M::f<int>(int)const{return 1;}',
    'struct M{template<class T>int f(T)noexcept;};template<>int M::f<int>(int){return 1;}',
    'struct M{template<class T>int f(T)noexcept;};template<class T>int M::f(T){return 1;}',
    'struct M{template<class T>int f(T);};template int M::f(int);',
    'struct M{template<class T>int f(T){return 1;}};template int M::f(int);template int M::f(int);',
    'namespace n{struct M{template<class T>int f(T){return 1;}};}namespace o{template<>int n::M::f(int){return 1;}}',
)
GAPS = (
    ('template<class T>struct M{template<class U>int f(U);};template<>template<>int M<int>::f(long){return 1;}', 'cpp.unsupported.explicit-specialization'),
    ('struct M{template<class T>int f(T){return 1;}template<>int f(int){return 2;}};', 'cpp.unsupported.templates'),
    ('struct M{template<class T>M(T);};template<>M::M(int){}', 'cpp.unsupported.explicit-specialization'),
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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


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
