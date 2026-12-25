"""Actual admitted shared managed runtime, no stand-in or foreign throw route."""
import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest
from tests.java.test_source_java_catch_unwind import NORMAL, TERMINAL, compilation
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner

ROOT=Path(__file__).resolve().parents[2]
TARGET='x86_64-unknown-linux-gnu'


@pytest.mark.integration
@pytest.mark.xdist_group(name='java-managed-reference')
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get('PCC_RUNTIME_ARCHIVE')) and
                     (os.environ.get('PCC_CI_REQUIRE_JAVA_MANAGED_INPUT') == '1' or bool(os.environ.get('PCC_JAVA_MANAGED_OBJECT'))) and
                     sys.platform=='linux' and platform.machine()=='x86_64')
def test_java_catch_preserves_actual_registered_handle_owners(tmp_path,monkeypatch):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.runtime.shared_managed_build import admit_managed_runtime_artifacts
    from tests.owned_runtime_c_fixture import admitted_runtime
    archive,digest,payload=admit_managed_runtime_artifacts(ROOT/'pcc/runtime',admitted_runtime(),os.environ['PCC_JAVA_MANAGED_OBJECT'],TARGET)
    assert len(digest)==64
    local=tmp_path/'py_shared_managed.o';local.write_bytes(payload)
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        program=compilation();assert program.managed_runtime
        obj=tmp_path/'catch.o';obj.write_bytes(program.emit_object())
        code='''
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
            if(n>=12) return 72;
            long roots=pcc_gc_scheduler_root_count();
            for(int i=0;i<3;++i){
                if(pcc_rt_managed_collect()<0) return 73;
                ENTRY(n);
                if(pcc_gc_scheduler_root_count()!=roots) return 71;
            }
            return 0;
        }
        '''.replace('ENTRY',program.entry_symbol)
        evaluator=CEvaluator(backend='self',target_triple=TARGET)
        units=evaluator.compile_translation_units([TranslationUnit('catch-client.c',None,code)],use_system_cpp=False,use_compile_cache=False,
                    include_dirs=[str(ROOT/'pcc/runtime/include'),str(ROOT/'utils/fake_libc_include')])
        exe=tmp_path/'catch-client';evaluator.emit_executable(units,str(exe),link_args=[str(obj),str(local),str(archive)])
    for i,text in enumerate(NORMAL):
        result=subprocess.run([str(exe),str(i)],capture_output=True,timeout=20,text=True)
        assert (result.returncode,result.stdout,result.stderr)==(0,text*4,'')
    result=subprocess.run([str(exe),str(len(NORMAL))],capture_output=True,timeout=20,text=True)
    assert (result.returncode,result.stdout,result.stderr)==(1,'',TERMINAL)
