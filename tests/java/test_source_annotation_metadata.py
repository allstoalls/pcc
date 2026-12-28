"""Annotation declaration/identity metadata only; no fabricated JUnit engine."""
import hashlib
import json
import os
from pathlib import Path

import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, compile_sources
from pcc.frontends.java.source_annotation_metadata import analyze_annotation_metadata

TEST = "org.junit.jupiter.api.Test"
TESTABLE = "org.junit.platform.commons.annotation.Testable"
API = "org.apiguardian.api.API"
RUNTIME = "java.lang.annotation.RetentionPolicy"
TARGET = "java.lang.annotation.ElementType"

# Small language unit tests, separate from the real pinned declarations below.
META = {
    "Policy.java": "package java.lang.annotation; public enum RetentionPolicy { SOURCE, CLASS, RUNTIME }",
    "Type.java": "package java.lang.annotation; public enum ElementType { TYPE, METHOD, ANNOTATION_TYPE, FIELD }",
    "Retention.java": """package java.lang.annotation;
      @Retention(RetentionPolicy.RUNTIME) @Target(ElementType.ANNOTATION_TYPE)
      public @interface Retention { RetentionPolicy value(); }""",
    "Target.java": """package java.lang.annotation;
      @Retention(RetentionPolicy.RUNTIME) @Target(ElementType.ANNOTATION_TYPE)
      public @interface Target { ElementType[] value(); }""",
}
DECLARATIONS = {
    "Flag.java": """package meta;
      import java.lang.annotation.*;
      @Retention(RetentionPolicy.RUNTIME) @Target({ElementType.TYPE,ElementType.METHOD})
      public @interface Flag {
        enum Mode { ON, OFF }
        Mode mode() default Mode.ON;
        String[] label() default "default";
      }""",
    "Invisible.java": """package meta;
      public @interface Invisible {}""",
    "OtherFlag.java": """package another;
      public @interface Flag {}""",
    "Hidden.java": """package meta;
      import java.lang.annotation.*;
      @Retention(RetentionPolicy.SOURCE) public @interface Hidden {}"""
}


def analyze(sources, declarations=DECLARATIONS, standard=META):
    return analyze_annotation_metadata(declarations, standard_sources=standard, ordinary_sources=sources)


def test_actual_syntax_nominal_values_defaults_and_retention():
    source = """package fixture; import meta.Flag; import meta.Invisible; import meta.Hidden;
    @Flag(label={"x","y"}) class Demo {
      @Flag(mode=Flag.Mode.OFF) @Invisible @Hidden static int run(int x) {return x;}
      @another.Flag void other() {}
    }"""
    registry, members = analyze({"Demo.java": source})
    assert [(m.owner,m.name,m.descriptor,m.target) for m in members] == [
        ("fixture/Demo","Demo","","TYPE"),("fixture/Demo","other","()V","METHOD"),
        ("fixture/Demo","run","(I)I","METHOD")]
    typ, other, run = members
    assert [x.name for x in registry.runtime_annotations(typ.annotations)] == ["meta.Flag"]
    assert registry.runtime_annotations(other.annotations) == ()
    assert [x.name for x in run.annotations] == ["meta.Flag","meta.Invisible","meta.Hidden"]
    assert [x.name for x in registry.runtime_annotations(run.annotations)] == ["meta.Flag"]
    value = dict(run.annotations[0].arguments)
    assert value["mode"].payload == ("meta.Flag.Mode","OFF")
    assert value["label"].payload[0].payload == tuple(map(ord,"default"))
    assert dict(typ.annotations[0].arguments)["label"].payload[1].payload == (ord("y"),)
    assert registry.annotations["meta.Invisible"].retention == "CLASS"
    assert registry.annotations["meta.Hidden"].retention == "SOURCE"
    assert registry.has_runtime_meta("meta.Flag","java.lang.annotation.Retention")
    assert not registry.has_runtime_meta("another.Flag","java.lang.annotation.Retention")
    _, reversed_members = analyze({"Demo.java": source}, dict(reversed(tuple(DECLARATIONS.items()))))
    assert members == reversed_members


