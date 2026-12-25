"""Bounded static generic variable-arity calls with the actual reified array.

Only a sole, unbounded T... formal and homogeneous proper scalar element
types are admitted. Fixed array applicability precedes the return target;
no later target contradiction can silently switch to an expanded call.
This fixture uses ordinary user source, not an Arrays or JUnit substitute.
"""
import os
from pathlib import Path

import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, compile_sources
from pcc.frontends.java.artifact import method_body_symbol, method_symbol
from pcc.frontends.java.source_object_project import parse_object_units
from pcc.frontends.java.source_object_sema import analyze_object_project
from pcc.frontends.java.source_object_types import Invocation
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
from tests.java.test_source_implicit_generic_methods import jdk_input,nodes


SOURCE={"VarargsProbe.java":"""class Pack<E> {
    private final E[] backing;
    Pack(E[] array){backing=array;}
    E get(int i){return backing[i];}
    E set(int i,E item){E old=backing[i];backing[i]=item;return old;}
    int size(){return backing.length;}
    Object array(){return backing;}
}
public class VarargsProbe {
    static int order;
    static int next(int value){order=order*10+value;return value;}
    static <T> Pack<T> pack(T... values){return new Pack<T>(values);}
    static <T> int shape(T... values){return values==null?-1:values.length;}
    static int choose(Object item){return -1;}
    static int choose(Pack<Number> item){return item.get(0).intValue();}
    public static int run(){
        order=0;
        Pack<Integer> expanded=pack(next(1),next(2));
        Pack<Number> wide=pack(59,101);
        Pack<Byte> bytes=pack((byte)1,(byte)2);
        Integer[] exact=new Integer[2]; exact[0]=1; exact[1]=2;
        Pack<Number> fixed=pack(exact);
        Pack<Number> explicitFixed=VarargsProbe.<Number>pack(exact);
        Pack<Integer> explicitExpanded=VarargsProbe.<Integer>pack(59,101);
        Pack<String> singleNull=pack((String)null);
        Pack<String> nullArray=pack(null);
        Pack<Number> empty=pack();
        Pack<Object> allNull=pack(null,null);
        if(order!=12 || expanded.size()!=2 || expanded.get(0)!=1 || expanded.get(1)!=2 ||
           !(expanded.array() instanceof Integer[]) || !(wide.array() instanceof Number[]) ||
           wide.array() instanceof Integer[] || wide.get(1).intValue()!=101 ||
           !(bytes.array() instanceof Byte[]) || bytes.get(1)!=(byte)2 ||
           fixed.array()!=exact || explicitFixed.array()!=exact ||
           !(explicitExpanded.array() instanceof Integer[]) || explicitExpanded.get(0)!=59 ||
           !(singleNull.array() instanceof String[]) || singleNull.size()!=1 || singleNull.get(0)!=null ||
           nullArray.array()!=null || !(empty.array() instanceof Number[]) || empty.size()!=0 ||
           !(allNull.array() instanceof Object[]) || allNull.size()!=2 ||
           allNull.get(0)!=null || allNull.get(1)!=null) return 1;
        if(shape(null)!=-1 || shape((String)null)!=1 || shape()!=0 || shape(exact)!=2 ||
           choose(pack(59,101))!=59) return 2;
        Number seven=Integer.valueOf(7);Number tooWide=Long.valueOf(8L);
        if(fixed.set(0,seven).intValue()!=1 || exact[0]!=7 || explicitFixed.get(0).intValue()!=7) return 3;
        exact[1]=9;
        if(fixed.get(1).intValue()!=9) return 4;
        // An existing Integer[] stays Integer[] even through Pack<Number>.
        // The bad store is a normal Java exception caught by the program.
        try{fixed.set(1,tooWide);return 5;}catch(ArrayStoreException expected){}
        if(exact[1]!=9 || expanded.set(1,11)!=2 || expanded.get(1)!=11) return 6;
        return 42;
    }
}"""}


def compilation():
    return compile_sources(SOURCE,entry_class="VarargsProbe")


