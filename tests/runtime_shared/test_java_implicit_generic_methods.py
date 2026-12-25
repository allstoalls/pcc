"""Actual managed contextual Java method inference, existing root/handle ABI only."""
import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest

from tests.java.test_source_implicit_generic_methods import compilation
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner

ROOT=Path(__file__).resolve().parents[2]
TARGET="x86_64-unknown-linux-gnu"


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT") == "1" or
                       bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and
                      sys.platform=="linux" and platform.machine()=="x86_64")
def test_implicit_generic_methods_keep_actual_reference_identity_and_roots(tmp_path,monkeypatch):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.runtime.shared_managed_build import admit_managed_runtime_artifacts
    from tests.owned_runtime_c_fixture import admitted_runtime
    archive,digest,payload=admit_managed_runtime_artifacts(
        ROOT/"pcc/runtime",admitted_runtime(),os.environ["PCC_JAVA_MANAGED_OBJECT"],TARGET)
    assert len(digest)==64
    companion=tmp_path/"py_shared_managed.o";companion.write_bytes(payload)
    with monkeypatch.context() as denied:
        forbid_bytecode_or_external_owner(denied)
        program=compilation()
        target=tmp_path/"implicit-generic.o";target.write_bytes(program.emit_object())
        source="""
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
        units=evaluator.compile_translation_units([TranslationUnit("implicit-generic-client.c",None,source)],
                                                  use_system_cpp=False,use_compile_cache=False,
            include_dirs=[str(ROOT/"pcc/runtime/include"),str(ROOT/"utils/fake_libc_include")])
        exe=tmp_path/"implicit-generic-client"
        evaluator.emit_executable(units,str(exe),link_args=[str(target),str(companion),str(archive)])
    result=subprocess.run([str(exe)],capture_output=True,timeout=20)
    assert (result.returncode,result.stdout,result.stderr)==(0,b"",b"")
