"""Constructor templates that a using-declaration takes from the base, and deleted member function templates.

N4659 [class.inhctor.init], [over.match.funcs]/8, [temp.param]/9, [dcl.fct.def.delete].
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
    ('views-and-packs', 887393507, r'''
#include <string>
#include <type_traits>
#include <vector>
''' + RECORDER + r'''
struct Sized { int n[3]; int size() const { return 3; } const int *data() const { return n; } };
template <class T> struct View {
    const T *p; std::size_t n;
    View() : p(nullptr), n(0) {}
    View(const T *q, std::size_t k) : p(q), n(k) {}
    template <class C, class U = decltype(std::declval<C>().data()),
              class = std::enable_if_t<std::is_same_v<U, T *> || std::is_same_v<U, const T *>>>
    View(const C &c) : p(c.data()), n(c.size()) {}
    template <std::size_t N> View(const T (&a)[N]) : p(a), n(N) {}
    template <class U> std::enable_if_t<std::is_same_v<U, T>, View<T>> &operator=(U &&) = delete;
    int total() const { int t = 0; for (std::size_t i = 0; i < n; ++i) t += p[i]; return t; }
};
template <class T> struct Span : View<T> {
    using View<T>::View;
    int extra = 7;
    template <class U> Span(const View<U> &v, U *) : View<T>(v.p, v.n) { extra = 8; }
    Span<T> tail() const { return Span<T>(this->p + 1, this->n - 1); }
};
struct Loud { int v; Loud(int k) : v(k) { printf("+%d ", v); } Loud(const Loud &o) : v(o.v) { printf("copy "); } ~Loud() { printf("-%d ", v); } };
struct Base {
    int n; std::string s;
    template <class T> Base(T t, std::string text = "none") : n(int(t)), s(std::move(text)) { printf("one "); }
    template <class... A> Base(Loud &l, A &&...a) : n(l.v + int(sizeof...(a))), s("pack") { ((printf("%d ", int(a))), ...); }
    template <class T> explicit Base(T *t) : n(*t), s("pointer") {}
    Base(const Base &) = default;
};
struct Middle : Base { using Base::Base; int m = n * 2; };
struct Last : Middle { using Middle::Middle; Loud own{m + 1}; };
struct Hides : Base { using Base::Base; template <class T> Hides(T t, std::string text = "hidden") : Base(0, text) { n = int(t) + 1000; } };
struct Moved { int k; template <class T> Moved(T &&t) : k(std::is_lvalue_reference_v<T> ? 1 : 2) {} Moved(const Moved &) = default; };
struct Passes : Moved { using Moved::Moved; };
int cpp_test_entry() {
    Sized z{{5, 6, 9}}; int a[] = {1, 2, 3, 4}; std::vector<int> v{4, 5, 6};
    Span<int> x(z), y(a), w(v), e, c(View<int>(a, 2), a);
    printf("%d %d %d %d %d %d %d\n", x.total(), y.total(), w.total(), int(e.n), c.total(), c.extra, y.extra);
    printf("%d %d\n", y.tail().total(), w.tail().tail().total());
    y = w; printf("%d\n", y.total());
    { Last l(4.5); printf("%d %d %s ", l.n, l.m, l.s.c_str()); Last t(3, "text"); printf("%s\n", t.s.c_str()); }
    { Loud o(20); Last l(o), k(o, 1, 'a', 2.5); printf("%d %d %s\n", l.n, k.n, k.s.c_str()); int i = 6; Last q(&i); printf("%d %s\n", q.n, q.s.c_str()); Last r(q); printf("%d\n", r.m); }
    Hides h(3), g(4, "given"); printf("%d %s %d %s\n", h.n, h.s.c_str(), g.n, g.s.c_str());
    int i = 0; Passes p(i), q(5), r(p); printf("%d %d %d\n", p.k, q.k, r.k);
    printf("%d %d %d\n", int(std::is_constructible_v<Span<int>, Sized>), int(std::is_constructible_v<Span<int>, int *, int>), int(std::is_convertible_v<int *, Last>));
  return recorded();
}
'''),
)
INVALID = (
    'struct H { template<class T> explicit H(T t) {} }; struct R : H { using H::H; }; void f() { R r = 4; }',
    'struct H { template<class T> H(const T &t) {} H(const H &) = default; }; struct R : H { using H::H; }; void f(H &h) { R r(h); }',
    'class H { template<class T> H(T t) {} }; struct R : H { using H::H; }; void f() { R r(1); }',
    "struct H { template<class T> H(T t) = delete; H(int) {} }; struct R : H { using H::H; }; void f() { R r('c'); }",
    'struct H { template<class T, class = decltype(T().size())> H(T t) {} }; struct R : H { using H::H; }; void f() { R r(3); }',
    'struct H { template<class T> H(T *t) {} }; struct R : H { using H::H; }; void f() { R r(nullptr); }',
    "struct R { template<class T> int g(T t) = delete; int g(int x) { return x; } }; int f() { R r; return r.g('c'); }",
    'template<class T> struct R { template<class U> R &operator=(U *) = delete; }; void f(R<int> &r, int *p) { r = p; }',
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