def test_actual_fixed_and_expanded_selection_and_typed_array_nodes(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    project=analyze_object_project(parse_object_units(sorted(SOURCE.items())))
    method=next(m for m in project.classes["VarargsProbe"].methods if m.token.text=="run")
    invokes=[n for n in nodes(method.body) if n.kind=="invoke" and isinstance(n.symbol,Invocation)]
    packs=[n for n in invokes if n.symbol.method.owner=="VarargsProbe" and n.symbol.method.token.text=="pack"]
    expected=[
        ("java.lang.Integer",True,2),("java.lang.Number",True,2),("java.lang.Byte",True,2),
        ("java.lang.Number",False,1),("java.lang.Number",False,1),("java.lang.Integer",True,2),
        ("java.lang.String",True,1),("java.lang.String",False,1),("java.lang.Number",True,0),
        ("java.lang.Object",True,2),("java.lang.Number",True,2),
    ]
    assert len(packs)==len(expected)
    for node,(component,expanded,count) in zip(packs,expected):
        call=node.symbol
        variable,=call.method.type_variables
        bound,=call.result.arguments
        assert str(bound)==component and call.method_substitution==((variable,bound),)
        assert tuple(map(str,call.parameters))==(component+"[]",)
        assert call.variable_arity is expanded
        operand,=node.children
        if expanded:
            assert operand.kind=="array_initializer" and operand.dtype==call.parameters[0]
            assert len(operand.children)==count
        else:
            assert operand.kind!="array_initializer"
    shapes=[n for n in invokes if n.symbol.method.token.text=="shape"]
    assert [n.symbol.variable_arity for n in shapes]==[False,True,True,False]
    chosen,=[n.symbol for n in invokes if n.symbol.method.token.text=="choose"]
    assert tuple(map(str,chosen.parameters))==("Pack<java.lang.Number>",)
    key=("VarargsProbe","pack","([Ljava/lang/Object;)LPack;")
    program=compilation()
    assert program.emitted_class_methods.count(key)==1
    assert method_symbol(*key) in program.module.globals and method_body_symbol(*key) in program.module.globals
    assert program.emit_object().startswith(b"\x7fELF")


# Preserve the exact source of the former managed rejection. Its unused
# method must still be checked as source; never replace it with a different
# body and then represent that as acceptance of this original.
FORMER_ORIGINAL={"Probe.java":'class Probe{static <T>T id(T... x){return x[0];}static int run(){return 1;}}'}


def test_exact_former_generic_varargs_original_now_checked(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    project=analyze_object_project(parse_object_units(sorted(FORMER_ORIGINAL.items())))
    method=next(m for m in project.classes["Probe"].methods if m.token.text=="id")
    variable,=method.type_variables
    parameter,=method.parameter_types
    assert method.is_varargs and parameter.component==variable and method.result==variable
    program=compile_sources(FORMER_ORIGINAL,entry_class="Probe")
    assert program.emit_object().startswith(b"\x7fELF")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else "requires independent development JDK")
def test_exact_former_generic_varargs_original_compiles_on_jdk(tmp_path):
    compiled,_=jdk_input(tmp_path,FORMER_ORIGINAL)
    assert compiled[0]==0,compiled
    assert (tmp_path/"classes"/"Probe.class").is_file()


def sample(body,method="static <T> Pack<T> pack(T... values){return new Pack<T>(values);}"):
    return {"Probe.java":"import java.util.List; import java.util.Collections; class Pack<E>{final E[] a; Pack(E[] x){a=x;}} class Probe{"+method+"static int run(){"+body+"return 42;}}"}


INVALID=(
    ('Pack<Byte> wrong=pack(1,2);',"incompatible implicit method type arguments for target"),
    ('Pack<String> wrong=pack(1,2);',"incompatible implicit method type arguments for target"),
    # Fixed applicability with String[] is selected before invariant target.
    # No target-driven retry can reinterpret this as one String[] element.
    ('Pack<String[]> wrong=pack(new String[]{"left","right"});',"incompatible implicit method type arguments for target"),
)


@pytest.mark.parametrize("body,reason",INVALID)
def test_actual_incompatible_generic_varargs_target(body,reason,monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    with pytest.raises(JavaError,match=reason) as caught:
        compile_sources(sample(body),entry_class="Probe")
    assert not isinstance(caught.value,UnsupportedJava)


OUTSIDE=(
    (sample('Pack<Number> mixed=pack(1,2L);'),"heterogeneous generic variable-arity"),
    (sample('Pack<Number> mixed=Probe.<Number>pack(1,2L);'),"heterogeneous generic variable-arity"),
    (sample('Pack<List<String>> nested=pack(Collections.<String>singletonList("x"));'),"proper reifiable class"),
    (sample('Pack<List<String>> nested=Probe.<List<String>>pack(Collections.<String>singletonList("x"));'),"proper reifiable class"),
    (sample('Pack<int[]> nested=pack(new int[]{1});'),"proper reifiable class"),
    (sample('Pack<String[]> nested=pack(new String[][]{new String[]{"x"}});'),"proper reifiable class"),
    (sample('','static <T> Pack<T> pack(T first,T... values){return new Pack<T>(values);}'),"generic variable-arity methods"),
    (sample('','static <T,U> Pack<T> pack(T... values){return new Pack<T>(values);}'),"generic variable-arity methods"),
    (sample('','static <T> T[] pack(T... values){return values;}'),"generic variable-arity result"),
    (sample('Pack<String> value=pack("x");','static <T> Pack<T> pack(T... values){return new Pack<T>(values);} static int pack(int value){return value;}'),"one unique static candidate"),
    (sample('Pack<String> value=Probe.<String>pack("x");','static <T> Pack<T> pack(T... values){return new Pack<T>(values);} static int pack(int value){return value;}'),"generic variable-arity overload"),
)


@pytest.mark.parametrize("source,reason",OUTSIDE)
def test_other_legal_varargs_domains_remain_explicit(source,reason,monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    with pytest.raises(UnsupportedJava,match=reason) as caught:
        compile_sources(source,entry_class="Probe")
    assert caught.value.code=="java.unsupported.generic-declarations"
    if "Probe.<" in source["Probe.java"]:
        assert "without explicit type arguments" not in str(caught.value)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else "requires independent development JDK")
def test_actual_jdk_positive_fixed_and_expanded_varargs(tmp_path):
    compiled,result=jdk_input(tmp_path,SOURCE,'class Observe{public static void main(String[] args){System.out.println(VarargsProbe.run());}}')
    assert compiled[0]==0 and result==(0,b"42\n",b"")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else "requires independent development JDK")
def test_actual_jdk_varargs_invalid_and_unadmitted_reference_controls(tmp_path):
    for ordinal,(body,_) in enumerate(INVALID):
        folder=tmp_path/("invalid-"+str(ordinal));folder.mkdir()
        compiled,_=jdk_input(folder,sample(body))
        assert compiled[0]!=0 and b"error:" in compiled[2]
        assert not (folder/"classes"/"Probe.class").exists()
    for ordinal,(source,_) in enumerate(OUTSIDE):
        folder=tmp_path/("outside-"+str(ordinal));folder.mkdir()
        compiled,_=jdk_input(folder,source)
        assert compiled[0]==0,compiled
        assert (folder/"classes"/"Probe.class").is_file()
