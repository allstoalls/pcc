"""Function-try-blocks, N4659 [dcl.fct.def.general], [except.handle].

The handlers can name the parameters, and a return in them gives the value of the function.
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
    ('first-look', 218250493, r'''
#include <stdexcept>
#include <string>
''' + RECORDER + r'''
int parse(const std::string &text) {
  if (text.empty()) throw std::invalid_argument("empty");
  return int(text.size());
}
int length(const std::string &text) try {
  return parse(text);
} catch (const std::exception &error) {
  printf("%s\n", error.what());
  return -1;
}
struct Log {
  int failures = 0;
  void write(int level) noexcept try {
    if (level > 1) throw level;
    printf("level %d\n", level);
  } catch (...) {
    failures++;
  }
};
int cpp_test_entry() {
  Log log;
  for (int level = 0; level < 4; level++) log.write(level);
  printf("%d %d %d\n", length("four"), length(""), log.failures);
  return recorded();
}
'''),
    ('function-try', 3272150, r'''
#include <string>
#include <stdexcept>
struct Mark { int *n; Mark(int *p) : n(p) {} ~Mark() { ++*n; } }; int fail(int v) {
  if (v > 2) throw std::runtime_error("big"); if (v == 2) throw v; return v; } int plain(int v) try {
  return fail(v); } catch (const std::exception &e) { return 100 + v; } catch (int k) { return k * 10; }
  void nothing(int &out, Mark m) try { out = fail(out); } catch (...) { out = -1; } struct S { int v;
  int get() const try { return fail(v); } catch (int) { return 7; } static int many(int a) noexcept try {
  return fail(a); } catch (...) { try { throw; } catch (int) { return 1; } catch (...) { return 2; } }
  int later(int); }; int S::later(int k) try { v = fail(k); return v; } catch (std::runtime_error &e) {
  return std::string(e.what()).size(); } namespace n { static int f() try { throw 1.5; } catch (double d) {
  return int(d * 2); } } auto g = [](int v) { return plain(v); }; int cpp_test_entry() {
  int gone = 0, out = 5, fine = 1; nothing(out, Mark(&gone)); nothing(fine, &gone); S s{2};
  return plain(1) + plain(2) + plain(3) + (out + 1) + fine * 3 + gone * 1000 + s.get() * 10000 + S::many(3) * 100000 + s.later(9) * 1000000 + n::f() + g(2); }
'''),
    ('rethrow-from-handler', 51, r'''
int count; int inner() try { throw 4; } catch (int v) { ++count; throw v + 1; } int cpp_test_entry() { try {
  inner(); } catch (int v) { return v * 10 + count; } return 0; }
'''),
    ('template-function-try', 659301, r'''
template<class T> int f(T t) try { if (t > T(2)) throw t; return t; } catch (T v) { return int(v) * 10; }
  template<class T> struct C { T v; int get() try { throw v; } catch (T k) { return int(k) + 1; }
  template<class U> int both(U u) const try { if (u) throw u; throw v; } catch (U a) { return 5; } catch (T b) {
  return 6; } }; int cpp_test_entry() { C<long> c{8};
  return f(1) + f(3.5) * 10 + c.get() * 1000 + c.both(1) * 10000 + c.both(0) * 100000; }
'''),
)
INVALID = (
    'int f() try{return 1;}',
    'int f() try{return 1;}catch(...){return 2;}catch(int){return 3;}',
    'int f(int a) try{int a=1;return a;}catch(...){return a;}',
    'int f(int a) try{return a;}catch(int a){return a;}',
    'int f(int a) try{return a;}catch(...){int a=1;return a;}',
    'int f() try return 1; catch(...){return 2;}',
    'int f() try{int x=1;return x;}catch(...){return x;}',
    'struct S{int f() try{return 1;}catch(...){return 2;} int f();};',
)
GAPS = (
    ('struct S{S() try{}catch(...){}};', 'cpp.unsupported.exceptions'),
    ('struct S{int v;S() try:v(1){}catch(...){}};', 'cpp.unsupported.exceptions'),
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


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
