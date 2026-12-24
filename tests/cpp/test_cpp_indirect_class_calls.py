"""Classes by value through pointers to functions, member pointers and virtual functions.

N4659 [expr.call], [conv.func], [expr.mptr.oper]; Itanium C++ ABI 3.1. A caller that
does not know the callee uses the convention that the types give: the address of the
result object, and the address of an argument that has a destructor or a copy
constructor of its own. The programs print each copy, move and destruction.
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
    ('results-and-arguments', 1826498387, r'''
#include <functional>
#include <string>
#include <utility>
#include <vector>
''' + RECORDER + r'''
struct Loud { int n; Loud(int k) : n(k) { printf("+%d ", n); } Loud(const Loud &o) : n(o.n + 10) { printf("copy%d ", n); } Loud(Loud &&o) : n(o.n + 1) { o.n = 0; printf("move%d ", n); } ~Loud() { printf("-%d ", n); } };
struct Pair { long a, b, c; }; struct Small { short a; char b; };
std::string join(std::string a, const std::string &b, int n) { for (int i = 0; i < n; ++i) a += b; return a; }
Loud pass(Loud l) { return Loud(l.n * 2); } int read(Loud l) { return l.n; } Pair pair(Pair p, Small s) { return {p.c, p.b + s.a, p.a + s.b}; }
using Join = std::string (*)(std::string, const std::string &, int); typedef Loud Pass(Loud);
Join choose(bool b) { return b ? join : nullptr; }
struct Shape { int k; virtual ~Shape() {} virtual std::string name() const { return "shape"; } virtual Loud loud(Loud l) { return Loud(l.n + k); } virtual Pair pair() { return {1, 2, 3}; } virtual int take(std::string s) const = 0; };
struct Circle : Shape { std::string name() const override { return "circle with a name that is long"; } Loud loud(Loud l) override { return Shape::loud(Loud(l.n * 100)); } int take(std::string s) const override { return (int)s.size() + k; } };
struct Deeper final : Circle { std::string name() const override { return Circle::name() + "!"; } Pair pair() override { return {4, 5, 6}; } };
struct Holder { Join f; Loud (*g)(Loud); std::string text(std::string s) const { return s + "?"; } Loud loud(int n) { return Loud(n); } std::vector<int> numbers(int n) { return std::vector<int>(n, 7); } };
int cpp_test_entry() {
    Join f = join; printf("%s %s\n", f("a", "bc", 2).c_str(), choose(true)(std::string("x"), "y", 1).c_str());
    Pass *p = pass; { Loud l = p(Loud(3)); printf("= %d ", l.n); } printf("\n"); { int (*r)(Loud) = read; Loud l(5); printf("= %d ", r(l)); printf("= %d ", (*r)(std::move(l))); } printf("\n");
    Pair (*q)(Pair, Small) = pair; Pair v = q(Pair{1, 2, 3}, Small{4, 5}); printf("%ld %ld %ld\n", v.a, v.b, v.c);
    Circle c; c.k = 4; Deeper d; d.k = 6; Shape *shapes[] = {&c, &d}; for (Shape *s : shapes) { printf("%s ", s->name().c_str()); Loud l = s->loud(Loud(2)); printf("= %d %ld %d\n", l.n, s->pair().b, s->take("four")); }
    const Shape &s = d; std::string n = s.name(); printf("%s %s\n", n.c_str(), s.Shape::name().c_str());
    Holder h{join, pass}; printf("%s ", h.f("1", "2", 3).c_str()); h.g(Loud(1)); printf("\n");
    std::string (Holder::*m)(std::string) const = &Holder::text; Loud (Holder::*o)(int) = &Holder::loud; auto z = &Holder::numbers; printf("%s ", (h.*m)("why").c_str()); printf("%d ", ((&h)->*o)(9).n); printf("%d\n", (int)(h.*z)(3).size());
    std::function<std::string(std::string, int)> fn = [](std::string a, int k) { return a + std::string(k, '.'); }; printf("%s\n", fn("dots", 3).c_str());
    std::function<Loud(Loud)> g = pass; { Loud l = g(Loud(8)); printf("= %d ", l.n); } printf("\n"); std::function<std::vector<std::string>()> list = [] { return std::vector<std::string>{"a", "b"}; }; printf("%d\n", (int)list().size());
  return recorded();
}
'''),
    ('protected-member-templates', 2049662852, r'''
#include <string>
''' + RECORDER + r'''
struct Parser {
  protected:
    template <typename T> static bool parse(const std::string &text, T *value) { *value = (T)text.size(); return !text.empty(); }
    template <class T> int next(T t) { return int(t) + step; }
    static int one() { return 1; }
    int step = 2;
};
struct Flag : Parser {
    int n; bool set;
    explicit Flag(const std::string &text) : set(Parser::parse<int>(text, &n)) { long m; set = Parser::parse(text, &m) && set; n += int(m) * 100; }
    int sum(Flag &other) { return next(1) + Parser::next<int>(1) + this->next(2.5) + other.next('a') + Parser::one() + one(); }
};
template <class T> struct Typed : Flag { using Flag::Flag; T get() { T t; return parse("four", &t) ? t : T(); } };
int cpp_test_entry() {
    Flag f("abc"), g(""); printf("%d %d %d %d\n", f.n, f.set, g.set, f.sum(g));
    Typed<double> t("x"); printf("%.1f %d\n", t.get(), t.n);
  return recorded();
}
'''),
)
INVALID = (
    'struct S { S(const S &); ~S(); }; S f(S); int (*p)(S) = f;',
    'struct S { S(const S &); ~S(); }; S f(S); void g(S s) { S (*p)(S) = f; p(1); }',
    'struct S { S(const S &) = delete; }; void g(void (*p)(S), S &s) { p(s); }',
    'struct A { protected: template<class T> int get(T t); }; struct B : A { int f(A &a) { return a.get(1); } };',
    'struct A { protected: template<class T> static int get(T t); }; int f() { return A::get(1); }',
    'struct A { private: template<class T> int get(T t); }; struct B : A { int f() { return get(1); } };',
)
GAPS = (
    ('struct S; using F = S (*)(S);', 'cpp.unsupported.function-pointers'),
    ('struct S { ~S(); }; struct A { virtual S f(); }; auto p = &A::f;', 'cpp.unsupported.member-pointers'),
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
