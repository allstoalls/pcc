"""Ordinary unchecked Java catch and owning operands: unchanged JVM originals.

No unsafe foreign exception path is executed. The observer validates zero
per-call handle/object growth, and the separate managed test uses the actual
shared runtime. A development JDK is an independent oracle only.
"""
import os
from pathlib import Path
import re

import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, compile_sources
from pcc.frontends.java.artifact import method_body_symbol, method_symbol
from tests.java.object_execution import HOST, compile_and_link, run_call
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner

TARGET = 'x86_64-unknown-linux-gnu'
UNAVAILABLE = None if HOST == TARGET else 'managed catch qualification requires Linux x86-64'
SOURCE = {'CatchProbe.java': '''public class CatchProbe {
    static class Box { Box(Object a, Object b) {} void use(Object a) {} }
    static class Result { Object item; Result(Object x){item=x;} }
    static class Parent { Object value(){return new Object();} }
    static class Child extends Parent { Object value(){return CatchProbe.fail();} }
    static void leaf(RuntimeException e){throw e;}
    static void middle(RuntimeException e){leaf(e);}
    static Object fail(){throw new IllegalArgumentException("operand");}
    static void accept(Object a, Object b) {}
    static int divide(int n){return 8/n;}
    public static void run(int which){
        if(which==0){
            IllegalArgumentException original=new IllegalArgumentException("identity");
            try{throw original;}
            catch(IllegalArgumentException e){System.out.println(e==original);System.out.println(e.getMessage());}
            return;
        }
        if(which==1){
            try{accept(new Object(),fail());}
            catch(IllegalArgumentException e){System.out.println(e.getMessage());}
            return;
        }
        if(which==2){
            try{new Box(new Object(),fail());}
            catch(IllegalArgumentException e){System.out.println("constructor");}
            return;
        }
        if(which==3){
            try{Object[] a=new Object[]{new Object(),fail()};System.out.println(a.length);}
            catch(IllegalArgumentException e){System.out.println("array");}
            return;
        }
        if(which==4){
            try{new Box(null,null).use(fail());}
            catch(IllegalArgumentException e){System.out.println("receiver");}
            return;
        }
        if(which==5){
            Result r=new Result(new Object());
            Object keep=r.item;
            RuntimeException original=new IllegalArgumentException("cross-frame");
            try{middle(original);}
            catch(IllegalArgumentException e){System.out.println(e==original);System.out.println(keep==r.item);}
            catch(RuntimeException e){System.out.println("wrong");}
            return;
        }
        if(which==6){
            IllegalArgumentException original=new IllegalArgumentException("rethrow");
            try{
                try{middle(original);}
                catch(IllegalStateException e){System.out.println("wrong");}
            }catch(IllegalArgumentException e){
                try{throw e;}catch(IllegalArgumentException again){System.out.println(again==original);}
            }
            return;
        }
        if(which==7){
            try{
                try{middle(new IllegalArgumentException());}
                catch(IllegalArgumentException e){throw new IllegalStateException("handler");}
                catch(IllegalStateException e){System.out.println("wrong");}
            }catch(IllegalStateException e){System.out.println(e.getMessage());}
            return;
        }
        if(which==8){
            try{System.out.println(divide(0));}catch(ArithmeticException e){System.out.println("division");}
            try{Object[] a=null;int ignored=a.length;}catch(NullPointerException e){System.out.println("null");}
            try{int[] a=new int[1];System.out.println(a[2]);}catch(ArrayIndexOutOfBoundsException e){System.out.println("bounds");}
            try{Object[] a=new String[1];a[0]=new Object();}catch(ArrayStoreException e){System.out.println("store");}
            try{Object a=new Object();String b=(String)a;System.out.println(b);}catch(ClassCastException e){System.out.println("cast");}
            return;
        }
        if(which==9){
            for(int i=0;i<4;i++){
                try{accept(i%2==0?new Object():new Box(null,null),fail());}
                catch(IllegalArgumentException e){System.out.println(i);}
            }
            return;
        }
        if(which==10){
            Parent p=new Child();
            try{accept(new Object(),p.value());}catch(IllegalArgumentException e){System.out.println("virtual");}
            return;
        }
        if(which==11){
            Object x=new Object();
            try{throw null;}catch(NullPointerException e){System.out.println(x!=null);}
            return;
        }
        try{middle(new IllegalStateException("escape"));}
        catch(IllegalArgumentException e){System.out.println("wrong");}
    }
}'''}
NORMAL = ('true\nidentity\n', 'operand\n', 'constructor\n', 'array\n', 'receiver\n',
          'true\ntrue\n', 'true\n', 'handler\n', 'division\nnull\nbounds\nstore\ncast\n',
          '0\n1\n2\n3\n', 'virtual\n', 'true\n')
