"""Member templates with class results, and private types in their definitions.

N4659 [temp.mem], [class.access]/6, [class.copy].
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
    ('moved-and-copied-results', 88805136, r'''
int trail = 0;
struct U {
  int k;
  U(int k = 0) : k(k) { trail += 1; }
  U(U &&o) : k(o.k) {
    o.k = -1;
    trail += 10;
  }
  U(const U &o) : k(o.k + 1) { trail += 100; }
  ~U() { trail += 1000; }
};
struct Pool {
  int w;
  int use(U &u) { return claim(u).k + made(u).k; }
  U copy(const U &u) { return U(u.k * 2); }
  template <class T>
  T claim(T &o) {
    if (w) return static_cast<T &&>(o);
    return copy(o);
  }
  template <class T>
  static T made(T &o) {
    T r;
    r.k = o.k + 5;
    return r;
  }
  template <class T>
  T same(T t) const {
    return t;
  }
  template <class T>
  T later(T &o);
};
template <class T>
T Pool::later(T &o) {
  T t(o.k * 3);
  return t;
}
int cpp_test_entry() {
  Pool p{0}, q{1};
  U u(7);
  const Pool &c = q;
  int r = p.use(u);
  r = r * 5 + q.use(u);
  u.k = 4;
  U a = p.claim(u), b = q.claim(u), d = c.same(a), e = p.later(a);
  r = r * 5 + a.k * 3 + b.k * 7 + d.k * 11 + e.k + c.same(8);
  return r * 100000 + trail;
}
'''),
)
VALID = (
    'struct U { U(); U(U &&); ~U(); int k; }; U copy(const U &); template <class T> T claim(T &o) { if '
    '(o.k) return static_cast<T &&>(o); return copy(o); } int g(U &u) { auto r = claim(u); return r.k; }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct Q { template <class T> T claim(T &o) { if (o.k) '
    'return static_cast<T &&>(o); return copy(o); } U copy(const U &); }; int g(Q &q, U &u) { auto r = '
    'q.claim(u); return r.k; }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct Q { template <class T> T claim(T &o) { if (o.k) '
    'return static_cast<T &&>(o); return copy(o); } U copy(const U &); }; int g(Q &q, U &u) { return '
    'q.claim(u).k; }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct Q { template <class T> T claim(T &o) { return '
    'static_cast<T &&>(o); } }; int g(Q &q, U &u) { return q.claim(u).k; }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct Q { int h(U &u) { auto r = claim(u); return r.k; } '
    'template <class T> T claim(T &o) { return static_cast<T &&>(o); } }; int g(Q &q, U &u) { return q.h(u); }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct O { struct Q { int h(U &u); template <class T> T '
    'claim(T &o) { return static_cast<T &&>(o); } }; }; int O::Q::h(U &u) { auto r = claim(u); return r.k; '
    '} int g(O::Q &q, U &u) { return q.h(u); }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct O { int w; struct Q { int h(U &u); O *b; template '
    '<class T> T claim(T &o) { if (b->w) return static_cast<T &&>(o); return copy(o); } U copy(const U &m) '
    '{ return U(); } }; }; int O::Q::h(U &u) { auto r = claim(u); return r.k; } int g(O::Q &q, U &u) { '
    'return q.h(u); }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct O { int w; struct Q { int h(U &u); O *b; template '
    '<class T> T claim(T &o) __attribute__((unused)) { if (b->w) return static_cast<T &&>(o); return '
    'copy(o); } U copy(const U &m) { return U(); } }; }; int O::Q::h(U &u) { auto r = claim(u); return '
    'r.k; } int g(O::Q &q, U &u) { return q.h(u); }',
    'struct F { struct Inner; static int v(int); static int (*const t)(int); static int (*const u)(int, '
    'int); }; struct F::Inner { static int start(int); static int start(int, int); }; int (*const '
    'F::t)(int) = F::Inner::start; int (*const F::u)(int, int) = &F::Inner::start; int g() { return F::t '
    '!= nullptr; }',
    'struct T { int (*a)(int); int (*b)(int, int); unsigned long c; }; class F { class L; static const T '
    't; static int v(int); static int v(int, int); }; class F::L { public: static int s(int); static int '
    's(int, int); }; const T F::t = { F::L::s, F::v, sizeof(F::L) }; int g() { return 1; }',
    'struct T { int (*a)(int); }; class F { class L; static const T t; }; class F::L { public: static int '
    's(int); }; const T F::t = { F::L::s }; int g() { return 1; }',
    'class F { class L; }; class F::L { class P { int k; public: int z; }; template <class Q> P '
    '*find(const char *m, Q q); P p[3]; }; template <class Q> F::L::P *F::L::find(const char *m, Q q) { '
    'for (int i = 0; i < 3; ++i) if (q(&p[i])) return &p[i]; return nullptr; } int g() { return 1; }',
    'class F { class L; }; class F::L { class P { int k; public: int z; }; P *find(const char *m); P p[3]; '
    '}; F::L::P *F::L::find(const char *m) { return p; } int g() { return 1; }',
    'class F { class P { }; template <class Q> P *find(Q q); }; template <class Q> F::P *F::find(Q q) { '
    'return nullptr; } int g() { return 1; }',
    'class S { static void done(void *, int); static void done(int); struct C { void *a; void (*f)(void *, '
    'int); C *init(void (*q)(void *, int), S *s); } c; void go() { c.init(done, this); } }; int g() { '
    'return 1; }',
    'struct C { void *a; }; static C *init(C *c, void (*q)(void *, int), void *s) { return c; } class S { '
    'static void done(void *, int); void done(int); C c; void go(); }; void S::go() { init(&c, done, '
    'this); } int g() { return 1; }',
    'struct C { void *a; }; static C *init(C *c, void (*q)(void *, int), void *s) { return c; } class S { '
    'static void done(void *, int); void done(int); C c; void go(); }; void S::go() { init(&c, &S::done, '
    'this); init(&c, S::done, this); } int g() { return 1; }',
    'class F { class P { }; template <class Q> int find(Q q, P *p); }; template <class Q> int F::find(Q q, '
    'P *p) { return 1; } int g() { return 1; }',
    'class F { class P { }; template <class Q> int find(Q q, P p); template <class Q> friend int h(Q q); '
    '}; template <class Q> int F::find(Q q, F::P p) { return 1; } template <class Q> int h(Q q) { F::P p; '
    'return 1; } int g() { return h(1); }',
    'class F { class P { }; template <class Q> static P find(Q q); public: template <class Q> static P '
    'get(Q q) { return find(q); } }; template <class Q> F::P F::find(Q q) { return P(); } int g() { '
    'F::get(1); return 1; }',
    'class F { struct P { int a[9]; }; template <class Q> static P find(Q q); public: template <class Q> '
    'static int get(Q q) { return find(q).a[1]; } }; template <class Q> F::P F::find(Q q) { return P{{q, '
    'q}}; } int g() { return F::get(1); }',
    'class F { enum P { A, B }; template <class Q> static P find(Q q); public: template <class Q> static '
    'int get(Q q) { return find(q); } }; template <class Q> F::P F::find(Q q) { return B; } int g() { '
    'return F::get(1); }',
    'class F { typedef int (*P)(int); template <class Q> static P find(Q q); public: template <class Q> '
    'static int get(Q q) { return find(q)(1); } }; template <class Q> F::P F::find(Q q) { return nullptr; '
    '} int g() { return F::get(1); }',
    '#include <memory>\n'
    '#include <utility>\n'
    'struct U { U(); U(U &&); ~U(); int k; }; struct O { int w; struct Q { int h(U &u); O *b; template '
    '<typename T> T claim(T &o) { if (b->w == 1) return std::move(o); return copy(o); } U copy(const U &m) '
    '{ return U(); } }; }; int O::Q::h(U &u) { auto r = claim(u); return r.k; } int g(O::Q &q, U &u) { '
    'return q.h(u); }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct O { O *w; struct Q { int h(U &u); O *b; template '
    '<typename T> T claim(T &o) { if (b->w == b) return static_cast<T &&>(o); return copy(o); } U '
    'copy(const U &m) { return U(); } }; }; int O::Q::h(U &u) { auto r = claim(u); return r.k; } int '
    'g(O::Q &q, U &u) { return q.h(u); }',
    'struct U { U(); U(U &&); ~U(); int k; }; template <class T> T &&mv(T &t) { return static_cast<T '
    '&&>(t); } struct Q { template <typename T> T claim(T &o) { return mv(o); } }; int g(Q &q, U &u) { '
    'return q.claim(u).k; }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct Q { U copy(U &); template <typename T> T claim(T &o) '
    '{ return copy(o); } }; int g(Q &q, U &u) { return q.claim(u).k; }',
    'struct U { U(); U(U &&); ~U(); int k; }; U copy(U &); struct Q { template <typename T> T claim(T &o) '
    '{ return copy(o); } }; int g(Q &q, U &u) { return q.claim(u).k; }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct Q { template <typename T> T claim(T &o) { return T(); '
    '} }; int g(Q &q, U &u) { return q.claim(u).k; }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct Q { template <typename T> T claim(T &o); }; template '
    '<class T> T Q::claim(T &o) { return T(); } int g(Q &q, U &u) { return q.claim(u).k; }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct Q { template <typename T> T claim(int); template '
    '<typename T> U other(T); }; int g(Q &q, U &u) { return q.claim<U>(1).k + q.other(1).k; }',
    'struct U { U(); U(U &&); ~U(); int k; }; template <class T> T claim(T &o) { return static_cast<T '
    '&&>(o); } template <class T> T made() { return T(); } template <class T> T decl(int); int g(U &u) { '
    'return claim(u).k + made<U>().k + decl<U>(1).k; }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct Q { int h(U &u) { return claim(u).k + cl2(u).k; } U '
    'copy(U &); template <typename T> T claim(T &o) { return copy(o); } template <class T> static T cl2(T '
    '&o) { T r; r.k = o.k; return r; } }; int g(Q &q, U &u) { return q.h(u); }',
    'struct U { U(); U(U &&); ~U(); int k; }; struct Q { template <typename T> T claim(T &o) { int k; k = '
    'o; return k; } template <class T> T id(T t) { return t; } }; int g(Q &q) { int k = 1; return '
    'q.claim(k) + q.id(2); }',
    'struct U { U(); U(const U &); ~U(); int k; }; struct Q { template <class T> T id(T t) { return t; } '
    'template <class T> T pick(const T &a, const T &b) const { return a.k < b.k ? b : a; } }; int g(Q &q, '
    'U &u) { return q.id(u).k + q.pick(u, U()).k; }',
)
INVALID = (
    ('class F { class P { }; }; template <class Q> F::P *find(Q q) { return nullptr; } int g() { return 1; }',
     'cpp.member-access'),
    ('struct C { void *a; }; static C *init(C *c, void (*q)(int), void *s) { return c; } class S { static '
     'void done(void *, int); void done(int); C c; void go(); }; void S::go() { init(&c, done, this); } '
     'int g() { return 1; }',
     'cpp.no-viable-overload'),
    ('class F { class P { }; }; template <class Q> int find(F::P *p, Q q) { return 1; } int g() { return 1; }',
     'cpp.member-access'),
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
