"""Member classes that are private or whose enclosing class is not complete yet.

N4659 [class.access]/6: a declaration outside the class checks the names in its
declarator from the member that it declares. [class.ctor]/6,7: the constructor
of a complete member class is trivial or not before the enclosing class ends.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('private-classes-defined-outside', 117295, r'''
namespace lib {
class Outer {
 public:
  int run(int);
 private:
  class State;
  friend class State;
  union Bits;
  static int secret(int v) { return v * 3; }
};
class Outer::State {
 public:
  State(int v);
  explicit State(const char *text);
  ~State();
  State &grow(int);
  operator int() const;
  int operator()(int k) const;
  static int count;
  int value;
  class Deep;
};
class Outer::State::Deep { public: Deep(); int v; int get() const; };
union Outer::Bits { int whole; unsigned char part[4]; int low() const; };
int Outer::State::count = 0;
Outer::State::State(int v) : value(Outer::secret(v)) { count++; }
Outer::State::State(const char *text) : value(text[0]) { count += 2; }
Outer::State::~State() { count += 10; }
Outer::State &Outer::State::grow(int by) { value += by; return *this; }
Outer::State::operator int() const { return value * 2; }
int Outer::State::operator()(int k) const { return value + k; }
Outer::State::Deep::Deep() : v(secret(4)) {}
int Outer::State::Deep::get() const { return v + 1; }
int Outer::Bits::low() const { return whole & 255; }
}
int lib::Outer::run(int v) {
  { State s(v), t("A"); v = s.grow(2).value + t(1) + int(s); }
  Bits b; b.whole = 0x1234;
  return v * 1000 + State::count * 10 + State::Deep().get() + b.low();
}
int cpp_test_entry() { lib::Outer o; return o.run(5); }
'''),
    ('queries-in-the-enclosing-class', 750563, r'''
#include <cstdint>
#include <cstring>
#include <type_traits>
enum EmptyOp { kNone = 0, kBegin = 1 };
class Prog {
 public:
  class Inst {
   public:
    Inst() = default;
    Inst(const Inst &) = default;
    Inst &operator=(const Inst &) = default;
    int out() { return out_opcode_ >> 4; }
    void set(uint32_t v, int32_t c) { out_opcode_ = v; cap_ = c; }
    int lo() { return lo_; }
   private:
    uint32_t out_opcode_;
    union { uint32_t out1_; int32_t cap_; struct { uint8_t lo_; uint8_t hi_; uint16_t hint_; }; EmptyOp empty_; };
    friend class Compiler;
  };
  static_assert(std::is_trivial<Inst>::value, "Inst must be trivial");
  struct Holder { Holder() = default; Inst inst[2]; };
  struct Late { Inst inst; Holder holder; };
  struct Built { Built() : v(3) {} int v; };
  struct Wrapped { Wrapped() = default; Built built; };
  struct Gone { Gone(int); int v; };
  struct Deleted { Deleted() = default; Gone gone; };
  static const int facts = std::is_trivial<Holder>::value + 2 * std::is_trivially_default_constructible<Late>::value
      + 4 * std::is_trivially_default_constructible<Wrapped>::value + 8 * std::is_default_constructible<Wrapped>::value
      + 16 * std::is_nothrow_default_constructible<Wrapped>::value + 32 * std::is_default_constructible<Deleted>::value
      + 64 * std::is_trivially_copyable<Deleted>::value;
};
int cpp_test_entry() {
  Prog::Inst a[2]; std::memset(static_cast<void *>(a), 0, sizeof a); a[0].set(0x50, 0x1234); a[1] = a[0];
  Prog::Wrapped w;
  return Prog::facts * 10000 + a[1].out() * 100 + a[1].lo() + sizeof(Prog::Inst) + w.built.v;
}
'''),
)
INVALID = (
    ('class O{class S;};class O::S{public:int f();};int O::S::f(){return 1;}O::S*p;', 'cpp.member-access'),
    ('class O{class S{public:void f();};};void O::S::g(){}', 'cpp.no-matching-member'),
    ('class O{class S{public:int v;};public:int f();};int O::f(){return 1;}int g(O::S*s){return s->v;}', 'cpp.member-access'),
    ('#include <type_traits>\nstruct O{struct I{I(){}int v;};static_assert(std::is_trivial<I>::value);};', 'cpp.static-assertion-failed'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux)
    assert artifact == compile_host_cpp(linux)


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


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message
