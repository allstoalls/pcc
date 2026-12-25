"""Actual admitted Java managed ABI: a singleton list/iterator owns one element."""
import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest

from pcc.frontends.java.artifact import method_symbol
from tests.java.test_source_collections_singleton_list import compilation,retry_compilation,EXPECTED
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner

ROOT=Path(__file__).resolve().parents[2]
TARGET="x86_64-unknown-linux-gnu"
pytestmark=[pytest.mark.integration,pytest.mark.xdist_group(name="java-managed-reference"),
            pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                                  (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or
                                   bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and
                                  sys.platform=="linux" and platform.machine()=="x86_64")]


def build(tmp_path,monkeypatch,compile_program,source,symbols=()):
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
        program=compile_program();assert program.managed_runtime
        obj=tmp_path/"typed-singleton.o";obj.write_bytes(program.emit_object())
        source=source.replace("ENTRY",program.entry_symbol)
        for label,name,descriptor in symbols:
            key=("SingletonProbe",name,descriptor)
            assert key in program.emitted_class_methods
            source=source.replace(label,method_symbol(*key))
        evaluator=CEvaluator(backend="self",target_triple=TARGET)
        units=evaluator.compile_translation_units([TranslationUnit("typed-singleton-client.c",None,source)],
                                                  use_system_cpp=False,use_compile_cache=False,
            include_dirs=[str(ROOT/"pcc/runtime/include"),str(ROOT/"utils/fake_libc_include")])
        exe=tmp_path/"typed-singleton-client"
        evaluator.emit_executable(units,str(exe),link_args=[str(obj),str(payload),str(archive)])
    return exe