TERMINAL = 'Exception in thread "main" java.lang.IllegalStateException: escape\n'


def compilation():
    return compile_sources(SOURCE, entry_class='CatchProbe', descriptor='(I)V')


def test_actual_catch_ir_has_local_landings_and_unmarked_public_boundary(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    program = compilation()
    private = method_body_symbol('CatchProbe', 'run', '(I)V')
    public = method_symbol('CatchProbe', 'run', '(I)V')
    raw = program.module.globals[private].render()
    wrapper = program.module.globals[public].render()
    assert '@llvm.pcc.unwind.site(i32 -1)' in wrapper and private in wrapper
    assert '@llvm.pcc.unwind.landing(' not in wrapper and 'tail call' not in wrapper
    sites = re.findall(r'@llvm.pcc.unwind.site\(i32 ([1-9][0-9]*)\)', raw)
    landings = re.findall(r'@llvm.pcc.unwind.landing\(i32 ([1-9][0-9]*)\)', raw)
    assert len(sites)>15 and sites==landings and len(set(sites))==len(sites)
    assert '@__pcc_java_subtype(' in raw and 'exception_pending_cleanup' in raw and 'exception_escape' in raw
    assert '@pcc_rt_managed_drop(' in raw and '@__pcc_unwind(' in raw
    for symbol in ('leaf','middle'):
        ir = program.module.globals[method_body_symbol('CatchProbe',symbol,'(Ljava/lang/RuntimeException;)V')].render()
        assert 'exception_escape' in ir and '@__pcc_unwind(' in ir


@pytest.mark.parametrize('fragment,message', [
    ('try{}catch(RuntimeException e){}catch(IllegalArgumentException e){}', 'already caught'),
    ('try{}catch(Object e){}', 'assignable to Throwable'),
    ('try{}catch(RuntimeException e){e=null;}catch(RuntimeException e){}', 'already caught'),
    ('int x;try{x=7;}catch(RuntimeException e){}System.out.println(x);', 'not definitely assigned'),
    ('try{}catch(final RuntimeException e){e=null;}', 'final local'),
])
def test_invalid_ordinary_catch_contracts(fragment, message, monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    with pytest.raises(JavaError,match=message) as error:
        compile_sources({'Probe.java':'class Probe{static int run(){'+fragment+'return 1;}}'},entry_class='Probe')
    assert not isinstance(error.value, UnsupportedJava)


@pytest.mark.parametrize('fragment,message', [
    ('try{}catch(Exception e){}', 'checked catch'),
    ('try{}catch(IllegalArgumentException | IllegalStateException e){}', 'multi-catch'),
    ('try{}finally{}', 'finally'),
    ('final int x;try{}catch(RuntimeException e){}x=1;', 'definite unassignment'),
])
def test_more_exception_domains_stay_explicitly_unsupported(fragment,message,monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    with pytest.raises(UnsupportedJava,match=message):
        compile_sources({'Probe.java':'class Probe{static Object marker=new Object();static int run(){'+fragment+'return 1;}}'},entry_class='Probe')


def test_catch_reachable_throwing_initializer_is_not_admitted(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    source={'Probe.java':'''class Probe {
      static class A {static Object a=fail(); static void use(){} }
      static Object fail(){throw new IllegalArgumentException();}
      static int run(){try{A.use();}catch(RuntimeException e){}return 1;}
    }'''}
    with pytest.raises(UnsupportedJava,match='class initializer'):
        compile_sources(source,entry_class='Probe')


def test_unproved_initializer_reachable_through_virtual_roster_stays_unsupported(monkeypatch):
    """Known-null virtual receiver, but no whole-program null/override proof.

    The actual selector roster may include Integer.hashCode and its cache
    initialization. Keep this valid source as a fail-closed phase boundary,
    instead of disabling the guard to get a green native fixture.
    """
    forbid_bytecode_or_external_owner(monkeypatch)
    old='Object[] a=null;int ignored=a.length;'
    text=SOURCE['CatchProbe.java'];assert text.count(old)==1
    originals={'CatchProbe.java':text.replace(old,'Object o=null;o.hashCode();')}
    with pytest.raises(UnsupportedJava,match='class initializer'):
        compile_sources(originals,entry_class='CatchProbe',descriptor='(I)V')


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_actual_java_catch_observer_no_handle_or_object_growth(tmp_path):
    exe=compile_and_link(SOURCE,'CatchProbe',tmp_path)
    for i,text in enumerate(NORMAL):
        outcome=run_call(exe,i,rounds=3)
        assert (outcome.status,outcome.output,outcome.errors,outcome.growth)==(0,text*3,'',(0,0))
    outcome=run_call(exe,len(NORMAL))
    assert (outcome.status,outcome.output,outcome.errors)==(1,'',TERMINAL)


def annotated_catch_compilation():
    # Only constructor metadata changes; source-level ownership, catch
    # semantics and executable symbols must not change.
    text = SOURCE['CatchProbe.java']
    original = 'Box(Object a, Object b)'
    assert text.count(original) == 1
    return compile_sources(
        {'CatchProbe.java': 'import meta.Flag;\n' + text.replace(original, '@Flag ' + original)},
        entry_class='CatchProbe', descriptor='(I)V',
        annotation_sources={'Flag.java': 'package meta; public @interface Flag {}'},
        standard_annotation_sources={},
    )


def test_constructor_annotation_has_no_executable_catch_owner_effect(monkeypatch):
    from tests.java.test_source_annotation_metadata import decode_artifact
    forbid_bytecode_or_external_owner(monkeypatch)
    plain = compilation()
    annotated = annotated_catch_compilation()
    [row] = decode_artifact(annotated)['members']
    assert (row['owner'], row['target'], row['name'], row['descriptor']) == (
        'CatchProbe$Box', 'CONSTRUCTOR', '<init>', '(Ljava/lang/Object;Ljava/lang/Object;)V',
    )
    assert row['symbol'] in annotated.module.globals and row['body_symbol'] in annotated.module.globals
    # Annotation bytes themselves are deliberately different. Every other
    # module declaration, including cleanup and unwind bodies, is identical.
    assert {k: v.render() for k, v in plain.module.globals.items()} == {
        k: v.render() for k, v in annotated.module.globals.items() if k != annotated.annotation_symbol
    }


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_annotated_constructor_preserves_actual_catch_observer(tmp_path, monkeypatch):
    from tests.java.object_execution import link_program, forbidden
    import subprocess
    with monkeypatch.context() as owned:
        owned.setattr(subprocess, 'Popen', forbidden)
        image = link_program(annotated_catch_compilation())
    exe = tmp_path / 'annotated-catch'
    exe.write_bytes(image)
    exe.chmod(0o755)
    for i, text in enumerate(NORMAL):
        outcome = run_call(exe, i, rounds=3)
        assert (outcome.status, outcome.output, outcome.errors, outcome.growth) == (0, text*3, '', (0, 0))
    outcome = run_call(exe, len(NORMAL))
    assert (outcome.status, outcome.output, outcome.errors) == (1, '', TERMINAL)


@pytest.mark.integration
@pytest.mark.xdist_group(name='java-raw-reference')
@pytest.mark.pcc_gate(unavailable=None if os.environ.get('PCC_JAVA_RAW_REFERENCE') else 'select an existing development JDK with PCC_JAVA_RAW_REFERENCE')
def test_unchanged_catch_program_in_reference_jdk(tmp_path):
    from tests.java.test_source_raw_reference import JVM_LIMITS, record_process, tool_identity
    java=Path(os.environ['PCC_JAVA_RAW_REFERENCE']).resolve(strict=True)
    before=tool_identity(java)
    level=os.environ.get('PCC_JAVA_RAW_REFERENCE_SOURCE','21');assert level in ('17','21')
    for name,text in SOURCE.items(): (tmp_path/name).write_bytes(text.encode())
    observer='''class CatchObserve {public static void main(String[] args){if(args.length==0){for(int n=0;n<12;n++)CatchProbe.run(n);}else CatchProbe.run(12);}}'''
    (tmp_path/'CatchObserve.java').write_bytes(observer.encode())
    command=(str(java),*JVM_LIMITS,'-m','jdk.compiler/com.sun.tools.javac.Main','-proc:none','-encoding','UTF-8','-source',level,'-target',level,'-classpath',str(tmp_path),'-d',str(tmp_path),str(tmp_path/'CatchProbe.java'),str(tmp_path/'CatchObserve.java'))
    assert record_process(command,tmp_path,'compile')[0]==0
    ok=record_process((str(java),*JVM_LIMITS,'-cp',str(tmp_path),'CatchObserve'),tmp_path,'reference-normal')
    assert ok==(0,''.join(NORMAL).encode(),b'')
    rc,out,err=record_process((str(java),*JVM_LIMITS,'-cp',str(tmp_path),'CatchObserve','terminal'),tmp_path,'reference-terminal')
    assert rc==1 and out==b'' and err.splitlines()[0]==TERMINAL.encode().strip()
    assert before==tool_identity(java) and all((tmp_path/name).read_bytes()==text.encode() for name,text in SOURCE.items())