@pytest.mark.parametrize("source,reason", [
    ("import meta.Flag; class X { @Flag(mode=Flag.Mode.MISSING) void run(){} }","enum constant"),
    ("import meta.Flag; class X { @Flag(label=Flag.Mode.ON) void run(){} }","String constant"),
    ("import meta.Flag; class X { @Flag(other=\"x\") void run(){} }","unknown annotation element"),
    ("import meta.Flag; class X { @Flag @meta.Flag void run(){} }","not a repeatable"),
    ("import meta.*; import another.*; class X { @Flag void run(){} }","ambiguous on-demand"),
])
def test_invalid_nominal_use_is_not_a_metadata_success(source,reason):
    with pytest.raises(JavaError,match=reason) as error:
        analyze({"X.java":source})
    assert not isinstance(error.value,UnsupportedJava)


def test_unavailable_metadata_does_not_enable_production_compile():
    source={"X.java":"import meta.Flag; class X { @Flag static int run(){return 1;} }"}
    _, methods=analyze(source)
    assert methods[0].descriptor=="()I"
    with pytest.raises(UnsupportedJava,match="annotation"):
        compile_sources(source,entry_class="X")


@pytest.mark.parametrize("source,reason", [
    ("class X { @Missing void run(){} }","actual supplied declaration"),
    ("import meta.Flag; class X { @Flag Object run(){return null;} }","checked nominal descriptors"),
    ("import meta.Invisible; class X { @Invisible int n; }","only class, method and constructor"),
])
def test_unsupported_metadata_remains_explicit(source,reason):
    with pytest.raises(UnsupportedJava,match=reason):
        analyze({"X.java":source})


def test_real_target_validation_and_unretained_standard_source_marker():
    methods=dict(DECLARATIONS)
    methods["MethodOnly.java"]="""package meta; import java.lang.annotation.*;
      @Retention(RetentionPolicy.RUNTIME) @Target(ElementType.METHOD)
      public @interface MethodOnly {}"""
    with pytest.raises(JavaError,match="not applicable"):
        analyze({"X.java":"@meta.MethodOnly class X {}"},methods)
    with pytest.raises(JavaError,match="not applicable"):
        analyze({"X.java":"class X { @meta.MethodOnly int field; }"},methods)
    _, rows=analyze({"X.java":"class X { @meta.MethodOnly void run(){} }"},methods)
    assert rows[0].annotations[0].name=="meta.MethodOnly"


def test_missing_mandatory_element_and_wrong_enum_identity():
    declarations=dict(DECLARATIONS)
    declarations["Need.java"]="package meta; public @interface Need { Flag.Mode value(); }"
    declarations["Different.java"]="package meta; public @interface Different { enum Mode { ON } }"
    with pytest.raises(JavaError,match="missing annotation element"):
        analyze({"X.java":"class X { @meta.Need void run(){} }"},declarations)
    with pytest.raises(JavaError,match="not a member of"):
        analyze({"X.java":"class X { @meta.Need(meta.Different.Mode.ON) void run(){} }"},declarations)


def pinned_packet():
    from scripts.ci_java_annotation_inputs import load_pinned_packet
    standard, declarations, _ = load_pinned_packet(Path(os.environ["PCC_JAVA_ANNOTATION_PACKET"]))
    return standard, declarations


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_ANNOTATION_PACKET") else
                      "requires actual pinned annotation source/license/notice packet")
