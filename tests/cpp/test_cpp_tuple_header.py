"""<tuple> and the parts of <utility> that it uses, executed and compared with a reference compiler.

N4659 [tuple], [pair.astuple], [utility.inplace]. PROGRAMS count the copies, the moves and
the objects that are left. GAPS are valid C++17 that is not implemented; INVALID must be
rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = {
    'construction': r'''
#include <tuple>
#include <string>

static unsigned state = 7;
static void note(long value) { state = state * 31 + unsigned(value); }
static int digest() { return int(state % 1000003); }

static int copies, moves, live;
struct Value {
    int v;
    Value(int x) : v(x) { live++; }
    Value(const Value &o) : v(o.v) { copies++; live++; }
    Value(Value &&o) : v(o.v) { o.v = -1; moves++; live++; }
    Value &operator=(const Value &o) { v = o.v; copies++; return *this; }
    Value &operator=(Value &&o) { v = o.v; o.v = -1; moves++; return *this; }
    ~Value() { live--; }
};
static void counts() { note(copies); note(moves); note(live); }

struct Both { int a, b; Both(int x, int y) : a(x), b(y) {} };
int cpp_test_entry() {
    std::tuple<int, long, char> t(1, 2, 3), zero;
    note(std::get<0>(t)); note(std::get<1>(t)); note(std::get<2>(t)); note(std::get<1>(zero));
    {
        Value x(5);
        std::tuple<Value, std::string> u(x, "hello");
        counts();
        std::tuple<Value, std::string> w(std::move(u));
        counts(); note(std::get<0>(u).v); note(std::get<1>(w).size());
        u = w; counts();
        w = std::move(u); counts(); note(std::get<0>(w).v);
        w.swap(u); swap(w, u); counts();
        std::tuple<Value> one(3), two = one;
        note(std::get<Value>(two).v); counts();
    }
    counts();
    std::tuple<long> widened = std::tuple<int>(8); note(std::get<0>(widened));
    std::pair<int, long> pair(4, 5);
    std::tuple<long, long> from_pair(pair); from_pair = std::make_pair(6, 7);
    note(std::get<0>(from_pair)); note(std::get<1>(from_pair)); note(std::get<1>(pair));
    note(std::make_from_tuple<Both>(std::make_tuple(3, 4)).b);
    const auto deduced = std::make_tuple(1, "x"); note(std::get<1>(deduced)[0]); note(std::get<int>(deduced));
    return digest();
}
''',
    'references': r'''
#include <tuple>
#include <string>

static unsigned state = 7;
static void note(long value) { state = state * 31 + unsigned(value); }
static int digest() { return int(state % 1000003); }

int add(int a, long b, char c) { return a + int(b) + c; }
struct Scale { int by; int operator()(int a, long b, char) const { return by * (a + int(b)); } };
template <class... A> int total(const std::tuple<A...> &t) { return std::apply(add, t); }
int cpp_test_entry() {
    std::tuple<int, long, char> t(1, 2, 3);
    int a = 0; long b = 0;
    std::tie(a, b, std::ignore) = t; note(a); note(b);
    std::tie(a, b) = std::make_tuple(b, a); note(a); note(b);
    int i = 1; std::tuple<int &, const int &> s(i, i);
    std::get<0>(s) = 9; note(std::get<1>(s)); note(i);
    note(total(t)); note(std::apply(Scale{10}, t));
    int j = 2; std::tuple<int &, int &> r = std::tie(i, j); std::get<0>(r) = 7;
    auto u = std::tuple_cat(r, std::tie(j)); std::get<2>(u) = 8; note(i); note(j);
    auto f = std::forward_as_tuple(i, j); note(std::get<0>(f)); note(std::get<1>(f));
    note(std::get<0>(std::make_tuple(4, 5)));
    return digest();
}
''',
    'concatenation-and-order': r'''
#include <tuple>
#include <string>

static unsigned state = 7;
static void note(long value) { state = state * 31 + unsigned(value); }
static int digest() { return int(state % 1000003); }

static int copies, moves, live;
struct Value {
    int v;
    Value(int x) : v(x) { live++; }
    Value(const Value &o) : v(o.v) { copies++; live++; }
    Value(Value &&o) : v(o.v) { o.v = -1; moves++; live++; }
    Value &operator=(const Value &o) { v = o.v; copies++; return *this; }
    Value &operator=(Value &&o) { v = o.v; o.v = -1; moves++; return *this; }
    ~Value() { live--; }
};
static void counts() { note(copies); note(moves); note(live); }

int cpp_test_entry() {
    {
        std::tuple<Value, std::string> w(Value(5), "text");
        auto c = std::tuple_cat(w, std::make_tuple(7, 'c'), std::tuple<>(), std::make_pair(8, 9.5));
        counts();
        note(std::get<1>(c).size()); note(std::get<2>(c)); note(std::get<3>(c)); note(std::get<4>(c));
        note(long(std::get<5>(c) * 2)); note(std::tuple_size<decltype(c)>::value);
    }
    counts();
    std::tuple<int, long> p(1, 2), q(1, 3); std::tuple<long, int> r(1, 2); std::tuple<> e, g;
    note(p == q); note(p != q); note(p < q); note(p > q); note(p <= q); note(p >= q); note(p == r); note(q > r);
    note(e == g); note(e < g); note(std::make_tuple(std::string("a"), 1) < std::make_tuple(std::string("b"), 0));
    return digest();
}
''',
}
EXPECTED = {'construction': 655782, 'references': 204930, 'concatenation-and-order': 969612}
ADMITTED = (
    '#include <tuple>\nstd::tuple<int, long> f() { return {1, 2}; } int g() { std::tuple<int, long> t = f(); return std::get<0>(t); }',
    '#include <tuple>\nstatic_assert(std::tuple_size<std::tuple<int, long>>::value == 2 && std::tuple_size_v<const std::tuple<int>> == 1); std::tuple_element_t<1, std::tuple<int, long>> x = 0; long *p = &x;',
    '#include <tuple>\n#include <type_traits>\nstatic_assert(!std::is_constructible<std::tuple<int, int>, int>::value); static_assert(std::is_constructible<std::tuple<int, int>, int, long>::value); static_assert(!std::is_convertible<int, std::tuple<int, int>>::value);',
    '#include <tuple>\nstruct X { int v; explicit X(int i) : v(i) {} }; void f() { std::tuple<X, X> t(1, 2); }',
    '#include <tuple>\nstruct M { int v; M(int x) : v(x) {} M(M &&o) : v(o.v) {} }; void f() { std::tuple<M, int> t(M(3), 1); std::tuple<M, int> u(std::move(t)); }',
    '#include <utility>\nint f() { std::pair<int, long> p(1, 2); std::get<0>(p) = 5; return std::get<0>(p) + std::get<long>(p); }',
    '#include <utility>\nstruct S { int a; S(std::in_place_t, int x) : a(x) {} template<class T> S(std::in_place_type_t<T>, int x) : a(x) {} template<std::size_t I> S(std::in_place_index_t<I>, int x) : a(x + I) {} }; void f() { S a(std::in_place, 3), b(std::in_place_type<int>, 3), c(std::in_place_index<2>, 3); }',
    '#include <utility>\nint f() { const std::pair<int, long> p(1, 2); return std::get<int>(p) + std::get<long>(p) + std::get<long>(std::make_pair(3, 4L)); }',
    '#include <tuple>\nvoid f(std::tuple<int, long>); std::tuple<int, long> g(); void h() { f({1, 2}); f(g()); f(std::make_tuple(1, 2)); }',
)
INVALID = (
    ('#include <tuple>\nstruct X { int v; explicit X(int i) : v(i) {} }; void f(std::tuple<X>); void g() { f({1}); }', 'cpp.explicit-copy-list'),
    ('#include <tuple>\nstruct X { int v; explicit X(int i) : v(i) {} }; void f() { std::tuple<X, X> t = std::tuple<int, int>(1, 2); }', 'cpp.no-viable-overload'),
    ('#include <tuple>\nstruct X { X() = delete; }; void f() { std::tuple<int, X> t; }', 'cpp.no-viable-overload'),
    ('#include <tuple>\nvoid f() { std::tuple<int, long> t(1); }', 'cpp.no-viable-overload'),
    ('#include <tuple>\nint f() { std::tuple<int, int> t(1, 2); return std::get<int>(t); }', 'cpp.static-assertion-failed'),
    ('#include <tuple>\nint f() { std::tuple<int> t(1); return std::get<1>(t); }', 'cpp.incomplete-class'),
    ('#include <tuple>\nvoid f() { std::tuple<int> t(1); std::tuple<int, int> u(t); }', 'cpp.no-viable-overload'),
    ('#include <tuple>\nvoid f() { const std::tuple<int> t(1); std::get<0>(t) = 2; }', 'cpp.const-assignment'),
    ('#include <tuple>\nstruct M { int v; M(int x) : v(x) {} M(M &&o) : v(o.v) {} }; void f() { std::tuple<M, int> t(M(3), 1); std::tuple<M, int> u(t); }', 'cpp.use-of-deleted-function'),
    ('#include <tuple>\nvoid f() { std::tuple<const int, int> t(1, 2), u(3, 4); t = u; }', 'cpp.use-of-deleted-function'),
)
GAPS = (
    ('#include <tuple>\nvoid f() { constexpr std::tuple<int, long> t(1, 2); static_assert(std::get<1>(t) == 2); }', 'cpp.unsupported.constexpr-objects'),
    ('#include <tuple>\nvoid f() { std::tuple t(1, 2L); }', 'cpp.unsupported.class-templates'),
    ('#include <tuple>\nint f(int i) { return std::get<1>(std::forward_as_tuple(i, 5)); }', 'cpp.unsupported.references'),
    ('#include <tuple>\nstruct S { int f(int) { return 1; } }; int g(S &s) { return std::apply(&S::f, std::forward_as_tuple(s, 1)); }', 'cpp.unsupported.references'),
)


def units(name, target):
    source = PROGRAMS[name]
    sources = (source,) if isinstance(source, str) else source
    return [(name + str(index) + '.cpp', preprocess_cpp(text, target_triple=target, source_name=name + '.cpp'))
            for index, text in enumerate(sources)]


@pytest.mark.parametrize('name', PROGRAMS)
def test_programs_compile_to_stable_linux_artifacts(owned_only, name):
    sources = units(name, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(sources).objects == compile_host_cpp(sources).objects


@pytest.mark.parametrize('name', PROGRAMS)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, tmp_path, monkeypatch):
    assert run_owned_cpp(units(name, TARGET), tmp_path, monkeypatch) == EXPECTED[name]


@pytest.mark.parametrize('name', PROGRAMS)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, tmp_path):
    source = PROGRAMS[name]
    sources = (source,) if isinstance(source, str) else source
    assert run_reference_cpp([(name + str(index) + '.cpp', text) for index, text in enumerate(sources)],
                             tmp_path) == EXPECTED[name]


def parse(source):
    return CppParser(target_triple=TARGET).parse(preprocess_cpp(source, target_triple=TARGET, source_name='unit.cpp'))


@pytest.mark.parametrize('source', ADMITTED)
def test_valid_programs_are_admitted(source):
    parse(source)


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


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, False) for source, _ in INVALID] + [(source, True) for source, _ in GAPS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects([('unit.cpp', source)], tmp_path)
    assert rejected is not valid, message
