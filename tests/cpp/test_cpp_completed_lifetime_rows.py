"""The exact former gap rows, with their now-owned lifetime obligations.

The negative rows were retired by 5a17120, 1d0aa0b and 53768285. Keep
each original source byte-for-byte as a prefix. Where the original has
no observable result, append a complete use and an independent observable
lifetime/initialization control. The actual original D1/new paths must
still be present in the emitted IR, not merely accepted by the parser.
"""
import struct
import subprocess

import pytest

from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import (
    Execution, compile_host_cpp, run_executable, unit_ir, write_host_executable,
)
from tests.cpp.test_cpp_heap_allocation import ALLOCATOR


OBSERVED_ELEMENT = (
    'int trace=0;struct Element{int n;~Element(){trace=trace*10+n;}};'
)
ROWS = (
    ('class-array-lifetime',
     'struct M{~M(){}};void f(){M values[2];}',
     OBSERVED_ELEMENT +
     'int cpp_test_entry(){f();{Element a[2]={{1},{2}};}return trace==21?42:1;}',
     ('[2 x ', 'sext i32 2 to i64', 'call void (ptr) @_ZN1MD1Ev(')),
    ('class-array-member',
     'struct M{~M(){}};struct O{M values[2];~O(){}};',
     OBSERVED_ELEMENT +
     'struct Outer{Element values[2];~Outer(){trace=trace*10+3;}};'
     'int cpp_test_entry(){{O o;}{Outer o={{{1},{2}}};}return trace==321?42:1;}',
     ('sext i32 2 to i64', 'call void (ptr) @_ZN1MD1Ev(', 'call void (ptr) @_ZN1OD1Ev(')),
    ('member-array-keeps-element-lifetime',
     'struct M{M(int n=1){}~M(){}};struct O{M members[2];O(){}~O(){}};',
     'int made=0,destroyed=0;struct Element{Element(int n=1){made+=n;}~Element(){++destroyed;}};'
     'struct Owner{Element members[2];Owner(){}~Owner(){}};'
     'int cpp_test_entry(){{O o;}{Owner owner;}return made==2&&destroyed==2?42:1;}',
     ('call void (ptr, i32) @_ZN1MC1Ei(', 'call void (ptr) @_ZN1MD1Ev(',
      'call void (ptr) @_ZN1OC1Ev(', 'call void (ptr) @_ZN1OD1Ev(')),
    ('const-class-conditional',
     'struct A { int x; }; A g() { A a = {3}; return a; } int f(int c) { const A a = {1}; A b = c ? g() : a; return b.x; }',
     'int cpp_test_entry(){return f(1)==3&&f(0)==1?42:1;}',
     ('@_Z1gv()', 'label %ternary_true, label %ternary_false', ' = phi ', 'store i32 1,', 'store i32 3,')),
    ('declared-d1-array',
     'struct S{~S();};int f(){S a[2];return 0;}',
     'int destroyed=0;S::~S(){++destroyed;}'
     'int cpp_test_entry(){return f()==0&&destroyed==2?42:1;}',
     ('sext i32 2 to i64', 'call void (ptr) @_ZN1SD1Ev(')),
    ('aggregate-array-new',
     'struct A{int a;int b[2];};void f(){new A[2]{{1},{2}};}',
     ALLOCATOR +
     'int cpp_test_entry(){double storage[128];arena=reinterpret_cast<unsigned char*>(storage);f();'
     'A*p=new A[2]{{1},{2}};int ok=p[0].a==1&&p[1].a==2&&p[0].b[0]==0&&p[0].b[1]==0&&p[1].b[0]==0&&p[1].b[1]==0;'
     'delete[]p;return ok?42:1;}',
     ('call ptr (i64) @_Znam(', 'store i32 1,', 'store i32 2,', 'store i32 0,')),
    ('scalar-array-new',
     'void f(){new int[2]{1,2};}',
     ALLOCATOR +
     'int cpp_test_entry(){double storage[128];arena=reinterpret_cast<unsigned char*>(storage);f();'
     'int*p=new int[2]{1,2};int ok=p[0]==1&&p[1]==2;delete[]p;return ok?42:1;}',
     ('call ptr (i64) @_Znam(', 'store i32 1,', 'store i32 2,')),
)


@pytest.mark.parametrize('name,original,completion,required', ROWS, ids=[row[0] for row in ROWS])
def test_exact_retired_gap_rows_lower_to_real_operations(name, original, completion, required):
    for target in ('x86_64-unknown-linux-gnu', 'arm64-apple-darwin'):
        # In the declaration-only member cases the complete use instantiates
        # the original C1/D1. Other rows can be inspected without the control.
        source = original + 'void use(){O o;}' if name in (
            'class-array-member', 'member-array-keeps-element-lifetime',
        ) else original
        ir = unit_ir(source, target)
        assert all(token in ir for token in required), (name, target, ir)


@pytest.mark.parametrize('name,original,completion,required', ROWS, ids=[row[0] for row in ROWS])
@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=('linux',), machines=('x86_64', 'amd64'))
def test_retired_gap_rows_execute_as_owned_linux_artifacts(name, original, completion, required, tmp_path, monkeypatch):
    units = ((name + '.cpp', original + completion),)
    with monkeypatch.context() as guard:
        guard.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('external compile/link'))
        artifact = compile_host_cpp(units)
        assert artifact == compile_host_cpp(units)
    binary = tmp_path / 'owned'
    write_host_executable(artifact, binary)
    assert run_executable(binary) == Execution(42, struct.pack('<i', 42), b'')


@pytest.mark.parametrize('name,original,completion,required', ROWS, ids=[row[0] for row in ROWS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_retired_gap_rows_execute_as_owned_darwin_artifacts(name, original, completion, required, tmp_path, monkeypatch):
    assert run_owned_cpp(((name + '.cpp', original + completion),), tmp_path, monkeypatch) == 42


@pytest.mark.parametrize('name,original,completion,required', ROWS, ids=[row[0] for row in ROWS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_retired_gap_rows_reference_semantics(name, original, completion, required, tmp_path):
    assert run_reference_cpp(((name + '.cpp', original + completion),), tmp_path) == 42