def test_actual_packet_notice_provenance_fails_closed(tmp_path):
    # Use the genuine input bytes, not a locally fabricated sealed packet.
    # This is an independent admission control, not a JUnit execution.
    import shutil
    from scripts.ci_java_annotation_inputs import (
        load_pinned_packet, bind_java_annotation_inputs, ANNOTATION_ENV, NOTICES,
    )
    root = Path(__file__).resolve().parents[2]
    original = Path(os.environ["PCC_JAVA_ANNOTATION_PACKET"]).absolute()
    standard, declarations, receipt = load_pinned_packet(original)
    assert len(standard) == 8 and len(declarations) == 3
    assert receipt["roles"] == {"standard": 8, "declaration": 3, "inventory": 1, "license": 4, "notice": 2}
    packet = tmp_path / "packet"
    shutil.copytree(original, packet)
    env = {ANNOTATION_ENV: str(packet)}
    bound_before = bind_java_annotation_inputs(root, env)
    assert bound_before["annotation"]["status"] == "AVAILABLE"
    for name in sorted(NOTICES):
        notice = packet / name
        before = notice.read_bytes()
        notice.write_bytes(bytes((before[0] ^ 1,)) + before[1:])
        with pytest.raises(ValueError, match="checksum"):
            load_pinned_packet(packet)
        with pytest.raises(ValueError, match="checksum"):
            bind_java_annotation_inputs(root, env)
        notice.unlink()
        with pytest.raises(ValueError, match="missing exact inputs"):
            load_pinned_packet(packet)
        if os.name != "nt":
            notice.symlink_to(original / name)
            with pytest.raises(ValueError, match="symlink"):
                load_pinned_packet(packet)
            notice.unlink()
        notice.write_bytes(before)
    extra = packet / "extra-notice"
    extra.write_text("not a pinned upstream notice")
    with pytest.raises(ValueError, match="unpinned"):
        load_pinned_packet(packet)
    extra.unlink()
    restored = load_pinned_packet(packet)
    assert restored[:2] == (standard, declarations)
    assert {k: v for k, v in restored[2].items() if k != "directory"} == {
        k: v for k, v in receipt.items() if k != "directory"}
    assert bind_java_annotation_inputs(root, env) == bound_before
    assert load_pinned_packet(original) == (standard, declarations, receipt)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_ANNOTATION_PACKET") else
                      "requires actual pinned official annotation declaration packet")
def test_actual_unmodified_junit_annotation_declarations_and_identity():
    standard,declarations=pinned_packet()
    source={"Probe.java":"""package fixture;
      import org.junit.jupiter.api.Test;
      class Probe { @Test void actual() {} }"""}
    registry,members=analyze(source,declarations,standard)
    assert len(standard)==8 and len(declarations)==3
    assert registry.annotations[TEST].retention == "RUNTIME"
    assert registry.annotations[TEST].targets == {"ANNOTATION_TYPE","METHOD"}
    assert registry.has_runtime_meta(TEST,TESTABLE)
    api=next(x for x in registry.annotations[TEST].meta if x.name==API)
    args=dict(api.arguments)
    assert args["status"].payload == ("org.apiguardian.api.API.Status","STABLE")
    assert args["since"].payload == tuple(map(ord,"5.0"))
    assert args["consumers"].payload[0].payload == (ord("*"),)
    assert [(m.owner,m.name,m.descriptor,[a.name for a in registry.runtime_annotations(m.annotations)])
            for m in members]==[("fixture/Probe","actual","()V",[TEST])]
    with pytest.raises(JavaError,match="not applicable"):
        analyze({"Probe.java":"@org.junit.jupiter.api.Test class Probe {}"},declarations,standard)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_ANNOTATION_PACKET") and
                      os.environ.get("PCC_JAVA_PRIMES_PACKET") else "requires both original source packets")
def test_original_primes_test_metadata_is_not_a_test_execution():
    from scripts.ci_java_primes_project import load_inputs,original_sources,TESTS
    _, files=load_inputs(Path(os.environ["PCC_JAVA_PRIMES_PACKET"]))
    standard,declarations=pinned_packet()
    originals=original_sources(files,TESTS)
    registry,members=analyze(originals,declarations,standard)
    tests=[m for m in members if any(registry.has_runtime_meta(a.name,TEST)
                                   for a in registry.runtime_annotations(m.annotations))]
    assert len(tests)==19 and all(m.descriptor=="()V" for m in tests)
    assert originals==original_sources(files,TESTS)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_ANNOTATION_PACKET") and
                      os.environ.get("PCC_JAVA_RAW_REFERENCE") else
                      "requires actual pinned annotation declarations and an independent development JDK")
