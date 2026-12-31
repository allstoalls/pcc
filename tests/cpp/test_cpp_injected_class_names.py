"""The name of a class inside it, also when a base has the same name.

N4659 [class]/2, [class.member.lookup], [class.qual].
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
    ('g55-0', 634, r'''
struct CF {
  struct Config {
    virtual ~Config() {}
    int z = 1;
  };
};
struct F {
  struct Config : CF::Config {
    int a = 4, b = 6;
    static int get();
    int inl() {
      Config c;
      int Config::* p = &Config::a;
      return c.*p;
    }
  };
};
int F::Config::get() {
  Config c;
  int Config::* p = &Config::b;
  return c.*p * 10 + sizeof(Config) / 8;
}
int cpp_test_entry() {
  F::Config c;
  return F::Config::get() * 10 + c.inl();
}
'''),
    ('g55-1', 8, r'''
namespace n {
struct Config {
  int z = 1;
};
} // namespace n
struct F {
  struct Config;
};
struct F::Config : n::Config {
  int a = 4;
  static int get();
  int inl(Config *o = nullptr) { return o ? o->a : a; }
};
int F::Config::get() {
  Config c;
  return c.a + c.inl(&c);
}
int cpp_test_entry() { return F::Config::get(); }
'''),
    ('g55-2', 8, r'''
template <class T>
struct Config {
  int z = 1;
};
struct Fa {
  template <class T>
  struct Config : ::Config<T> {
    int a = 4;
    static int get();
  };
};
template <class T>
int Fa::Config<T>::get() {
  Config c;
  Config<T> d;
  return c.a + d.a;
}
int cpp_test_entry() { return Fa::Config<int>::get(); }
'''),
    ('g55-3', 43, r'''
struct B {
  struct I {
    int x = 1;
  };
};
struct D : B {
  struct I : B::I {
    int y = 2;
    I *next = nullptr;
  };
  I i;
  int f() { return i.y + I().y; }
};
struct E : D::I {
  int g() {
    I k;
    return k.y + x;
  }
};
int cpp_test_entry() {
  D d;
  E e;
  return d.f() * 10 + e.g();
}
'''),
    ('g55-4', 35, r'''
struct X {
  static int n;
  struct X2 {};
};
int X::n = 3;
struct Y : X {
  int q = 5;
  static int h() { return X::n; }
};
struct Z {
  struct Y : ::Y {
    static int m() { return Y::n + sizeof(Y) / 4; }
    int w = 0;
  };
};
int cpp_test_entry() { return Z::Y::m() + Y::h() * 10; }
'''),
    ('g55-5', 2229, r'''
struct Y {
  int q = 5;
  static int h() { return 1; }
  static int k() { return 9; }
};
struct Z {
  struct Y : ::Y {
    static int h() { return 2; }
  };
  struct W : Y {
    int f() { return Y::h() * 100 + W::Y::h() * 10 + Z::Y::Y::h(); }
  };
};
int cpp_test_entry() {
  Z::W w;
  return w.f() * 10 + Z::Y::k();
}
'''),
    ('g55-6', 5, r'''
struct B {
  int D;
};
struct D : B {
  D *next = nullptr;
  int f() {
    D d;
    d.B::D = 3;
    return d.B::D + (int)sizeof(D) / 8;
  }
};
int cpp_test_entry() {
  struct D d{};
  return d.f();
}
'''),
    ('g55-7', 4, r'''
class P {
  class I {
   public:
    int v = 2;
    static I mk() { return I(); }
  };

 public:
  struct J : I {
    int g() {
      I i = I::mk();
      return i.v + J().v;
    }
  };
};
int cpp_test_entry() { return P::J().g(); }
'''),
    ('incomplete-classes', 49, r'''
#include <memory>
#include <utility>
struct cc;
template <class T>
struct P {
  P() : v(nullptr) {}
  explicit P(T *t) : v(t) {}
  P(P &&o) : v(o.v) { o.v = nullptr; }
  ~P() {
    if (v != nullptr) v->Unref();
  }
  T *v;
};
struct St {
  St();
  ~St();
  P<cc> c;
  int k = 2;
};
struct Fac {
  virtual ~Fac() = default;
  virtual P<cc> mk(P<cc> x) const = 0;
  virtual int z() const { return 5; }
};
int g(const Fac &f) { return f.z(); }
struct cc {
  int n = 0;
  void Unref() { --n; }
};
St::St() {}
St::~St() {}
struct Fi : Fac {
  P<cc> mk(P<cc> x) const override { return x; }
};
int cpp_test_entry() {
  cc c;
  {
    Fi f;
    P<cc> p = f.mk(P<cc>(&c));
    St s;
  }
  return g(Fi()) * 10 + c.n;
}
'''),
    ('private-member-templates', 10, r'''
struct M {
  struct Pr {
    virtual ~Pr() {}
    virtual bool eq(const Pr &) const = 0;
  };
  template <class T>
  static Pr *mk(T t) {
    return new SP<T>(t);
  }

 private:
  template <class T>
  class SP;
  int z;
};
template <class T>
const T &dc(const M::Pr &p) {
  return static_cast<const T &>(p);
}
template <class T>
class M::SP : public M::Pr {
 public:
  SP(T t) : v(t) {}
  static int ty() { return sizeof(T); }
  bool eq(const Pr &o) const override {
    const auto &s = static_cast<const SP<T> &>(o);
    const auto &q = static_cast<const SP &>(o);
    return s.v == v && q.v == v && ty() == SinglePred<T>::k;
  }
  template <class U>
  struct SinglePred {
    enum { k = sizeof(U) };
  };

 private:
  T v;
};
int cpp_test_entry() {
  M::Pr *a = M::mk(3), *b = M::mk(3), *c = M::mk(4);
  return a->eq(*b) * 10 + a->eq(*c);
}
'''),
    ('casts-in-member-templates', 10, r'''
template <class To, class From>
To down(From &f) {
  return static_cast<To>(f);
}
struct M {
  struct Pr {
    virtual ~Pr() {}
    virtual bool eq(const Pr &) const = 0;
  };
  template <class T>
  static Pr *mk(T t) {
    return new SP<T>(t);
  }

 private:
  template <class T>
  class SP;
  int z;
};
template <class T>
class M::SP : public M::Pr {
 public:
  SP(T t) : v(t) {}
  bool eq(const Pr &o) const override {
    const auto &s = down<const SP<T> &>(o);
    return s.v == v;
  }

 private:
  T v;
};
int cpp_test_entry() {
  M::Pr *a = M::mk(3), *b = M::mk(3), *c = M::mk(4);
  return a->eq(*b) * 10 + a->eq(*c);
}
'''),
)
VALID = (
    'struct CF { struct Config { virtual ~Config() {} int z = 1; }; }; struct F { struct Config : '
    'CF::Config { int a = 4, b = 6; static int get(); int inl() { Config c; int Config::*p = &Config::a; '
    'return c.*p; } }; }; int F::Config::get() { Config c; int Config::*p = &Config::b; return c.*p * 10 + '
    'sizeof(Config) / 8; } int cpp_test_entry() { F::Config c; return F::Config::get() * 10 + c.inl(); }',
    'namespace n { struct Config { int z = 1; }; } struct F { struct Config; }; struct F::Config : '
    'n::Config { int a = 4; static int get(); int inl(Config *o = nullptr) { return o ? o->a : a; } }; int '
    'F::Config::get() { Config c; return c.a + c.inl(&c); } int cpp_test_entry() { return F::Config::get(); }',
    'template <class T> struct Config { int z = 1; }; struct Fa { template <class T> struct Config : '
    '::Config<T> { int a = 4; static int get(); }; }; template <class T> int Fa::Config<T>::get() { Config '
    'c; Config<T> d; return c.a + d.a; } int cpp_test_entry() { return Fa::Config<int>::get(); }',
    'struct B { struct I { int x = 1; }; }; struct D : B { struct I : B::I { int y = 2; I *next = nullptr; '
    '}; I i; int f() { return i.y + I().y; } }; struct E : D::I { int g() { I k; return k.y + x; } }; int '
    'cpp_test_entry() { D d; E e; return d.f() * 10 + e.g(); }',
    'struct X { static int n; struct X2 {}; }; int X::n = 3; struct Y : X { int q = 5; static int h() { '
    'return X::n; } }; struct Z { struct Y : ::Y { static int m() { return Y::n + sizeof(Y) / 4; } int w = '
    '0; }; }; int cpp_test_entry() { return Z::Y::m() + Y::h() * 10; }',
    'struct Y { int q = 5; static int h() { return 1; } static int k() { return 9; } }; struct Z { struct '
    'Y : ::Y { static int h() { return 2; } }; struct W : Y { int f() { return Y::h() * 100 + W::Y::h() * '
    '10 + Z::Y::Y::h(); } }; }; int cpp_test_entry() { Z::W w; return w.f() * 10 + Z::Y::k(); }',
    'struct B { int D; }; struct D : B { D *next = nullptr; int f() { D d; d.B::D = 3; return d.B::D + '
    '(int)sizeof(D) / 8; } }; int cpp_test_entry() { struct D d{}; return d.f(); }',
    'class P { class I { public: int v = 2; static I mk() { return I(); } }; public: struct J : I { int '
    'g() { I i = I::mk(); return i.v + J().v; } }; }; int cpp_test_entry() { return P::J().g(); }',
    '#include <memory>\n'
    '#include <utility>\n'
    'struct cc; template <class T> struct P { P() : v(nullptr) {} explicit P(T *t) : v(t) {} P(P &&o) : '
    'v(o.v) { o.v = nullptr; } ~P() { if (v != nullptr) v->Unref(); } T *v; }; struct St { St(); ~St(); '
    'P<cc> c; int k = 2; }; struct Fac { virtual ~Fac() = default; virtual P<cc> mk(P<cc> x) const = 0; '
    'virtual int z() const { return 5; } }; int g(const Fac &f) { return f.z(); } struct cc { int n = 0; '
    'void Unref() { --n; } }; St::St() {} St::~St() {} struct Fi : Fac { P<cc> mk(P<cc> x) const override '
    '{ return x; } }; int cpp_test_entry() { cc c; { Fi f; P<cc> p = f.mk(P<cc>(&c)); St s; } return '
    'g(Fi()) * 10 + c.n; }',
    'struct M { struct Pr { virtual ~Pr() {} virtual bool eq(const Pr &) const = 0; }; template <class T> '
    'static Pr *mk(T t) { return new SP<T>(t); } private: template <class T> class SP; int z; }; template '
    '<class T> const T &dc(const M::Pr &p) { return static_cast<const T &>(p); } template <class T> class '
    'M::SP : public M::Pr { public: SP(T t) : v(t) {} static int ty() { return sizeof(T); } bool eq(const '
    'Pr &o) const override { const auto &s = static_cast<const SP<T> &>(o); const auto &q = '
    'static_cast<const SP &>(o); return s.v == v && q.v == v && ty() == SinglePred<T>::k; } template '
    '<class U> struct SinglePred { enum { k = sizeof(U) }; }; private: T v; }; int cpp_test_entry() { '
    'M::Pr *a = M::mk(3), *b = M::mk(3), *c = M::mk(4); return a->eq(*b) * 10 + a->eq(*c); }',
    'template <class To, class From> To down(From &f) { return static_cast<To>(f); } struct M { struct Pr '
    '{ virtual ~Pr() {} virtual bool eq(const Pr &) const = 0; }; template <class T> static Pr *mk(T t) { '
    'return new SP<T>(t); } private: template <class T> class SP; int z; }; template <class T> class M::SP '
    ': public M::Pr { public: SP(T t) : v(t) {} bool eq(const Pr &o) const override { const auto &s = '
    'down<const SP<T> &>(o); return s.v == v; } private: T v; }; int cpp_test_entry() { M::Pr *a = '
    'M::mk(3), *b = M::mk(3), *c = M::mk(4); return a->eq(*b) * 10 + a->eq(*c); }',
)
GAPS = (
    ('#include <string>\n'
     '#include <utility>\n'
     'struct F { struct Config; F(); }; struct F::Config { std::string a, b; static const void *loader(); '
     '}; template <class C> struct L { template <class T> L &opt(const char *, T C::*p) { off = p; ok = p '
     '!= nullptr; return *this; } std::string C::*off; bool ok; }; const void *F::Config::loader() { '
     'static const auto *l = new L<Config>(L<Config>().opt("x", &Config::a).opt("y", &Config::b)); return '
     'l; } int cpp_test_entry() { F::Config c; c.b = "abc"; return (int)(c.*(static_cast<const '
     'L<F::Config> *>(F::Config::loader())->off)).size(); }',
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


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code
