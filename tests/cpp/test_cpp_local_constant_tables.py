"""Local arrays of literals that the element type converts, N4659 [dcl.init.aggr], [conv]: they start as a copy of read-only data."""
import pytest

from pcc.frontends.c.codegen.c_codegen import CCodeGenerator
from pcc.frontends.cpp import CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp

PROGRAMS = (
    ('converted-literals', 1294714171, r'''
''' + RECORDER + r'''
struct Pair { short a; unsigned char b; double c; };
enum Color { red, green = 7 };
int bits(int k) {
  const struct { const unsigned int length: 11; } index[] = {
      {6}, {2}, {232}, {64}, {54}, {1978}, {36}, {179}, {61}, {48}, {56}, {1}, {1}, {1}, {1}, {1}, {2047}};
  int sum = 0;
  for (auto &entry : index) sum = sum * 3 % 100003 + entry.length;
  return sum + index[k].length;
}
long changed(int add) {
  long a[20] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, -17, 'a', true, 5L};
  a[3] += add; a[19] += add;
  long sum = 0;
  for (long x : a) sum = sum * 3 % 1000003 + x;
  return sum;
}
double records() {
  Pair a[17] = {{1, 'a', 2}, {-2, 200, 1.5f}, {3}, {4, 4, -1}, {5, 5}, {6, 6}, {7, 7}, {8, 8}, {9, 9}, {10, 10}, {11, 11},
                {12, 12}, {13, 13}, {14, 14}, {15, 15}, {16, 16, 0.25}};
  double sum = 0;
  for (Pair &p : a) sum = sum / 2 + p.a + p.b + p.c;
  return sum;
}
int others(int i) {
  Color c[16] = {red, green, green, red, red, red, red, red, red, red, red, red, red, red, red, green};
  bool b[16] = {true, false, true};
  unsigned char u[16] = {255, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15};
  const char *names[16] = {"a", nullptr, "bc"};
  int computed[16] = {i, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15};
  return c[i] + b[i] * 100 + u[i] * 1000 + names[i][1] + computed[0] * 3;
}
int cpp_test_entry() {
  printf("%d %d %ld %ld %ld\\n", bits(4), bits(16), changed(100), changed(0), changed(100));
  printf("%g %d %d\\n", records(), others(2), others(0));
  return recorded();
}
'''),
)


def units(source):
    return (('unit.cpp', preprocess_cpp(source, target_triple='arm64-apple-darwin', source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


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


def test_lists_of_converted_literals_become_tables():
    source = 'long f(int i) { const long a[16] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, -16}; return a[i]; }'
    codegen = CCodeGenerator()
    codegen.generate_code(CppParser('arm64-apple-darwin').parse(source))
    assert str(codegen.module).count('@localtable') == 2  # its definition and its one use