def test_pinned_annotation_metadata_matches_actual_jdk(tmp_path):
    from tests.java.test_source_raw_reference import JVM_LIMITS, record_process, tool_identity
    standard,declarations=pinned_packet()
    registry,_=analyze({},declarations,standard)
    java=Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before=tool_identity(java)
    originals=[]
    for name,text in declarations.items():
        p=tmp_path/Path(name).name
        p.write_bytes(text.encode("utf-8"))
        originals.append((p,text))
    observer=tmp_path/"MetaObserve.java"
    observer.write_text("""import org.junit.jupiter.api.Test;
        import org.junit.platform.commons.annotation.Testable;
        import org.apiguardian.api.API;
        import java.lang.annotation.Retention;
        import java.lang.annotation.Target;
        import java.util.Arrays;
        class MetaObserve {
          @Test void run() {}
          public static void main(String[] args) throws Exception {
            Class<Test> t=Test.class;
            API a=t.getAnnotation(API.class);
            System.out.println(t.getName());
            System.out.println(t.getAnnotation(Retention.class).value().name());
            System.out.println(String.join(",",Arrays.stream(t.getAnnotation(Target.class).value())
              .map(Enum::name).sorted().toArray(String[]::new)));
            System.out.println(t.isAnnotationPresent(Testable.class));
            System.out.println(a.status().name());
            System.out.println(a.since());
            System.out.println(String.join(",",a.consumers()));
            System.out.println(MetaObserve.class.getDeclaredMethod("run").isAnnotationPresent(t));
          }
        }""",encoding="utf-8")
    classes=tmp_path/"classes";classes.mkdir()
    command=(str(java),*JVM_LIMITS,"-m","jdk.compiler/com.sun.tools.javac.Main",
             "-proc:none","-encoding","UTF-8","-d",str(classes),"-classpath",str(classes),
             *(str(p) for p,_ in originals),str(observer))
    assert record_process(command,tmp_path,"compile")[0]==0
    status,out,err=record_process((str(java),*JVM_LIMITS,"-cp",str(classes),"MetaObserve"),
                                  tmp_path,"metadata-ref")
    meta=registry.annotations[TEST]
    api=next(x for x in meta.meta if x.name==API)
    values=dict(api.arguments)
    expected=[meta.name,meta.retention,",".join(sorted(meta.targets)),
              str(registry.has_runtime_meta(TEST,TESTABLE)).lower(),
              values["status"].payload[1],"".join(map(chr,values["since"].payload)),
              ",".join("".join(map(chr,v.payload)) for v in values["consumers"].payload),"true"]
    assert (status,out,err)==(0,("\n".join(expected)+"\n").encode(),b"")
    assert before==tool_identity(java) and all(p.read_bytes()==t.encode() for p,t in originals)


def decode_artifact(compilation):
    data=compilation.annotation_bytes
    assert data[:8]==b"PCCJANN1"
    payload=data[16:]
    assert int.from_bytes(data[8:16],"little")==len(payload)
    assert compilation.annotation_symbol=="__pcc_java_annotations_v1_"+hashlib.sha256(payload).hexdigest()
    assert compilation.annotation_symbol in compilation.module.globals
    return json.loads(payload)


COMPILE_DECLARATIONS = {
    "Flag.java": """package meta;
      public @interface Flag {
        enum Mode { ON, OFF }
        Mode mode() default Mode.ON;
        String[] label() default "default";
      }"""
}


def compiled_program(sources, declarations=COMPILE_DECLARATIONS, standard=None, **options):
    return compile_sources(sources,entry_class=options.pop("entry_class","fixture.Probe"),
                           annotation_sources=declarations,standard_annotation_sources={} if standard is None else standard,
                           **options)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_ANNOTATION_PACKET") else
                      "requires actual official pinned standard annotation declarations")
