"""Actual admitted runtime roots, immutable empty list aliases and failures."""
import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest

from tests.java.test_source_collections_empty_list import compilation, EXPECTED
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner

ROOT=Path(__file__).resolve().parents[2]
TARGET="x86_64-unknown-linux-gnu"


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT") == "1" or
                       bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and
                      sys.platform=="linux" and platform.machine()=="x86_64")
def test_empty_singletons_and_actual_mutation_failures_survive_managed_collection(tmp_path,monkeypatch):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.runtime.shared_managed_build import admit_managed_runtime_artifacts
    from tests.owned_runtime_c_fixture import admitted_runtime
    archive,sha,companion=admit_managed_runtime_artifacts(ROOT/"pcc/runtime",admitted_runtime(),
                                                           os.environ["PCC_JAVA_MANAGED_OBJECT"],TARGET)
    assert len(sha)==64
    payload=tmp_path/"py_shared_managed.o";payload.write_bytes(companion)
    with monkeypatch.context() as denied:
        forbid_bytecode_or_external_owner(denied)
        program=compilation();assert program.managed_runtime
        obj=tmp_path/"empty-list.o";obj.write_bytes(program.emit_object())
        source='''
        #include "pcc_shared_managed.h"
        extern void ENTRY(int);
        extern long pcc_gc_scheduler_root_count(void);
        extern long pcc_gc_backend(void);
        extern long pcc_current_thread_id(void);
        extern long pcc_thread_registered(void);
        int main(int argc,char **argv){
            if(argc!=2 || pcc_gc_backend()!=0 || pcc_current_thread_id()<=0 || !pcc_thread_registered()) return 70;
            int n=0;
            for(char *p=argv[1];*p;++p) n=n*10+(*p-'0');
            ENTRY(n);
            if(n!=0) return 72;  /* A failed mutation/read must not return. */
            long roots=pcc_gc_scheduler_root_count();
            for(int i=0;i<3;++i){
                if(pcc_rt_managed_collect()<0) return 73;
                ENTRY(n);
                if(pcc_gc_scheduler_root_count()!=roots) return 71;
            }
            return 0;
        }
        '''.replace('ENTRY',program.entry_symbol)
        evaluator=CEvaluator(backend="self",target_triple=TARGET)
        units=evaluator.compile_translation_units([TranslationUnit("empty-list-client.c",None,source)],
                                                  use_system_cpp=False,use_compile_cache=False,
            include_dirs=[str(ROOT/"pcc/runtime/include"),str(ROOT/"utils/fake_libc_include")])
        exe=tmp_path/"empty-list-client"
        evaluator.emit_executable(units,str(exe),link_args=[str(obj),str(payload),str(archive)])
    for mode,(status,out,error) in enumerate(EXPECTED):
        run=subprocess.run([str(exe),str(mode)],capture_output=True,timeout=20,text=True)
        assert (run.returncode,run.stdout,run.stderr)==(status,out*4 if mode==0 else out,error),(mode,run)
