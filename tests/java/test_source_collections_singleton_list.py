"""Actual typed singletonList, including immutable iterator/callback behavior.

The locked original OpenJDK8u512 implementation is Collections.java at
b661ee6ff840d6922aa7424a4d8f24760b21cf26, Git blob
3ab4c5ec0681ccce557bafbabea38e10dc4c1cf0, lines 4672--4695, 4790--4842.
Only the explicit generic method path is admitted here; inference, other
Collections methods, serialization and JUnit remain separate boundaries.
"""
import os
from pathlib import Path

import pytest

from pcc.frontends.java import UnsupportedJava, compile_sources
from pcc.frontends.java.artifact import method_body_symbol, method_symbol
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner


SOURCE={"SingletonProbe.java":"""import java.util.ArrayList;
import java.util.Collections;
import java.util.Iterator;
import java.util.List;
import java.util.RandomAccess;
import java.io.Serializable;
class SingletonPayload {
    private final int number;
    SingletonPayload(int value){number=value;}
    int value(){return number;}
}
class EquivalentQuery {
    public boolean equals(Object other){return other instanceof SingletonPayload;}
}
public class SingletonProbe {
    static int visits;
    public static SingletonPayload make(int value){return new SingletonPayload(value);}
    public static List<SingletonPayload> wrap(SingletonPayload value){return Collections.<SingletonPayload>singletonList(value);}
    public static SingletonPayload read(List<SingletonPayload> values){return values.get(0);}
    public static Iterator<SingletonPayload> iterate(List<SingletonPayload> values){return values.iterator();}
    public static SingletonPayload advance(Iterator<SingletonPayload> items){return items.next();}
    public static boolean available(Iterator<SingletonPayload> items){return items.hasNext();}
    public static int readValue(SingletonPayload value){return value.value();}
    public static void run(int mode){
        List<Integer> a=Collections.<Integer>singletonList(59);
        List<Integer> b=Collections.<Integer>singletonList(59);
        List<Integer> mutable=new ArrayList<Integer>();
        Iterator<Integer> it=a.iterator();
        if(mode==1){a.add(101);return;}
        if(mode==2){a.add(0,101);return;}
        if(mode==3){a.set(0,101);return;}
        if(mode==4){a.remove(0);return;}
        if(mode==5){a.get(-1);return;}
        if(mode==6){a.get(1);return;}
        if(mode==7){it.next();it.next();return;}
        if(mode==8){it.remove();return;}
        if(mode==9){it.next();it.remove();return;}
        if(mode==10){a.removeIf(value -> false);return;}
        if(mode==11){a.removeIf(null);return;}
        if(mode==12){a.removeIf(value -> {System.out.println("unexpected");return true;});return;}
        if(mode==13){a.clear();return;}
        if(mode==14){a.remove((Object)Integer.valueOf(59));return;}
        if(mode==15){mutable.add(101);a.addAll(mutable);return;}
        if(mode==16){it.forEachRemaining(null);return;}
        if(mode==17){mutable.add(59);a.removeAll(mutable);return;}
        if(mode==18){a.retainAll(mutable);return;}
        if(a==b || !a.equals(b) || a.size()!=1 || a.isEmpty() || a.get(0)!=59 || a.hashCode()!=90 ||
           !a.toString().equals("[59]") || !(a instanceof RandomAccess) || !(a instanceof Serializable)) {
            System.out.println(1);return;
        }
        List<Number> wider=Collections.<Number>singletonList(59);
        if(wider.get(0).intValue()!=59 || !wider.equals(a) || it==a.iterator()) {System.out.println(2);return;}
        Object[] first=a.toArray();Object[] second=a.toArray();
        if(first==second || first.length!=1 || first[0]!=a.get(0) || a.addAll(mutable) || a.addAll(1,mutable) ||
           a.removeAll(mutable) || a.remove((Object)Integer.valueOf(101))) {System.out.println(3);return;}
        mutable.add(59);
        if(!a.containsAll(mutable) || !a.equals(mutable) || !mutable.equals(a) || a.retainAll(mutable)) {System.out.println(4);return;}
        List<String> nil=Collections.<String>singletonList(null);
        if(nil.size()!=1 || nil.isEmpty() || nil.get(0)!=null || !nil.contains(null) || nil.contains("x") || nil.hashCode()!=31) {
            System.out.println(5);return;
        }
        SingletonPayload payload=make(42);
        List<SingletonPayload> objects=wrap(payload);
        Object query=new EquivalentQuery();
        if(!objects.contains(query) || payload.equals(query) || read(objects)!=payload) {System.out.println(6);return;}
        Iterator<SingletonPayload> left=iterate(objects); Iterator<SingletonPayload> right=iterate(objects);
        if(left==right || !available(left) || !available(right) || advance(left)!=payload || available(left) || !available(right)) {
            System.out.println(7);return;
        }
        visits=0;
        objects.forEach(value -> {if(value==payload) visits++;});
        right.forEachRemaining(value -> {if(value==payload) visits++;});
        right.forEachRemaining(value -> {System.out.println("unexpected");});
        if(visits!=2 || available(right) || !objects.contains(payload) || objects.get(0)!=payload) {System.out.println(8);return;}
        System.out.println(42);
    }
}"""}
PREFIX='Exception in thread "main" '
UOE=("java.lang.UnsupportedOperationException", "")
ERRORS=(UOE,UOE,UOE,UOE,("java.lang.IndexOutOfBoundsException",": Index: -1, Size: 1"),
        ("java.lang.IndexOutOfBoundsException",": Index: 1, Size: 1"),("java.util.NoSuchElementException",""),
        UOE,UOE,UOE,UOE,UOE,UOE,UOE,UOE,("java.lang.NullPointerException",""),UOE,UOE)
