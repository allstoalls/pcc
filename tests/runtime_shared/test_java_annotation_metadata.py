"""Real owned annotated ordinary method: no JUnit runner, reflection or stub."""
import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest

from tests.java.test_source_annotation_metadata import (
    ANNOTATED_EXEC_SOURCE, compiled_program, decode_artifact, pinned_packet, TEST,
)
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner

ROOT=Path(__file__).resolve().parents[2]
TARGET="x86_64-unknown-linux-gnu"


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT") == "1" or
                       bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and
                      bool(os.environ.get("PCC_JAVA_ANNOTATION_PACKET")) and
                      sys.platform=="linux" and platform.machine()=="x86_64")
def test_annotated_method_explicit_native_call_and_retained_executable_metadata(tmp_path,monkeypatch):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.runtime.shared_managed_build import admit_managed_runtime_artifacts
    from tests.owned_runtime_c_fixture import admitted_runtime

    standard,declarations=pinned_packet()
    archive,digest,payload=admit_managed_runtime_artifacts(
        ROOT/"pcc/runtime",admitted_runtime(),os.environ["PCC_JAVA_MANAGED_OBJECT"],TARGET)
    assert len(digest)==64
    companion=tmp_path/"py_shared_managed.o";companion.write_bytes(payload)
    with monkeypatch.context() as denied:
        forbid_bytecode_or_external_owner(denied)
        program=compiled_program({"Probe.java":ANNOTATED_EXEC_SOURCE},declarations,standard)
        [member]=decode_artifact(program)["members"]
        assert member["annotations"]==[{"type":TEST,"retention":"RUNTIME","arguments":[]}]
        obj=tmp_path/"annotation.o";obj.write_bytes(program.emit_object())
        code="""
        #include "pcc_shared_managed.h"
        extern int ENTRY(void);
        extern long pcc_gc_scheduler_root_count(void);
        extern long pcc_gc_backend(void);
        extern long pcc_current_thread_id(void);
        extern long pcc_thread_registered(void);
        int main(void){
          if(pcc_gc_backend()!=0 || pcc_current_thread_id()<=0 || !pcc_thread_registered()) return 70;
          if(ENTRY()!=42) return 72;
          long roots=pcc_gc_scheduler_root_count();
          for(int i=0;i<3;i++){
            if(pcc_rt_managed_collect()<0) return 73;
            if(ENTRY()!=42) return 72;
            if(pcc_gc_scheduler_root_count()!=roots) return 71;
          }
          return 0;
        }
        """.replace("ENTRY",program.entry_symbol)
        evaluator=CEvaluator(backend="self",target_triple=TARGET)
        units=evaluator.compile_translation_units([TranslationUnit("metadata-client.c",None,code)],
            use_system_cpp=False,use_compile_cache=False,
            include_dirs=[str(ROOT/"pcc/runtime/include"),str(ROOT/"utils/fake_libc_include")])
        exe=tmp_path/"metadata-client"
        evaluator.emit_executable(units,str(exe),link_args=[str(obj),str(companion),str(archive)])
    # Retention through actual owned link, independent of a runtime reflection
    # consumer. The normal typed Java source directly invokes the annotated
    # method; metadata is not used to discover or execute a JUnit test.
    assert exe.read_bytes().count(program.annotation_bytes)==1
    result=subprocess.run([str(exe)],capture_output=True,timeout=20)
    (tmp_path/"native.stdout.bin").write_bytes(result.stdout)
    (tmp_path/"native.stderr.bin").write_bytes(result.stderr)
    assert (result.returncode,result.stdout,result.stderr)==(0,b"annotation-body\n"*4,b"")
