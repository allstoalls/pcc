"""Functions with an ellipsis whose result is a class object in memory.

N4659 [dcl.fct]/4, [expr.call]/9. The address of the result comes before the
other arguments, in x8 on AArch64, and `va_start` must not count it. RE2
declares `std::string StringPrintf(const char *, ...)`. The expected values
come from the reference compiler.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('free-and-member-functions', 31081001, r'''
#include <cstdarg>
#include <string>
struct Tracked {
  static int alive;
  int value;
  explicit Tracked(int v) : value(v) { alive++; }
  Tracked(const Tracked &o) : value(o.value) { alive++; }
  ~Tracked() { alive--; }
};
int Tracked::alive = 0;
std::string text(const char *format, ...);
Tracked sum(int count, ...) {
  va_list items;
  va_start(items, count);
  Tracked total(0);
  for (int i = 0; i < count; i++) total.value += i % 2 ? (int)va_arg(items, double) : va_arg(items, int);
  va_end(items);
  return total;
}
struct Maker {
  int base;
  Tracked make(int count, ...) const {
    va_list items;
    va_start(items, count);
    int last = 0;
    while (count--) last = va_arg(items, int);
    va_end(items);
    return Tracked(base + last);
  }
};
std::string text(const char *format, ...) {
  std::string out;
  va_list items;
  va_start(items, format);
  for (; *format; ++format) {
    if (*format == 'd') out += (char)('0' + va_arg(items, int));
    else if (*format == 's') out += va_arg(items, const char *);
    else if (*format == 'f') out += va_arg(items, double) == 2.5 ? "2.5" : "?";
    else if (*format == 'l') out += va_arg(items, long) == 1L << 40 ? "big" : "?";
    else out += *format;
  }
  va_end(items);
  return out;
}
int cpp_test_entry() {
  short small = 7;
  float real = 2.5f;
  std::string got = text("d s f l", small, "words that are long enough for the heap", real, 1L << 40);
  int r = got == "7 words that are long enough for the heap 2.5 big";
  r += sum(4, 10, 20.0, 30, 40.0).value * 10;
  Maker maker = {5};
  const Tracked &kept = maker.make(3, 1, 2, 3);
  r += kept.value * 10000 + Tracked::alive * 1000000;
  return r + sum(1, 3).value * 10000000;
}
'''),
    ('receivers-and-long-lists', 2909022, r'''
#include <cstdarg>
struct Log {
  static int calls;
  int total, count;
  Log() : total(0), count(0) { ++calls; }
  Log(const Log &o) : total(o.total), count(o.count) { ++calls; }
  ~Log() { --calls; }
};
int Log::calls = 0;
struct Base {
  int seed;
  virtual Log collect(int a, double b, const char *kinds, ...) {
    Log log;
    va_list items;
    va_start(items, kinds);
    log.total = seed + a + (int)b;
    for (; *kinds; ++kinds, ++log.count) {
      if (*kinds == 'i') log.total += va_arg(items, int);
      else if (*kinds == 'l') log.total += (int)(va_arg(items, long) >> 32);
      else if (*kinds == 'd') log.total += (int)(va_arg(items, double) * 4);
      else log.total += *va_arg(items, int *);
    }
    va_end(items);
    return log;
  }
  static Log none(int a, ...) { Log log; log.total = a; return log; }
  Log operator()(int n, ...) const {
    Log log;
    va_list items, again;
    va_start(items, n);
    va_copy(again, items);
    for (int i = 0; i < n; ++i) log.total += va_arg(items, int);
    for (int i = 0; i < n; ++i) log.total += va_arg(again, int) * 100;
    va_end(again);
    va_end(items);
    return log;
  }
  virtual ~Base() {}
};
struct Derived : Base {
  Log collect(int a, double b, const char *kinds, ...) override {
    va_list items;
    va_start(items, kinds);
    Log log;
    log.total = va_arg(items, int) * 1000 + a;
    va_end(items);
    return log;
  }
};
template <class T> Log many(T first, ...) {
  Log log;
  va_list items;
  va_start(items, first);
  for (int i = 0; i < (int)first; ++i) log.total = log.total * 3 + va_arg(items, int);
  va_end(items);
  return log;
}
Base *receiver(Base *b, int &order) { order = order * 10 + 1; return b; }
int argument(int v, int &order) { order = order * 10 + 2; return v; }
int cpp_test_entry() {
  Base base;
  base.seed = 1;
  Derived derived;
  derived.seed = 2;
  int seven = 7, order = 0;
  char small = 3;
  int r = base.collect(10, 20.5, "ildpiiiiiiii", 1, 5L << 32, 2.25, &seven, 1, 2, 3, 4, 5, 6, 7, small).total;
  Base *b = &derived;
  r += receiver(b, order)->collect(argument(4, order), 1, "i", 9).total * 10;
  r += b->Base::collect(0, 0, "ii", 30, 40).count * 100000;
  r += Base::none(5, 6, 7).total + derived(3, 1, 2, 3).total;
  r += many(12L, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12).total % 1009;
  r += many<int>(2, 5, 6).total * 7;
  return r * 10 + order + Log::calls * 1000000;
}
'''),
)
INVALID = (
    ('struct T{~T();};struct S{T f(int,...);T f(int,...);};', 'cpp.redeclaration'),
    ('struct T{~T();};T f(int,...);int g(){f();return 0;}', 'cpp.no-viable-overload'),
)
GAPS = (
    ('struct T{~T();};T f(int,...);T(*p)(int,...)=f;', 'cpp.unsupported.variadic-functions'),
    ('struct T{~T();};enum class E{A};T f(int,...);void g(){f(0,E::A);}', 'cpp.unsupported.variadic-argument'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp', cpp_args=['-std=c++17'])),)


def parse(source, target='arm64-apple-darwin'):
    return CppParser(target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.parametrize('target', ['x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu'])
def test_programs_have_a_linux_form(name, expected, source, target):
    assert parse(source, target).ext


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
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code