def test_singleton_list_and_iterator_hold_the_same_element_across_real_collection(tmp_path,monkeypatch):
    # Exported returned handles are owned; every successful return is dropped
    # precisely once. Borrowed input handles remain live throughout their own
    # call. No raw payload access or use after dropping any handle.
    symbols=(('MAKE_PAYLOAD','make','(I)LSingletonPayload;'),
             ('WRAP_PAYLOAD','wrap','(LSingletonPayload;)Ljava/util/List;'),
             ('READ_LIST','read','(Ljava/util/List;)LSingletonPayload;'),
             ('ITERATE_LIST','iterate','(Ljava/util/List;)Ljava/util/Iterator;'),
             ('ADVANCE_ITER','advance','(Ljava/util/Iterator;)LSingletonPayload;'),
             ('AVAILABLE_ITER','available','(Ljava/util/Iterator;)Z'),
             ('READ_VALUE','readValue','(LSingletonPayload;)I'))
    source='''
    #include "pcc_shared_managed.h"
    extern void ENTRY(int);
    extern pcc_rt_managed_handle *MAKE_PAYLOAD(int);
    extern pcc_rt_managed_handle *WRAP_PAYLOAD(pcc_rt_managed_handle *);
    extern pcc_rt_managed_handle *READ_LIST(pcc_rt_managed_handle *);
    extern pcc_rt_managed_handle *ITERATE_LIST(pcc_rt_managed_handle *);
    extern pcc_rt_managed_handle *ADVANCE_ITER(pcc_rt_managed_handle *);
    extern _Bool AVAILABLE_ITER(pcc_rt_managed_handle *);
    extern int READ_VALUE(pcc_rt_managed_handle *);
    extern long pcc_gc_scheduler_root_count(void);
    extern long pcc_gc_backend(void);
    extern long pcc_current_thread_id(void);
    extern long pcc_thread_registered(void);

    static int owners(void){
        ENTRY(0); /* Warm the real Java class/static roots first. */
        long roots=pcc_gc_scheduler_root_count();
        for(int n=0;n<4;n++){
            int expected=1000+n;
            pcc_rt_managed_handle *original=MAKE_PAYLOAD(expected);
            if(!original || pcc_gc_scheduler_root_count()!=roots+1) return 81;
            pcc_rt_managed_handle *list=WRAP_PAYLOAD(original);
            if(!list || pcc_gc_scheduler_root_count()!=roots+2) return 82;
            pcc_rt_managed_handle *alias=READ_LIST(list);
            if(!alias || !pcc_rt_managed_identity_equal(original,alias) || READ_VALUE(alias)!=expected ||
               pcc_gc_scheduler_root_count()!=roots+3) return 83;
            pcc_rt_managed_drop(alias); alias=0;
            pcc_rt_managed_drop(original); original=0;
            if(pcc_gc_scheduler_root_count()!=roots+1 || pcc_rt_managed_collect()<0) return 84;
            /* At this point only the list's typed element edge retains it. */
            alias=READ_LIST(list);
            if(!alias || READ_VALUE(alias)!=expected || pcc_gc_scheduler_root_count()!=roots+2) return 85;
            pcc_rt_managed_drop(alias); alias=0;
            pcc_rt_managed_handle *iterator=ITERATE_LIST(list);
            if(!iterator || !AVAILABLE_ITER(iterator) || pcc_gc_scheduler_root_count()!=roots+2) return 86;
            pcc_rt_managed_drop(list); list=0;
            if(pcc_gc_scheduler_root_count()!=roots+1 || pcc_rt_managed_collect()<0) return 87;
            /* The list owner is gone; the iterator's own edge retains it. */
            alias=ADVANCE_ITER(iterator);
            if(!alias || READ_VALUE(alias)!=expected || AVAILABLE_ITER(iterator) ||
               pcc_gc_scheduler_root_count()!=roots+2) return 88;
            pcc_rt_managed_drop(iterator); iterator=0;
            if(pcc_gc_scheduler_root_count()!=roots+1 || pcc_rt_managed_collect()<0 || READ_VALUE(alias)!=expected) return 89;
            pcc_rt_managed_drop(alias); alias=0;
            if(pcc_rt_managed_collect()<0 || pcc_gc_scheduler_root_count()!=roots) return 90;
        }
        return 0;
    }
    int main(int argc,char **argv){
        if(argc!=2 || pcc_gc_backend()!=0 || pcc_current_thread_id()<=0 || !pcc_thread_registered()) return 70;
        if(argv[1][0]=='o') return owners();
        int n=0;for(char *p=argv[1];*p;++p) n=n*10+(*p-'0');
        ENTRY(n);
        if(n!=0) return 72; /* A terminal mutation must not return. */
        long roots=pcc_gc_scheduler_root_count();
        for(int i=0;i<3;i++){
            if(pcc_rt_managed_collect()<0) return 73;
            ENTRY(n);
            if(pcc_gc_scheduler_root_count()!=roots) return 71;
        }
        return 0;
    }
    '''
    exe=build(tmp_path,monkeypatch,compilation,source,symbols)
    for mode,(status,out,error) in enumerate(EXPECTED):
        seen=subprocess.run([str(exe),str(mode)],capture_output=True,text=True,timeout=20)
        assert (seen.returncode,seen.stdout,seen.stderr)==(status,out*4 if mode==0 else out,error),(mode,seen)
    seen=subprocess.run([str(exe),"owners"],capture_output=True,text=True,timeout=20)
    assert (seen.returncode,seen.stdout,seen.stderr)==(0,"42\n","")


def test_actual_managed_throwing_consumer_does_not_consume_singleton_iterator(tmp_path,monkeypatch):
    source='''
    #include "pcc_shared_managed.h"
    extern int ENTRY(void);
    extern long pcc_gc_scheduler_root_count(void);
    int main(void){
        if(ENTRY()!=42) return 1;
        long roots=pcc_gc_scheduler_root_count();
        for(int i=0;i<3;i++){
            if(pcc_rt_managed_collect()<0 || ENTRY()!=42 || pcc_gc_scheduler_root_count()!=roots) return 2;
        }
        return 0;
    }
    '''
    exe=build(tmp_path,monkeypatch,retry_compilation,source)
    result=subprocess.run([str(exe)],capture_output=True,timeout=20)
    assert (result.returncode,result.stdout,result.stderr)==(0,b"",b"")
