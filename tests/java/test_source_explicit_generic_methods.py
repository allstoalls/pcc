"""Explicit unbounded static generic methods: checked nominal type application.

No inference, runtime type-argument reification, Collections implementation,
JUnit substitute, external compiler fallback or silent generic erasure.
"""
import os
from pathlib import Path

import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, compile_sources
from pcc.frontends.java.artifact import method_symbol, method_body_symbol
from pcc.frontends.java.source_object_project import parse_object_units, method_key
from pcc.frontends.java.source_object_sema import analyze_object_project
from pcc.frontends.java.source_types import TypeVariable
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner

OWNER="fixture/Probe"
SOURCE={"Probe.java":"""package fixture;
class Box<E> {
    private E item;
    Box(E x){item=x;}
    E get(){return item;}
}
public class Probe<T> {
    static <T> T identity(T value){return value;}
    static <T> T second(T value){return value;}
    static <U> Box<U> wrap(U value){return new Box<U>(value);}
    static int ordinary(int n){return n+1;}
    static <V> V choose(V x){return x;}
    static int choose(int n){return n+2;}
    public static int run(){
        String text="same";
        Integer integer=Integer.valueOf(7);
        int[] array=new int[2];
        String result=Probe.<String>identity(text);
        Integer number=Probe.<Integer>identity(integer);
        Box<String> box=Probe.<String>wrap(text);
        int[] sameArray=Probe.<int[]>identity(array);
        if(result!=text || number!=integer || box.get()!=text || sameArray!=array) return 1;
        if(Probe.<String>ordinary(8)!=9 || Probe.<String>choose(8)!=10) return 2;
        if(Probe.<String>second(text)!=text) return 3;
        return 42;
    }
}"""}


def compilation():
    return compile_sources(SOURCE,entry_class="fixture.Probe")


def nodes(node):
    yield node
    for child in node.children:
        yield from nodes(child)


