"""References to arrays, and the array arguments that they bind.

C++17 [dcl.ref], [temp.deduct.call]/2-4, [temp.deduct.type]/17, [over.ics.ref] and
[over.ics.rank]/3.2.
"""
import re
import subprocess

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE, REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)

PROGRAMS = {
    "ordinary-functions": """
typedef int Row[3];
struct P { int x; int y; };
struct H { int v[3]; };
int total(const int (&a)[3]) { int s = 0; for (int i = 0; i < 3; ++i) s += a[i]; return s; }
void set(int (&a)[3], int k) { a[1] = k; }
int plain(Row &r) { return r[2]; }
int deep(const int (&g)[2][3]) { return g[1][2]; }
int size(const char (&s)[4]) { return (int)sizeof(s); }
int points(P (&p)[2]) { p[1].y = 9; return p[0].x; }
int over(const int *) { return 1; }
int over(const int (&)[2]) { return 2; }
int cpp_test_entry() {
    int a[3] = {1, 2, 3}; int g[2][3] = {{1, 2, 3}, {4, 5, 6}}; P p[2] = {{7, 0}, {0, 0}}; H h = {{4, 5, 6}};
    set(a, 5);
    if (total(a) != 9 || plain(a) != 3 || deep(g) != 6 || size("abc") != 4) return 1;
    if (points(p) != 7 || p[1].y != 9 || total(h.v) != 15 || total(g[1]) != 15) return 2;
    int (&r)[3] = a; r[0] = 10; const int (&cr)[3] = a;
    if (a[0] != 10 || cr[0] != 10 || sizeof(r) != sizeof(a) || &r[0] != a) return 3;
    int *q = r; int n = 0; for (int x : r) n += x; for (int &x : r) x = 1;
    if (q[1] != 1 || n != 18 || total(cr) != 3) return 4;
    auto &whole = g;
    if (sizeof(whole) != sizeof(g) || &whole[1][0] != &g[1][0]) return 5;
    return 42;
}
""",
    "deduced-bounds": """
typedef decltype(sizeof(0)) size_t;
template<class T, size_t N> constexpr T *first(T (&a)[N]) { return a; }
template<class T, size_t N> constexpr T *last(T (&a)[N]) { return a + N; }
template<class T, size_t N> constexpr size_t count(const T (&)[N]) { return N; }
template<class T, int N> int sum(const T (&a)[N]) { int s = 0; for (int i = 0; i < N; ++i) s += a[i]; return s; }
template<class T, size_t N, size_t M> size_t cells(T (&)[N][M]) { return N * 10 + M; }
template<class T> T pick(T (&a)[4]) { return a[3]; }
template<size_t N> int text(const char (&s)[N]) { return (int)N + s[0]; }
template<class T, size_t N> bool same(const T (&a)[N], const T (&b)[N]) { return a[N - 1] == b[N - 1]; }
int cpp_test_entry() {
    int a[4] = {1, 2, 3, 4}; const int c[3] = {5, 6, 7}; int g[2][3] = {{1, 2, 3}, {4, 5, 6}}; int d[4] = {0, 0, 0, 4};
    if (*first(a) != 1 || last(a) - first(a) != 4 || last(c)[-1] != 7) return 1;
    if (count(a) != 4 || count(c) != 3 || sum(a) != 10 || sum(c) != 18) return 2;
    if (cells(g) != 23 || pick(a) != 4 || text("abc") != 4 + 'a') return 3;
    if (!same(a, d) || first<int, 4>(a) != a || first<int>(a) != a) return 4;
    return 42;
}
""",
    "constructors-members-and-overloads": """
typedef decltype(sizeof(0)) size_t;
template<class T> struct ArrayRef {
    const T *data; size_t length;
    ArrayRef(const T *d, size_t n) : data(d), length(n) {}
    template<size_t N> ArrayRef(const T (&a)[N]) : data(a), length(N) {}
    T back() const { return data[length - 1]; }
};
struct Buf {
    int v[4];
    template<size_t N> int fill(const int (&a)[N]) { for (size_t i = 0; i < N; ++i) v[i] = a[i]; return (int)N; }
    int first(int (&a)[2]) { return a[0]; }
    int first(int *a) { return -a[0]; }
};
int over(const int *) { return 1; }
int over(const int (&)[2]) { return 2; }
template<class T> int kind(const T &) { return 1; }
template<class T, size_t N> int kind(const T (&)[N]) { return 2; }
template<class T> constexpr int decays(T p) { return sizeof(p); }
template<class T> int whole(const T &) { return sizeof(T); }
int refs(ArrayRef<int> r) { return r.back(); }
int cpp_test_entry() {
    int a[2] = {3, 4}; const int c[3] = {5, 6, 7};
    ArrayRef<int> r(a), s(c);
    if (r.length != 2 || r.back() != 4 || s.length != 3 || s.back() != 7) return 1;
    Buf b = {{0, 0, 0, 0}};
    if (b.fill(c) != 3 || b.v[2] != 7) return 2;
    if (over(a) != 2 || over(c) != 1) return 3;
    if (kind(a) != 2 || kind(3) != 1 || kind("ab") != 2) return 4;
    if (decays(a) != sizeof(int *) || whole(a) != 8 || whole("abc") != 4) return 5;
    return 42;
}
""",
    "partial-ordering": """
typedef decltype(sizeof(0)) size_t;
template<class T> int kind(const T &) { return 1; }
template<class T, size_t N> int kind(const T (&)[N]) { return 2; }
template<class T> int kind(const T (&)[3]) { return 3; }
template<size_t N> int kind(const char (&)[N]) { return 4; }
template<class T> constexpr int plain(T &) { return 1; }
template<class T, size_t N> int plain(T (&)[N]) { return 2; }
template<class T, size_t N, size_t M> int plain(T (&)[N][M]) { return 3; }
int cpp_test_entry() {
    int a[2] = {3, 4}; int b[3] = {5, 6, 7}; int g[2][2] = {{1, 2}, {3, 4}}; const int c[2] = {1, 2}; int n = 0;
    if (kind(a) != 2 || kind(b) != 3 || kind("a") != 4 || kind(n) != 1 || kind(c) != 2) return 1;
    if (plain(n) != 1 || plain(a) != 2 || plain(g) != 3 || plain(c) != 2) return 2;
    return 42;
}
""",
}
SIGNATURES = """
template<class T, unsigned long N> int size(const T (&)[N]) { return N; }
template<class T, unsigned long N> int both(T (&a)[N], T (&b)[N]) { return a[0] + b[0]; }
template<class T, unsigned long N, unsigned long M> int rows(T *(&a)[N][M], T *b) { return N; }
template<class T> int four(T (&a)[4], const T (&b)[4]) { return a[0]; }
int plain(const int (&a)[3], int (&b)[2][3]) { return a[0]; }
int use(int (&a)[4], int *(&p)[2][3], int (&g)[2][3]) {
    return size(a) + size("ab") + both(a, a) + rows(p, p[0][0]) + four(a, a) + plain(g[0], g);
}
"""


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_owned_program(name, tmp_path, monkeypatch):
    assert run_owned_cpp([("arrays.cpp", PROGRAMS[name])], tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_reference_result(name, tmp_path):
    assert run_reference_cpp([("arrays.cpp", PROGRAMS[name])], tmp_path) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_symbol_names_are_those_of_the_reference_compiler(tmp_path):
    source = tmp_path / "names.cpp"
    source.write_text(SIGNATURES)
    subprocess.run([REFERENCE, "-std=c++17", "-c", str(source), "-o", str(tmp_path / "names.o")], check=True)
    listed = subprocess.run(["nm", str(tmp_path / "names.o")], check=True, capture_output=True, text=True).stdout
    # Mach-O puts one more underscore in front of every C name than ELF does.
    expected = {name for name in re.findall(r"\b_?(_Z\w+)", listed)}
    parser = CppParser(TARGET)
    tree = parser.parse(SIGNATURES)
    names = {node.decl.name for node in tree.ext if hasattr(node, "decl")}
    assert {name for name in names if name.startswith("_Z")} == expected


ERRORS = {
    "bound": ("int f(int (&a)[3]); int g() { int a[2] = {1, 2}; return f(a); }", "cpp.no-viable-overload"),
    "const-elements": ("int f(int (&a)[2]); int g() { const int a[2] = {1, 2}; return f(a); }", "cpp.no-viable-overload"),
    "pointer": ("int f(int (&a)[2]); int g(int *p) { return f(p); }", "cpp.no-viable-overload"),
    "different-bounds": (
        "template<class T, int N> int f(T (&a)[N], T (&b)[N]) { return N; }"
        "int g() { int a[2] = {1, 2}; int b[3] = {1, 2, 3}; return f(a, b); }", "cpp.no-viable-overload"),
    "pointer-for-a-bound": (
        "template<class T, int N> int f(T (&a)[N]) { return N; } int g(int *p) { return f(p); }",
        "cpp.no-viable-overload"),
    "array-of-references": ("int f(int &a[2]);", "cpp.invalid-array-element"),
}


@pytest.mark.parametrize("name", ERRORS)
def test_errors(name):
    text, code = ERRORS[name]
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(text)
    assert error.value.code == code


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", ERRORS)
def test_reference_rejects_the_same_sources(name, tmp_path):
    rejected, message = reference_rejects([("error.cpp", ERRORS[name][0])], tmp_path)
    assert rejected, message
