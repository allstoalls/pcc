"""Calls through a function that a using-declaration takes from a base.

N4659 [namespace.udecl], [class.temporary].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('results-in-memory', 221, r'''
template <class T>
struct Ptr {
  T *p;
  Ptr() : p(nullptr) {}
  explicit Ptr(T *q) : p(q) {}
  Ptr(const Ptr &o) : p(o.p) {
    if (p) p->n++;
  }
  Ptr(Ptr &&o) : p(o.p) { o.p = nullptr; }
  ~Ptr() {
    if (p) p->n--;
  }
};
template <class C>
struct Count {
  int n = 0;

 protected:
  Ptr<C> Ref() {
    n++;
    return Ptr<C>(static_cast<C *>(this));
  }
  Ptr<C> Ref(int k) {
    n += k;
    return Ptr<C>(static_cast<C *>(this));
  }
};
struct Queue {
  struct Handle : Count<Handle> {
    Handle() = default;
    template <class F>
    explicit Handle(F f) : k(f()) {}
    int k = 0;

   private:
    friend struct Queue;
    using Count<Handle>::Ref;
  };
  int got = 0;
  template <class F>
  Handle *Insert(F f) {
    auto p = new Handle(f);
    Enqueue(p->Ref());
    Enqueue(p->Ref(3));
    return p;
  }
  void Enqueue(Ptr<Handle> h) { got += h.p->k; }
};
struct Alloc {
  Queue q;
  template <class F>
  int Post(F f) {
    Queue::Handle *h = q.Insert(static_cast<F &&>(f));
    int r = h->n * 100 + h->k + q.got;
    delete h;
    return r;
  }
};
int cpp_test_entry() {
  Alloc a;
  int z = 4;
  return a.Post([z] { return z + 3; });
}
'''),
    ('references-to-the-object', 221, r'''
template <class T>
struct Ptr {
  T *p;
  Ptr() : p(nullptr) {}
  explicit Ptr(T *q) : p(q) {}
  Ptr(const Ptr &o) : p(o.p) {
    if (p) p->n++;
  }
  Ptr(Ptr &&o) : p(o.p) { o.p = nullptr; }
  ~Ptr() {
    if (p) p->n--;
  }
};
template <class C>
struct Count {
  int n = 0;

 public:
  Ptr<C> Ref() {
    n++;
    return Ptr<C>(static_cast<C *>(this));
  }
  Ptr<C> Ref(int k) {
    n += k;
    return Ptr<C>(static_cast<C *>(this));
  }
};
struct Queue {
  struct Handle : Count<Handle> {
    Handle() = default;
    template <class F>
    explicit Handle(F f) : k(f()) {}
    int k = 0;

   private:
    friend struct Queue;
    friend int dummy();
  };
  int got = 0;
  template <class F>
  Handle *Insert(F f) {
    auto p = new Handle(f);
    Enqueue(p->Ref());
    Enqueue(p->Ref(3));
    return p;
  }
  void Enqueue(Ptr<Handle> h) { got += h.p->k; }
};
struct Alloc {
  Queue q;
  template <class F>
  int Post(F f) {
    Queue::Handle *h = q.Insert(static_cast<F &&>(f));
    int r = h->n * 100 + h->k + q.got;
    delete h;
    return r;
  }
};
int cpp_test_entry() {
  Alloc a;
  int z = 4;
  return a.Post([z] { return z + 3; });
}
'''),
    ('overloads', 111805, r'''
template <class T>
struct Ptr {
  T *p;
  Ptr() : p(nullptr) {}
  explicit Ptr(T *q) : p(q) {}
  Ptr(const Ptr &o) : p(o.p) {
    if (p) p->n++;
  }
  Ptr(Ptr &&o) : p(o.p) { o.p = nullptr; }
  ~Ptr() {
    if (p) p->n--;
  }
};
template <class C>
struct Count {
  int n = 0;

 protected:
  int take(Ptr<C> a, int k) { return a.p->n * 10 + k; }
  static Ptr<C> none() { return Ptr<C>(); }
  Ptr<C> ref() {
    n++;
    return Ptr<C>(static_cast<C *>(this));
  }
  template <class U>
  Ptr<C> as(U k) {
    n += k;
    return ref();
  }
};
struct Plain {
  ~Plain() {}
  int k;
};
struct Make {
  Plain make(int k) {
    Plain p;
    p.k = k;
    return p;
  }
};
struct A : Count<A> {
  using Count<A>::ref;
  using Count<A>::take;
  using Count<A>::none;
  using Count<A>::as;
  using Count<A>::n;
  int ref(int k) { return k; }
};
struct B : private Make {
  using Make::make;
  int make() { return 1; }
};
int cpp_test_entry() {
  A a;
  int r = a.take(a.ref(), a.ref(4));
  r += A::none().p == nullptr ? 100 : 0;
  r += a.as(5).p == &a ? 1000 : 0;
  B b;
  return (r + b.make(3).k + b.make()) * 100 + a.n;
}
'''),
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
