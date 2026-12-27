"""Inline variables that code can modify, initialize or destroy, N4659 [dcl.inline]/6, [basic.start.dynamic]/1,
[class.static.data]/3.

All units share one object, which is initialized once. inline_variables.py has the constant ones.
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
    ('first-look', 1810503320, r'''
#include <string>
''' + RECORDER + r'''
inline int calls = 0;
inline int next() { return ++calls; }
inline const int first = next();
inline std::string name = "unit";
struct Counter {
  static inline int total = 40;
  static inline std::string label{"total"};
  int id = ++total;
};
int cpp_test_entry() {
  Counter a, b;
  name += "s";
  printf("%d %d %s\n", first, calls, name.c_str());
  printf("%d %d %s %d\n", a.id, b.id, Counter::label.c_str(), Counter::total);
  return recorded();
}
'''),
    ('inline-kinds', 499041683, r'''
#include <string>
#include <vector>
#include <map>
#include <atomic>
''' + RECORDER + r'''
int made = 0;
struct Noisy { int v; Noisy(int n) : v(n) { ++made; printf("make %d\n", n); } ~Noisy() { printf("drop %d\n", v); } };
inline int counter = 3;
inline double ratio;
inline const char *text = "ab";
inline const char *const names[] = {"x", "yy"};
inline int (*callback)(int) = nullptr;
inline Noisy noisy(4);
inline const Noisy steady{5};
inline std::string word = "word";
inline std::vector<int> list{1, 2, 3};
inline std::map<std::string, int> table;
inline std::atomic<int> hits{7};
int twice(int n) { return 2 * n; }
inline const int late = twice(21);
inline int sums[3] = {twice(1), 2, twice(3)};
namespace n { inline int counter = 8; inline long wide(9); }
namespace { inline int hidden = 5; inline Noisy secret(6); }
struct Pair { int a; double b; };
inline Pair pair{1, 2.5};
int entry() {
    ++counter; ratio += 1.5; callback = twice; list.push_back(4); table["a"] = 1; hits += 2; n::counter += counter;
    pair.a = 9; word += "s"; hidden++;
    printf("%d %g %s %s %d %d %d %s %zu %zu %d %d %d %d %d %ld %d %d %d %g\n", counter, ratio, text, names[1], callback(5),
        noisy.v, steady.v, word.c_str(), list.size(), table.size(), hits.load(), late, sums[0], sums[2], n::counter,
        n::wide, hidden, secret.v, pair.a, pair.b);
    return made;
}
int cpp_test_entry() {
  printf(" %d\n", entry());
  return recorded();
}
'''),
    ('inline-members', 877627573, r'''
#include <string>
#include <vector>
''' + RECORDER + r'''
struct Noisy { int v; Noisy(int n) : v(n) { printf("make %d\n", n); } ~Noisy() { printf("drop %d\n", v); } };
int base() { return 40; }
class Registry {
    static int secret() { return 11; }
    int id;
public:
    Registry() : id(++count) { last = this; ids.push_back(id); }
    int number() const { return id; }
    inline static int count = 0;
    static inline Registry *last = nullptr;
    inline static std::vector<int> ids{};
    inline static std::string name{"registry"};
    inline static const int limit = base() + 2;
    inline static const int fixed = 6;
    inline static int hidden = Registry::secret();
    inline static double zero;
    inline static Noisy noisy{3};
    inline static int grid[2][2] = {{1, 2}, {3, 4}};
    static int declared;
    static const Noisy constructed;
};
inline int Registry::declared = secret() + 1;
inline const Noisy Registry::constructed(8);
int entry() {
    Registry a, b;
    int bound[Registry::fixed] = {};
    a.count += 10;
    Registry::grid[1][0] = 30;
    printf("%d %d %d %zu %s %d %zu %d %g %d %d %d %d\n", Registry::count, Registry::last == &b, b.number(), Registry::ids.size(),
        Registry::name.c_str(), Registry::limit, sizeof bound / sizeof *bound, Registry::hidden, Registry::zero, Registry::noisy.v, a.grid[1][0] + a.grid[1][1],
        Registry::declared, Registry::constructed.v);
    return 0;
}
int cpp_test_entry() {
  printf(" %d\n", entry());
  return recorded();
}
'''),
    ('inline-in-templates', 71845669, r'''
#include <string>
#include <vector>
''' + RECORDER + r'''
int made = 0;
struct Noisy { int v; Noisy(int n) : v(n) { ++made; } };
template <class T> struct Holder {
    inline static T value{};
    inline static int uses = 0;
    inline static Holder *first = nullptr;
    static inline std::vector<T> all{T(1), T(2)};
    inline static T doubled = T(21) * 2;
    inline static Noisy noisy{sizeof(T)};
    Holder() { if (!first) first = this; ++uses; all.push_back(value); }
    static T broken() { return never; }
    inline static T never = T::nothing;
};
template <> struct Holder<char> { inline static int uses = 100; };
int entry() {
    Holder<int> a, b; Holder<long> c;
    Holder<int>::value = 9;
    printf("%d %d %d %d %zu %zu %d %ld %d\n", Holder<int>::uses, Holder<long>::uses, Holder<char>::uses, Holder<int>::first == &a,
        Holder<int>::all.size(), Holder<long>::all.size(), Holder<int>::doubled, Holder<long>::value, Holder<int>::value);
    printf("%d\n", Holder<int>::noisy.v);
    return made;
}
int cpp_test_entry() {
  printf(" %d\n", entry());
  return recorded();
}
'''),
    ('order-and-self', 1948959962, r'''
''' + RECORDER + r'''
inline int first = 1;
inline int second = first + 1;
int plain = second + 1;
struct Node { Node *next; int v; inline static Node *head = nullptr; Node(int n) : next(head), v(n) { head = this; } };
inline Node a{1}; inline Node b{2};
Node c{3};
struct Self { inline static void *me = &me; inline static int size = sizeof(int); };
int entry() {
    int n = 0;
    for (Node *p = Node::head; p; p = p->next) n = n * 10 + p->v;
    printf("%d %d %d %d %d %d\n", first, second, plain, n, Self::me == &Self::me, Self::size);
    return 0;
}
int cpp_test_entry() {
  printf(" %d\n", entry());
  return recorded();
}
'''),
    ('inline-static-members', 3421, r'''
#include <string>
#include <unordered_set>
struct A { static bool has(const char *k) { return keys_.count(k) != 0; } static int next() { return ++count_; }
 private: inline static std::unordered_set<std::string> keys_{"one", "two"}; inline static int count_ = 40;
   static inline std::string name_ = "xyz";
 public: static int size() { return (int)name_.size(); } };
int cpp_test_entry() { A::next(); return A::has("one") + A::has("three") * 2 + A::next() * 10 + A::size() * 1000; }
'''),
    ('inline-static-one-key', 1, r'''
#include <string>
#include <unordered_set>
struct A { static int size() { return (int)keys_.size(); }
  inline static std::unordered_set<std::string> keys_{"device_specific_option_mb"}; };
int cpp_test_entry() { return A::size(); }
'''),
)
INVALID = (
    'inline int f(){static inline int n=1;return n;}',
    'inline int n=1;inline int n=2;',
    'struct S{inline int n=1;};',
    'inline int n="a";',
    'struct S{static int n=1;};',
    'struct S{static inline S s;int v;};',
    'inline const int n;',
)
GAPS = (
    ('inline thread_local int n=1;', 'cpp.unsupported.thread-local-objects'),
    ('extern int n;inline int n=1;', 'cpp.unsupported.inline-variables'),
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
