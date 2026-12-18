"""Template parameter packs of integral and enumeration constants.

N4659 [temp.variadic], [temp.class.spec.match]. NumPy's string_ufuncs.cpp
registers its comparison loops through `add_loops<rstrip, enc, comp, comps...>`.
GAPS are valid C++17 that stays diagnosed; INVALID must be rejected by both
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
    ('constant-packs', 49498, r'''
enum class COMP { EQ, NE, LT };
enum class ENC { A, U };
struct Spec { int slot; };
static int log_[16]; static int n_;
template <bool r, COMP c, ENC e> static int loop(int x) { return x * 10 + (int)c * 3 + (int)e + r; }
static int add(int *t, const char *name, Spec *s, int (*l)(int)) { log_[n_++] = l(s->slot) + name[0]; return *t; }
static const char *comp_name(COMP c) { switch (c) { case COMP::EQ: return "a"; case COMP::NE: return "b"; default: return "c"; } }
template<bool rstrip, ENC enc, COMP...> struct add_loops;
template<bool rstrip, ENC enc> struct add_loops<rstrip, enc> { int operator()(int *, Spec *) { return 7; } };
template<bool rstrip, ENC enc, COMP comp, COMP... comps>
struct add_loops<rstrip, enc, comp, comps...> {
  int operator()(int *u, Spec *s) {
    int (*l)(int) = loop<rstrip, comp, enc>;
    if (add(u, comp_name(comp), s, l) < 0) { return -1; }
    else { return add_loops<rstrip, enc, comps...>()(u, s) + (int)sizeof...(comps); }
  }
};
template <int... V> struct sum { static int get(int i) { int a[] = {V...}; return a[i] + (int)sizeof...(V); } };
template <typename T, int... V> struct Head { T v; int n() { return (int)sizeof...(V) + sum<V..., 5>::get(2); } };
int cpp_test_entry() {
  int t = 0; Spec s = {4};
  using looper = add_loops<false, ENC::A, COMP::EQ, COMP::NE, COMP::LT>;
  int r = looper()(&t, &s);
  using u = add_loops<true, ENC::U, COMP::LT, COMP::EQ>;
  if ((t = 0, u()(&t, &s)) < 0) return 1;
  t = -1; r = r * 10 + u()(&t, &s) + 1;
  for (int i = 0; i < n_; i++) r = (r * 7 + log_[i]) % 65521;
  Head<int, 3, 4> h; h.v = 2;
  return (r + h.n() * 5 + sum<9, 8>::get(1)) % 65521;
}
'''),
    ('pack-sizes-as-template-arguments', 12588, r'''
#include <array>
template <int N> struct count { static constexpr int value = N; };
template <int... V> struct constants { static constexpr int size = count<sizeof...(V)>::value; static constexpr int next = count<sizeof...(V) + 1>::value; };
template <class... T> struct types { static constexpr unsigned long size = sizeof...(T); static constexpr int same = count<sizeof...(T)>::value; };
struct byte_tag { using type = signed char; static constexpr int number = 1; };
struct int_tag { using type = int; static constexpr int number = 5; };
struct long_tag { using type = long; static constexpr int number = 7; };
typedef int search_function(const void *, const void *);
template <class Tag, bool right> static int search(const void *a, const void *b) {
    typedef typename Tag::type T;
    return *(const T *)a < *(const T *)b ? 1 + right : (int)sizeof(T);
}
struct entry { int number; search_function *search[2]; };
template <class... Tags>
static constexpr std::array<entry, sizeof...(Tags)> make_map(types<Tags...>) {
    return std::array<entry, sizeof...(Tags)>{entry{Tags::number, {&search<Tags, false>, &search<Tags, true>}}...};
}
struct table {
    using tags = types<byte_tag, int_tag, long_tag>;
    static constexpr std::array<entry, tags::size> map = make_map(tags());
};
constexpr std::array<entry, table::tags::size> table::map;
int cpp_test_entry() {
    long a[2] = {3, 9};
    int sum = constants<4, 5, 6>::size * 10 + constants<4, 5, 6>::next + constants<>::size + types<int, char>::same;
    for (unsigned long i = 0; i < table::map.size(); i++)
        sum = sum * 7 + table::map[i].number + table::map[i].search[i & 1](&a[0], &a[1]) + table::map[i].search[1](&a[1], &a[0]);
    return sum;
}
'''),
)
ADMITTED = (
    'template <int... V> struct S { int n() { return sizeof...(V); } }; int main() { S<1, 2, 3> s; return s.n() - 3; }',
    'template <int... V> struct S { int n() { return sizeof...(V); } }; int main() { S<> s; return s.n(); }',
    'enum class E { A }; template <E... V> struct S { int n() { return sizeof...(V); } }; int main() { S<E::A> s; return s.n() - 1; }',
    'template <int... V> struct S; template <int A, int... V> struct S<A, V...> { int n() { return A; } }; int main() { S<0, 1> s; return s.n(); }',
    'template <int... V> struct S; template <int A> struct S<A> { int n() { return A; } }; template <int A, int B> struct S<A, B> { int n() { return B; } }; int main() { S<0> s; S<1, 0> t; return s.n() + t.n(); }',
    'template <int... V> struct S { int n() { int a[] = {V...}; return a[0]; } }; int main() { S<0, 3> s; return s.n(); }',
    'template <int... V> struct S { int n() { int a[] = {(V + 1)...}; return a[0] - 1; } }; int main() { S<0, 3> s; return s.n(); }',
    'template <typename... T> struct S { int n() { return sizeof...(T); } }; template <typename... T> struct U { S<T...> s; int n() { return s.n(); } }; int main() { U<int, char> u; return u.n() - 2; }',
    'template <typename... T> struct S; template <typename H, typename... T> struct S<H, T...> { H v; int n() { return sizeof...(T); } }; int main() { S<int, char> u; return u.n() - 1; }',
    'template <int N, int... V> struct S { int n() { return N; } }; int main() { S<0> s; return s.n(); }',
    'template <int... V> struct S; template <int... V> struct S { int n() { return 0; } }; int main() { S<1> s; return s.n(); }',
    'template <int A, int... V> struct S; template <int B, int... V> struct S { int n() { return B; } }; int main() { S<0> s; return s.n(); }',
    'template <int... V> struct S { int n() { return 1; } }; template <> struct S<1, 2> { int n() { return 0; } }; int main() { S<1, 2> s; return s.n(); }',
    'template <int... V> struct S { int n() { return 0; } }; template <int A> struct S<A, 3> { int n() { return 1; } }; int main() { S<1, 2> s; S<1, 3> t; return s.n() + t.n() - 1; }',
    'template <int A, int B> struct P { int n() { return B; } }; template <int... V> struct S { int n() { P<V...> p; return p.n(); } }; int main() { S<1, 0> t; return t.n(); }',
)
INVALID = (
    ('template <int N> struct I { static constexpr int v = N; }; template <class T> struct L { static constexpr int k = I<sizeof...(T)>::v; }; int main() { return L<int>::k; }', 'cpp.invalid-pack'),
    ('template <int... V> struct S { int n() { return sizeof...(V); } }; int main() { S<int> s; return s.n(); }', 'cpp.template-argument-kind'),
    ('template <int... V> struct S { int n() { return sizeof...(V); } }; int main() { S<1.5> s; return s.n(); }', 'cpp.invalid-template-argument'),
    ('template <unsigned char... V> struct S { int n() { return sizeof...(V); } }; int main() { S<300> s; return s.n() - 1; }', 'cpp.narrowing-template-argument'),
    ('enum class E { A }; template <E... V> struct S { int n() { return sizeof...(V); } }; int main() { S<0> s; return s.n() - 1; }', 'cpp.invalid-template-argument'),
    ('template <int... V> struct S; template <int A, int... V> struct S<A, V...> { int n() { return A; } }; int main() { S<> s; return 0; }', 'cpp.incomplete-class'),
    ('template <int... V> struct S; template <int... V> struct S<V...> { int n() { return 0; } }; int main() { S<1> s; return s.n(); }', 'cpp.unsupported.class-templates'),
    ('template <int... V> struct S; template <int A, int... V> struct S<V..., A> { int n() { return 0; } }; int main() { S<1> s; return 0; }', 'cpp.template-argument-kind'),
    ('template <int... V> struct S; template <int A, int... V> struct S<A> { int n() { return 0; } }; int main() { S<1> s; return 0; }', 'cpp.invalid-pack'),
    ('template <int... V> struct S; template <int A, int... V> struct S<A, V...> { int n() { return A; } }; template <int A, int... W> struct S<A, W...> { int n() { return A; } }; int main() { return 0; }', 'cpp.redeclaration'),
    ('template <int... V> struct S { int n() { return V; } }; int main() { S<1> s; return s.n(); }', 'cpp.unsupported.variadic-templates'),
    ('template <int... V, int A> struct S {}; int main() { return 0; }', 'cpp.unsupported.variadic-templates'),
    ('template <typename... T> struct S; template <typename H, int... T> struct S<H, T...> { H v; }; int main() { return 0; }', 'cpp.template-argument-kind'),
    ('template <int N, int... V> struct S { int n() { return N; } }; int main() { S<> s; return s.n(); }', 'cpp.template-argument-count'),
    ('template <int... V> struct S; template <long... V> struct S { int n() { return 0; } }; int main() { S<1> s; return s.n(); }', 'cpp.redeclaration'),
    ('template <int... V> struct S; template <typename... V> struct S { int n() { return 0; } }; int main() { S<1> s; return s.n(); }', 'cpp.redeclaration'),
    ('template <long A, int... V> struct S; template <int B, int... V> struct S { int n() { return B; } }; int main() { S<0> s; return s.n(); }', 'cpp.redeclaration'),
    ('template <int A, int B> struct P { int n() { return B; } }; template <int... V> struct S { int n() { P<V...> p; return p.n(); } }; int main() { S<1> t; return t.n(); }', 'cpp.template-argument-count'),
    ('template <int... V> struct S { int n() { return 0; } }; int main() { int V = 3; S<V...> s; return s.n(); }', 'cpp.invalid-pack'),
)
GAPS = (
    ('template <typename T, T... V> struct S { int n() { return sizeof...(V); } }; int main() { S<int, 1> s; return s.n() - 1; }', 'cpp.unsupported.variadic-templates'),
    ('template <int... V> int f() { return sizeof...(V); } int main() { return f<1>() - 1; }', 'cpp.unsupported.variadic-templates'),
    ('template <int... V> struct S { template <int... W> int n() { return sizeof...(W); } }; int main() { S<1> s; return s.n<1>() - 1; }', 'cpp.unsupported.variadic-templates'),
    ('template <int... V> struct S { int n() { return 1; } }; template <int A, int... V> struct S<A, V...> { int n() { return 2; } }; template <int A> struct S<A, 3> { int n() { return 0; } }; int main() { S<1, 3> t; return t.n(); }', 'cpp.unsupported.class-templates'),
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
