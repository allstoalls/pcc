"""Arrays of classes with constructors or destructors: locals, members and `new[]`.

N4659 [dcl.init.aggr], [class.copy.ctor], [except.ctor]/3, [expr.new], [expr.delete].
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
    ('elements-are-constructed-in-order', 2126910538, r'''
#include <new>
#include <string>
#include <utility>
''' + RECORDER + r'''
int live = 0, limit = 1000; char text[256]; int used = 0;
struct T { int id; T() : id(live) { if (live == limit) throw 1; ++live; } T(int n) : id(n) { if (live == limit) throw 2; ++live; } T(const T &o) : id(o.id) { if (live == limit) throw 3; ++live; } T(T &&o) noexcept : id(o.id) { o.id = -1; ++live; } T &operator=(const T &o) { id = o.id + 100; return *this; } ~T() { --live; if (used < 250) used += snprintf(text + used, 256 - used, "%d ", id); } };
struct Pair { T a[2]; int plain[3]; std::string names[2][2]; }; struct Holder { T t[3]; int k; Holder() : k(1) {} explicit Holder(int n) : t{n, n + 1}, k(n) {} };
struct Defaults { std::string s[2] = {"a", "bc"}; int d[3] = {1, 2}; T t[2]{7}; double z[2]{}; }; struct Wide { alignas(16) long double w; ~Wide() { ++live; } };
struct Count { static int made; int n; Count(int k = made++) : n(k) {} }; int Count::made = 0; template<class U, int N> struct Fixed { U u[N]; int size() const { return N; } }; struct Trivial { int a, b; };
static void show(const char *s) { printf("%s live%d [%s]\n", s, live, text); used = 0; text[0] = 0; }
int cpp_test_entry() {
    { T a[3]; T b[] = {4, T(5), {6}}; const T c[4]{8, 9}; printf("%d%d %d%d%d %d%d ", a[0].id, a[2].id, b[0].id, b[1].id, b[2].id, c[1].id, c[3].id > 5); } show("local");
    { Pair p{{1, 2}, {3}, {{"x", "y"}, {"z"}}}; Pair q = p, r = std::move(p); printf("%d %d %s%s%s| %d %s ", q.a[1].id, q.plain[0], q.names[0][1].c_str(), q.names[1][0].c_str(), q.names[1][1].c_str(), p.a[0].id, p.names[0][0].c_str()); q = r; printf("%d ", q.a[1].id); } show("member");
    { Holder h, i(5); Holder j = i; printf("%d %d %d ", h.k, i.t[1].id, j.t[2].id >= 0); } show("holder"); { Defaults d; Defaults e = d; printf("%s%s %d%d%d %d %.1f ", e.s[0].c_str(), e.s[1].c_str(), d.d[0], d.d[1], d.d[2], d.t[0].id, d.z[1]); } show("defaults");
    { int n = 3; T *p = new T[n]; T *q = new T[4]{1, 2}; T *r = new T[]{7, 8, 9}; printf("%d %d %d ", p[1].id, q[1].id, r[2].id); delete[] p; delete[] q; delete[] r; } show("new");
    limit = live + 2; try { T a[5]; } catch (int e) { printf("e%d ", e); } show("throw local"); try { new T[5]; } catch (int e) { printf("e%d ", e); } show("throw new"); try { Holder h(3); } catch (int e) { printf("e%d ", e); } show("throw member"); try { Pair p{{1, 2}, {}, {}}; Pair q = p; } catch (int e) { printf("e%d ", e); } show("throw copy"); limit = 1000;
    int *z = new int[4]{1, 2}, *v = new int[3](); Trivial *t = new Trivial[2]{{1, 2}}; printf("%d%d%d%d %d%d %d%d%d\n", z[0], z[1], z[2], z[3], v[0], v[2], t[0].b, t[1].a, t[1].b); delete[] z; delete[] v; delete[] t; std::string *none = new (std::nothrow) std::string[2]; none[1] = "set"; printf("%s\n", none[1].c_str()); delete[] none;
    std::string two[2][3] = {{"a", "b"}, {"c"}}; std::string flat[2][2] = {"p", "q", "r"}; printf("%s%s%s %s%s%s %zu\n", two[0][0].c_str(), two[0][1].c_str(), two[1][0].c_str(), flat[0][1].c_str(), flat[1][0].c_str(), flat[1][1].c_str(), sizeof(two) / sizeof(two[0])); Count c[3], *d = new Count[2]; printf("%d%d %d %d\n", c[0].n, c[2].n, d[1].n, Count::made); delete[] d;
    { Fixed<std::string, 2> f{{"m", "n"}}, g = f; g.u[0] += "!"; Fixed<T, 2> k{}; printf("%s%s %d %d\n", f.u[0].c_str(), g.u[0].c_str(), g.size(), (int)(k.u[1].id >= 0)); } live = 0; { Wide *w = new Wide[2]; printf("%d ", (int)(reinterpret_cast<unsigned long>(w) % 16)); delete[] w; } show("wide"); T *null = nullptr; delete[] null;
  return recorded();
}
'''),
    ('pointer-to-an-array-of-unknown-bound', 465, r'''
extern int table[]; int (*whole)[] = &table; int table[3] = {4, 5, 6};
int at(int (*p)[], int i) { return (*p)[i]; }
int cpp_test_entry() { int own[2] = {1, 2}; (*whole)[1] += 1; int (*q)[] = reinterpret_cast<int (*)[]>(&own);
  return at(whole, 0) * 100 + (*whole)[1] * 10 + at(whole, 2) - at(q, 0); }
'''),
)
INVALID = (
    'struct S { S(int) {} }; void f() { S a[2]; }',
    'struct S { S(int) {} }; void f() { S a[2] = {1}; }',
    'struct S { S() {} }; void f() { S a[1] = {{}, {}}; }',
    'struct S { explicit S(int) {} }; void f() { S a[1] = {1}; }',
    'struct S { S(int) {} }; struct H { S a[2]; H() {} };',
    'struct S { S() {} S(const S &) = delete; }; struct H { S a[2]; }; void f(H &h) { H g = h; }',
    'class S { ~S() {} }; void f() { S a[2]; }',
    'struct S { S() {} }; void f() { new S[1]{{}, {}}; }',
    'void f() { new int[]; }',
    'int f(int (*p)[]) { return p[1][0]; }',
)
GAPS = (
    ('struct S { S() {} int k; }; void f(int n) { new S[n][2]{{}, {}}; }', 'cpp.unsupported.allocation'),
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
