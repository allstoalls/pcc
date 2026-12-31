"""Objects declared before their definition and members of thread storage.

N4659 [basic.link], [basic.stc.thread], [class.static.data].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('objects-of-unnamed-namespaces', 21102951, r'''
int order = 0;
struct M {
  int a;
  int (*f)(int);
};
struct C {
  int v;
  C(int k) : v(k + order) { order = order * 10 + 1; }
  ~C() { order += 5; }
};
namespace {
extern const M m;
extern C c;
extern C late;
struct Own {
  int q;
};
extern Own own;
} // namespace
int early() { return m.f(3) * 10 + m.a; }
int cs() { return c.v * 100 + late.v * 7 + own.q; }
const M *where() { return &m; }
struct First {
  int r;
  First() : r(early() + own.q) { order = 2; }
} first;
namespace {
int h(int x) { return x * 2 + 1; }
const M m = {3, h};
C c(4);
C late(6);
Own own = {9};
} // namespace
int cpp_test_entry() { return (where() == &m) + early() * 2 + cs() * 3 + first.r * 5 + order * 100000; }
'''),
    ('thread-local-static-members', 15899, r'''
#include <thread>
#include <atomic>
std::atomic<int> made{0}, gone{0};
struct Bin {
  int n;
  bool on;
  Bin() : n(made.fetch_add(1) + 10), on(true) {}
  ~Bin() {
    gone += on ? 1 : 100;
    on = false;
  }
};
struct Own {
  int n;
  Own() : n(9) {}
  ~Own() { n = 0; }
};
class App {
 public:
  static int add(int k) {
    App a;
    Bin &b = bin_;
    b.n += k;
    return a.bin_.n + App::bin_.n + (&bin_ == &b);
  }
  static int size() { return sizeof(bin_); }
  struct Inner {
    static thread_local Bin deep;
    int get() const { return deep.n; }
  };

 private:
  static thread_local Bin bin_;
};
thread_local Bin App::bin_;
thread_local Bin App::Inner::deep;
template <class T>
struct Pool {
  static thread_local T item;
  static T &get() { return item; }
};
template <class T>
thread_local T Pool<T>::item;
struct K {
  static thread_local int plain;
  static thread_local const char *text;
};
thread_local int K::plain = 5;
thread_local const char *K::text = "ab";
int cpp_test_entry() {
  int r = made.load(), t = 0;
  r = r * 10 + App::size();
  r = r * 7 + App::add(3);
  r = r * 3 + App::Inner().get();
  std::thread([&] {
    K::plain += 2;
    t = App::add(1) * 5 + Pool<Own>::get().n * 3 + K::plain + K::text[1];
  }).join();
  r = r * 3 + t;
  r = r * 3 + App::add(2) + K::plain;
  r = r * 5 + made.load() * 3 + gone.load();
  return r;
}
'''),
    ('addresses-in-thread-storage', 33604496, r'''
#include <thread>
extern "C" int puts(const char *);
int g = 7;
int twice(int x) { return x * 2; }
struct Row {
  const char *name;
  int *where;
  int (*f)(int);
  int n;
};
thread_local const char *text = "hello";
thread_local Row row = {"row", &g, twice, 4};
thread_local Row rows[2] = {{"a", &g, twice, 1}, {"bc", &g + 1, 0, 2}};
thread_local int *self = &g;
static int use() {
  int r =
      text[1] + row.name[2] + *row.where + row.f(row.n) + rows[1].name[1] + int(rows[1].where - &g) + (self == &g);
  ++text;
  row.n++;
  rows[1].name = "zz";
  return r;
}
int cpp_test_entry() {
  int r = use(), t = 0;
  std::thread([&] { t = use() * 3 + use(); }).join();
  return r * 100000 + t * 3 + use();
}
'''),
    ('aggregates-initialized-by-calls', 1125731, r'''
int order = 0;
struct E {
  int a;
  long b;
};
struct Z {};
struct R {
  int k;
  R(int &x, int k) : k(k) { x = x * 10 + k; }
  operator E() const { return {k, order}; }
  operator Z() const {
    order += 100;
    return {};
  }
  R &&up(void (*f)()) && {
    f();
    return static_cast<R &&>(*this);
  }
  ~R() { order = order * 2 + 1; }
};
void cb() { order += 7; }
E f(int k) { return {k, order += 3}; }
constexpr E g(int k) { return {k, 5}; }
extern E late;
int seen = late.a;
E a = R(order, 1);
Z z = R(order, 2).up(cb);
E b(R(order, 3));
static const E c = f(6), d{f(7)};
E e[2] = {f(4), {3, 4}};
E late = g(8);
const E h = g(9);
struct D : E {
  int q;
};
D make() {
  D r;
  r.a = 4;
  r.b = 5;
  r.q = 6;
  return r;
}
E sliced = make();
E copy = late;
int cpp_test_entry() {
  int r = 0;
  const E *all[] = {&a, &b, &c, &d, &e[0], &e[1], &late, &h, &sliced, &copy};
  for (const E *p : all) r = (r * 7 + p->a * 3 + int(p->b)) % 1000003;
  return r + order % 1000 * 1000 + seen * 100;
}
'''),
    ('calls-of-functions-without-a-definition', 489334129, r'''
#include <optional>
#include <string>
''' + RECORDER + r'''
struct N { int v; N(int x) : v(x) {} N(const N &o) : v(o.v) {} ~N() {} int get() const { return v; } };
struct M { int k; static N make(int); N same() const; const N &ref() const; static const N &shared(); };
struct Z { int a; };
N outer(int); const N &kept(); Z plain(); const Z &plain_ref();
namespace env { std::optional<std::string> get(const char *name); }
// Nothing here is a constant: the functions are not constexpr, and none has a definition yet.
const bool set = env::get("GRPC").has_value();
const int made = M::make(4).get(), result = outer(5).v, referred = kept().v, copied = plain().a, inside = plain_ref().a;
M m{3};
const int same = m.same().v, member = m.ref().v, common = M::shared().get();
namespace env { std::optional<std::string> get(const char *name) { return std::string(name); } }
N outer(int x) { return x; }
const N &kept() { static N s(6); return s; }
Z plain() { return Z{11}; }
const Z &plain_ref() { static Z s{12}; return s; }
N M::make(int x) { return N(x); }
N M::same() const { return N(k + 5); }
const N &M::ref() const { static N s(9); return s; }
const N &M::shared() { static N s(7); return s; }
int cpp_test_entry() {
  printf("%d %d %d %d %d %d %d %d %d\n", set, made, result, referred, copied, inside, same, member, common);
  return recorded();
}
'''),
)
VALID = (
    'struct B { B(); ~B(); int n; }; class A { static thread_local B b; public: static int g() { return '
    'b.n; } }; thread_local B A::b; int h() { return A::g(); }',
    'struct B { B(); ~B(); int n; }; class A { static thread_local B b; public: static int g() { return '
    'b.n; } }; int h() { return A::g(); }',
    'struct B { B(int); ~B(); int n; }; class A { public: static thread_local const B b; }; thread_local '
    'const B A::b(4); int h() { return A::b.n; }',
    'struct B; class A { public: static thread_local B b; static int g(); }; struct B { B(); int n; }; '
    'thread_local B A::b; int A::g() { return b.n; }',
    'namespace { struct B { B() {} int n; }; class A { public: static thread_local B b; }; thread_local B '
    'A::b; } int h() { return A::b.n; }',
    'struct B { constexpr B() : n(3) {} int n; }; class A { public: static thread_local B b; }; '
    'thread_local B A::b; int h() { return A::b.n; }',
)
INVALID = (
    ('struct B { B(); ~B(); int n; }; class A { static thread_local B b; public: static int g() { return '
     'b.n; } }; B A::b; int h() { return A::g(); }',
     'cpp.conflicting-object-type'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


def test_valid_forms_are_accepted():
    refused = []
    for source in VALID:
        try:
            parse(source)
        except CppDiagnostic as error:
            refused.append((str(error), source))
    assert not refused


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_accepts_the_same_forms(tmp_path):
    forms = [(str(index) + '.cpp', source) for index, source in enumerate(VALID)]
    rejected, message = reference_rejects(forms, tmp_path)
    assert not rejected, message


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message