def test_production_metadata_retained_in_actual_typed_member_and_owned_elf(monkeypatch):
    from pcc.frontends.java.artifact import method_symbol,method_body_symbol
    from pcc.backend.elf_x86_64 import parse_relocatable
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
    originals={"Probe.java":"""package fixture;
      import meta.Flag; import meta.Invisible; import meta.Hidden;
      @Flag class Probe {
        @Flag @Invisible @Hidden static Object same(Object x){return x;}
        public static int run(){return 42;}
      }"""}
    forbid_bytecode_or_external_owner(monkeypatch)
    standard,_=pinned_packet()
    program=compiled_program(originals,DECLARATIONS,standard)
    metadata=decode_artifact(program)
    method=next(row for row in metadata["members"] if row["name"]=="same")
    identity=("fixture/Probe","same","(Ljava/lang/Object;)Ljava/lang/Object;")
    assert method["descriptor"]==identity[2]
    assert method["symbol"]==method_symbol(*identity) and method["body_symbol"]==method_body_symbol(*identity)
    assert identity in program.emitted_class_methods
    assert method["symbol"] in program.module.globals and method["body_symbol"] in program.module.globals
    assert [(row["type"],row["retention"]) for row in method["annotations"]]==[
        ("meta.Flag","RUNTIME"),("meta.Invisible","CLASS")]
    typ=next(row for row in metadata["members"] if row["target"]=="TYPE")
    assert typ["descriptor"]=="Lfixture/Probe;" and typ["annotations"][0]["type"]=="meta.Flag"
    assert all(row["type"]!="meta.Hidden" for member in metadata["members"] for row in member["annotations"])
    again=compiled_program(originals,dict(reversed(tuple(DECLARATIONS.items()))),standard)
    assert again.annotation_symbol==program.annotation_symbol and again.annotation_bytes==program.annotation_bytes
    obj=parse_relocatable(program.emit_object())
    [sym]=[item for item in obj.symbols if item.name==program.annotation_symbol and item.section_index]
    assert sym.size==len(program.annotation_bytes)
    section=obj.sections[sym.section_index-1]
    assert section.data[sym.value:sym.value+sym.size]==program.annotation_bytes
    assert any(item.name==method["symbol"] and item.section_index for item in obj.symbols)


@pytest.mark.parametrize("body,reason",[
    ('@Flag @meta.Flag static int run(){return 1;}','not repeatable'),
    ('@Flag(mode=Flag.Mode.UNKNOWN) static int run(){return 1;}','enum constant'),
])
def test_production_annotation_invalid_sources_fail_actual_semantics(body,reason):
    with pytest.raises(JavaError,match=reason) as error:
        compiled_program({"Probe.java":"package fixture; import meta.Flag; class Probe{"+body+"}"})
    assert not isinstance(error.value,UnsupportedJava)


def test_production_class_retention_default_and_checked_member_symbol():
    program=compiled_program({"Probe.java":"package fixture; import meta.Flag; class Probe{@Flag static int run(){return 1;}}"})
    [row]=decode_artifact(program)["members"]
    assert row["descriptor"]=="()I" and row["annotations"][0]["retention"]=="CLASS"
    assert row["symbol"] in program.module.globals
    with pytest.raises(UnsupportedJava,match="pinned actual OpenJDK"):
        compiled_program({"Probe.java":"package fixture; class Probe{static int run(){return 1;}}"},
                         DECLARATIONS,META)


def test_constructor_metadata_is_bound_to_actual_overloaded_source_members():
    from pcc.frontends.java.artifact import method_symbol, method_body_symbol
    from pcc.backend.elf_x86_64 import parse_relocatable
    source = {"Probe.java": """package fixture; import meta.Flag;
      class Probe {
        @Flag protected Probe(){}
        @Flag(mode=Flag.Mode.OFF) Probe(int n){}
        Probe(long n){}
        public static int run(){return 42;}
      }"""}
    compiled = compiled_program(source)
    rows = decode_artifact(compiled)["members"]
    assert [(r["target"], r["name"], r["descriptor"]) for r in rows] == [
        ("CONSTRUCTOR", "<init>", "()V"), ("CONSTRUCTOR", "<init>", "(I)V")]
    obj = parse_relocatable(compiled.emit_object())
    for row in rows:
        identity = ("fixture/Probe", "<init>", row["descriptor"])
        assert identity in compiled.emitted_class_methods
        assert row["symbol"] == method_symbol(*identity)
        assert row["body_symbol"] == method_body_symbol(*identity)
        assert row["symbol"] in compiled.module.globals and row["body_symbol"] in compiled.module.globals
        assert any(sym.name == row["symbol"] and sym.section_index for sym in obj.symbols)
        assert row["annotations"][0]["retention"] == "CLASS"
    assert rows[0]["modifiers"] == ["protected"]
    assert dict(rows[1]["annotations"][0]["arguments"])["mode"]["value"] == ["meta.Flag.Mode", "OFF"]
    registry, members = analyze(source, COMPILE_DECLARATIONS, {})
    assert [(m.target, m.name, m.descriptor) for m in members] == [
        ("CONSTRUCTOR", "<init>", "()V"), ("CONSTRUCTOR", "<init>", "(I)V")]


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_ANNOTATION_PACKET") else
                      "requires actual official pinned annotation declarations")
