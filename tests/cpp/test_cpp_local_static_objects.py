"""Objects with static storage in a block, which code initializes when control first gets there.

N4659 [stmt.dcl]/4. An initialization that throws is tried again. All units share the
object of an inline function or of a template specialization.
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
    ('initialized-once', 140069804, r'''
#include <string>
#include <vector>
''' + RECORDER + r'''
int made;
int next() { return ++made; }
struct Noisy { int id; Noisy(int i) : id(i) { printf("+%d ", id); } ~Noisy() { printf("-%d ", id); } };
int counter() { static int first = next(); return first++; }
const std::string &empty() { static const std::string text; return text; }
inline const std::string &name(int n) { static const std::string text = std::string("number ") + char('0' + n); return text; }
template<class T> inline T &instance() { static T value(sizeof(T)); return value; }
struct Registry {
    static Registry &get() { static Registry registry; return registry; }
    int add() { return ++count; }
    int count = 10;
};
int throwing(bool fail) {
    struct Thrown {};
    static int value = fail ? throw 1 : next();
    return value;
}
int in_switch(int n) {
    switch (n) {
    case 1: static int a = next() * 100; return a;
    default: static const int b = next() * 1000; return b;
    }
}
int blocks() {
    int sum = 0;
    { static int x = next(); sum += x; }
    { static int x = next() + 100; sum += x; }
    for (int i = 0; i < 3; ++i) { static std::vector<int> seen; seen.push_back(i); sum += seen.size(); }
    return sum;
}
inline int inline_blocks() {
    int sum = 0;
    { static int x = next(); sum += x++; }
    { static int x = next() + 100; sum += x++; }
    { static int x = 5; sum += x++; }
    return sum;
}
struct Pair { int a; const char *b; };
const Pair &pair() { static const Pair p = {next(), "pair"}; return p; }
const int &reference() { static int target = 3; static const int &r = next() > 0 ? target : made; ++target; return r; }
int (&table())[3] { static int t[3] = {next(), 5, next()}; return t; }
int cpp_test_entry() {
    int one = counter(), two = counter();
    printf("%d %d %d\n", one, two, made);
    printf("%zu %s %s %d\n", empty().size(), name(1).c_str(), name(2).c_str(), &name(1) == &name(3));
    { Noisy &n = instance<Noisy>(); printf("%d %d\n", n.id, &n == &instance<Noisy>()); }
    Registry::get().add();
    printf("%d\n", Registry::get().add());
    try { throwing(true); } catch (int) { printf("caught "); }
    int once = throwing(false);
    printf("%d %d\n", once == throwing(true), once == made);
    int a = in_switch(1), b = in_switch(2);
    printf("%d %d %d\n", a == in_switch(1), b == in_switch(3), b / 1000 - a / 100);
    made = 0;
    one = blocks(), two = blocks();
    printf("%d %d\n", one, two);
    int first = inline_blocks(), second = inline_blocks();
    printf("%d %d\n", first, second);
    made = 0;
    printf("%d %s %d\n", pair().a, pair().b, pair().a);
    printf("%d %d\n", reference(), reference());
    table()[1]++;
    printf("%d %d %d\n", table()[0], table()[1], table()[2]);
  return recorded();
}
'''),
    ('switches-arrays-and-references', 671700594, r'''
#include <string>
''' + RECORDER + r'''
int made; int next() { return ++made; }
int before(int n) { switch (n) { static int x = 41; case 1: return ++x; } return 0; }
int between(int n) { switch (n) { case 1: static int x = 41; case 2: return ++x; } return 0; }
int after(int n) { switch (n) { case 1: return 1; static int x[2] = {42, 3}; case 2: return x[1]; } return 0; }
int nested(int n) { switch (n) { case 1: { static int x = 42; return x++; } default: static int y = next() * 10; return y; } }
const char *text(int n) { switch (n) { case 1: static std::string s = "one"; s += "!"; return s.c_str(); case 2: static const char *t = "two"; return t; } return ""; }
int list() { static int n{42}; return n++; }
int reference() { static int n = 5; static int &r = n; return r++; }
int empty() { static int n; static const char *const names[2] = {"ab", "cd"}; static double d; d += 1.5; return ++n + names[1][0] + d; }
struct S { int f() { static int n = 0; return ++n; } };
int table(int n) { static int a[] = {next(), n, 7}; static double d[2] = {1.5}; static int *p[2] = {nullptr, a}; return a[0] + ++p[1][1] + (int)d[0]; }
struct Two { int n; const char *s; };
int records() { static Two t[] = {{42, "x"}, {7, "yz"}}; static const char *a[1][2] = {{"a", 0}}; return t[1].n++ + t[1].s[1] + a[0][0][0]; }
inline int shared_table() { static int a[] = {42, 1}; static unsigned long total = 5; return a[0]++ + a[1] + total++; }
template<class T> inline int own_table(T) { static short a[2] = {1, sizeof(T)}; return a[1]++; }
int cpp_test_entry() {
    int a = before(1), b = before(1), c = between(2), d = between(1), e = after(2);
    printf("%d %d %d %d %d\n", a, b, c, d, e);
    a = nested(1), b = nested(1), c = nested(2), d = nested(3);
    printf("%d %d %d %d\n", a, b, c, d);
    printf("%s", text(1)); printf(" %s", text(1)); printf(" %s\n", text(2));
    a = list(), b = list(), c = reference(), d = reference();
    printf("%d %d %d %d\n", a, b, c, d);
    a = empty(), b = empty();
    S s, t; c = s.f(), d = t.f();
    printf("%d %d %d %d\n", a, b, c, d);
    a = table(3), b = table(4), c = records(), d = records();
    printf("%d %d %d %d\n", a, b, c, d);
    a = shared_table(), b = shared_table(), c = own_table(1) + own_table('c'), d = own_table(2) + own_table('d');
    printf("%d %d %d %d\n", a, b, c, d);
  return recorded();
}
'''),
    ('deduced-types', 2029659821, r'''
#include <array>
#include <string>
''' + RECORDER + r'''
int made;
int next() { return ++made; }
struct Entry { short offset{}, mask{}; };
std::array<Entry, 3> build() { std::array<Entry, 3> a; a[1].offset = short(next() + 4); return a; }
static const std::array<Entry, 3> &entries() { static auto all = build(); return all; }
int counter() { static auto n = 3; return ++n; }
int called() { static auto n = next(); return n++; }
int constant() { static const auto n = 3 * 1.5; return int(n * 2); }
int &global() { static int g = 5; return g; }
int reference() { static auto &r = global(); return ++r; }
int forwarding() { static auto &&r = global(); return r; }
int pointers() { static auto *p = "abc"; static auto q = "de"; static const auto *r = &made; return p[1] + q[0] + (r == &made); }
int closure(int n) { static auto g = [](int k) { return k + 1; }; return g(n); }
int text() { static auto s = std::string("ab") + "c"; s += "d"; return int(s.size()); }
template <class T> T each() { static auto n = T(3); return ++n; }
struct Counter { int down() { static auto n = 5; return n--; } };
int listed() { static auto n{7}; return n++; }
int constants() { static constexpr auto n = 7; constexpr static auto m = 2; return n * m; }
int cpp_test_entry() {
  entries();
  printf("%d %d %d\n", entries()[1].offset, entries()[2].mask, made);
  int a = counter(), b = counter(), c = called(), d = called();
  printf("%d %d %d %d %d\n", a, b, c, d, constant());
  a = reference(), b = reference(), c = pointers(), d = closure(4);
  printf("%d %d %d %d\n", a, b, c, d);
  a = text(), b = text(), c = each<int>(), d = each<char>();
  printf("%d %d %d %d %d\n", a, b, c, d, each<int>());
  Counter x, y;
  a = x.down(), b = y.down(), c = listed(), d = listed();
  printf("%d %d %d %d %d\n", a, b, c, d, constants());
  return recorded();
}
'''),
    ('static-declarators', 42, r'''
#include <string>
struct P { int a, b; };
int next(int step) { static int n = 3, *p = &n, m[2] = {1, 2}; *p += step; m[1]++; return n + m[1]; }
const char *name(int i) { static const char from[] = "fnrtv", to[] = "\f\n\r\t\v";
  const char *at = from; while (*at && *at != i) at++; return *at ? to + (at - from) : ""; }
template<class T> int counted(T v) { static T a = 1, b(2); static thread_local int c, d = 5; a = a + v;
  return (int)(a + b) + ++c + ++d; }
int text() { static std::string s = "ab", t("cd"), u; u += s + t; return (int)u.size(); }
int cpp_test_entry() { next(1); int r = next(2); counted(1); int q = counted(2); text();
  static P x = {1, 2}, y; y.a += x.b;
  return r == 10 && *name('t') == '\t' && q == 4 + 2 + 2 + 7 && text() == 8 && y.a == 2 ? 42 : 0; }
'''),
)
INVALID = (
    'struct S { S(int); }; void f() { static S s; }',
    'void f() { static int &r; }',
    'struct S { private: ~S(); }; void f() { static S s; }',
    'void f() { static const int n; }',
)
GAPS = (
    ('struct S { S(); }; void f() { static const S &s = S(); }', 'cpp.unsupported.static-initialization-analysis'),
    ('struct S { S(); }; struct T { T() { static S s; } }; T t;', 'cpp.unsupported.static-initialization-analysis'),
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


SHARED = '''
struct Count { int value; Count(int n) : value(n) {} ~Count() {} };
inline Count &shared() { static Count count(40); return count; }
template<class T> T &own() { static T value = static_cast<T>(shared().value); return value; }
int more();
'''


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_units_share_the_objects_of_inline_functions(tmp_path, monkeypatch):
    sources = (('first.cpp', SHARED + 'int cpp_test_entry() { int n = ++shared().value; n += more(); '
                                      'n = n * 100 + own<int>()++; n += own<long>(); return n + more(); }'),
               ('second.cpp', SHARED + 'int more() { return ++shared().value + ++own<int>(); }'))
    expected = run_reference_cpp(sources, tmp_path)
    assert run_owned_cpp(sources, tmp_path, monkeypatch) == expected
