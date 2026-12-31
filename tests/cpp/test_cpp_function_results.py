"""Functions whose result is a pointer to a function, written without an alias.

N4659 [dcl.fct]/9, [dcl.meaning]. `int (*pick(bool))(int)` declares a function;
`int (*p)(int)` an object. [dcl.link]/1 makes the language linkage a part of a
function type. GCC and Clang do not, and libraries such as BoringSSL define in
C++ what their headers declare in `extern "C"`, so pcc follows them. The
expected values come from the reference compiler.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

TRACE = '''static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
'''
PROGRAMS = (
    ('declarations-of-every-kind', 11876, TRACE + r'''int up(int x) { return x + 1; }
int dn(int x) { return x - 1; }
int (*pick(bool))(int);
static inline int (*larger(int a, int b))(int) { return a > b ? up : dn; }
int (*other(int a = 1) noexcept)(int) { return a ? up : dn; }
int (*over(int))(int) { return up; }
int (*over(char))(int) { return dn; }
int (*(*deep(int))(bool))(int) { return pick; }
int table[3] = {1, 2, 42};
int (*row(int))[3] { return &table; }
int (&whole())[3] { return table; }
namespace n { int (*inner())(int); }
int (*n::inner())(int) { return dn; }
int (*pick(bool b))(int) { return b ? up : dn; }
int (*(*chosen)(bool))(int) = pick;
auto trailing(int k) -> int (*)(int) { return k ? up : dn; }
struct S { int v; };
S make(int v) { return {v}; }
S (*maker())(int) { return make; }
int cpp_test_entry() {
  int (*(*q)(bool))(int) = &pick;
  int (*pick(bool))(int);
  note(pick(true)(20)); note(q(false)(20)); note(chosen(true)(7)); note(larger(1, 2)(5)); note(other()(5));
  note(over(1)(9)); note(over('a')(9)); note(deep(0)(false)(3)); note((*row(0))[2]); note(whole()[1]);
  note(n::inner()(4)); note(trailing(0)(8)); note(maker()(11).v); note(noexcept(other(1)));
  return trace;
}
'''),
    ('members-and-templates', 626328, TRACE + r'''int up(int x) { return x + 1; }
int dn(int x) { return x - 1; }
struct Base { virtual int (*rule())(int) = 0; virtual ~Base() {} };
struct Table : Base {
  int (*data)(int);
  int (*get(bool b) const)(int) { return b ? up : data; }
  static int (*fixed())(int) { return dn; }
  int (*later(int))(int);
  int (*rule())(int) override { return data; }
  template <class T> int (*typed(T t))(int) { return t ? up : dn; }
};
int (*Table::later(int k))(int) { return k ? data : up; }
class Hidden {
  int v = 41;
  friend int (*open(Hidden &h, int &out))(int);
};
int (*open(Hidden &h, int &out))(int) { out = h.v; return up; }
template <class T> T (*id(T (*f)(T)))(T) { return f; }
template <class R, class A> R (*choose(R (*a)(A), R (*b)(A), bool c))(A) { return c ? a : b; }
template <class T> struct Holder { T (*get(bool b))(T) { return b ? up : dn; } };
int cpp_test_entry() {
  Table t;
  t.data = dn;
  Base &b = t;
  Hidden h;
  int out = 0;
  note(t.get(true)(1)); note(t.get(false)(1)); note(Table::fixed()(5)); note(t.later(1)(6)); note(b.rule()(7));
  note(t.typed(0L)(8)); note(open(h, out)(9) + out); note(id(up)(10)); note(choose(up, dn, false)(11));
  note(choose<int, int>(up, dn, true)(12)); note(Holder<int>().get(true)(13));
  return trace;
}
'''),
    ('c-and-cpp-callbacks-are-one-type', 259355, TRACE + r'''extern "C" {
typedef int (*Rule)(int);
struct Method { int (*rule)(int); };
int (*method_rule(const struct Method *))(int);
int apply(int (*rule)(int), int value);
void store(int (**out)(int));
extern int (*current)(int);
int twice(int x) { return x * 2; }
}
int half(int x) { return x / 2; }
int (*method_rule(const Method *m))(int) { return m->rule; }
int apply(int (*rule)(int), int value) { return rule(value); }
void store(int (**out)(int)) { *out = half; }
int (*current)(int) = half;
template <class T> struct Known { static constexpr int id = 1; };
template <> struct Known<int (*)(int)> { static constexpr int id = 2; };
template <class T> bool same(T a, T b) { return a == b; }
int cpp_test_entry() {
  int (*mine)(int) = twice;
  Rule rule = half;
  Method m{half}, k{mine};
  note(method_rule(&m)(40)); note(k.rule(4)); note(apply(half, 9)); note(apply(twice, 9)); note(current(30));
  rule = mine; note(rule == mine); note((trace ? mine : rule)(6)); store(&mine); note(mine(50));
  note(Known<Rule>::id); note(same(mine, rule)); note(&same<Rule> == &same<int (*)(int)>);
  return trace;
}
'''),
)
INVALID = (
    ('int(f(int))(int);', 'cpp.unsupported.function-pointers'),
    ('int(*f(int))(int);char(*f(int))(int);', 'cpp.return-type-overload'),
    ('extern "C"{void f(void(*)(int));}void f(void(*g)(int)){}void f(void(*g)(int)){}', 'cpp.redefinition'),
    ('extern "C"{typedef void C(int);}void f(C*){}void f(void(*)(int)){}', 'cpp.redefinition'),
)
GAPS = (
    ('int u(int);int(*(f)(int)noexcept)(int)noexcept;', 'cpp.unsupported.function-pointers'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp', cpp_args=['-std=c++17'])),)


def parse(source, target='arm64-apple-darwin'):
    return CppParser(target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))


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
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(row[0], False) for row in INVALID] + [(row[0], True) for row in GAPS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
