"""std::unique_ptr with any deleter, std::shared_ptr, std::weak_ptr and std::enable_shared_from_this.

N4659 [unique.ptr], [util.smartptr].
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
    ('unique-owners', 1493247792, r'''
#include <memory>
#include <string>
#include <vector>
''' + RECORDER + r'''
struct Base { int n; explicit Base(int k) : n(k) {} virtual ~Base() { printf("~%d ", n); } };
struct Derived : Base { explicit Derived(int k) : Base(k * 10) {} ~Derived() override { printf("d "); } };
struct Counting { int *calls; void operator()(int *p) const { ++*calls; delete p; } };
struct Fd { int n; Fd(decltype(nullptr) = nullptr) : n(-1) {} explicit Fd(int k) : n(k) {} explicit operator bool() const { return n >= 0; } friend bool operator==(Fd a, Fd b) { return a.n == b.n; } friend bool operator!=(Fd a, Fd b) { return a.n != b.n; } };
struct Handle { using pointer = Fd; void operator()(Fd h) const { printf("close%d ", h.n); } };
static void release(int *p) { printf("release%d ", *p); delete p; }
int cpp_test_entry() {
    { std::unique_ptr<Base> a(new Base(1)), b = std::make_unique<Derived>(2), c; c = std::move(a); printf("%d %d %d ", a == nullptr, b->n, (*c).n); b.reset(); c.swap(b); printf("%d ", (bool)c); std::unique_ptr<Derived> d = std::make_unique<Derived>(3); b = std::move(d); } printf("\n");
    int calls = 0; { std::unique_ptr<int, Counting> a(new int(1), Counting{&calls}), b(new int(2), Counting{&calls}); a = std::move(b); printf("%d %d %d\n", *a, calls, (int)sizeof(a)); } printf("%d %d\n", calls, (int)sizeof(std::unique_ptr<int>));
    { std::unique_ptr<int, void (*)(int *)> f(new int(4), release); std::unique_ptr<int, void (*)(int *)> g(std::move(f)); Counting c{&calls}; std::unique_ptr<int, Counting &> r(new int(5), c); r.reset(new int(6)); printf("%d ", calls); } printf("%d\n", calls);
    { std::unique_ptr<int[]> v(new int[3]{1, 2, 3}); auto z = std::make_unique<int[]>(4); z[1] = v[2]; printf("%d %d\n", z[0], z[1]); v = std::move(z); printf("%d\n", v[1]); }
    { std::unique_ptr<int, Handle> h(Fd(7)); int raw = h.get().n; h.reset(Fd(8)); std::unique_ptr<int, Handle> none; printf("%d %d ", raw, (bool)none); } printf("\n");
    std::vector<std::unique_ptr<std::string>> list; for (int i = 0; i < 5; ++i) list.push_back(std::make_unique<std::string>(i, 'x')); list.erase(list.begin()); printf("%zu %s\n", list.size(), list[3]->c_str());
    std::unique_ptr<const int> q = std::make_unique<int>(9); std::unique_ptr<int> e; printf("%d %d %d %d\n", *q, e != nullptr, nullptr == e, std::hash<std::unique_ptr<int>>()(e) == std::hash<int *>()(nullptr));
    int *raw = nullptr; { auto p = std::make_unique<int>(3); raw = p.release(); } printf("%d\n", *raw); delete raw;
  return recorded();
}
'''),
    ('shared-and-weak-owners', 1960048065, r'''
#include <memory>
#include <string>
#include <vector>
''' + RECORDER + r'''
struct Base { int n; explicit Base(int k) : n(k) {} virtual ~Base() { printf("~%d ", n); } };
struct Derived : Base { std::string s; explicit Derived(int k, const char *t = "") : Base(k * 10), s(t) {} };
struct Self : std::enable_shared_from_this<Self> { int n = 4; std::shared_ptr<Self> me() { return shared_from_this(); } std::shared_ptr<const Self> me() const { return shared_from_this(); } };
struct Child : Self { int m = 5; };
struct Node { std::weak_ptr<Node> up; std::shared_ptr<Node> down; ~Node() { printf("node "); } };
struct Drop { int tag; void operator()(int *p) const { printf("drop%d ", tag); delete p; } };
int cpp_test_entry() {
    { std::shared_ptr<Base> a(new Derived(1)), b = a, c = std::make_shared<Derived>(2, "text"); printf("%ld %d %s ", a.use_count(), c->n, std::static_pointer_cast<Derived>(c)->s.c_str()); b = c; printf("%ld %ld ", a.use_count(), c.use_count()); a = nullptr; b.reset(); } printf("\n");
    { std::weak_ptr<int> w; { auto p = std::make_shared<int>(3); w = p; if (auto q = w.lock()) printf("%d %ld ", *q, w.use_count()); } printf("%d %d ", w.expired(), w.lock() == nullptr); try { std::shared_ptr<int> x(w); } catch (const std::bad_weak_ptr &e) { printf("%s\n", e.what()); } }
    { auto s = std::make_shared<Child>(); auto t = s->me(); const Child &k = *s; printf("%ld %d %d ", s.use_count(), t->n, k.me()->n); std::shared_ptr<Self> u(new Self); printf("%ld ", u->me().use_count()); Self lone; try { lone.me(); } catch (const std::bad_weak_ptr &) { printf("lone "); } auto copy = std::make_shared<Self>(*u); printf("%d\n", copy->me() == copy); }
    { auto top = std::make_shared<Node>(); top->down = std::make_shared<Node>(); top->down->up = top; printf("%ld %ld ", top.use_count(), top->down->up.use_count()); } printf("\n");
    { std::shared_ptr<int> p(new int(1), Drop{7}); auto *d = std::get_deleter<Drop>(p); printf("%d %d ", d->tag, std::get_deleter<int>(p) == nullptr); std::shared_ptr<void> v = p; p.reset(new int(2), Drop{8}); p.reset(); v.reset(); std::shared_ptr<int> n(nullptr, [](int *q) { printf("null%d ", q == nullptr); }); printf("%ld %d ", n.use_count(), !n); } printf("\n");
    { auto pair = std::make_shared<std::pair<int, std::string>>(1, "second"); std::shared_ptr<std::string> part(pair, &pair->second); pair.reset(); printf("%s %ld ", part->c_str(), part.use_count()); std::owner_less<std::shared_ptr<std::string>> less; auto other = part; printf("%d %d ", less(part, other), part.owner_before(other)); std::hash<std::shared_ptr<std::string>> h; printf("%d\n", h(part) == h(other)); }
    { std::shared_ptr<Base> from = std::make_unique<Derived>(6); Drop d{9}; std::unique_ptr<int, Drop &> u(new int(3), d); std::shared_ptr<int> r = std::move(u); d.tag = 1; r.reset(); std::shared_ptr<int[]> arr(new int[3]{1, 2, 3}); printf("%d %d ", arr[2], u == nullptr); } printf("\n");
    std::vector<std::shared_ptr<int>> many(3, std::make_shared<int>(5)); many.push_back(many[0]); printf("%ld %d %d\n", many[0].use_count(), many[1] == many[3], many[0] != nullptr); const std::shared_ptr<const int> c = many[2]; auto m = std::const_pointer_cast<int>(c); *m = 6; printf("%d\n", *many[0]); std::swap(many[0], m);
  return recorded();
}
'''),
    ('atomic-aliases', 17651826, r'''
#include <atomic>
#include <memory>
#include <type_traits>
''' + RECORDER + r'''
int dropped = 0;
static void drop(void *p) { dropped += *static_cast<int *>(p); }
struct Shared {
  Shared(void *p, void (*d)(void *)) : owned(p, d), count(1) {}
  std::unique_ptr<void, void (*)(void *)> owned;
  std::atomic_int count;
};
static_assert(std::is_same_v<std::atomic_uint, std::atomic<unsigned>> && std::is_same_v<std::atomic_llong, std::atomic<long long>>);
static_assert(std::is_same_v<std::atomic_uint64_t, std::atomic<std::uint64_t>> && std::is_same_v<std::atomic_ptrdiff_t, std::atomic<std::ptrdiff_t>>);
int cpp_test_entry() {
  int x = 7;
  {
    Shared s(&x, drop);
    s.count.fetch_add(2);
    printf("%d %d\n", s.count.load(), dropped);
  }
  std::atomic_bool b(true);
  std::atomic_size_t z{6};
  std::atomic_char c('a');
  printf("%d %d %d %c\n", dropped, (int)b.load(), (int)z.fetch_sub(1), c.exchange('b'));
  return recorded();
}
'''),
)
INVALID = (
    '#include <memory>\nvoid f(std::unique_ptr<int> &p) { std::unique_ptr<int> q = p; }',
    '#include <memory>\nvoid f() { std::unique_ptr<int> p = new int; }',
    '#include <memory>\nvoid f() { std::shared_ptr<int> p = new int; }',
    '#include <memory>\nstruct A {}; struct B {}; void f(std::shared_ptr<A> a) { std::shared_ptr<B> b = a; }',
    '#include <memory>\nvoid f(std::unique_ptr<int[]> p) { std::unique_ptr<int> q = std::move(p); }',
    '#include <memory>\nvoid f() { std::unique_ptr<int, void (*)(int *)> p; }',
    '#include <memory>\nint f(std::unique_ptr<int[]> &p) { return *p; }',
    '#include <memory>\nstruct A {}; struct B : A {}; void f(std::unique_ptr<B[]> p) { std::unique_ptr<A[]> q = std::move(p); }',
    '#include <memory>\nint f(std::weak_ptr<int> w) { return *w; }',
    '#include <memory>\nvoid f(std::shared_ptr<const int> p) { std::shared_ptr<int> q = p; }',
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