def test_actual_api_constructor_target_and_junit_method_target_are_distinct():
    standard, declarations = pinned_packet()
    source = {"Probe.java": """package fixture;
      import org.apiguardian.api.API;
      import org.junit.jupiter.api.Test;
      @API(status=API.Status.STABLE, since="5.0")
      class Probe {
        @API(status=API.Status.STABLE, since="5.3") protected Probe(){}
        @Test void actual(){}
        public static int run(){return 42;}
      }"""}
    compilation = compiled_program(source, declarations, standard)
    rows = decode_artifact(compilation)["members"]
    ctor = next(r for r in rows if r["target"] == "CONSTRUCTOR")
    assert (ctor["owner"], ctor["name"], ctor["descriptor"]) == ("fixture/Probe", "<init>", "()V")
    assert ctor["annotations"][0]["type"] == API
    assert ctor["annotations"][0]["retention"] == "RUNTIME"
    with pytest.raises(JavaError, match="not applicable to CONSTRUCTOR") as e:
        compiled_program({"Probe.java": source["Probe.java"].replace(
            '@API(status=API.Status.STABLE, since="5.3") protected Probe()', '@Test protected Probe()')},
                         declarations, standard)
    assert not isinstance(e.value, UnsupportedJava)
    with pytest.raises(JavaError, match="not repeatable"):
        compiled_program({"Probe.java": source["Probe.java"].replace(
            '@API(status=API.Status.STABLE, since="5.3") protected Probe()',
            '@API(status=API.Status.STABLE) @org.apiguardian.api.API(status=API.Status.STABLE) protected Probe()')},
                         declarations, standard)


def test_production_annotation_import_is_not_an_ordinary_runtime_class():
    source={"Probe.java":"package fixture; import meta.Flag; class Probe{static int run(){Flag f=null;return 1;}}"}
    with pytest.raises(UnsupportedJava,match="annotation-instance"):
        compiled_program(source)


def test_no_missing_third_party_declaration_or_fake_discovery():
    source={"Probe.java":"package fixture; import org.junit.jupiter.api.Test; class Probe{@Test static int run(){return 1;}}"}
    with pytest.raises(UnsupportedJava,match="supplied source"):
        compiled_program(source)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_ANNOTATION_PACKET") else
                      "requires actual official pinned annotation declarations")
def test_production_real_junit_annotation_is_nominal_metadata_not_runner(monkeypatch):
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
    standard,declarations=pinned_packet()
    source={"Probe.java":"package fixture; import org.junit.jupiter.api.Test; class Probe{@Test void actual(){} public static int run(){return 42;}}"}
    forbid_bytecode_or_external_owner(monkeypatch)
    compilation=compiled_program(source,declarations,standard)
    metadata=decode_artifact(compilation)
    [method]=metadata["members"]
    [declaration]=[row for row in metadata["declarations"] if row["type"]==TEST]
    test_source=next(text for path,text in declarations.items() if path.endswith("/Test.java"))
    assert declaration["source_sha256"]==hashlib.sha256(test_source.encode("utf-8")).hexdigest()
    assert method["owner"]=="fixture/Probe" and method["name"]=="actual" and method["descriptor"]=="()V"
    assert method["annotations"]==[{"type":TEST,"retention":"RUNTIME","arguments":[]}]
    assert method["symbol"] in compilation.module.globals and method["body_symbol"] in compilation.module.globals
    assert compilation.entry==("run","()I")  # Not a JUnit runner or discovery count.
    from pcc.backend.elf_x86_64 import parse_relocatable
    obj=parse_relocatable(compilation.emit_object())
    [sym]=[item for item in obj.symbols if item.name==compilation.annotation_symbol and item.section_index]
    assert obj.sections[sym.section_index-1].data[sym.value:sym.value+sym.size]==compilation.annotation_bytes