def test_explicit_application_is_checked_before_actual_erased_invocation(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    project=analyze_object_project(parse_object_units(sorted(SOURCE.items())))
    owner=project.classes[OWNER]
    methods={m.token.text:m for m in owner.methods if m.token.text!="choose"}
    classvar=project.variables(owner)[0]
    first=methods["identity"].type_variables[0]
    second=methods["second"].type_variables[0]
    assert isinstance(first,TypeVariable) and first.name==second.name==classvar.name=="T"
    assert len({first,second,classvar})==3
    assert methods["identity"].parameter_types==(first,) and methods["identity"].result==first
    applied=[n.symbol for n in nodes(methods["run"].body) if n.kind=="invoke" and n.symbol.method is methods["identity"]]
    assert len(applied)==3
    assert [str(i.result) for i in applied]==["java.lang.String","java.lang.Integer","int[]"]
    for invocation in applied:
        assert invocation.parameters==(invocation.result,)
        assert invocation.explicit_types==(invocation.result,)
        assert invocation.method_substitution==((first,invocation.result),)
    actual=[n.symbol for n in nodes(methods["run"].body) if n.kind=="invoke" and n.symbol.method.token.text=="wrap"]
    assert len(actual)==1 and str(actual[0].result)=="fixture.Box<java.lang.String>"
    assert str(actual[0].parameters[0])=="java.lang.String"
    key=(OWNER,"identity","(Ljava/lang/Object;)Ljava/lang/Object;")
    assert method_key(methods["identity"])==key
    program=compilation()
    assert program.emitted_class_methods.count(key)==1
    assert method_symbol(*key) in program.module.globals and method_body_symbol(*key) in program.module.globals
    assert all(not (k[0]==OWNER and k[1]=="identity" and k!=key) for k in program.emitted_class_methods)
    assert program.emit_object()[:4]==b"\x7fELF"


def sample(body, method="static <T>T id(T x){return x;}"):
    return {"Probe.java":"class Probe{"+method+"static int run(){"+body+"return 42;}}"}


INVALID_APPLICATIONS=(
    ('Probe.<String,Integer>id("x");',"no applicable method"),
    ('Probe.<?>id("x");',"cannot be wildcards"),
    ('Probe.<int>id(1);',"a type argument must be a reference type"),
    ('Probe.<Integer>id("x");',"no applicable method"),
    ('String x=Probe.<Integer>id(Integer.valueOf(7));',"incompatible"),
)


@pytest.mark.parametrize("fragment,reason",INVALID_APPLICATIONS)
def test_explicit_generic_type_errors_are_not_accepted(fragment,reason,monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    with pytest.raises(JavaError,match=reason) as caught:
        compile_sources(sample(fragment),entry_class="Probe")
    assert not isinstance(caught.value,UnsupportedJava)


def test_explicit_call_to_ordinary_static_method_uses_object_parser_even_without_generic_declaration(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    source={"Probe.java":"class Probe{static int ordinary(int x){return x;} static int run(){return Probe.<String>ordinary(42);}}"}
    program=compile_sources(source,entry_class="Probe")
    assert program.emit_object()[:4]==b"\x7fELF"


def test_method_variable_shadows_class_but_other_class_variables_stay_static_errors(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    with pytest.raises(JavaError,match="static declaration cannot use the class type parameter T") as caught:
        compile_sources({"Probe.java":"class Probe<T>{static <U>T leak(U x){return null;} static int run(){return 1;}}"},
                        entry_class="Probe")
    assert not isinstance(caught.value,UnsupportedJava)


@pytest.mark.parametrize("source,reason",[
    ('class Probe{static <T>T pair(T left,T right){return left;}static int run(){pair("x","y");return 1;}}',"multiple lower-bound constraints"),
    ('class Probe{static <T extends Number>T id(T x){return x;}static int run(){return 1;}}',"bounded type parameters"),
    ('class Probe{<T>T id(T x){return x;}static int run(){return 1;}}',"only ordinary static source methods"),
    ('class Probe<X>{<T>T id(T x){return x;}static int run(){return 1;}}',"generic instance methods"),
    ('class Probe{static <T>T id(T first,T... x){return first;}static int run(){return 1;}}',"generic variable-arity methods"),
    ('class Probe{static <T>T id(T x){return x;}static int run(){Probe p=new Probe();p.<String>id("x");return 1;}}',
     "value qualifier"),
])
def test_more_generic_domains_remain_explicit(source,reason,monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    with pytest.raises(UnsupportedJava,match=reason):
        compile_sources({"Probe.java":source},entry_class="Probe")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else "requires independent development JDK")
def test_same_generic_method_sources_on_actual_jdk(tmp_path,monkeypatch):
    from tests.java.test_source_raw_reference import JVM_LIMITS,record_process,tool_identity
    with monkeypatch.context() as denied:
        forbid_bytecode_or_external_owner(denied)
        program=compilation()
        assert program.emit_object()[:4]==b"\x7fELF"
    java=Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before=tool_identity(java)
    unit=tmp_path/"Probe.java";unit.write_bytes(SOURCE["Probe.java"].encode("utf-8"))
    observer=tmp_path/"Observe.java"
    observer.write_text("package fixture; class Observe{public static void main(String[] args){System.out.println(Probe.run());}}",encoding="utf-8")
    classes=tmp_path/"classes";classes.mkdir()
    command=(str(java),*JVM_LIMITS,"-m","jdk.compiler/com.sun.tools.javac.Main","-proc:none","-encoding","UTF-8",
             "-d",str(classes),"-classpath",str(classes),str(unit),str(observer))
    assert record_process(command,tmp_path,"compile")[0]==0
    assert record_process((str(java),*JVM_LIMITS,"-cp",str(classes),"fixture.Observe"),
                          tmp_path,"reference")== (0,b"42\n",b"")
    assert before==tool_identity(java) and unit.read_bytes()==SOURCE["Probe.java"].encode("utf-8")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else "requires independent development JDK")
def test_same_invalid_generic_sources_rejected_by_actual_jdk(tmp_path):
    from tests.java.test_source_raw_reference import JVM_LIMITS,record_process,tool_identity
    java=Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before=tool_identity(java)
    for ordinal,(fragment,_) in enumerate(INVALID_APPLICATIONS):
        case=tmp_path/str(ordinal);case.mkdir()
        unit=case/"Probe.java";source=sample(fragment)["Probe.java"].encode("utf-8");unit.write_bytes(source)
        classes=case/"classes";classes.mkdir()
        command=(str(java),*JVM_LIMITS,"-m","jdk.compiler/com.sun.tools.javac.Main","-proc:none","-encoding","UTF-8",
                 "-d",str(classes),"-classpath",str(classes),str(unit))
        status,_,diagnostic=record_process(command,case,"compile")
        assert status!=0 and b"error:" in diagnostic
        assert unit.read_bytes()==source and not (classes/"Probe.class").exists()
    assert before==tool_identity(java)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else "requires independent development JDK")
def test_exact_former_static_boundary_original_has_an_actual_reference(tmp_path):
    # Keep the original runtime-free static rejection test intact; prove the
    # newly admitted managed path of precisely that original with a real JDK.
    import json
    from tests.java.static_domain import PROGRAMS,origin
    from tests.java.test_source_raw_reference import JVM_LIMITS,record_process,tool_identity
    source="class Diagnostic{static <T> int run(){return 42;}}"
    [row]=[r for r in json.loads(PROGRAMS.read_text()) if r["origin"]==origin([source])]
    java=Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before=tool_identity(java)
    unit=tmp_path/"Diagnostic.java";unit.write_text(source,encoding="utf-8")
    observer=tmp_path/"Observe.java";observer.write_text("class Observe{public static void main(String[] a){System.out.println(Diagnostic.<Object>run());}}",encoding="utf-8")
    classes=tmp_path/"classes";classes.mkdir()
    command=(str(java),*JVM_LIMITS,"-m","jdk.compiler/com.sun.tools.javac.Main","-proc:none","-encoding","UTF-8",
             "-d",str(classes),"-classpath",str(classes),str(unit),str(observer))
    assert record_process(command,tmp_path,"compile")[0]==0
    assert record_process((str(java),*JVM_LIMITS,"-cp",str(classes),"Observe"),tmp_path,"reference")==(
        0,row["output"].encode(),row["errors"].encode())
    assert before==tool_identity(java) and unit.read_text()==source
