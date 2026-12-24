"""C++17 <optional> of class types: constructors, assignment, access, swap and comparison.

N4659 [optional]. The program counts live objects and marks copies and moves, so the
test covers which constructor, assignment and destructor run. GAPS are explicit.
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
    ('class-values-and-disengagement', 2003620092, r'''
#include <optional>
#include <string>
#include <utility>
#include <vector>
''' + RECORDER + r'''
int live = 0;
struct Tracked {
    int value;
    Tracked(int v) : value(v) { ++live; }
    Tracked(int a, int b) : value(a * 10 + b) { ++live; }
    Tracked(const Tracked &o) : value(o.value + 100) { ++live; }
    Tracked(Tracked &&o) noexcept : value(o.value) { o.value = -1; ++live; }
    Tracked &operator=(const Tracked &o) { value = o.value + 1000; return *this; }
    Tracked &operator=(Tracked &&o) noexcept { value = o.value; o.value = -2; return *this; }
    ~Tracked() { --live; }
    bool operator==(const Tracked &o) const { return value == o.value; }
    bool operator!=(const Tracked &o) const { return value != o.value; }
    bool operator<(const Tracked &o) const { return value < o.value; }
};
struct MoveOnly {
    int *p;
    explicit MoveOnly(int v) : p(new int(v)) {}
    MoveOnly(MoveOnly &&o) noexcept : p(o.p) { o.p = nullptr; }
    MoveOnly &operator=(MoveOnly &&o) noexcept { delete p; p = o.p; o.p = nullptr; return *this; }
    MoveOnly(const MoveOnly &) = delete;
    ~MoveOnly() { delete p; }
};
struct Plain { int a; double b; };
struct Empty {};

std::optional<Tracked> find(int key) {
    if (key < 0) return std::nullopt;
    if (key == 0) return Tracked(7);
    return std::optional<Tracked>(std::in_place, key, 5);
}
std::optional<std::string> name(bool given) { if (given) return "given"; return {}; }
int take(std::optional<int> v) { return v.value_or(-9); }
int length(const std::optional<std::string> &s) { return s ? int(s->size()) : -1; }

static void program() {
    {
        std::optional<Tracked> none, a = find(3), b = find(0), c = find(-1);
        printf("%d %d %d %d %d\n", none.has_value(), a->value, (*b).value, c.has_value(), live);
        std::optional<Tracked> d(a);
        std::optional<Tracked> e(std::move(a));
        printf("%d %d %d %d\n", d->value, e->value, a->value, live);
        none = b;
        printf("%d ", none->value);
        none = d;
        printf("%d ", none->value);
        none = std::move(d);
        printf("%d %d %d\n", none->value, d->value, live);
        none = Tracked(4);
        printf("%d ", none->value);
        none = std::nullopt;
        printf("%d %d\n", none.has_value(), live);
        none.emplace(8, 9);
        Tracked &made = none.emplace(2);
        printf("%d %d %d\n", none->value, made.value, live);
        none.swap(c);
        printf("%d %d %d\n", none.has_value(), c->value, live);
        swap(b, e);
        printf("%d %d\n", b->value, e->value);
        b.reset();
        printf("%d %d\n", bool(b), live);
        printf("%d %d %d %d %d\n", b == none, e == c, e != c, e < c, b < c);
        printf("%d %d %d %d\n", b == std::nullopt, std::nullopt != e, e == Tracked(7), Tracked(8) < e);
        printf("%d %d\n", b.value_or(Tracked(44)).value, e.value_or(Tracked(44)).value);
        printf("%d\n", std::move(e).value_or(6).value);
        b = {};
        printf("%d %d\n", b.has_value(), live);
        const std::optional<Tracked> k(find(2));
        printf("%d %d %d\n", k.value().value, (*k).value, std::move(k)->value);
        Tracked out = *std::move(c);
        printf("%d %d %d\n", out.value, c->value, live);
    }
    printf("live %d\n", live);
    {
        std::optional<MoveOnly> m(std::in_place, 5), n;
        n = std::move(m);
        printf("%d %d %d\n", *n->p, m.has_value(), m->p == nullptr);
        MoveOnly got = std::move(n).value();
        printf("%d %d\n", *got.p, n->p == nullptr);
        std::optional<MoveOnly> r = MoveOnly(6);
        r = MoveOnly(7);
        printf("%d\n", *r->p);
        auto s = std::make_optional<MoveOnly>(8);
        printf("%d\n", *s->p);
    }
    try {
        std::optional<int> x;
        printf("%d\n", x.value());
    } catch (const std::bad_optional_access &e) {
        printf("%d\n", e.what()[0] == 'b');
    }
    std::optional<std::string> s = name(true), t = name(false);
    printf("%s %d %d %d\n", s->c_str(), length(s), length(t), length(std::string("abc")));
    printf("%s %s\n", t.value_or("other").c_str(), s.value_or("other").c_str());
    s = "assigned";
    t = s;
    printf("%s %d %d\n", t->c_str(), t == s, t == std::string("assigned"));
    std::optional<std::vector<int>> v(std::in_place, 3, 4);
    v->push_back(9);
    printf("%d %d\n", int(v->size()), (*v)[3]);
    auto w = std::make_optional(5);
    auto z = std::make_optional<Tracked>(6, 1);
    printf("%d %d %d\n", *w, z->value, take(3));
    printf("%d %d\n", take(std::nullopt), take({}));
    std::optional<Plain> p = Plain{1, 2.5};
    std::optional<Plain> q;
    q = p;
    printf("%d %g\n", q->a, q->b);
    std::optional<Empty> h, i = Empty();
    printf("%d %d\n", h.has_value(), i.has_value());
    std::optional<const int> ci = 4;
    printf("%d\n", *ci);
    std::optional<long> l = w;
    l = w;
    printf("%ld %d\n", *l, l == 5);
    printf("%d %d %d %d\n", w < 6, 6 > w, w >= 5, std::nullopt < w);
    std::optional<std::optional<int>> oo = std::optional<int>();
    printf("%d %d\n", oo.has_value(), oo->has_value());
    if (std::optional<int> found = w; found && *found == 5) printf("found %d\n", *found);
}
int cpp_test_entry() { program(); return recorded(); }
'''),
)
# Rejected by both compilers.
INVALID = (
    ('#include <optional>\n#include <string>\nstd::optional<int&> v;', 'cpp.static-assertion-failed'),
    ('#include <optional>\n#include <string>\nstd::optional<std::nullopt_t> v;', 'cpp.static-assertion-failed'),
    ('#include <optional>\n#include <string>\nstd::optional<int[2]> v;', 'cpp.static-assertion-failed'),
    ('#include <optional>\n#include <string>\nstd::optional<std::in_place_t> v;', 'cpp.static-assertion-failed'),
    ('#include <optional>\n#include <string>\nstd::optional<int> f(){return {std::in_place,1,2};}', 'cpp.no-viable-overload'),
    ('#include <optional>\n#include <string>\nstruct M{M();M(M&&);};std::optional<M> v;void f(){std::optional<M> w(v);}', 'cpp.use-of-deleted-function'),
    ('#include <optional>\n#include <string>\nstd::optional<int> v="text";', 'cpp.no-viable-overload'),
    ('#include <optional>\n#include <string>\nstruct S{explicit S(int);};std::optional<S> v=1;', 'cpp.no-viable-overload'),
    ('#include <optional>\n#include <string>\nstd::optional<const int> v;void f(){v=1;}', 'cpp.use-of-deleted-function'),
    ('#include <optional>\n#include <string>\nstd::nullopt_t v;', 'cpp.no-viable-overload'),
    ('#include <optional>\n#include <string>\nstd::optional<std::string> v;bool f(){return v==1;}', 'cpp.no-viable-overload'),
)
# Valid programs that are not implemented.
GAPS = (
    ('#include <optional>\n#include <string>\nconstexpr std::optional<int> v(3);', 'cpp.unsupported.inline-variables'),
    ('#include <optional>\n#include <string>\nstd::optional v(3);', 'cpp.unsupported.class-templates'),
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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++17') == expected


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
