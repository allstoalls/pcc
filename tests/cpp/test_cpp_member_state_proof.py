"""Bounded exact receiver-state proof; original exception gates unchanged.

Fixed-target source obligations and a separate Linux x86_64 owned/reference
execution witness. This is not a whole TinyXML2 or general EH qualification.
"""
import pytest
from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.owned_execution import (Execution, assert_exact, compile_host_cpp,
    compile_reference_cpp, run_executable, write_host_executable)
import os, shutil, struct
from tests.cpp.test_cpp_owned_execution import _require_linux_x86_64

TARGET = 'x86_64-unknown-linux-gnu'

PREFIX = r'''
int trace=0;
void grow(int count);
template<class T, int N> struct Buffer {
    T pool[N]; T* mem; int allocated; int size;
    Buffer():mem(pool),allocated(N),size(0){}
    ~Buffer(){}
    void ensure(int cap){
        if(cap>allocated){grow(cap);}
    }
    void push(T v){ensure(size+1);mem[size]=v;++size;}
};
'''

POSITIVE = PREFIX + r'''
void grow(int count){trace+=count*100;}
struct Owner {
    Buffer<int,20> buffer;
    int other[2];
    Owner():buffer(){for(int i=0;i<2;++i)other[i]=i;buffer.push(42);}
    ~Owner(){}
};
int cpp_test_entry(){ {Owner o;if(o.buffer.pool[0]!=42)return 1;}
  return trace==0?42:2; }
'''

NEGATIVE = {
    'unknown-size': 'Owner(int n):buffer(){buffer.size=n;buffer.push(42);}',
    'mutation-proves-growth': 'Owner():buffer(){buffer.size=20;buffer.push(42);}',
    'escape': 'Owner():buffer(){effect(&buffer.size);buffer.push(42);}',
    'unknown-direct-call': 'Owner():buffer(){effect(&buffer.size);}',
    'wrong-member-path': 'Owner():buffer(){*other_pointer=20;buffer.push(42);}',
    'call-in-subscript-capture': 'Owner():buffer(){buffer.pool[effect_index()]=42;buffer.push(42);}',
    'mutation-in-subscript-capture': 'Owner():buffer(){buffer.pool[++buffer.size]=42;buffer.push(42);}',
    'signed-overflow-not-proved': 'Owner():buffer(){buffer.size=2147483647;buffer.push(42);}',
}

@pytest.mark.parametrize('name,body', NEGATIVE.items())
def test_unknown_or_escaping_state_remains_fail_closed(name,body):
    source=PREFIX+'void effect(int*);int effect_index(); int* other_pointer; struct Owner{Buffer<int,20> buffer;'+body+'~Owner(){}};'
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple=TARGET).parse(source)
    assert error.value.code=='cpp.unsupported.destructor-subobjects'


def typed_assertion_source():
    return (POSITIVE.replace('int allocated; int size;', 'unsigned long allocated; unsigned long size;')
            .replace('void ensure(int cap){', 'void ensure(unsigned long cap){do{}while(false);')
            .replace('void push(T v){', 'void push(T v){do{}while(false);'))


def test_direct_construction_state_positive_parses():
    CppParser(target_triple=TARGET).parse(POSITIVE)


def test_empty_false_do_preserves_exact_unsigned_parameter():
    CppParser(target_triple=TARGET).parse(typed_assertion_source())


@pytest.mark.parametrize('change', ('mutation', 'conversion', 'unsigned-overflow'))
def test_unsigned_condition_does_not_guess_state(change):
    source=typed_assertion_source()
    if change == 'mutation':
        source=source.replace('do{}while(false);\n        if(cap>allocated)',
                              'do{cap=21;}while(false);\n        if(cap>allocated)')
    elif change == 'conversion':
        source=source.replace('buffer.push(42);', 'buffer.size=-1;buffer.push(42);')
    else:
        source=source.replace('buffer.push(42);', 'buffer.size=18446744073709551615UL;buffer.push(42);')
    assert source!=typed_assertion_source()
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple=TARGET).parse(source)
    assert error.value.code=='cpp.unsupported.destructor-subobjects'


def test_generated_polymorphic_base_constructor_is_an_exact_subobject():
    source=POSITIVE.replace('struct Owner {',
                            'struct Base{virtual ~Base(){}};struct Owner:public Base {')
    CppParser(target_triple=TARGET).parse(source)


def test_actual_new_branch_requires_same_state_proof():
    # A full language-level allocation branch, not a synthetic no-op header.
    source=POSITIVE.replace('grow(cap);','T* next=new T[cap];delete[] next;')
    CppParser(target_triple=TARGET).parse(source)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_exact_member_state_path_preserves_native_behavior(tmp_path):
    _require_linux_x86_64()
    # The separate reference and owned compiler receive the same original
    # source. grow has actual observable behavior if the branch is taken.
    units=(('member-state.cpp',POSITIVE),)
    artifact=compile_host_cpp(units)
    owned=tmp_path/'owned';write_host_executable(artifact,owned)
    compiler=shutil.which(os.environ.get('PCC_CPP_ORACLE','g++'))
    assert compiler
    reference=compile_reference_cpp(units,tmp_path/'reference',compiler=compiler)
    expected=Execution(42,struct.pack('<i',42),b'')
    observed=run_executable(reference)
    assert_exact(observed,expected)
    assert_exact(run_executable(owned),observed)
