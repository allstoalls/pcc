"""Virtual functions with an ellipsis, N4659 [class.virtual], [expr.call]/9.

A table entry has the type of the function, and a call through it passes the arguments as a direct call does.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + '.globl strcat\nstrcat:\n  ud2\n.globl vsnprintf\nvsnprintf:\n  ud2\n'
PROGRAMS = (
    ('first-look', 1286900802, r'''
#include <cstdarg>
#include <stdio.h>
#include <cstring>
''' + RECORDER + r'''
struct Text { char data[96]; };
struct Out {
  virtual ~Out() {}
  virtual void print(const char *format, ...) = 0;
  virtual Text make(int count, ...) const = 0;
  virtual const int &pick(int index, ...) { return zero; }
  int zero = 0;
};
struct Screen : Out {
  int one = 1, two = 2;
  void print(const char *format, ...) override;
  Text make(int count, ...) const override {
    Text t; t.data[0] = 0;
    va_list args; va_start(args, count);
    for (int i = 0; i < count; ++i) { char part[24]; snprintf(part, sizeof part, "[%g]", va_arg(args, double)); strcat(t.data, part); }
    va_end(args);
    return t;
  }
  const int &pick(int index, ...) override { return index ? one : two; }
};
void Screen::print(const char *format, ...) {
  va_list args; va_start(args, format);
  char line[80];
  vsnprintf(line, sizeof line, format, args);
  printf("%s", line);
  va_end(args);
}
template <typename T, int N> struct Sum {
  T start;
  Sum(T s) : start(s) {}
  virtual T of(int count, ...) { va_list a; va_start(a, count); T r = start; for (int i = 0; i < count; ++i) r += va_arg(a, T) * N; va_end(a); return r; }
  template <typename U> T with(U u) { return of(2, T(u), T(1)); }
};
template <typename T> struct Less : Sum<T, 1> {
  using Sum<T, 1>::Sum;
  T of(int count, ...) override { va_list a; va_start(a, count); T r = this->start; while (count-- > 0) r -= va_arg(a, T); va_end(a); return r; }
};
int cpp_test_entry() {
  Screen s; Out &o = s;
  signed char c = -3; unsigned short u = 65535; float f = 1.5f;
  o.print("%d %u %.2f %s %ld\n", c, u, f, "text", 1234567890123L);
  printf("%s %s|\n", o.make(3, 1.5, f, 2e10).data, o.make(0).data);
  printf("%d %d %d\n", o.pick(0, 1.0), o.pick(1), &o.pick(1, "x") == &s.one);
  printf("%d\n", s.Out::pick(4));
  Sum<long, 3> three(100); Less<double> less(10.5); Sum<double, 1> *base = &less;
  printf("%ld %ld %g %g %g\n", three.of(2, 5L, 6L), three.with(2), base->of(2, 1.0, 2.5), base->with(3), base->Sum<double, 1>::of(1, 4.0));
  return recorded();
}
'''),
    ('overriders', 1589395994, r'''
#include <cstdarg>
''' + RECORDER + r'''
struct Base { virtual int sum(int count, ...); virtual int unused(const char *, ...) { return 1; } };
struct Side { int s = 9; virtual int side() { return s; } };
struct Both : Base, Side { int side() override { return s + 1; } int sum(int count, ...) override; };
struct Last final : Both { int sum(int count, ...) final { va_list a, b; va_start(a, count); va_copy(b, a); int r = 0;
  for (int i = 0; i < count; ++i) r = r * 10 + va_arg(a, int); for (int i = 0; i < count; ++i) r += va_arg(b, int); va_end(b); va_end(a); return r; } };
int Both::sum(int count, ...) { va_list a; va_start(a, count); int r = 0; while (count--) r += va_arg(a, int); va_end(a); return r; }
int Base::sum(int count, ...) { return -count; }
static int order;
static Base &object(Base &b) { order = order * 10 + 1; return b; }
static int next() { order = order * 10 + 2; return order; }
int cpp_test_entry() {
  Base b; Both m; Last l; Base *all[] = {&b, &m, &l};
  for (Base *p : all) printf("%d %d %d\n", p->sum(3, 1, 2, 3), p->sum(0), p->unused("x", 1.0, 2));
  printf("%d ", object(l).sum(1, next()));
  printf("%d\n", order);
  printf("%d\n", m.side() + static_cast<Side &>(l).side());
  return recorded();
}
'''),
)
INVALID = (
    'struct B{virtual int f(int,...);};struct D:B{int f(int)override;};',
    'struct B{virtual int f(int,...)=0;};B b;',
    'struct B{virtual int f(int,...);};struct D:B{void f(int,...);};',
    'struct B{virtual int f(int,...)final;};struct D:B{int f(int,...);};',
    'struct T{virtual static int f(int,...);};',
    'struct B{virtual int f(int,...);};int g(B&b){return b.f();}',
)
GAPS = (
    ('struct A{virtual int a();int x;};struct B{virtual int f(int,...);};struct D:A,B{int f(int n,...)override{return n;}};D d;', 'cpp.unsupported.virtual-functions'),
    ('struct B{virtual int f(int,...);};int(B::*p)(int,...)=&B::f;', 'cpp.unsupported.variadic-functions'),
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