ANNOTATED_EXEC_SOURCE = """package fixture;
      import org.junit.jupiter.api.Test;
      class Probe {
        @Test void actual(){System.out.println("annotation-body");}
        public static int run(){Probe p=new Probe();p.actual();return 42;}
      }"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_ANNOTATION_PACKET") and
                      os.environ.get("PCC_JAVA_RAW_REFERENCE") else
                      "requires real official annotation declaration inputs and independent JDK")
def test_production_annotated_method_descriptor_matches_identical_source_jdk(tmp_path,monkeypatch):
    from tests.java.test_source_raw_reference import JVM_LIMITS,record_process,tool_identity
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
    standard,declarations=pinned_packet()
    text=ANNOTATED_EXEC_SOURCE
    source={"Probe.java":text}
    with monkeypatch.context() as denied:
        forbid_bytecode_or_external_owner(denied)
        compiled=compiled_program(source,declarations,standard)
    [member]=decode_artifact(compiled)["members"]
    java=Path(os.environ["PCC_JAVA_RAW_REFERENCE"]).resolve(strict=True)
    before=tool_identity(java)
    originals=[]
    for name,contents in tuple(declarations.items())+tuple(source.items()):
        path=tmp_path/Path(name).name
        path.write_bytes(contents.encode("utf-8"));originals.append((path,contents))
    observer=tmp_path/"Observe.java"
    observer.write_text("""package fixture;
      import java.lang.invoke.MethodType;
      import org.junit.jupiter.api.Test;
      class Observe {public static void main(String[] args)throws Exception{
        var m=Probe.class.getDeclaredMethod("actual");
        System.out.println(m.getDeclaringClass().getName().replace('.', '/'));
        System.out.println(m.getName());
        System.out.println(MethodType.methodType(m.getReturnType(),m.getParameterTypes()).toMethodDescriptorString());
        System.out.println(m.getAnnotation(Test.class).annotationType().getName());
        System.out.println(Probe.run());
      }}""",encoding="utf-8")
    classes=tmp_path/"classes";classes.mkdir()
    command=(str(java),*JVM_LIMITS,"-m","jdk.compiler/com.sun.tools.javac.Main","-proc:none",
             "-encoding","UTF-8","-d",str(classes),"-classpath",str(classes),
             *(str(path) for path,_ in originals),str(observer))
    assert record_process(command,tmp_path,"compile")[0]==0
    expected=("\n".join((member["owner"],member["name"],member["descriptor"],member["annotations"][0]["type"],"annotation-body","42"))+"\n").encode()
    assert record_process((str(java),*JVM_LIMITS,"-cp",str(classes),"fixture.Observe"),tmp_path,"reference")==(
        0,expected,b"")
    assert before==tool_identity(java)
    assert all(p.read_bytes()==s.encode("utf-8") for p,s in originals)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.environ.get("PCC_JAVA_ANNOTATION_PACKET") and
                      os.environ.get("PCC_JAVA_PRIMES_PACKET") else "requires both original source packets")
def test_original_source_compilation_annotation_boundary_progress_only():
    # Diagnostic only: DO NOT equate this exact still-rejected original source
    # with project/test acceptance. The original all-19 metadata and CI gates
    # remain strict. No Assertions stub or test rewrite.
    from scripts.ci_java_primes_project import load_inputs, original_sources, PRODUCTION, TESTS, ENTRY
    _,files=load_inputs(Path(os.environ["PCC_JAVA_PRIMES_PACKET"]))
    standard,declarations=pinned_packet()
    originals=original_sources(files,PRODUCTION+TESTS)
    # Explicit type-argument syntax is now retained and checked. The unchanged
    # whole original still cannot enter method checking without its real JUnit
    # library closure; the original whole-project gate remains a strict failure.
    with pytest.raises(UnsupportedJava,match=r"requires supplied source for org\.junit\.jupiter\.api\.Assertions$") as error:
        compile_sources(originals,**ENTRY,annotation_sources=declarations,standard_annotation_sources=standard)
    assert error.value.code=="java.unsupported.source-dependency"
    assert originals==original_sources(files,PRODUCTION+TESTS)
