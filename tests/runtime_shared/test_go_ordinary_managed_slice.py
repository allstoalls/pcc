"""Real native ordinary Go caller with matching managed carrier/companion."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
TARGET = "x86_64-unknown-linux-gnu"


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and
                      sys.platform=="linux" and platform.machine()=="x86_64")
def test_go_ordinary_managed_slice_native(tmp_path, monkeypatch):
    import resource
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.frontends.go.lowering import function_symbol
    from scripts.ci_validation_java_managed import object_identity
    from tests.go.test_go_ordinary_managed_slice import (
        PRODUCER, CONSUMER, CACHE, compile_component, compile_cache, locked_inputs,
    )
    from tests.owned_runtime_c_fixture import admitted_runtime

    archive=admitted_runtime()
    selected=Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    identity=object_identity(ROOT, selected.parent)
    payload=selected.read_bytes()
    assert hashlib.sha256(payload).hexdigest()==identity["sha256"]
    local=tmp_path/selected.name
    local.write_bytes(payload)
    with monkeypatch.context() as patch:
        def forbidden(*args,**kwargs):
            pytest.fail("ordinary Go carrier attempted external ownership")
        patch.setattr(subprocess,"Popen",forbidden)
        generic,generic_symbol=compile_component()
        cache,cache_symbol,cpuid=compile_cache()
        generic_obj,cache_obj,cpu_obj=(tmp_path/name for name in ("generic.o","cache.o","cpuid.o"))
        generic_obj.write_bytes(emit_owned_object(str(generic),TARGET))
        cache_obj.write_bytes(emit_owned_object(str(cache),TARGET))
        cpu_obj.write_bytes(cpuid)
        fixture=Path(__file__).with_name("fixtures")/"go_ordinary_managed_slice.c"
        evaluator=CEvaluator(backend="self",target_triple=TARGET)
        units=evaluator.compile_translation_units(
            [TranslationUnit(fixture.name,str(fixture),fixture.read_text())],
            use_system_cpp=False,use_compile_cache=False,
            cpp_args=["-DOBSERVE="+generic_symbol,"-DCACHE="+cache_symbol,
                      "-DCPUID="+function_symbol("cpuid","internal/cpu")],
            include_dirs=[str(ROOT/"pcc/runtime/include"),str(ROOT/"utils/fake_libc_include")])
        # The owned C executable route provides actual ordinary runtime startup;
        # never link the managed slice through Go's bare syscall-only _start.
        executable=tmp_path/"observe-ordinary-go-slice"
        evaluator.emit_executable(units,str(executable),
            link_args=[str(generic_obj),str(cache_obj),str(cpu_obj),str(local),str(archive)])
    cpus=os.sched_getaffinity(0)
    assert cpus
    def limit():
        os.sched_setaffinity(0,{min(cpus)})
        resource.setrlimit(resource.RLIMIT_AS,(64*1024*1024,64*1024*1024))
    args=[(),("negative",),("high",),("zero",)]
    results=[subprocess.run([str(executable),*arg],capture_output=True,timeout=10,preexec_fn=limit)
             for arg in args]
    assert object_identity(ROOT,selected.parent)==identity
    assert hashlib.sha256(local.read_bytes()).hexdigest()==identity["sha256"]
    digest=lambda b:hashlib.sha256(b).hexdigest()
    (tmp_path/"observation.json").write_text(json.dumps({
        "results":[{"argv":arg,"status":res.returncode,"stdout":res.stdout.hex(),"stderr":res.stderr.hex()}
                   for arg,res in zip(args,results)],
        "go_source_sha256":[digest(value.encode()) for value in (PRODUCER,CONSUMER,CACHE)],
        "original_cpu_source_sha256":[digest(value) for value in locked_inputs()],
        "objects_sha256":{path.name:digest(path.read_bytes()) for path in (generic_obj,cache_obj,cpu_obj)},
        "executable_sha256":digest(executable.read_bytes()),"runtime_sha256":digest(archive.read_bytes()),
        "companion":identity,"selected_cpu":min(cpus),
    },indent=2))
    first,*bad=results
    assert (first.returncode,first.stdout,first.stderr)==(0,b"",b"")
    for result,index,length in zip(bad,(-1,1,0),(1,1,0)):
        assert (result.returncode,result.stdout)==(2,b"")
        expected=f"panic: runtime error: index out of range [{index}]"
        if index>=0:
            expected+=f" with length {length}"
        assert result.stderr==(expected+"\n").encode()


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and
                      sys.platform=="linux" and platform.machine()=="x86_64")
def test_locked_bytealg_make_no_zero_ordinary_consumer_native(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from scripts.ci_validation_java_managed import object_identity
    from tests.go.test_go_ordinary_managed_slice import BYTEALG, BYTEALG_CONSUMER, compile_bytealg_component
    from tests.owned_runtime_c_fixture import admitted_runtime

    archive=admitted_runtime()
    selected=Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    identity=object_identity(ROOT,selected.parent)
    payload=selected.read_bytes()
    assert hashlib.sha256(payload).hexdigest()==identity["sha256"]
    local=tmp_path/selected.name
    local.write_bytes(payload)
    with monkeypatch.context() as denied:
        def forbidden(*args,**kwargs):
            pytest.fail("ordinary Go byte owner attempted an external compiler")
        denied.setattr(subprocess,"Popen",forbidden)
        module, symbol, binding, obj=compile_bytealg_component()
        consumer_obj=tmp_path/"consumer.o"
        producer_obj=tmp_path/"bytealg.o"
        consumer_obj.write_bytes(emit_owned_object(str(module),TARGET))
        producer_obj.write_bytes(obj)
        assert hashlib.sha256(obj).hexdigest()==binding.object_sha256
        fixture=Path(__file__).with_name("fixtures")/"go_bytealg_make_no_zero.c"
        evaluator=CEvaluator(backend="self",target_triple=TARGET)
        units=evaluator.compile_translation_units(
            [TranslationUnit(fixture.name,str(fixture),fixture.read_text())],
            use_system_cpp=False,use_compile_cache=False,
            cpp_args=["-DOBSERVE="+symbol,"-DMAKE="+binding.symbol],
            include_dirs=[str(ROOT/"pcc/runtime/include"),str(ROOT/"utils/fake_libc_include")])
        executable=tmp_path/"observe-make-no-zero"
        evaluator.emit_executable(units,str(executable),
            link_args=[str(consumer_obj),str(producer_obj),str(local),str(archive)])
    results=[subprocess.run([str(executable),*arg],capture_output=True,timeout=10)
             for arg in ((),("negative",),("x-limit",),("low",),("high",),("zero",))]
    assert object_identity(ROOT,selected.parent)==identity
    assert hashlib.sha256(local.read_bytes()).hexdigest()==identity["sha256"]
    digest=lambda b:hashlib.sha256(b).hexdigest()
    (tmp_path/"bytealg-observation.json").write_text(json.dumps({
        "original_sha256":digest(BYTEALG.read_bytes()),
        "consumer_source_sha256":digest(BYTEALG_CONSUMER.encode()),
        "producer_obj_sha256":digest(producer_obj.read_bytes()),
        "consumer_obj_sha256":digest(consumer_obj.read_bytes()),
        "executable_sha256":digest(executable.read_bytes()),
        "runtime_sha256":digest(archive.read_bytes()),"companion":identity,
        "results":[{"status":r.returncode,"stdout":r.stdout.hex(),"stderr":r.stderr.hex()} for r in results],
    },indent=2))
    first,*bad=results
    assert (first.returncode,first.stdout,first.stderr)==(0,b"",b"")
    for result,error in zip(bad, (
        b"makeslice: len out of range", b"makeslice: len out of range", b"index out of range [-1]",
        b"index out of range [1] with length 1", b"index out of range [0] with length 0",
    )):
        assert (result.returncode,result.stdout,result.stderr)==(
            2,b"",b"panic: runtime error: "+error+b"\n")


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and
                      sys.platform=="linux" and platform.machine()=="x86_64")
def test_locked_full_byte_compare_ordinary_native(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from scripts.ci_validation_java_managed import object_identity
    from tests.go.test_go_ordinary_managed_slice import (COMPARE_CONSUMER, COMPARE_NIL_LEFT,
        COMPARE_NIL_RIGHT, COMPARE_NIL_BOTH, compile_compare_component)
    from tests.owned_runtime_c_fixture import admitted_runtime
    archive=admitted_runtime(); selected=Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    identity=object_identity(ROOT,selected.parent)
    local=tmp_path/selected.name; local.write_bytes(selected.read_bytes())
    assert hashlib.sha256(local.read_bytes()).hexdigest()==identity["sha256"]
    names=("ObserveCompare","ObserveNilLeft","ObserveNilRight","ObserveNilBoth")
    sources=(COMPARE_CONSUMER,COMPARE_NIL_LEFT,COMPARE_NIL_RIGHT,COMPARE_NIL_BOTH)
    definitions=("OBSERVE","NIL_LEFT","NIL_RIGHT","NIL_BOTH")
    with monkeypatch.context() as denied:
        def forbidden(*args,**kwargs):
            pytest.fail("ordinary Go compare attempted an external compiler")
        denied.setattr(subprocess,"Popen",forbidden)
        objects=[]; macros=[]; native=None
        for source,name,macro in zip(sources,names,definitions):
            module,symbol,make,make_obj,compare,compare_obj=compile_compare_component(source,function=name)
            path=tmp_path/(name+".o");path.write_bytes(emit_owned_object(str(module),TARGET));objects.append(path)
            macros.append("-D"+macro+"="+symbol)
            if native is None:
                native=(make,make_obj,compare,compare_obj)
            else:
                assert native==(make,make_obj,compare,compare_obj)
        make,make_obj,compare,compare_obj=native
        for binding,payload,name in ((make,make_obj,"MAKE"),(compare,compare_obj,"COMPARE")):
            assert hashlib.sha256(payload).hexdigest()==binding.object_sha256
            path=tmp_path/(name+".o");path.write_bytes(payload);objects.append(path);macros.append("-D"+name+"="+binding.symbol)
        fixture=Path(__file__).with_name("fixtures")/"go_full_byte_compare.c"
        evaluator=CEvaluator(backend="self",target_triple=TARGET)
        units=evaluator.compile_translation_units([TranslationUnit(fixture.name,str(fixture),fixture.read_text())],
            use_system_cpp=False,use_compile_cache=False,cpp_args=macros,
            include_dirs=[str(ROOT/"pcc/runtime/include"),str(ROOT/"utils/fake_libc_include")])
        executable=tmp_path/"observe-full-byte-compare"
        evaluator.emit_executable(units,str(executable),link_args=[*(str(path) for path in objects),str(local),str(archive)])
    argv=((),("a",),("b",),("s",),("t",))
    results=[subprocess.run([str(executable),*args],capture_output=True,timeout=10) for args in argv]
    assert object_identity(ROOT,selected.parent)==identity
    digest=lambda b:hashlib.sha256(b).hexdigest()
    (tmp_path/"compare-native-observation.json").write_text(json.dumps({
        "objects":{path.name:digest(path.read_bytes()) for path in objects},
        "original_declaration":compare.source_sha256,"original_assembly":compare.assembly_sha256,
        "sources":[digest(source.encode()) for source in sources],"runtime_sha256":digest(archive.read_bytes()),
        "companion":identity,"binary_sha256":digest(executable.read_bytes()),
        "results":[{"argv":args,"status":row.returncode,"stdout":row.stdout.hex(),"stderr":row.stderr.hex()}
                  for args,row in zip(argv,results)]},indent=2))
    first,*bad=results
    assert (first.returncode,first.stdout,first.stderr)==(0,b"",b"")
    for row,error in zip(bad,(b"makeslice: len out of range",b"makeslice: len out of range",
            b"index out of range [1] with length 1",b"index out of range [1] with length 1")):
        assert (row.returncode,row.stdout,row.stderr)==(2,b"",b"panic: runtime error: "+error+b"\n")


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and
                      sys.platform=="linux" and platform.machine()=="x86_64")
def test_locked_full_byte_count_ordinary_native(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from scripts.ci_validation_java_managed import object_identity
    from tests.go.test_go_byte_count import COUNT_CONSUMER, COUNT_NIL, COUNT_BAD, compile_count_component
    from tests.owned_runtime_c_fixture import admitted_runtime
    archive=admitted_runtime()
    selected=Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    identity=object_identity(ROOT,selected.parent)
    local=tmp_path/selected.name;local.write_bytes(selected.read_bytes())
    assert hashlib.sha256(local.read_bytes()).hexdigest()==identity["sha256"]
    names=("ObserveCount","ObserveCountNil","ObserveCountBad")
    sources=(COUNT_CONSUMER,COUNT_NIL,COUNT_BAD)
    definitions=("OBSERVE","NIL_COUNT","BAD_COUNT")
    with monkeypatch.context() as denied:
        def forbidden(*args,**kwargs):
            pytest.fail("ordinary Go Count attempted an external compiler")
        denied.setattr(subprocess,"Popen",forbidden)
        objects=[];macros=[];native=None
        for source,name,macro in zip(sources,names,definitions):
            module,symbol,make,make_obj,count,count_obj=compile_count_component(source,function=name)
            path=tmp_path/(name+".o");path.write_bytes(emit_owned_object(str(module),TARGET));objects.append(path)
            macros.append("-D"+macro+"="+symbol)
            if native is None:
                native=(make,make_obj,count,count_obj)
            else:
                assert native==(make,make_obj,count,count_obj)
        make,make_obj,count,count_obj=native
        for binding,payload,name in ((make,make_obj,"MAKE"),(count,count_obj,"COUNT")):
            assert hashlib.sha256(payload).hexdigest()==binding.object_sha256
            path=tmp_path/(name+".o");path.write_bytes(payload);objects.append(path);macros.append("-D"+name+"="+binding.symbol)
        fixture=Path(__file__).with_name("fixtures")/"go_full_byte_count.c"
        evaluator=CEvaluator(backend="self",target_triple=TARGET)
        units=evaluator.compile_translation_units([TranslationUnit(fixture.name,str(fixture),fixture.read_text())],
            use_system_cpp=False,use_compile_cache=False,cpp_args=macros,
            include_dirs=[str(ROOT/"pcc/runtime/include"),str(ROOT/"utils/fake_libc_include")])
        executable=tmp_path/"observe-full-byte-count"
        evaluator.emit_executable(units,str(executable),link_args=[*(str(path) for path in objects),str(local),str(archive)])
    argv=((),("a",),("b",),("c",))
    results=[subprocess.run([str(executable),*args],capture_output=True,timeout=10) for args in argv]
    assert object_identity(ROOT,selected.parent)==identity
    digest=lambda b:hashlib.sha256(b).hexdigest()
    (tmp_path/"count-native-observation.json").write_text(json.dumps({
        "objects":{path.name:digest(path.read_bytes()) for path in objects},
        "original_declaration":count.source_sha256,"original_assembly":count.assembly_sha256,
        "sources":[digest(source.encode()) for source in sources],"runtime_sha256":digest(archive.read_bytes()),
        "companion":identity,"binary_sha256":digest(executable.read_bytes()),
        "results":[{"argv":args,"status":row.returncode,"stdout":row.stdout.hex(),"stderr":row.stderr.hex()}
                   for args,row in zip(argv,results)]},indent=2))
    first,*bad=results
    assert (first.returncode,first.stdout,first.stderr)==(0,b"",b"")
    for row,error in zip(bad,(b"makeslice: len out of range",b"index out of range [1] with length 1",b"index out of range [-1]")):
        assert (row.returncode,row.stdout,row.stderr)==(2,b"",b"panic: runtime error: "+error+b"\n")


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and
                      sys.platform=="linux" and platform.machine()=="x86_64")
def test_exact_full_byte_equal_ordinary_native(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.frontends.go.lowering import function_symbol
    from scripts.ci_validation_java_managed import object_identity
    from tests.go.test_go_byte_equal import EQUAL_CONSUMER,EQUAL_NIL_LEFT,EQUAL_NIL_RIGHT,EQUAL_NIL_BOTH,EQUAL_SOURCE_SHA256,compile_equal_component
    from tests.owned_runtime_c_fixture import admitted_runtime
    archive=admitted_runtime();selected=Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    identity=object_identity(ROOT,selected.parent)
    local=tmp_path/selected.name;local.write_bytes(selected.read_bytes())
    assert hashlib.sha256(local.read_bytes()).hexdigest()==identity["sha256"]
    names=("ObserveEqual","ObserveEqualNilLeft","ObserveEqualNilRight","ObserveEqualNilBoth")
    sources=(EQUAL_CONSUMER,EQUAL_NIL_LEFT,EQUAL_NIL_RIGHT,EQUAL_NIL_BOTH)
    digest=lambda b:hashlib.sha256(b).hexdigest()
    binaries=[];object_hashes={};native=None
    with monkeypatch.context() as denied:
        def forbidden(*args,**kwargs):
            pytest.fail("ordinary Go Equal attempted an external compiler")
        denied.setattr(subprocess,"Popen",forbidden)
        for mode,(name,source) in enumerate(zip(names,sources)):
            module,symbol,make,make_obj,compare,compare_obj=compile_equal_component(source,function=name)
            path=tmp_path/(name+".o");path.write_bytes(emit_owned_object(str(module),TARGET))
            object_hashes[path.name]=digest(path.read_bytes())
            if native is None:
                native=(make,make_obj,compare,compare_obj)
                for binding,payload,native_name in ((make,make_obj,"MAKE"),(compare,compare_obj,"COMPARE")):
                    assert digest(payload)==binding.object_sha256
                    obj=tmp_path/(native_name+".o");obj.write_bytes(payload);object_hashes[obj.name]=digest(payload)
            else:
                assert native==(make,make_obj,compare,compare_obj)
            assert compare.object_sha256=="60e046563c898778d5775d901f0878ccd308190f83810b33390f9f9147a84b6b"
            equal=function_symbol("Equal","internal/bytealg")
            fixture=Path(__file__).with_name("fixtures")/"go_full_byte_equal.c"
            evaluator=CEvaluator(backend="self",target_triple=TARGET)
            units=evaluator.compile_translation_units([TranslationUnit(fixture.name,str(fixture),fixture.read_text())],
                use_system_cpp=False,use_compile_cache=False,cpp_args=["-DPCC_EQUAL_MODE="+str(mode),"-DOBSERVE="+symbol,
                    "-DMAKE="+make.symbol,"-DEQUAL="+equal],
                include_dirs=[str(ROOT/"pcc/runtime/include"),str(ROOT/"utils/fake_libc_include")])
            executable=tmp_path/name
            evaluator.emit_executable(units,str(executable),link_args=[str(path),str(tmp_path/"MAKE.o"),
                str(tmp_path/"COMPARE.o"),str(local),str(archive)])
            binaries.append(executable)
    results=[subprocess.run([str(binary)],capture_output=True,timeout=10) for binary in binaries]
    assert object_identity(ROOT,selected.parent)==identity
    (tmp_path/"equal-native-observation.json").write_text(json.dumps({
        "objects":object_hashes,"original_source":EQUAL_SOURCE_SHA256,
        "compare_source_sha256":compare.source_sha256,"compare_assembly_sha256":compare.assembly_sha256,
        "consumer_sha256":[digest(source.encode()) for source in sources],"runtime_sha256":digest(archive.read_bytes()),
        "companion":identity,"binaries":{path.name:digest(path.read_bytes()) for path in binaries},
        "results":[{"status":row.returncode,"stdout":row.stdout.hex(),"stderr":row.stderr.hex()} for row in results]},indent=2))
    assert all((row.returncode,row.stdout,row.stderr)==(0,b"",b"") for row in results),results
