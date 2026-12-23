"""N4659 [expr.cast], [conv.ptr], [conv.qual]: narrow standard conversion.

Execute exactly these originals on both
owned PCC x86 and G++ C++17, including the side-effecting pointer producer.
"""
import pytest
from pcc.frontends.cpp import CppParser
from tests.cpp.sizeof_execution import execute_row_pair

CASES = (
    ('scalar', 'int cpp_test_entry(){int x=42;void*p=(void*)&x;void*q=&x;if(p!=q)return 1;return x;}'),
    ('add-const', 'int cpp_test_entry(){int x=42;const void*p=(const void*)&x;const void*q=&x;if(p!=q)return 1;return x;}'),
    ('retain-const', 'int cpp_test_entry(){const int x=42;const void*p=(const void*)&x;const void*q=&x;if(p!=q)return 1;return x;}'),
    ('top-level-const', 'int cpp_test_entry(){int x=42;int*const p=&x;void*q=(void*)p;void*r=&x;if(q!=r)return 1;return x;}'),
    ('class', 'struct S{int x;};int cpp_test_entry(){S s{42};void*p=(void*)&s;void*q=&s;if(p!=q)return 1;return s.x;}'),
    ('incomplete', 'struct S;void*f(S*p){return (void*)p;}int cpp_test_entry(){if(f(nullptr)==nullptr)return 42;return 1;}'),
    ('pointer-object', 'int cpp_test_entry(){const int x=42;const int*p=&x;void*q=(void*)&p;void*r=&p;if(q!=r)return 1;return *p;}'),
    ('once', 'int*get(int*p,int*n){*n=*n+1;return p;}int cpp_test_entry(){int x=42;int n=0;void*p=(void*)get(&x,&n);void*q=&x;if(p!=q)return 1;if(n!=1)return 2;return x;}'),
)

@pytest.mark.parametrize('name,source', CASES, ids=[row[0] for row in CASES])
def test_cstyle_object_void_parses(name, source):
    CppParser(target_triple='x86_64-unknown-linux-gnu').parse(source, name+'.cpp')

@pytest.mark.integration
@pytest.mark.parametrize('name,source', CASES, ids=[row[0] for row in CASES])
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_cstyle_object_void_executes_originals(name, source, tmp_path, monkeypatch):
    execute_row_pair(tmp_path, monkeypatch, ((name+'.cpp',source),))
