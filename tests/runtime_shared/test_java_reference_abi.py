"""Native ownership independently exercised by a PCC-built client; JDK only as an oracle."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest

from pcc.frontends.java import compile_source, compile_sources
from pcc.frontends.java.artifact import method_symbol
from tests.java.test_source_managed_reference_calls import ARRAY, DECLARED, NOMINAL, TAG
from tests.java.test_source_native_static_arrays import SOURCE as STATIC_PROGRAM, upstream_declarations_program

ROOT=Path(__file__).resolve().parents[2]
TARGET="x86_64-unknown-linux-gnu"

@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and sys.platform=="linux"
                      and platform.machine()=="x86_64")
def test_managed_reference_native_abi_restores_real_roots(tmp_path,monkeypatch):
    import resource
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.tools import runtime_archive_provenance as provenance
    from pcc.frontends.python.owned_runtime_build import runtime_build_config
    from tests.owned_runtime_c_fixture import admitted_runtime
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner

    assert os.environ.get("PCC_JAVA_MANAGED_OBJECT"), "verified Java GC0 companion object is missing"
    archive=admitted_runtime()
    observer=ROOT/"tests/java/ManagedReferenceObserve.c"
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        programs=[compile_source(ARRAY,filename="References.java"),compile_sources({"RefOps.java":NOMINAL},
            entry_class="observer.RefOps",descriptor=TAG),compile_source(DECLARED,filename="Declared.java"),
            compile_sources(STATIC_PROGRAM,entry_class="Entry"),
            compile_source(upstream_declarations_program(),filename="PrimeTableProbe.java")]
        objects=[]
        for i,program in enumerate(programs):
            assert program.managed_runtime
            path=tmp_path/("managed"+str(i)+".o")
            path.write_bytes(program.emit_object())
            objects.append(str(path))
        code=observer.read_text().replace("ARRAY_ENTRY",programs[0].entry_symbol).replace("TOKEN_ENTRY",programs[1].entry_symbol)
        code=code.replace("DECLARED_ENTRY",programs[2].entry_symbol)
        code=code.replace("ARRAY_RELAY",method_symbol("References","relay","(I)[I")).replace("TOKEN_FORWARD",
            method_symbol("observer/RefOps","forward","(Lobserver/Token;)Lobserver/Token;"))
        # Read and verify the optional product input; no provisioning (including
        # no builder invocation inside a validation worker). Copy the verified
        # bytes to the private link input rather than trusting a mutable path.
        selected=Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
        assert selected.name=="py_shared_managed.o"
        payload=selected.read_bytes()
        record=json.loads(provenance.receipt_path_for_object(selected).read_text())
        assert provenance._validate_member_record(record,member=selected.name,member_bytes=payload,
            runtime_root=ROOT/"pcc/runtime")==TARGET
        assert record["source"]=="pcc/runtime/py/py_shared_managed.py"
        assert record["codegen_checksum"]==provenance.codegen_checksum()
        assert record["runtime_build_config"]==runtime_build_config()
        assert record["object_emitter"]=="pcc-self-backend-object-writer"
        # Verify the same producer's actual bytes and reject three changed
        # private copies. Never mutate a shared artifact or rebuild on failure.
        from scripts import ci_validation_java_managed as managed
        baseline=managed.object_identity(ROOT,selected.parent)
        assert baseline["sha256"]==record["object_sha256"]
        corrupt=tmp_path/"changed-input";corrupt.mkdir()
        bad_obj=corrupt/selected.name
        bad_receipt=provenance.receipt_path_for_object(bad_obj)
        bad_obj.write_bytes(payload[:-1]+bytes([payload[-1]^1]))
        bad_receipt.write_text(json.dumps(record))
        with pytest.raises(provenance.ProvenanceError,match="does not match its receipt"):
            managed.object_identity(ROOT,corrupt)
        bad_obj.write_bytes(payload)
        for field,value in (("target_triple","aarch64-unknown-linux-gnu"),("codegen_checksum","0"*64)):
            bad_receipt.write_text(json.dumps(dict(record,**{field:value})))
            with pytest.raises(ValueError):
                managed.object_identity(ROOT,corrupt)
        local=tmp_path/selected.name
        local.write_bytes(payload)
        evaluator=CEvaluator(backend="self",target_triple=TARGET)
        statics=ROOT/"tests/java/StaticArrayObserve.c"
        static_code=statics.read_text().replace("PRIME_TABLE_RUN",programs[4].entry_symbol)
        for name in ("cold","use","run","last","sum","other","get","pick","nums"):
            static_code=static_code.replace("STATIC_"+name.upper(),method_symbol("Entry",name,"()[I" if name=="get" else "()I"))
        units=evaluator.compile_translation_units([TranslationUnit(observer.name,str(observer),code),
                TranslationUnit(statics.name,str(statics),static_code)],
                use_system_cpp=False,use_compile_cache=False,
                include_dirs=[str(ROOT/"pcc/runtime/include"),str(ROOT/"utils/fake_libc_include")])
        exe=tmp_path/"observe"
        evaluator.emit_executable(units,str(exe),link_args=[*objects,str(local),str(archive)])
        # Three old gap witnesses have the same source owner and exported
        # symbol. Preserve every input byte and link them in separate executables.
        from tests.java.test_source_class_initialization_model import PROGRAMS as CLASS_ORIGINALS
        from tests.java.test_source_native_arrays import STATIC_FIELD_ORIGINAL
        from tests.java.test_source_constants import FORMER_STATIC_ARRAY
        from tests.java.test_source_static_member_classes import FORMER_NESTED_STATIC
        from tests.java.test_source_static_initializers import STATIC_BLOCK_OWNERS
        executables = [exe]
        cases = [(label, {"ArrayExample.java": original}, "ArrayExample", 1)
                 for label, original in [*CLASS_ORIGINALS[:2], STATIC_FIELD_ORIGINAL]]
        cases += [("active-owner", {"Constants.java": FORMER_STATIC_ARRAY}, "Constants", 1),
                  ("passive-nested-owner", FORMER_NESTED_STATIC, "p.Outer", 0),
                  ("static-block-owners", {"ArrayExample.java": STATIC_BLOCK_OWNERS}, "ArrayExample", 2)]
        for label, inputs, owner, roots in cases:
            compilation=compile_sources(inputs, entry_class=owner)
            assert compilation.managed_runtime
            collect = "pcc_rt_managed_collect();" if label == "static-block-owners" else ""
            observer_text = ("extern int "+compilation.entry_symbol+"(void);"
                "extern long pcc_rt_managed_collect(void);"
                "extern long pcc_gc_scheduler_root_count(void);int main(void){"
                "long initial=pcc_gc_scheduler_root_count();"
                "if("+compilation.entry_symbol+"()!=42)return 66;"+collect+
                "return ("+compilation.entry_symbol+"()==42 && "
                "pcc_gc_scheduler_root_count()==initial+"+str(roots)+")?0:66;}")
            path=tmp_path/(label+".o"); path.write_bytes(compilation.emit_object())
            client=evaluator.compile_translation_units([TranslationUnit("observe.c","observe.c",observer_text)],
                use_system_cpp=False,use_compile_cache=False)
            executable=tmp_path/label
            evaluator.emit_executable(client,str(executable),link_args=[str(path),str(local),str(archive)])
            executables.append(executable)
    def limit():
        resource.setrlimit(resource.RLIMIT_AS,(64*1024*1024,64*1024*1024))
    for executable in executables:
        result=subprocess.run([str(executable)],capture_output=True,timeout=8,preexec_fn=limit,
                              env={**os.environ,"PCC_GC_BACKEND":"0"})
        assert (result.returncode,result.stdout,result.stderr)==(0,b"",b""), (executable.name,result)


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and sys.platform=="linux"
                      and platform.machine()=="x86_64")
def test_nominal_static_native_slots_survive_repeated_active_use_and_collection(tmp_path, monkeypatch):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from scripts.ci_validation_java_managed import object_identity
    from tests.owned_runtime_c_fixture import admitted_runtime
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
    from tests.java.test_source_managed_reference_calls import STATIC_NOMINAL

    archive = admitted_runtime()
    selected = Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    assert selected.name == "py_shared_managed.o"
    identity = object_identity(ROOT, selected.parent)
    local = tmp_path / selected.name
    payload = selected.read_bytes()
    assert hashlib.sha256(payload).hexdigest() == identity["sha256"]
    local.write_bytes(payload)
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        program = compile_sources({"Slots.java": STATIC_NOMINAL}, entry_class="Slots")
        assert program.managed_runtime
        obj = tmp_path / "nominal-static.o"
        obj.write_bytes(program.emit_object())
        get = method_symbol("Slots", "get", "()LToken;")
        observer = (
            "extern int " + program.entry_symbol + "(void);"
            "extern void *" + get + "(void);"
            "extern long pcc_gc_scheduler_root_count(void);"
            "extern long pcc_rt_managed_collect(void);"
            "int main(void){long before=pcc_gc_scheduler_root_count();int i=0;"
            "for(;i<8;i++){if(" + program.entry_symbol + "()!=42||" + get + "()!=0)return 66;"
            "pcc_rt_managed_collect();if(pcc_gc_scheduler_root_count()!=before)return 67;}"
            "return 0;}"
        )
        evaluator = CEvaluator(backend="self", target_triple=TARGET)
        units = evaluator.compile_translation_units([TranslationUnit("observe.c", "observe.c", observer)],
                                                    use_system_cpp=False, use_compile_cache=False)
        executable = tmp_path / "observe-nominal"
        evaluator.emit_executable(units, str(executable), link_args=[str(obj), str(local), str(archive)])
    result = subprocess.run([str(executable)], capture_output=True, timeout=8)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    assert object_identity(ROOT, selected.parent) == identity

@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and sys.platform=="linux"
                      and platform.machine()=="x86_64")
def test_empty_constructor_native_roots_survive_repeated_active_use_and_collection(tmp_path, monkeypatch):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from scripts.ci_validation_java_managed import object_identity
    from tests.owned_runtime_c_fixture import admitted_runtime
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
    from tests.java.test_source_managed_reference_calls import EMPTY_CONSTRUCTOR

    archive = admitted_runtime()
    selected = Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    assert selected.name == "py_shared_managed.o"
    identity = object_identity(ROOT, selected.parent)
    local = tmp_path / selected.name
    payload = selected.read_bytes()
    assert hashlib.sha256(payload).hexdigest() == identity["sha256"]
    local.write_bytes(payload)
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        program = compile_sources({"ConstructorWitness.java": EMPTY_CONSTRUCTOR}, entry_class="ConstructorWitness")
        assert program.managed_runtime
        obj = tmp_path / "empty-constructor.o"
        obj.write_bytes(program.emit_object())
        get = method_symbol("ConstructorWitness", "make", "()LConstructorWitness;")
        observer = (
            "extern int " + program.entry_symbol + "(void);"
            "extern void *" + get + "(void);"
            "extern long pcc_gc_scheduler_root_count(void);"
            "extern long pcc_rt_managed_collect(void);"
            "extern int pcc_rt_managed_identity_equal(void *,void *);"
            "extern void pcc_rt_managed_drop(void *);"
            "int main(void){long before=pcc_gc_scheduler_root_count();int i=0;"
            "for(;i<8;i++){if(" + program.entry_symbol + "()!=31)return 66;"
            "if(pcc_gc_scheduler_root_count()!=before+3)return 67;"
            "void *a=" + get + "(),*b=" + get + "();"
            "if(!a||!b||pcc_rt_managed_identity_equal(a,b))return 68;"
            "if(pcc_gc_scheduler_root_count()!=before+5)return 69;"
            "pcc_rt_managed_drop(b);pcc_rt_managed_drop(a);"
            "pcc_rt_managed_collect();if(pcc_gc_scheduler_root_count()!=before+3)return 70;}"
            "return 0;}"
        )
        evaluator = CEvaluator(backend="self", target_triple=TARGET)
        units = evaluator.compile_translation_units([TranslationUnit("observe.c", "observe.c", observer)],
                                                    use_system_cpp=False, use_compile_cache=False)
        executable = tmp_path / "observe-empty-constructor"
        evaluator.emit_executable(units, str(executable), link_args=[str(obj), str(local), str(archive)])
    result = subprocess.run([str(executable)], capture_output=True, timeout=8)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    assert object_identity(ROOT, selected.parent) == identity

@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and sys.platform=="linux"
                      and platform.machine()=="x86_64")
def test_scalar_constructor_native_payload_and_roots_survive_collection(tmp_path, monkeypatch):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from scripts.ci_validation_java_managed import object_identity
    from tests.owned_runtime_c_fixture import admitted_runtime
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
    from tests.java.test_source_managed_reference_calls import SCALAR_CONSTRUCTOR

    archive = admitted_runtime()
    selected = Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    assert selected.name == "py_shared_managed.o"
    identity = object_identity(ROOT, selected.parent)
    local = tmp_path / selected.name
    payload = selected.read_bytes()
    assert hashlib.sha256(payload).hexdigest() == identity["sha256"]
    local.write_bytes(payload)
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        program = compile_sources({"GenericGF.java": SCALAR_CONSTRUCTOR}, entry_class="GenericGF")
        assert program.managed_runtime
        obj = tmp_path / "scalar-constructor.o"
        obj.write_bytes(program.emit_object())
        get = method_symbol("GenericGF", "make", "()LGenericGF;")
        order = method_symbol("GenericGF", "order", "()I")
        observer = (
            "extern int " + program.entry_symbol + "(void);"
            "extern void *" + get + "(void);"
            "extern int " + order + "(void);"
            "extern long pcc_gc_scheduler_root_count(void);"
            "extern long pcc_rt_managed_collect(void);"
            "extern int pcc_rt_managed_identity_equal(void *,void *);"
            "extern void pcc_rt_managed_drop(void *);"
            "extern void *pcc_rt_managed_data(void *);"
            "int main(void){long before=pcc_gc_scheduler_root_count();int i=0;"
            "for(;i<8;i++){if(" + program.entry_symbol + "()!=178)return 66;"
            "if(pcc_gc_scheduler_root_count()!=before+4)return 67;"
            "void *a=" + get + "();if(!a||" + order + "()!=123)return 68;"
            "void *b=" + get + "();if(!b||" + order + "()!=123||pcc_rt_managed_identity_equal(a,b))return 69;"
            "if(pcc_gc_scheduler_root_count()!=before+6)return 70;"
            "pcc_rt_managed_collect();"
            "int *pa=(int*)pcc_rt_managed_data(a),*pb=(int*)pcc_rt_managed_data(b);"
            "if(pa[0]!=2||pa[1]!=1||pa[2]!=3||pb[0]!=2||pb[1]!=1||pb[2]!=3)return 71;"
            "pcc_rt_managed_drop(b);pcc_rt_managed_drop(a);"
            "pcc_rt_managed_collect();if(pcc_gc_scheduler_root_count()!=before+4)return 72;}"
            "return 0;}"
        )
        evaluator = CEvaluator(backend="self", target_triple=TARGET)
        units = evaluator.compile_translation_units([TranslationUnit("observe.c", "observe.c", observer)],
                                                    use_system_cpp=False, use_compile_cache=False)
        executable = tmp_path / "observe-scalar-constructor"
        evaluator.emit_executable(units, str(executable), link_args=[str(obj), str(local), str(archive)])
    result = subprocess.run([str(executable)], capture_output=True, timeout=8)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    assert object_identity(ROOT, selected.parent) == identity

@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and sys.platform=="linux"
                      and platform.machine()=="x86_64")
def test_array_field_constructor_native_child_edges_survive_collection(tmp_path, monkeypatch):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from scripts.ci_validation_java_managed import object_identity
    from tests.owned_runtime_c_fixture import admitted_runtime
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
    from tests.java.test_source_managed_reference_calls import ARRAY_FIELD_CONSTRUCTOR

    archive = admitted_runtime()
    selected = Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    assert selected.name == "py_shared_managed.o"
    identity = object_identity(ROOT, selected.parent)
    local = tmp_path / selected.name
    payload = selected.read_bytes()
    assert hashlib.sha256(payload).hexdigest() == identity["sha256"]
    local.write_bytes(payload)
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        program = compile_sources({"GenericGF.java": ARRAY_FIELD_CONSTRUCTOR}, entry_class="GenericGF")
        assert program.managed_runtime
        obj = tmp_path / "array-field-constructor.o"
        obj.write_bytes(program.emit_object())
        get = method_symbol("GenericGF", "make", "()LGenericGF;")
        order = method_symbol("GenericGF", "order", "()I")
        observer = (
            "extern int " + program.entry_symbol + "(void);"
            "extern void *" + get + "(void);"
            "extern int " + order + "(void);"
            "extern long pcc_gc_scheduler_root_count(void);"
            "extern long pcc_rt_managed_collect(void);"
            "extern int pcc_rt_managed_identity_equal(void *,void *);"
            "extern void pcc_rt_managed_drop(void *);"
            "extern void *pcc_rt_managed_data(void *);"
            "extern long pcc_rt_managed_payload_size(void *);"
            "extern long pcc_rt_managed_element_count(void *);"
            "extern int pcc_rt_managed_ref_load(void *,long,void **);"
            "int main(void){long before=pcc_gc_scheduler_root_count();int i=0;"
            "for(;i<8;i++){if(" + program.entry_symbol + "()!=258)return 66;"
            "if(pcc_gc_scheduler_root_count()!=before+4)return 67;"
            "void *a=" + get + "();if(!a||" + order + "()!=13)return 68;"
            "void *b=" + get + "();if(!b||" + order + "()!=13||pcc_rt_managed_identity_equal(a,b))return 69;"
            "if(pcc_gc_scheduler_root_count()!=before+6)return 70;"
            "pcc_rt_managed_collect();"
            "int *pa=(int*)pcc_rt_managed_data(a),*pb=(int*)pcc_rt_managed_data(b);"
            "if(pa[0]!=2||pa[1]!=1||pa[2]!=3||pb[0]!=2||pb[1]!=1||pb[2]!=3)return 71;"
            "if(pcc_rt_managed_payload_size(a)!=12)return 72;"
            "void *x=0,*y=0,*z=0,*w=0;"
            "if(pcc_rt_managed_ref_load(a,0,&x)||pcc_rt_managed_ref_load(a,1,&y)||"
            "pcc_rt_managed_ref_load(b,0,&z)||pcc_rt_managed_ref_load(b,1,&w))return 73;"
            "if(!x||!y||!z||!w||pcc_rt_managed_identity_equal(x,y)||pcc_rt_managed_identity_equal(x,z)||"
            "pcc_rt_managed_identity_equal(y,w)||pcc_rt_managed_identity_equal(z,w))return 74;"
            "if(pcc_gc_scheduler_root_count()!=before+10)return 75;"
            "if(pcc_rt_managed_element_count(x)!=2||pcc_rt_managed_element_count(y)!=2||"
            "pcc_rt_managed_element_count(z)!=2||pcc_rt_managed_element_count(w)!=2)return 76;"
            "int *px=(int*)pcc_rt_managed_data(x),*py=(int*)pcc_rt_managed_data(y),"
            "*pz=(int*)pcc_rt_managed_data(z),*pw=(int*)pcc_rt_managed_data(w);"
            "if(px[0]||px[1]||py[0]||py[1]||pz[0]||pz[1]||pw[0]||pw[1])return 77;"
            "pcc_rt_managed_drop(w);pcc_rt_managed_drop(z);pcc_rt_managed_drop(y);pcc_rt_managed_drop(x);"
            "pcc_rt_managed_collect();if(pcc_gc_scheduler_root_count()!=before+6)return 78;"
            "if(pcc_rt_managed_ref_load(a,0,&x)||!x||pcc_rt_managed_element_count(x)!=2)return 79;"
            "pcc_rt_managed_drop(x);pcc_rt_managed_drop(b);pcc_rt_managed_drop(a);"
            "pcc_rt_managed_collect();if(pcc_gc_scheduler_root_count()!=before+4)return 80;}"
            "return 0;}"
        )
        evaluator = CEvaluator(backend="self", target_triple=TARGET)
        units = evaluator.compile_translation_units([TranslationUnit("observe.c", "observe.c", observer)],
                                                    use_system_cpp=False, use_compile_cache=False)
        executable = tmp_path / "observe-array-field-constructor"
        evaluator.emit_executable(units, str(executable), link_args=[str(obj), str(local), str(archive)])
    result = subprocess.run([str(executable)], capture_output=True, timeout=8)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    assert object_identity(ROOT, selected.parent) == identity


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and sys.platform=="linux"
                      and platform.machine()=="x86_64")
def test_zxing_paired_table_loops_native_values_and_gc(tmp_path, monkeypatch):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from scripts.ci_validation_java_managed import object_identity
    from tests.owned_runtime_c_fixture import admitted_runtime
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
    from tests.java.test_source_managed_reference_calls import TABLE_LOOP_CONSTRUCTOR, TABLE_LOOP_CASES

    archive = admitted_runtime()
    selected = Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    identity = object_identity(ROOT, selected.parent)
    local = tmp_path / selected.name
    payload = selected.read_bytes()
    assert hashlib.sha256(payload).hexdigest() == identity["sha256"]
    local.write_bytes(payload)
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        program = compile_sources({"GenericGF.java": TABLE_LOOP_CONSTRUCTOR}, entry_class="GenericGF")
        assert program.managed_runtime
        obj = tmp_path / "actual-paired-table.o"
        obj.write_bytes(program.emit_object())
        table = method_symbol("GenericGF", "table", "(I)LGenericGF;")
        make = method_symbol("GenericGF", "make", "()LGenericGF;")
        order = method_symbol("GenericGF", "order", "()I")
        cases = ",".join("{"+str(int(p,0))+","+str(n)+","+str(b)+"}" for _,p,n,b in TABLE_LOOP_CASES)
        observer = (
            "extern int "+program.entry_symbol+"(void);"
            "extern void *"+table+"(int);extern void *"+make+"(void);extern int "+order+"(void);"
            "extern long pcc_gc_scheduler_root_count(void);"
            "extern long pcc_rt_managed_collect(void);"
            "extern int pcc_rt_managed_identity_equal(void *,void *);"
            "extern void pcc_rt_managed_drop(void *);"
            "extern void *pcc_rt_managed_data(void *);"
            "extern long pcc_rt_managed_payload_size(void *);"
            "extern long pcc_rt_managed_element_count(void *);"
            "extern int pcc_rt_managed_ref_load(void *,long,void **);"
            "static int cases[][3]={"+cases+"};"
            "int main(void){long before=pcc_gc_scheduler_root_count();"
            "int k=0;for(;k<8;k++){if("+program.entry_symbol+"()!=258)return 1;"
            "long roots=before+13;if(pcc_gc_scheduler_root_count()!=roots)return 2;"
            "int j=0;for(;j<"+str(len(TABLE_LOOP_CASES))+";j++){"
            "void *parent="+table+"(j);if(!parent)return 3;"
            "int n=cases[j][1],primitive=cases[j][0],base=cases[j][2];"
            "pcc_rt_managed_collect();int *p=(int*)pcc_rt_managed_data(parent);"
            "if(p[0]!=n||p[1]!=primitive||p[2]!=base||pcc_rt_managed_payload_size(parent)!=12)return 4;"
            "void *a=0,*b=0;if(pcc_rt_managed_ref_load(parent,0,&a)||pcc_rt_managed_ref_load(parent,1,&b))return 5;"
            "if(!a||!b||pcc_rt_managed_identity_equal(a,b)||pcc_gc_scheduler_root_count()!=roots+3)return 6;"
            "if(pcc_rt_managed_element_count(a)!=n||pcc_rt_managed_element_count(b)!=n)return 7;"
            "int *exp=(int*)pcc_rt_managed_data(a),*log=(int*)pcc_rt_managed_data(b);"
            "int expected[4096];int i=0,x=1;for(;i<n;i++)expected[i]=0;"
            "for(i=0;i<n;i++){if(exp[i]!=x)return 8;"
            "x*=2;if(x>=n){x^=primitive;x&=n-1;}}"
            "for(i=0;i<n-1;i++)expected[exp[i]]=i;"
            "for(i=0;i<n;i++)if(log[i]!=expected[i])return 9;"
            "pcc_rt_managed_drop(b);pcc_rt_managed_drop(a);pcc_rt_managed_collect();"
            "if(pcc_gc_scheduler_root_count()!=roots+1||pcc_rt_managed_ref_load(parent,0,&a)||!a)return 10;"
            "if(pcc_rt_managed_element_count(a)!=n)return 11;"
            "pcc_rt_managed_drop(a);pcc_rt_managed_drop(parent);"
            "if(pcc_gc_scheduler_root_count()!=roots)return 12;}"
            "void *p="+make+"();if(!p||"+order+"()!=13)return 13;"
            "pcc_rt_managed_drop(p);pcc_rt_managed_collect();"
            "if(pcc_gc_scheduler_root_count()!=roots)return 14;}return 0;}"
        )
        evaluator = CEvaluator(backend="self", target_triple=TARGET)
        units = evaluator.compile_translation_units([TranslationUnit("observe.c", "observe.c", observer)],
                                                    use_system_cpp=False, use_compile_cache=False)
        executable = tmp_path / "observe-paired-table"
        evaluator.emit_executable(units, str(executable), link_args=[str(obj), str(local), str(archive)])
    result = subprocess.run([str(executable)], capture_output=True, timeout=8)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    assert object_identity(ROOT, selected.parent) == identity


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and sys.platform=="linux"
                      and platform.machine()=="x86_64")
def test_fresh_singleton_array_arguments_native_owner_and_gc(tmp_path, monkeypatch):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from scripts.ci_validation_java_managed import object_identity
    from tests.owned_runtime_c_fixture import admitted_runtime
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
    from tests.java.test_source_singleton_array_arguments import singleton_source

    archive = admitted_runtime()
    selected = Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    identity = object_identity(ROOT, selected.parent)
    local = tmp_path / selected.name
    payload = selected.read_bytes()
    assert hashlib.sha256(payload).hexdigest() == identity["sha256"]
    local.write_bytes(payload)
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        program = compile_source(singleton_source(), filename="SingletonArrays.java")
        assert program.managed_runtime
        obj = tmp_path / "singleton.o"
        obj.write_bytes(program.emit_object())
        names = ("zero","one","minimum","maximum")
        arrays = [method_symbol("SingletonArrays",name,"()[I") for name in names]
        order = method_symbol("SingletonArrays","order","()I")
        consume = method_symbol("SingletonArrays","consume","()I")
        discard = method_symbol("SingletonArrays","discard","()V")
        observer = (
            "".join("extern void *"+name+"(void);" for name in arrays)
            +"extern int "+order+"(void);extern int "+consume+"(void);extern void "+discard+"(void);"
            +"extern int "+program.entry_symbol+"(void);"
            "extern long pcc_gc_scheduler_root_count(void);extern long pcc_rt_managed_collect(void);"
            "extern int pcc_rt_managed_identity_equal(void *,void *);extern void pcc_rt_managed_drop(void *);"
            "extern void *pcc_rt_managed_data(void *);extern long pcc_rt_managed_payload_size(void *);"
            "extern long pcc_rt_managed_element_count(void *);"
            "int main(void){long before=pcc_gc_scheduler_root_count();"
            "if("+program.entry_symbol+"()!=42)return 1;long roots=before+1;"
            "if(pcc_gc_scheduler_root_count()!=roots)return 2;"
            "int values[4]={0,1,-2147483647-1,2147483647};"
            "for(int k=0;k<8;k++){void *a[4];"
            +"".join("a["+str(i)+"]="+name+"();" for i,name in enumerate(arrays))
            +"if("+order+"()!=12||pcc_gc_scheduler_root_count()!=roots+4)return 3;"
            "pcc_rt_managed_collect();for(int i=0;i<4;i++){"
            "if(!a[i]||pcc_rt_managed_element_count(a[i])!=1||pcc_rt_managed_payload_size(a[i])!=4)return 4;"
            "if(*(int*)pcc_rt_managed_data(a[i])!=values[i])return 5;"
            "for(int j=0;j<i;j++)if(pcc_rt_managed_identity_equal(a[i],a[j]))return 6;}"
            "for(int i=3;i>=0;i--)pcc_rt_managed_drop(a[i]);"
            +"if("+consume+"()!=7)return 7;"+discard+"();"
            "pcc_rt_managed_collect();if(pcc_gc_scheduler_root_count()!=roots)return 8;}return 0;}"
        )
        evaluator=CEvaluator(backend="self",target_triple=TARGET)
        units=evaluator.compile_translation_units([TranslationUnit("observe.c","observe.c",observer)],
                                                  use_system_cpp=False,use_compile_cache=False)
        executable=tmp_path/"observe-singletons"
        evaluator.emit_executable(units,str(executable),link_args=[str(obj),str(local),str(archive)])
    result=subprocess.run([str(executable)],capture_output=True,timeout=8)
    assert (result.returncode,result.stdout,result.stderr)==(0,b"",b"")
    assert object_identity(ROOT,selected.parent)==identity


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and sys.platform=="linux"
                      and platform.machine()=="x86_64")
def test_nominal_final_fields_native_child_edges_survive_collection(tmp_path, monkeypatch):
    import resource
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from scripts.ci_validation_java_managed import object_identity
    from tests.owned_runtime_c_fixture import admitted_runtime
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
    from tests.java.test_source_managed_reference_calls import NOMINAL_FIELD_SOURCES

    archive = admitted_runtime()
    selected = Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    assert selected.name == "py_shared_managed.o"
    identity = object_identity(ROOT, selected.parent)
    payload = selected.read_bytes()
    assert hashlib.sha256(payload).hexdigest() == identity["sha256"]
    local = tmp_path / selected.name
    local.write_bytes(payload)
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        compilation = compile_sources(NOMINAL_FIELD_SOURCES, entry_class="Box", target=TARGET)
        assert compilation.managed_runtime
        adapter = tmp_path / "java-nominal-fields.o"
        adapter.write_bytes(compilation.emit_object())
        fixture = Path(__file__).with_name("fixtures") / "java_nominal_final_fields.c"
        evaluator = CEvaluator(backend="self", target_triple=TARGET)
        units = evaluator.compile_translation_units(
            [TranslationUnit(fixture.name, str(fixture), fixture.read_text())],
            use_system_cpp=False, use_compile_cache=False,
            cpp_args=["-DNOMINAL_RUN=" + compilation.entry_symbol,
                      "-DNOMINAL_LEAF=" + method_symbol("Leaf", "make", "(I)LLeaf;"),
                      "-DNOMINAL_FRESH=" + method_symbol("Cross", "fresh", "()LCross;"),
                      "-DNOMINAL_ALIAS=" + method_symbol("Cross", "make", "(LLeaf;)LCross;")],
            include_dirs=[str(ROOT/"pcc/runtime/include"), str(ROOT/"utils/fake_libc_include")])
        executable = tmp_path / "observe-nominal-fields"
        evaluator.emit_executable(units, str(executable), link_args=[str(adapter), str(local), str(archive)])
    def limit():
        resource.setrlimit(resource.RLIMIT_AS, (64*1024*1024,64*1024*1024))
    result = subprocess.run([str(executable)], capture_output=True, timeout=8, preexec_fn=limit,
                            env={**os.environ, "PCC_GC_BACKEND": "0"})
    assert object_identity(ROOT, selected.parent) == identity
    assert hashlib.sha256(local.read_bytes()).hexdigest() == identity["sha256"]
    (tmp_path / "observed.stdout.bin").write_bytes(result.stdout)
    (tmp_path / "observed.stderr.bin").write_bytes(result.stderr)
    (tmp_path / "observation.json").write_text(json.dumps({
        "exit_code": result.returncode,
        "stdout_hex": result.stdout.hex(),
        "stderr_hex": result.stderr.hex(),
        "original_source_sha256": {name: hashlib.sha256(source.encode()).hexdigest()
                                     for name, source in NOMINAL_FIELD_SOURCES.items()},
        "object_sha256": hashlib.sha256(adapter.read_bytes()).hexdigest(),
        "executable_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
        "runtime_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "companion": identity,
    }, indent=2))
    assert (result.returncode, result.stdout, result.stderr) == (0,b"",b"")


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and sys.platform=="linux"
                      and platform.machine()=="x86_64")
def test_mixed_managed_fields_native_slot_identity_and_root_cleanup(tmp_path, monkeypatch):
    import resource
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from scripts.ci_validation_java_managed import object_identity
    from tests.owned_runtime_c_fixture import admitted_runtime
    from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
    from tests.java.test_source_managed_reference_calls import MIXED_MANAGED_FIELDS

    archive = admitted_runtime()
    selected = Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    assert selected.name == "py_shared_managed.o"
    identity = object_identity(ROOT, selected.parent)
    payload = selected.read_bytes()
    assert hashlib.sha256(payload).hexdigest() == identity["sha256"]
    local = tmp_path / selected.name
    local.write_bytes(payload)
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        compilation = compile_source(MIXED_MANAGED_FIELDS, filename="Mixed.java", target=TARGET)
        assert compilation.managed_runtime
        adapter = tmp_path / "java-mixed-fields.o"
        adapter.write_bytes(compilation.emit_object())
        fixture = Path(__file__).with_name("fixtures") / "java_mixed_managed_fields.c"
        evaluator = CEvaluator(backend="self", target_triple=TARGET)
        units = evaluator.compile_translation_units(
            [TranslationUnit(fixture.name, str(fixture), fixture.read_text())],
            use_system_cpp=False, use_compile_cache=False,
            cpp_args=["-DMIXED_RUN=" + compilation.entry_symbol,
                      "-DMIXED_ROOT=" + method_symbol("Mixed", "root", "()LMixed;"),
                      "-DMIXED_BASE=" + method_symbol("Mixed", "base", "()LMixed;"),
                      "-DMIXED_FRESH=" + method_symbol("Mixed", "fresh", "(LMixed;)LMixed;")],
            include_dirs=[str(ROOT/"pcc/runtime/include"), str(ROOT/"utils/fake_libc_include")])
        executable = tmp_path / "observe-mixed-fields"
        evaluator.emit_executable(units, str(executable), link_args=[str(adapter), str(local), str(archive)])
    def limit():
        resource.setrlimit(resource.RLIMIT_AS, (64*1024*1024,64*1024*1024))
    result = subprocess.run([str(executable)], capture_output=True, timeout=8, preexec_fn=limit)
    assert object_identity(ROOT, selected.parent) == identity
    assert hashlib.sha256(local.read_bytes()).hexdigest() == identity["sha256"]
    assert (result.returncode, result.stdout, result.stderr) == (0,b"",b"")
