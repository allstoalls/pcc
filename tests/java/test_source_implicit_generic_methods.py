"""Bounded contextual method inference with checked nominal substitutions.

The supported domain is one unique unbounded static candidate, at most one
direct lower constraint, and a proper reference target. Actual source
arguments are typed once. Multiple bounds, generic overload selection,
varargs, wildcard/capture and conditional poly inference remain explicit
unsupported domains. Library declarations and bodies remain owned.
"""
from collections import Counter
import os
from pathlib import Path

import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, compile_sources
from pcc.frontends.java.artifact import method_symbol
from pcc.frontends.java.source_object_project import parse_object_units
from pcc.frontends.java.source_object_sema import analyze_object_project
from pcc.frontends.java.source_object_types import Invocation
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner


SOURCE={"InferenceProbe.java":"""import java.util.Collections;
import java.util.List;
import java.util.Objects;
public class InferenceProbe {
    static int calls;
    static <T> T id(T value){ return value; }
    static <T> T nil(String name){ calls++; return null; }
    static int pick(Object value){ return -1; }
    static int pick(List<Number> value){ return value.get(0).intValue(); }
    static int outerObject(Object value){ return value.equals(Collections.<Integer>singletonList(101))?101:0; }
    static int originalImplicit(){List<Integer> values=Collections.singletonList(59);return values.get(0);}
    public static int run(){
        calls=0;
        List<Integer> direct=Collections.singletonList(59);
        List<Number> wide=Collections.singletonList(59);
        List<Byte> small=Collections.singletonList((byte)1);
        List<String> nils=Collections.singletonList(null);
        List<Number> empty=Collections.emptyList();
        Object any=Collections.singletonList(101);
        List<Number> explicit=Collections.<Number>singletonList(59);
        String name="same";String preserved=id(name);
        Number boxed=id(59);
        String missing=id(null);
        String otherMissing=nil("assigned");
        nil("discarded");
        id("discarded");
        if(direct.get(0)!=59 || wide.get(0).intValue()!=59 || small.get(0)!=(byte)1 ||
           nils.get(0)!=null || !empty.isEmpty() || !any.equals(Collections.<Integer>singletonList(101)) ||
           explicit.get(0).intValue()!=59 || preserved!=name || boxed.intValue()!=59 ||
           missing!=null || otherMissing!=null || calls!=2 || originalImplicit()!=59) return 1;
        if(pick(Collections.singletonList(59))!=59 || outerObject(Collections.singletonList(101))!=101 ||
           !Objects.equals(Collections.singletonList(59),Collections.<Integer>singletonList(59)) ||
           !Objects.equals(Collections.singletonList(101),Collections.<Integer>singletonList(101)) ||
           Collections.singletonList(59).get(0)!=59) return 2;
        return 42;
    }
}"""}


def compilation():
    return compile_sources(SOURCE,entry_class="InferenceProbe")


def nodes(node):
    yield node
    for child in node.children:
        yield from nodes(child)


