"""C++17 <variant>: alternatives, visitation, assignment, swap and comparison.

N4659 [variant]. The program counts copies, moves and live objects of an
alternative, so the test covers which constructor and destructor run. GAPS are explicit.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY as LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('alternatives-and-visitation', 31136083, r'''
#include <variant>
#include <string>
''' + RECORDER + r'''
static int copies, moves, live;
struct T { int v; T(int x) : v(x) { live++; } T(const T &o) : v(o.v) { copies++; live++; } T(T &&o) noexcept : v(o.v) { o.v = -1; moves++; live++; }
  T &operator=(const T &o) { v = o.v; copies++; return *this; } T &operator=(T &&o) noexcept { v = o.v; o.v = -1; moves++; return *this; } ~T() { live--; }
  bool operator==(const T &o) const { return v == o.v; } bool operator!=(const T &o) const { return v != o.v; } bool operator<(const T &o) const { return v < o.v; } };
struct A {}; struct B {}; struct Name { template <class U> int operator()(const U &u) const { return sizeof(u); } };
struct Size { int operator()(const T &t) const { return t.v; } int operator()(const std::string &s) const { return int(s.size()) + 100; } int operator()(long v) const { return int(v) + 1000; } };
struct MoveOnly { int *p; explicit MoveOnly(int v) : p(new int(v)) {} MoveOnly(MoveOnly &&o) : p(o.p) { o.p = nullptr; } MoveOnly &operator=(MoveOnly &&o) { delete p; p = o.p; o.p = nullptr; return *this; } ~MoveOnly() { delete p; } };
int kind(std::variant<A, B> v) { return int(v.index()); }
static void program() {
  std::variant<long, bool> n(3L), m(true); printf("%d %d %ld %d\n", int(n.index()), int(m.index()), std::get<long>(n), std::get<bool>(m));
  n = false; printf("%d %d\n", int(n.index()), std::holds_alternative<bool>(n)); n = 7L; printf("%ld\n", std::get<0>(n));
  printf("%d %d %d\n", kind(A()), kind(B()), kind(std::variant<A, B>(std::in_place_index<1>)));
  {
    std::variant<T, std::string, long> a(T(5)), b(std::string("text")), c(9L), d("chars");
    printf("%d%d%d%d\n", int(a.index()), int(b.index()), int(c.index()), int(d.index()));
    printf("%d %d %d %d\n", std::visit(Size(), a), std::visit(Size(), b), std::visit(Size(), c), std::visit(Size(), d));
    std::variant<T, std::string, long> e(a); printf("%d %d %d\n", copies, moves, live); e = b; printf("%s %d\n", std::get<std::string>(e).c_str(), live);
    e = std::move(a); printf("%d %d %d %d\n", copies, moves, live, std::get<T>(a).v); e = a; printf("%d %d %d\n", copies, moves, live);
    e.emplace<T>(8); printf("%d %d %d\n", copies, moves, std::get<0>(e).v); e.emplace<1>("again"); printf("%s %d\n", std::get<1>(e).c_str(), live);
    e.swap(c); printf("%d %d\n", int(e.index()), int(c.index())); swap(e, c); printf("%d %d\n", int(e.index()), int(c.index()));
    if (T *p = std::get_if<T>(&a)) p->v = 11; printf("%d %d\n", std::get<T>(a).v, std::get_if<long>(&a) == nullptr);
    printf("%d%d%d%d\n", b == d, b != d, a < b, a == a);
    try { std::get<long>(a); } catch (const std::bad_variant_access &x) {
#ifdef PCC_VARIANT_REFERENCE
      // [variant.bad.access]: what() is an implementation-defined NTBS.
      printf("%s\n", x.what() != nullptr ? "bad" : "other");
#else
      // Retain the PCC-owned library's chosen message contract.
      printf("%s\n", x.what()[0] == 'b' ? "bad" : "other");
#endif
    }
  }
  printf("%d\n", live);
  std::variant<std::monostate, MoveOnly> o; printf("%d\n", int(o.index())); o.emplace<MoveOnly>(4); std::variant<std::monostate, MoveOnly> q(std::move(o)); printf("%d %d\n", *std::get<1>(q).p, std::get<1>(o).p == nullptr);
  printf("%d%d%d\n", std::is_copy_constructible_v<std::variant<MoveOnly>>, std::is_move_constructible_v<std::variant<MoveOnly>>, std::is_trivially_copyable_v<std::variant<int, bool>>);
  std::variant<int, double> x(1.5), y('a'), z(2.5f); printf("%d%d%d\n", int(x.index()), int(y.index()), int(z.index()));
  printf("%d %d\n", x < std::variant<int, double>(2.5), std::monostate() == std::monostate());
  std::variant<bool, std::string> w("str"); printf("%d\n", int(w.index()));
  printf("%d %d\n", int(std::variant_size_v<decltype(x)>), std::visit(Name(), x));
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('special-members', 432276667, r'''
#include <optional>
#include <variant>
#include <string>
#include <type_traits>
''' + RECORDER + r'''
struct ConstMember { const int x; }; struct MoveOnly { MoveOnly(); MoveOnly(MoveOnly &&); MoveOnly &operator=(MoveOnly &&); };
struct Unassigned { Unassigned(); Unassigned(const Unassigned &); Unassigned &operator=(const Unassigned &) = delete; }; struct MovedOnce { MovedOnce(MovedOnce &&); MovedOnce &operator=(MovedOnce &&) = delete; };
struct Trivial { int a; double b; }; struct Pinned { Pinned(); Pinned(const Pinned &) = delete; Pinned &operator=(const Pinned &) = delete; };
#define SHOW(...) printf("%d%d%d%d%d ", std::is_copy_constructible_v<__VA_ARGS__>, std::is_move_constructible_v<__VA_ARGS__>, std::is_copy_assignable_v<__VA_ARGS__>, std::is_move_assignable_v<__VA_ARGS__>, std::is_destructible_v<__VA_ARGS__>)
#define BOTH(T) SHOW(T); SHOW(std::optional<T>); SHOW(std::variant<T>); SHOW(std::variant<int, T>); printf("\n")
static void program() {
  BOTH(int); BOTH(Trivial); BOTH(std::string); BOTH(ConstMember);
  BOTH(MoveOnly); BOTH(Unassigned); BOTH(MovedOnce); BOTH(Pinned);
  SHOW(std::optional<const int>);
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('generic-visitor', 93712, r'''
#include <string>
#include <variant>
#include <type_traits>
int cpp_test_entry() { std::variant<int, long, std::string> v(4), w(std::string("abc")), x(70L); int n = 0; auto size = [](const auto &a) { if constexpr (std::is_same_v<std::decay_t<decltype(a)>, std::string>) return int(a.size()); else return int(a) + 1; }; std::visit([&n](auto &a) { a += a; n++; }, v); std::visit([&](auto &&a) { n += sizeof(a) == sizeof(long); }, x); int r = std::visit(size, v) * 1000 + std::visit(size, w) * 100 + std::visit(size, x); return r * 10 + n; }
'''),
)
# Rejected by both compilers.
INVALID = (
    ('#include <variant>\n#include <string>\nstd::variant<int> v;int f(){return std::get<1>(v);}', 'cpp.static-assertion-failed'),
    ('#include <variant>\n#include <string>\nstd::variant<int,long> v;int f(){return std::get<double>(v);}', 'cpp.static-assertion-failed'),
    ('#include <variant>\n#include <string>\nstd::variant<int,int> v;int f(){return std::get<int>(v);}', 'cpp.static-assertion-failed'),
    ('#include <variant>\n#include <string>\nstruct N{N(int);};std::variant<N> f(){std::variant<N> v;return v;}', 'cpp.no-viable-overload'),
    ('#include <variant>\n#include <string>\nstd::variant<int,std::string> v;struct F{int operator()(int);};int f(){return std::visit(F(),v);}', 'cpp.no-viable-overload'),
    ('#include <variant>\n#include <string>\nstruct M{M();M(M&&);};std::variant<M> v;void f(){std::variant<M> w(v);}', 'cpp.use-of-deleted-function'),
    ('#include <variant>\n#include <string>\nstd::variant<int> v;void f(){v="text";}', 'cpp.no-viable-overload'),
    ('#include <variant>\n#include <string>\nstd::variant<int,long> v;using T=std::variant_alternative_t<2,decltype(v)>;T t;', 'cpp.static-assertion-failed'),
)
# Valid programs that are not implemented.
GAPS = (
    ('#include <variant>\n#include <string>\nstd::variant<int> v,w;struct F{int operator()(int,int);};int f(){return std::visit(F(),v,w);}', 'cpp.no-viable-overload'),
    ('#include <variant>\n#include <string>\nconstexpr std::variant<int> v(3);', 'cpp.invalid-constexpr-object'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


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
    # Compare the typed exception and its what() contract without imposing the
    # spelling of the PCC/libc++ diagnostic on development libstdc++.
    assert run_reference_cpp((('unit.cpp', '#define PCC_VARIANT_REFERENCE 1\n' + source),),
                             tmp_path, 'c++17') == expected


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


@pytest.mark.parametrize('source', [row[0] for row in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++17')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
