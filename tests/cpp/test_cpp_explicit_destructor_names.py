"""Names of a class in an explicit destructor call.

N4659 [basic.lookup.classref]/3, [class.dtor]/12, [class.access].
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
    ('qualified-calls', 318111, r'''
#include <new>
int log_;
struct Base {
  int k = 1;
  virtual ~Base() { log_ = log_ * 10 + 1; }
};
struct Other {
  int o = 2;
  ~Other() { log_ = log_ * 10 + 2; }
};
struct Derived : Other, Base {
  ~Derived() override { log_ = log_ * 10 + 3; }
};
template <class T>
struct Box {
  T v;
  ~Box() { log_ = log_ * 10 + 4; }
  void close() {
    this->~Box();
    this->Box<T>::~Box();
    this->Box::~Box<T>();
  }
};
template <class T>
using Alias = Box<T>;
struct Chain {
  template <class F>
  void add(F f) {
    alignas(8) static char room[32];
    first = new (room) Step<F>(f, first);
  }
  int run(int a) { return first->run(a); }

 private:
  struct Link {
    virtual int run(int) = 0;

   protected:
    ~Link() { log_ = log_ * 10 + 5; }
  };
  template <class F>
  struct Step final : Link {
    Step(F f, Link *next) : f(f), next(next) {}
    int run(int a) override {
      int r = f(a);
      Link *later = next;
      this->~Step();
      return later ? later->run(r) : r;
    }
    void *operator new(__SIZE_TYPE__, void *where) { return where; }
    F f;
    Link *next;
  };
  Link *first = nullptr;
};
union Room {
  char c;
  Derived d;
  Box<int> b;
  Room() : c(0) {}
  ~Room() {}
};
int cpp_test_entry() {
  Room one, two, three;
  Base *b = &one.d;
  new (static_cast<void *>(&one.d)) Derived;
  b->~Base();
  int r = log_;
  log_ = 0;
  new (static_cast<void *>(&two.d)) Derived;
  two.d.Base::~Base();
  two.d.Other::~Other();
  r = r * 1000 + log_;
  log_ = 0;
  three.b.close();
  three.b.~Alias<int>();
  r += log_;
  log_ = 0;
  Chain c;
  c.add([](int a) { return a + 1; });
  c.add([r](int a) { return a * 3 + r % 7; });
  return r + c.run(5) * 100 + log_;
}
'''),
)
VALID = (
    'struct S { ~S() {} private: using A = S; }; using A = S; void f(S *s) { s->~A(); }',
    'struct S { ~S() {} using A = S; }; using A = S; void f(S *s) { s->~A(); }',
    'struct S { ~S() {} private: using A = int; }; using A = S; void f(S *s) { s->~A(); }',
    'struct S { ~S() {} using A = int; }; using A = S; void f(S *s) { s->~A(); }',
    'struct S { ~S() {} }; struct T { using A = S; void f(S *s) { s->~A(); } private: using B = S; }; '
    'struct U : T { void f(S *s) { s->~A(); } };',
    'struct C { private: template <class F> struct T { F f; void run() { T *t = this; t->~T(); '
    'this->~T<F>(); } }; public: static void go() { char b[8]; T<int> *t = reinterpret_cast<T<int> *>(b); '
    't->run(); t->~T(); t->~T<int>(); } }; int g() { C::go(); return 0; }',
    'struct C { template <class F> struct T { F f; }; private: template <class F> struct P { F f; }; '
    'public: static P<int> *p; }; void go(C::T<int> *t) { t->~T(); C::p->~P(); }',
    'struct C { template <class F> struct T { F f; ~T() {} }; }; void go(C::T<int> *t) { t->~T<int>(); }',
    'struct C { private: struct T { ~T() {} }; public: static T *t; }; void go() { C::t->~T(); }',
    'struct C { private: class T { public: ~T() {} void f() { this->~T(); } }; public: static T *t; }; '
    'void go() { C::t->f(); }',
    'namespace n { struct T { ~T() {} }; } void go(n::T *t) { t->~T(); }',
    'template <class U, int N = 2> struct T { ~T() {} }; void go(T<int> *t) { t->~T<int>(); t->~T<int, '
    '2>(); t->~T(); }',
    'template <class U> struct T { ~T() {} }; template <class U> using A = T<U>; void go(T<int> *t) { '
    't->~A<int>(); }',
    'template <class U> struct T { ~T() {} }; template <class U> void go(T<U> *t) { t->~T<U>(); } void '
    'run(T<int> *t) { go(t); }',
    'template <class U> struct T { ~T() {} }; template <class U> void go(U *t) { t->~U(); } void '
    'run(T<int> *t, int *k) { go(t); go(k); }',
    'template <class U> struct T { ~T() {} void f() { this->~T<U>(); } }; void run(T<int> *t) { t->f(); }',
    'struct B { virtual ~B() {} }; struct D : B { ~D() override {} }; void go(D *d, B *b, D &r) { '
    'd->B::~B(); b->B::~B(); d->D::~D(); r.B::~B(); r.D::~D(); r.~D(); }',
    'template <class T> struct B { T k; ~B() {} void f() { this->B::~B(); this->B<T>::~B(); } }; void '
    'go(B<int> *d) { d->f(); }',
    'void go(int *p) { using I = int; p->I::~I(); p->~I(); }',
)
INVALID = (
    ('struct S { ~S() {} private: using A = S; }; void f(S *s) { s->~A(); }',
     'cpp.member-access'),
    ('struct S { ~S() {} }; struct T { private: using B = S; }; struct U : T { void f(S *s) { s->~B(); } };',
     'cpp.member-access'),
    ('struct S { ~S() {} using B = S; }; struct T { private: using B = S; }; struct U : T { void f(S *s) { '
     's->~B(); } };',
     'cpp.member-access'),
    ('struct C { private: struct S { virtual ~S() {} }; template <class F> struct T : S { T(F f) : f(f) {} '
     'void run() { this->~T(); } F f; }; public: template <class F> static void go(F f) { alignas(8) char '
     'b[32]; (new (b) T<F>(f))->run(); } }; int g() { C::go(3); return 0; }',
     'cpp.undeclared-allocation-function'),
    ('struct C { template <class F> struct T { F f; ~T() {} }; }; void go(C::T<int> *t) { t->~T<long>(); }',
     'cpp.destructor-type-mismatch'),
    ('struct T { ~T() {} }; void go(T *t) { t->~T<int>(); }',
     'cpp.invalid-destructor-name'),
    ('template <class U, int N = 2> struct T { ~T() {} }; void go(T<int> *t) { t->~T<int, 3>(); }',
     'cpp.destructor-type-mismatch'),
    ('struct B { ~B() {} }; struct D { ~D() {} }; void go(D *d) { d->B::~B(); }',
     'cpp.invalid-member-access'),
    ('struct B { ~B() {} }; struct D : private B { ~D() {} }; void go(D *d) { d->B::~B(); }',
     'cpp.inaccessible-base'),
    ('struct B { ~B() {} }; using X = B; struct D : B { using Y = B; }; void go(D *d) { d->X::~X(); '
     'd->Y::~Y(); d->X::~B(); }',
     'cpp.destructor-type-mismatch'),
)
GAPS = (
    ('namespace n { template <class U> struct T { ~T() {} }; } void go(n::T<int> *t) { t->~T(); '
     't->n::template T<int>::~T(); }',
     'cpp.unsupported.dependent-template-names'),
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