def test_implicit_result_constraints_select_nominal_arguments_without_retyping(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    project=analyze_object_project(parse_object_units(sorted(SOURCE.items())))
    method=next(m for m in project.classes["InferenceProbe"].methods if m.token.text=="run")
    calls=[n.symbol for n in nodes(method.body) if n.kind=="invoke" and isinstance(n.symbol,Invocation)]
    singleton=[i for i in calls if i.method.owner=="java/util/Collections" and i.method.token.text=="singletonList" and not i.explicit_types]
    assert Counter(str(i.result) for i in singleton)=={
        "java.util.List<java.lang.Integer>":6,"java.util.List<java.lang.Number>":2,
        "java.util.List<java.lang.Byte>":1,"java.util.List<java.lang.String>":1}
    for call in singleton:
        variable,=call.method.type_variables
        assert call.method_substitution==((variable,call.result.arguments[0]),)
        assert call.parameters==(call.result.arguments[0],)
    empty,=[i for i in calls if i.method.owner=="java/util/Collections" and i.method.token.text=="emptyList"]
    assert str(empty.result)=="java.util.List<java.lang.Number>" and not empty.parameters
    pick,=[i for i in calls if i.method.token.text=="pick"]
    assert tuple(map(str,pick.parameters))==("java.util.List<java.lang.Number>",)
    identity=[i for i in calls if i.method.token.text=="id"]
    assert Counter(str(i.result) for i in identity)=={"java.lang.String":3,"java.lang.Integer":1}
    nil=[i for i in calls if i.method.token.text=="nil"]
    assert [str(i.result) for i in nil]==["java.lang.String","java.lang.Object"]
    emitted=compilation()
    key=("java/util/Collections","singletonList","(Ljava/lang/Object;)Ljava/util/List;")
    assert emitted.emitted_class_methods.count(key)==1
    assert emitted.module.globals[method_symbol(*key)].linkage=="internal"
    assert emitted.emit_object().startswith(b"\x7fELF")


def sample(body,methods="static <T>T id(T x){return x;}"):
    return {"Probe.java":"import java.util.Collections; import java.util.List; import java.util.Collection; class Probe{"+methods+"static int run(){"+body+"return 42;}}"}


INVALID=(
    'List<Byte> narrowed=Collections.singletonList(1);',
    'List<String> wrong=Collections.singletonList(59);',
    'List<Integer> wrong=Collections.singletonList("x");',
    'Integer wrong=id("x");',
    'String wrong=id(59);',
)


@pytest.mark.parametrize("body",INVALID)
def test_incompatible_target_is_java_type_error(body,monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    with pytest.raises(JavaError,match="incompatible implicit method type arguments for target") as caught:
        compile_sources(sample(body),entry_class="Probe")
    assert not isinstance(caught.value,UnsupportedJava)


OUTSIDE=(
    (sample('int value=id(59);'),"primitive target"),
    (sample('List<? extends Number> x=Collections.singletonList(59);'),"target must be a proper"),
    (sample('Collection<Number> x=Collections.singletonList(59);'),"parameterized supertype target"),
    (sample('pair("left","right");','static <T>T pair(T a,T b){return a;}'),"multiple lower-bound constraints"),
    (sample('id(59);','static <T>T id(T x){return x;}static int id(int x){return x;}'),"unique static candidate"),
    (sample('item(Collections.<Integer>singletonList(59));','static <T>T item(List<T> values){return values.get(0);}'),"nested generic formal"),
    (sample('boolean flag=true;List<Integer> q=flag?Collections.singletonList(59):Collections.singletonList(101);'),"conditional poly-expression"),
    (sample('relay("x");','static <T>T id(T x){return x;}static <U>U relay(U x){return id(x);}'),"poly argument, type variable"),
    (sample('var value=Collections.singletonList(59);'),"reference local inference"),
)


@pytest.mark.parametrize("source,reason",OUTSIDE)
def test_other_valid_inference_domains_remain_explicit(source,reason,monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    with pytest.raises(UnsupportedJava,match=reason):
        compile_sources(source,entry_class="Probe")


def jdk_input(folder,source,observer=None):
    import json
    from tests.java.test_source_raw_reference import JVM_LIMITS,record_process,tool_identity
    java=Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before=tool_identity(java)
    release=(java.parent.parent/"release").read_text()
    (folder/"jdk-identity.json").write_text(json.dumps({"identity":before,"release":release},indent=2))
    paths=[]
    for name,text in source.items():
        p=folder/name;p.write_bytes(text.encode("utf-8"));paths.append(p)
    if observer is not None:
        other=folder/"Observe.java";other.write_text(observer,encoding="utf-8");paths.append(other)
    classes=folder/"classes";classes.mkdir()
    command=(str(java),*JVM_LIMITS,"-m","jdk.compiler/com.sun.tools.javac.Main","-proc:none","-encoding","UTF-8",
             "-d",str(classes),"-classpath",str(classes),*(str(p) for p in paths))
    compiled=record_process(command,folder,"compile")
    result=None
    if observer is not None and compiled[0]==0:
        result=record_process((str(java),*JVM_LIMITS,"-cp",str(classes),"Observe"),folder,"reference")
    assert before==tool_identity(java)
    assert (java.parent.parent/"release").read_text()==release
    assert all((folder/name).read_bytes()==text.encode("utf-8") for name,text in source.items())
    return compiled,result


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else "requires independent development JDK")
def test_actual_jdk_positive_target_constraints(tmp_path):
    compiled,result=jdk_input(tmp_path,SOURCE,'class Observe{public static void main(String[] args){System.out.println(InferenceProbe.run());}}')
    assert compiled[0]==0 and result==(0,b"42\n",b"")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else "requires independent development JDK")
def test_actual_jdk_incompatible_and_unadmitted_source_controls(tmp_path):
    for ordinal,body in enumerate(INVALID):
        folder=tmp_path/("invalid-"+str(ordinal));folder.mkdir()
        compiled,_=jdk_input(folder,sample(body))
        assert compiled[0]!=0 and b"error:" in compiled[2]
        assert not (folder/"classes"/"Probe.class").exists()
    for ordinal,(source,_) in enumerate(OUTSIDE):
        folder=tmp_path/("outside-"+str(ordinal));folder.mkdir()
        compiled,_=jdk_input(folder,source)
        assert compiled[0]==0,compiled
        assert (folder/"classes"/"Probe.class").is_file()