EXPECTED=((0,"42\n",""),*tuple((1,"",PREFIX+name+detail+"\n") for name,detail in ERRORS))

# Separately exercise the source language's ordinary unchecked catch paths.
# The current shared unwinder gate must honestly accept this source before
# any native claim for the throwing-Consumer retry behavior is made.
CALLBACK_RETRY={"SingletonRetry.java":"""import java.util.Collections;
import java.util.Iterator;
public class SingletonRetry {
    static void fail(Integer value){throw new IllegalArgumentException("callback");}
    public static int run(){
        Iterator<Integer> it=Collections.<Integer>singletonList(59).iterator();
        try {it.forEachRemaining(value -> fail(value));}
        catch(IllegalArgumentException error){
            if(!error.getMessage().equals("callback")) return 5;
            if(!it.hasNext()) return 1;
            if(it.next()!=59 || it.hasNext()) return 2;
            return 42;
        }
        return 3;
    }
}"""}


def compilation():
    return compile_sources(SOURCE,entry_class="SingletonProbe",descriptor="(I)V")


def retry_compilation():
    return compile_sources(CALLBACK_RETRY,entry_class="SingletonRetry")


def test_actual_typed_singleton_list_erased_body_and_fresh_iterator(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    program=compilation()
    key=("java/util/Collections","singletonList","(Ljava/lang/Object;)Ljava/util/List;")
    symbol=method_symbol(*key)
    assert program.emitted_class_methods.count(key)==1 and program.module.globals[symbol].linkage=="internal"
    assert method_body_symbol(*key) not in program.module.globals
    for owner,name in (("java/util/Collections$SingletonList","get"),("java/util/Collections$SingletonIterator","next"),
                       ("java/util/Collections$SingletonIterator","forEachRemaining")):
        assert any(x[0]==owner and x[1]==name for x in program.emitted_class_methods)
    assert program.emit_object().startswith(b"\x7fELF")


def test_implicit_original_singleton_list_requires_actual_inference(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    source={"Probe.java":"import java.util.Collections; import java.util.List; class Probe{static int run(){List<Integer> values=Collections.singletonList(59);return values.get(0);}}"}
    with pytest.raises(UnsupportedJava,match="requires method inference") as caught:
        compile_sources(source,entry_class="Probe")
    assert caught.value.code=="java.unsupported.generic-declarations"


def test_same_source_throwing_callback_retry_compiles_with_ordinary_java_catch(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    assert retry_compilation().emit_object().startswith(b"\x7fELF")


def reference(tmp_path,source,owner,observer,expected):
    import json
    from tests.java.test_source_raw_reference import JVM_LIMITS,record_process,tool_identity
    java=Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before=tool_identity(java);release=java.parent.parent/"release"
    (tmp_path/"jdk-identity.json").write_text(json.dumps({"release":release.read_text(),"identity":before},indent=2))
    unit=tmp_path/(owner+".java");original=source[unit.name].encode("utf-8");unit.write_bytes(original)
    other=tmp_path/"Observe.java";other.write_text(observer,encoding="utf-8")
    classes=tmp_path/"classes";classes.mkdir()
    command=(str(java),*JVM_LIMITS,"-m","jdk.compiler/com.sun.tools.javac.Main","-proc:none","-encoding","UTF-8",
             "-d",str(classes),"-classpath",str(classes),str(unit),str(other))
    assert record_process(command,tmp_path,"compile")[0]==0
    for mode,(status,out,error) in enumerate(expected):
        seen=record_process((str(java),*JVM_LIMITS,"-cp",str(classes),"Observe",str(mode)),tmp_path,f"reference-{mode}")
        assert seen==(status,out.encode(),error.encode()),(mode,seen,release.read_text())
    assert before==tool_identity(java) and unit.read_bytes()==original


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else "requires independent development JDK")
def test_actual_jdk_same_singleton_list_original(tmp_path):
    reference(tmp_path,SOURCE,"SingletonProbe",'class Observe{public static void main(String[] argv){try{SingletonProbe.run(Integer.parseInt(argv[0]));}catch(Throwable error){System.err.println("Exception in thread \\\"main\\\" "+error);System.exit(1);}}}',EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else "requires independent development JDK")
def test_actual_jdk21_throwing_consumer_state_is_edition_specific(tmp_path):
    # The locked 8u512 implementation consumes after a successful callback
    # (Collections blob 3ab4c5ec..., lines 4672--4695). Its owned witness
    # therefore returns 42. OpenJDK 21.0.13.1+2 instead consumes first
    # (Collections blob 63949db2cc072b05e8f0d6816e85b68f05078ed1, lines
    # 5027--5049). Iterator.java at that same tag, blob
    # aaf6a0497f458a6f8527a5d8a3974240f28af60a, lines 116--117, explicitly
    # leaves subsequent state unspecified after the Consumer throws.
    # Record the selected JDK21's different state, not same-state parity or
    # a permission to change the source owner's locked JDK8 behavior.
    import re
    java=Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    release=(java.parent.parent/"release").read_text()
    assert re.search(r'^JAVA_VERSION="21(?:[.][^"\n]*)?"$',release,re.MULTILINE), "this control requires the actual JDK21 reference edition"
    reference(tmp_path,CALLBACK_RETRY,"SingletonRetry",'class Observe{public static void main(String[] argv){System.out.println(SingletonRetry.run());}}',((0,"1\n",""),))
