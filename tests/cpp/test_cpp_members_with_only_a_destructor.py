"""Members whose class has a destructor and implicit constructors that do nothing.

N4659 [class.base.init]/9, [class.ctor]/6, [dcl.init]/7.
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
    ('construction-copies-and-exceptions', 80737258, r'''
unsigned order;
void note(int k) { order = order * 37 + k; }
struct Note {
  int k;
  ~Note() { note(k); }
};
struct Pair {
  Note a, b;
};
struct Derived : Note {
  int more;
};
struct Fail {
  Fail(int x) {
    if (x) throw x;
  }
};
struct Plain {
  Note n;
  int v = 3;
};
struct Named {
  Note n;
  int v;
  Named(int x) : v(x) { n.k = x; }
  Named(const Named &o) : n(o.n), v(o.v + 1) {}
};
struct Zero {
  Note n;
  Pair p;
  Zero() : n(), p() {}
};
struct Listed {
  Note n;
  Derived d;
  Listed(int x) : n{x}, d{{x + 1}, x + 2} {}
};
struct Array {
  Note n[2];
  int v = 4;
  Array() {
    n[0].k = 5;
    n[1].k = 6;
  }
};
struct Throwing {
  Note n;
  Pair p;
  Fail f;
  Throwing(int x) : n{x}, p{{x + 1}, {x + 2}}, f(x) {}
};
struct Virtual {
  virtual ~Virtual() { note(33); }
  Note n;
};
template <class T>
struct Held : Virtual {
  T t;
  Note last;
  int size = sizeof(T);
};
int cpp_test_entry() {
  int sum = 0;
  {
    Plain p;
    p.n.k = 1;
    sum += p.v;
  }
  {
    Named a(2);
    Named b(a);
    sum += b.n.k * 10 + b.v;
  }
  {
    Zero z;
    sum += z.n.k + z.p.a.k + z.p.b.k;
  }
  {
    Listed l(3);
    sum += l.d.more;
  }
  {
    Array a;
    sum += a.v;
  }
  try {
    Throwing t(7);
  } catch (int x) { sum += x; }
  { Throwing t(0); }
  {
    Virtual *h = new Held<Pair>;
    h->n.k = 20;
    auto *d = static_cast<Held<Pair> *>(h);
    d->t.a.k = 21;
    d->t.b.k = 22;
    d->last.k = 23;
    sum += d->size;
    delete h;
  }
  {
    Plain p = Plain();
    p.n.k = 30;
    Plain q = p;
    q.n.k = 31;
    Plain r{{32}, 5};
    sum += r.v + q.v;
  }
  return static_cast<int>(order % 1000003) * 100 + sum;
}
'''),
)
VALID = (
    'int l; struct I { struct N { ~N() { ++l; } } n; }; int f() { I i; return 0; }',
    'int l; template <class T> struct I { struct N { ~N() { ++l; } } n; }; int f() { I<int> i; return 0; }',
    'int l; template <class T> struct I { struct N { ~N() { ++l; } }; N n; }; int f() { I<int> i; return 0; }',
    'int l; struct N { ~N() { ++l; } }; template <class T> struct I { N n; }; int f() { I<int> i; return 0; }',
    'int l; struct N { ~N() { ++l; } }; template <class T> struct I { T n; }; int f() { I<N> i; return 0; }',
    'int l; template <class T> struct I { struct N { ~N() { ++l; } } n; }; int f() { I<int> *i = new '
    'I<int>; delete i; return 0; }',
    'int l; struct B { virtual ~B() {} }; struct I : B { struct N { ~N() { ++l; } } n; }; int f() { I i; '
    'return 0; }',
    'int l; struct B { virtual ~B() {} }; template <class T> struct I : B { struct N { ~N() { ++l; } } n; '
    '}; int f() { I<int> i; return 0; }',
    'int l; struct B { virtual ~B() {} }; template <class T> struct I : B { struct N { ~N() { ++l; } }; N '
    'n; }; int f() { I<int> i; return 0; }',
    'int l; struct N { ~N() { ++l; } }; struct B { virtual ~B() {} }; template <class T> struct I : B { N '
    'n; }; int f() { I<int> i; return 0; }',
    'int l; struct B { ~B() {} }; template <class T> struct I : B { struct N { ~N() { ++l; } } n; }; int '
    'f() { I<int> i; return 0; }',
    'int l; struct B { }; template <class T> struct I : B { struct N { ~N() { ++l; } } n; }; int f() { '
    'I<int> i; return 0; }',
    'int l; template <class T> struct B { }; template <class T> struct I : B<T> { struct N { ~N() { ++l; } '
    '} n; }; int f() { I<int> i; return 0; }',
    'int l; template <class T> struct B { virtual ~B() = default; }; template <class T> struct I : B<T> { '
    'struct N { ~N() { ++l; } } n; }; int f() { I<int> i; return 0; }',
    'int l; template <class T> struct I { struct N { int k; ~N() { ++l; } } n; int v = 3; }; int f() { '
    'I<int> i; return i.v; }',
    'int l; template <class T> struct I { struct N { N() {} ~N() { ++l; } } n; }; int f() { I<int> i; '
    'return 0; }',
    'int l; struct B { virtual ~B() {} }; template <class T> struct I : B { struct N { N() {} ~N() { ++l; '
    '} } n; }; int f() { I<int> i; return 0; }',
    'int l; struct B { virtual ~B() {} }; template <class T> struct I : B { struct N { int k = 3; } n; }; '
    'int f() { I<int> i; return 0; }',
    'int l; struct B { virtual ~B() {} }; template <class T> struct I : B { struct N { virtual int g() { '
    'return 1; } } n; }; int f() { I<int> i; return 0; }',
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
