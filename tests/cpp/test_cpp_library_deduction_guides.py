"""Class template argument deduction for the library templates and undefined templates.

N4659 [over.match.class.deduct], [vector.overview], [pair], [func.wrap.func], [util.smartptr].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('guides-of-the-library', 16374586, r'''
#include <deque>
#include <functional>
#include <list>
#include <map>
#include <memory>
#include <optional>
#include <queue>
#include <set>
#include <stack>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>
template <class A, class B>
struct same {
  static const int v = 0;
};
template <class A>
struct same<A, A> {
  static const int v = 1;
};
template <class T, class U>
int is(const U &) {
  return same<T, U>::v;
}
static int twice(int a) { return a * 2; }
struct Scale {
  int by;
  long operator()(int a, char b) const noexcept { return by * a + b; }
};
enum Flag { Normal, Other, Extra };
template <class T> struct Binding;
template <> struct Binding<decltype(std::pair{"DEFAULT", Normal})::second_type> {
  static constexpr int value = 42;
};
int containers() {
  static_assert(Binding<Flag>::value == 42);
  auto items = {std::pair{1, "Expected"}, std::pair{2, "Actual"}};
  auto flags = std::vector{std::pair{"DEFAULT", Normal}, {"UNFITTED", Other}, {"UNSCALED", Extra}};
  if (!is<std::initializer_list<std::pair<int, const char *>>>(items) ||
      !is<std::vector<std::pair<const char *, Flag>>>(flags) ||
      flags.size() != 3 || flags[1].first[0] != 'U' || flags[2].second != Extra)
    return 0;
  int data[] = {4, 1, 3, 1};
  std::vector v(data, data + 4);
  std::vector copy(v);
  std::vector moved(std::vector<long>(3, 7L));
  std::deque d(v.begin(), v.end());
  std::list l(d.begin(), d.end());
  std::set s(l.begin(), l.end());
  std::multiset m(v.begin(), v.end(), [](int a, int b) { return a > b; });
  std::basic_string text(3, 'x');
  std::basic_string part(text.begin() + 1, text.end());
  int types = is<std::vector<int>>(copy) + is<std::vector<long>>(moved) + is<std::deque<int>>(d) +
              is<std::list<int>>(l) + is<std::set<int>>(s) + is<std::string>(part);
  return types * 1000 + s.size() * 100 + *m.begin() * 10 + part.size() + moved[2];
}
int maps() {
  std::pair<int, char> pairs[] = {{2, 'b'}, {1, 'a'}, {2, 'c'}};
  std::map m(pairs, pairs + 3);
  std::multimap mm(m.begin(), m.end());
  std::unordered_map u{std::pair{3, 4L}, std::pair{5, 6L}};
  int types = is<std::map<int, char>>(m) + is<std::multimap<int, char>>(mm) + is<std::unordered_map<int, long>>(u);
  return types * 1000 + m[2] - 'a' + mm.size() * 10 + u[5];
}
int adaptors() {
  std::vector<int> v{3, 9, 5};
  std::priority_queue p(v.begin(), v.end());
  std::priority_queue q(std::greater<int>(), v);
  std::stack s(std::deque<int>{1, 2});
  std::queue w(s);
  std::queue x(std::deque<int>{1, 2});
  return p.top() * 100 + q.top() * 10 + s.top() + x.front() + is<std::queue<int, std::deque<int>>>(x);
}
int pointers() {
  std::shared_ptr a(std::unique_ptr<int>(new int(5)));
  std::weak_ptr w(a);
  std::shared_ptr b(w);
  *b += 1;
  std::optional o(*a);
  return *a * 100 + a.use_count() * 10 + *o + is<std::optional<int>>(o);
}
int functions() {
  std::function f = twice;
  std::function g = Scale{10};
  int count = 0;
  std::function h = [&count](int by) mutable { count += by; };
  h(3);
  h(4);
  std::reference_wrapper r(count);
  r.get() += 1;
  return f(21) * 1000 + g(2, 1) * 10 + count + is<std::function<int(int)>>(f) +
         is<std::function<long(int, char)>>(g) + is<std::function<void(int)>>(h);
}
int cpp_test_entry() {
  int r = containers();
  r = r * 7 + maps();
  r = r * 7 + adaptors();
  r = r * 7 + pointers();
  return r * 7 + functions();
}
'''),
    ('templates-without-a-definition', 4993, r'''
template <class... P>
struct Race;
template <class P>
struct Race<P> {
  P p;
  explicit Race(P &&q) : p(static_cast<P &&>(q)) {}
  int run() { return p(); }
};
template <class P, class... Q>
struct Race<P, Q...> {
  P p;
  Race<Q...> rest;
  explicit Race(P &&a, Q &&...b) : p(static_cast<P &&>(a)), rest(static_cast<Q &&>(b)...) {}
  int run() {
    int r = p();
    return r ? r : rest.run();
  }
};
template <class... P>
Race(P...) -> Race<P...>;
template <class T = long>
struct Late;
template <>
struct Late<long> {
  int k = sizeof(long);
};
template <class S>
struct Iter {
  using value = typename S::item;
  const S *s;
  typename S::step by;
  value get() const { return s->at(by); }
};
template <class I>
struct traits {
  using value = typename I::value;
};
template <class D, class V>
struct Split {
  using item = V;
  using step = D;
  using iter = Iter<Split>;
  using value = typename traits<iter>::value;
  value v[3];
  value at(D d) const { return v[d]; }
  iter begin() const { return iter{this, D(1)}; }
};
int cpp_test_entry() {
  int n = 3;
  Race r([] { return 0; }, [n] { return n - 3; }, [&n] { return ++n; });
  int first = r.run();
  Race one([] { return 9; });
  Late l;
  Split<char, int> s{{4, 5, 6}};
  return first * 1000 + one.run() * 100 + Late().k * 10 + l.k + s.begin().get();
}
'''),
)
VALID = (
    '#include <vector>\n'
    'int g() { std::vector v{1, 2, 3}; std::vector w(v); std::vector u(v.begin(), v.end()); int k[] = {1, '
    '2}; std::vector y(k, k + 2); return v[1] + w[2] + u[0]; }',
    '#include <deque>\n'
    '#include <list>\n'
    '#include <forward_list>\n'
    'int g() { int k[] = {1, 2}; std::deque v(k, k + 2); std::list w(k, k + 2); std::forward_list u(k, k + '
    '2); return v[1] + w.back() + u.front(); }',
    '#include <string>\n'
    '#include <string_view>\n'
    'int g() { std::string_view s = "abc"; std::basic_string t(s); std::basic_string u(s.begin(), '
    's.end()); std::basic_string_view w("abc"); return t.size() + u.size() + w.size(); }',
    '#include <set>\n'
    'int g() { int k[] = {1, 2}; std::set s(k, k + 2); std::set t{3, 4, 4}; std::multiset u{3, 4, 4}; '
    'return s.size() + t.size() * 10 + u.size() * 100; }',
    '#include <set>\nint g() { std::set t({3, 4, 4}, [](int a, int b) { return a > b; }); return *t.begin(); }',
    '#include <map>\n'
    'int g() { std::pair<int, long> k[] = {{1, 2}, {3, 4}}; std::map m(k, k + 2); std::map n{std::pair{1, '
    "'a'}, std::pair{2, 'b'}}; std::multimap o(m.begin(), m.end()); return m[3] + n[1] + o.size(); }",
    '#include <unordered_map>\n'
    '#include <unordered_set>\n'
    'int g() { std::pair<int, long> k[] = {{1, 2}, {3, 4}}; std::unordered_map m(k, k + 2); '
    "std::unordered_map n{std::pair{1, 'a'}, std::pair{2, 'b'}}; std::unordered_set s{1, 1}; int q[] = {1, "
    '2}; std::unordered_set u(q, q + 2); return m[3] + n[1] + s.size() + u.size(); }',
    '#include <memory>\n'
    'int g() { std::shared_ptr<int> s(new int(3)); std::weak_ptr w(s); std::shared_ptr t(w); '
    'std::shared_ptr u(std::unique_ptr<int>(new int(4))); return *t + *u; }',
    '#include <functional>\n'
    'int h(int a) { return a; } int g() { std::function f = h; std::function k = [](int a, long b) { '
    'return a; }; int n = 0; std::function m = [n]() mutable { return ++n; }; return f(3) + k(1, 2) + m(); }',
    '#include <functional>\n'
    'struct S { int operator()(int) const noexcept; }; int g() { S s; std::function f = s; return 0; }',
    '#include <functional>\nint g() { int a = 3; std::reference_wrapper r(a); r.get() = 4; return a; }',
    '#include <queue>\n'
    '#include <stack>\n'
    'int g() { std::deque<int> d; std::stack s(d); std::queue q(d); int k[] = {3, 5, 4}; '
    'std::priority_queue p(k, k + 3); std::priority_queue r{std::greater<int>(), std::vector<int>()}; '
    'return p.top() + s.size() + q.size(); }',
    'template <class A, class C = void()> struct S { static const int v = sizeof(A); }; int g() { return '
    'S<int>::v; }',
    'template <class A, class C = void()> struct S; template <class C> struct S<int, C> { C *p; }; void '
    'f(); int g() { S<int> s; s.p = f; s.p(); return 0; }',
    'template <class A, class C = int(A, long)> struct S { C *p; }; int f(char, long); int g() { S<char> '
    "s; s.p = f; return s.p('a', 2); }",
    'template <class A = int (*)(int)> struct S { A p; }; int f(int); int g() { S<> s; s.p = f; return '
    's.p(2); }',
    'template <class A = int[3]> struct S { A p; }; int g() { S<> s; return sizeof(s.p); }',
    'template <class A = const int &> struct S { A p; }; int g() { int k = 2; S<> s{k}; return s.p; }',
    'template <class T, class C = void()> int h(T) { return sizeof(C *); } int g() { return h(1); }',
    'template <class T = int (&)[2]> struct S { T p; }; int g() { int a[2] = {}; S<> s{a}; return s.p[1]; }',
    'template <class T, class C = T()> struct S { C *p; }; int f(); int g() { S<int> s; s.p = f; return '
    's.p(); }',
    'template <class T, class C = T (*)(T)> struct S { C p; }; int f(int); int g() { S<int> s; s.p = f; '
    'return s.p(1); }',
    'template <class T, class C = void() const> struct S { }; int g() { S<int> s; return 0; }',
    'template <class T, class C = void(T) noexcept> struct S { }; int g() { S<int> s; return 0; }',
    'template <class... P> struct R; template <class P> struct R<P> { P p; explicit R(P q) : p(q) {} }; '
    'template <class P, class... Q> struct R<P, Q...> { P p; R<Q...> q; explicit R(P a, Q... b) : p(a), '
    "q(b...) {} }; template <class... P> R(P...) -> R<P...>; int g() { R r(1, 'a', 2L); R s(3); return "
    'r.q.p + s.p; }',
    'template <class P> struct R; template <class P> R(P) -> R<P>; template <> struct R<int> { int k; '
    'R(int a) : k(a) {} }; int g() { R r(1); R s(r); return r.k + s.k; }',
    'template <class P = int> struct R; template <> struct R<int> { int k = 3; }; int g() { R r; return r.k; }',
    'template <class P = int> struct R; template <> struct R<int> { int k = 3; }; int g() { return R().k + '
    'R{}.k; }',
)
INVALID = (
    ('#include <functional>\n'
     'struct S { int operator()(int); int operator()(long); }; int g() { S s; std::function f = s; return 0; }',
     'cpp.no-viable-overload'),
    ('#include <memory>\nint g() { std::shared_ptr s(new int(3)); return *s; }',
     'cpp.no-viable-overload'),
    ('template <class... P> struct R; template <class P> struct R<P> { P p; explicit R(P q) : p(q) {} }; '
     'int g() { R r(1); return r.p; }',
     'cpp.no-viable-overload'),
    ('template <class P> struct R; int g() { R r(1); return 0; }',
     'cpp.no-viable-overload'),
    ('template <class P> struct R; template <class P> R(P) -> R<P>; int g() { R r(1); return 0; }',
     'cpp.incomplete-class'),
)
GAPS = (
    ('#include <functional>\n'
     'struct S { int operator()(int) const &; }; int g() { S s; std::function f = s; return 0; }',
     'cpp.unsupported.member-pointers'),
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


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code
