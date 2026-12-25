"""Owned emptyList: actual generic singleton, not a mutable ArrayList substitute.

The independent JDK reference uses identical original public Java source. The
locked OpenJDK 8u512 reference is Collections.java at
b661ee6ff840d6922aa7424a4d8f24760b21cf26, blob
3ab4c5ec0681ccce557bafbabea38e10dc4c1cf0 (lines 4399, 4422--4491).
The selected executable JDK's version and byte identity are recorded separately.
No raw EMPTY_LIST field, serialization, arbitrary Collections API or JUnit
execution is asserted by this fixture.
"""
import os
from pathlib import Path

import pytest

from pcc.frontends.java import UnsupportedJava, compile_sources
from pcc.frontends.java.artifact import method_body_symbol, method_symbol
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner


SOURCE = {"EmptyProbe.java": """import java.util.ArrayList;
import java.util.Collections;
import java.util.Iterator;
import java.util.List;
import java.util.RandomAccess;
import java.io.Serializable;
public class EmptyProbe {
    static int visits;
    static boolean unexpected(String value) { visits++; return true; }
    public static void run(int mode) {
        List<String> text=Collections.<String>emptyList();
        List<Integer> numbers=Collections.<Integer>emptyList();
        List<String> other=new ArrayList<String>();
        Iterator<String> iter=text.iterator();
        Iterator<Integer> numberIter=numbers.iterator();
        if(mode==1) { text.add("x"); return; }
        if(mode==2) { text.add(0,"x"); return; }
        if(mode==3) { text.set(0,"x"); return; }
        if(mode==4) { text.remove(0); return; }
        if(mode==5) { text.get(0); return; }
        if(mode==6) { text.get(-1); return; }
        if(mode==7) { iter.next(); return; }
        if(mode==8) { iter.remove(); return; }
        if(mode==9) { text.addAll(1,other); return; }
        if(mode==10) { other.add("y"); text.addAll(other); return; }
        if(mode==11) { text.removeIf(null); return; }
        if(mode==12) { iter.forEachRemaining(null); return; }
        if((Object)text!=(Object)numbers || text!=Collections.<String>emptyList() ||
           (Object)iter!=(Object)numberIter || iter!=text.iterator()) { System.out.println(1); return; }
        if(!text.isEmpty() || text.size()!=0 || iter.hasNext() || numberIter.hasNext() ||
           !text.equals(numbers) || !text.equals(other) || !other.equals(text) || text.equals(new Object()) ||
           text.hashCode()!=1 || !text.toString().equals("[]") || !(text instanceof RandomAccess) ||
           !(text instanceof Serializable)) { System.out.println(2); return; }
        Object[] first=text.toArray(); Object[] second=text.toArray();
        if(first==second || first.length!=0 || second.length!=0 || text.contains(null) ||
           text.indexOf("x")!=-1 || text.lastIndexOf(null)!=-1 || !text.containsAll(other) ||
           text.addAll(other) || text.addAll(0,other) || text.remove((Object)"x") ||
           text.removeAll(other) || text.retainAll(other)) { System.out.println(3); return; }
        text.clear();
        other.add("y");
        visits=0;
        if(text.containsAll(other) || text.equals(other) || other.equals(text) ||
           text.removeAll(other) || text.retainAll(other) || text.removeIf(x -> unexpected(x))) {
            System.out.println(4); return;
        }
        iter.forEachRemaining(x -> { unexpected(x); });
        if(visits!=0 || !text.isEmpty() || !numbers.isEmpty() || iter.hasNext()) { System.out.println(5); return; }
        System.out.println(42);
    }
}"""}
PREFIX = 'Exception in thread "main" '
EXPECTED = ((0, "42\n", ""), *tuple((1, "", PREFIX + name + detail + "\n") for name, detail in (
    ("java.lang.UnsupportedOperationException", ""),
    ("java.lang.UnsupportedOperationException", ""),
    ("java.lang.UnsupportedOperationException", ""),
    ("java.lang.UnsupportedOperationException", ""),
    ("java.lang.IndexOutOfBoundsException", ": Index: 0"),
    ("java.lang.IndexOutOfBoundsException", ": Index: -1"),
    ("java.util.NoSuchElementException", ""),
    ("java.lang.IllegalStateException", ""),
    ("java.lang.IndexOutOfBoundsException", ": Index: 1, Size: 0"),
    ("java.lang.UnsupportedOperationException", ""),
    ("java.lang.NullPointerException", ""),
    ("java.lang.NullPointerException", ""),
)))


def compilation():
    return compile_sources(SOURCE, entry_class="EmptyProbe", descriptor="(I)V")


def test_empty_list_actual_erased_body_and_owned_nominal_classes(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    program=compilation()
    key=("java/util/Collections", "emptyList", "()Ljava/util/List;")
    assert program.emitted_class_methods.count(key)==1
    # Owned library bodies use one internal symbol, not the public Java
    # foreign-entry thunk reserved for supplied user methods.
    symbol=method_symbol(*key)
    assert program.module.globals[symbol].linkage=="internal"
    assert method_body_symbol(*key) not in program.module.globals
    assert any(owner=="java/util/Collections$EmptyList" and name=="get" for owner,name,_ in program.emitted_class_methods)
    assert any(owner=="java/util/Collections$EmptyIterator" and name=="next" for owner,name,_ in program.emitted_class_methods)
    assert program.emit_object()[:4]==b"\x7fELF"


def test_user_cannot_retype_an_arbitrary_mutable_list(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    user={"Probe.java":"import java.util.List; import java.util.ArrayList; class Probe{static int run(){ List<Object> any=new ArrayList<Object>(); List<String> wrong=(List<String>)(List<?>)any; return 42; }}"}
    with pytest.raises(UnsupportedJava,match="heap-pollution"):
        compile_sources(user,entry_class="Probe")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_RAW_REFERENCE") else "requires independent development JDK")
def test_unchanged_empty_list_original_on_actual_jdk(tmp_path):
    from tests.java.test_source_raw_reference import JVM_LIMITS,record_process,tool_identity
    import json
    java=Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before=tool_identity(java)
    release=java.parent.parent/"release"
    (tmp_path/"jdk-identity.json").write_text(json.dumps({"release":release.read_text(),"identity":before},indent=2))
    unit=tmp_path/"EmptyProbe.java";original=SOURCE[unit.name].encode("utf-8");unit.write_bytes(original)
    observer=tmp_path/"Observe.java"
    observer.write_text('class Observe{ public static void main(String[] argv){try{ EmptyProbe.run(Integer.parseInt(argv[0])); }catch(Throwable error){System.err.println("Exception in thread \\\"main\\\" "+error);System.exit(1);} }}',encoding="utf-8")
    classes=tmp_path/"classes";classes.mkdir()
    command=(str(java),*JVM_LIMITS,"-m","jdk.compiler/com.sun.tools.javac.Main","-proc:none","-encoding","UTF-8",
             "-d",str(classes),"-classpath",str(classes),str(unit),str(observer))
    assert record_process(command,tmp_path,"compile")[0]==0
    for mode,(status,out,error) in enumerate(EXPECTED):
        observed=record_process((str(java),*JVM_LIMITS,"-cp",str(classes),"Observe",str(mode)),tmp_path,f"reference-{mode}")
        assert observed==(status,out.encode(),error.encode()),(mode,observed,release.read_text())
    assert before==tool_identity(java) and unit.read_bytes()==original
