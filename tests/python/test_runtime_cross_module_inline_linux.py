"""Owned Linux x86-64 external TLS import + real pthread qualification.

This tests the opt-in transform; never changes the production target gate.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import subprocess
from unittest.mock import patch

import pytest
from pcc.frontends.python import runtime_cross_module_inline as xinline

ROOT = Path(__file__).resolve().parents[2]
TARGET = 'x86_64-unknown-linux-gnu'
HEADER = f'target triple = "{TARGET}"\n'
PROVIDER = HEADER + '''@xinline_tls = thread_local global i64 37, align 8
@xinline_zero = thread_local global i64 0, align 8
declare ptr @llvm.threadlocal.address.p0(ptr)
define external i64 @xinline_bump(i64 %delta) {
entry:
  %addr = call ptr @llvm.threadlocal.address.p0(ptr @xinline_tls)
  %old = load i64, ptr %addr, align 8
  %new = add i64 %old, %delta
  store i64 %new, ptr %addr, align 8
  ret i64 %new
}
define external i64 @xinline_zero_bump(i64 %delta) {
entry:
  %old = load i64, ptr @xinline_zero, align 8
  %new = add i64 %old, %delta
  store i64 %new, ptr @xinline_zero, align 8
  ret i64 %new
}
define external ptr @xinline_addr() {
entry:
  %addr = call ptr @llvm.threadlocal.address.p0(ptr @xinline_tls)
  ret ptr %addr
}
define external ptr @xinline_zero_addr() {
entry:
  %addr = call ptr @llvm.threadlocal.address.p0(ptr @xinline_zero)
  ret ptr %addr
}
'''
CONSUMER = HEADER + '''declare i64 @xinline_bump(i64)
declare i64 @xinline_zero_bump(i64)
declare ptr @xinline_addr()
declare ptr @xinline_zero_addr()
@xinline_keep = global ptr @xinline_bump, align 8
define external i64 @xinline_step(i64 %delta) {
entry:
  %a = call i64 @xinline_bump(i64 %delta)
  %b = call i64 @xinline_zero_bump(i64 %delta)
  %sum = add i64 %a, %b
  ret i64 %sum
}
define external ptr @xinline_consumer_addr() {
entry:
  %addr = call ptr @xinline_addr()
  ret ptr %addr
}
define external ptr @xinline_consumer_zero_addr() {
entry:
  %addr = call ptr @xinline_zero_addr()
  ret ptr %addr
}
'''
C_HARNESS = r'''#include <pthread.h>
extern _Thread_local long long xinline_tls;
extern _Thread_local long long xinline_zero;
extern long long xinline_bump(long long);
extern long long (*xinline_keep)(long long);
extern long long xinline_step(long long);
extern long long *xinline_addr(void), *xinline_zero_addr(void);
extern long long *xinline_consumer_addr(void), *xinline_consumer_zero_addr(void);
static pthread_mutex_t gate=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t wake=PTHREAD_COND_INITIALIZER;
static int ready,release;
static long long *main_addr,*main_zero;
struct observed { long long delta; long long *addr,*zero; int failed; };
static struct observed rows[2];
static int same_addresses(void) {
    return &xinline_tls==xinline_addr() && &xinline_tls==xinline_consumer_addr() &&
           &xinline_zero==xinline_zero_addr() && &xinline_zero==xinline_consumer_zero_addr();
}
static void *worker(void *arg) {
    struct observed *r=(struct observed *)arg;
    r->addr=&xinline_tls; r->zero=&xinline_zero;
    if (!same_addresses() || r->addr==main_addr || r->zero==main_zero || xinline_tls!=37 || xinline_zero!=0) r->failed=1;
    if (xinline_step(r->delta)!=37+2*r->delta || xinline_tls!=37+r->delta || xinline_zero!=r->delta) r->failed=2;
    if (xinline_keep!=xinline_bump || xinline_keep(3)!=40+r->delta || xinline_tls!=40+r->delta) r->failed=3;
    pthread_mutex_lock(&gate);
    ready+=1; pthread_cond_broadcast(&wake);
    while (!release) pthread_cond_wait(&wake,&gate);
    pthread_mutex_unlock(&gate);
    if (!same_addresses() || xinline_tls!=40+r->delta || xinline_zero!=r->delta) r->failed=4;
    return 0;
}
int main(void) {
    pthread_t first,second; void *a=0,*b=0;
    if(!same_addresses() || xinline_tls!=37 || xinline_zero!=0 || xinline_keep!=xinline_bump) return 1;
    main_addr=&xinline_tls; main_zero=&xinline_zero;
    if(xinline_step(5)!=47 || xinline_tls!=42 || xinline_zero!=5 || xinline_keep(7)!=49) return 2;
    rows[0].delta=11; rows[1].delta=23;
    if(pthread_create(&first,0,worker,&rows[0])) return 3;
    if(pthread_create(&second,0,worker,&rows[1])) return 4;
    pthread_mutex_lock(&gate);
    while(ready!=2) pthread_cond_wait(&wake,&gate);
    /* Both workers are alive and blocked: no address reuse can hide aliasing. */
    if(rows[0].addr==rows[1].addr || rows[0].zero==rows[1].zero) return 5;
    if(xinline_tls!=49 || xinline_zero!=5 || !same_addresses()) return 6;
    release=1; pthread_cond_broadcast(&wake); pthread_mutex_unlock(&gate);
    if(pthread_join(first,&a) || pthread_join(second,&b) || a || b) return 7;
    if(rows[0].failed || rows[1].failed) return 8;
    return same_addresses() && xinline_tls==49 && xinline_zero==5 ? 0 : 9;
}
'''

@pytest.mark.parametrize('imported', (False,True))
@pytest.mark.pcc_gate(platforms=('linux',), machines=('x86_64',),
                      probe=lambda: bool(os.environ.get('PCC_RUNTIME_ARCHIVE')))
@pytest.mark.integration
def test_owned_xinline_external_tls_concurrent_threads(tmp_path, imported):
    from pcc.backend.elf_x86_64 import parse_relocatable, parse_static_executable, STT_TLS, SHF_TLS
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.backend.self_backend_verify import verify_parsed_module
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.ir.optimization.driver import optimize_ir
    from tests.owned_runtime_c_fixture import admitted_runtime
    from scripts.bootstrap_platform import dependency_receipt

    archive=admitted_runtime()
    from pcc.frontends.python.owned_runtime_build import runtime_build_config
    assert runtime_build_config()['threads'] is True
    user=CONSUMER
    if imported:
        table=xinline.cross_module_inline_table({'provider':PROVIDER,'consumer':CONSUMER})
        user,copies=xinline.import_cross_module_definitions(CONSUMER,table,'consumer')
        assert copies==4
        assert '@xinline_keep = global ptr @xinline_bump, align 8' in user
        user=optimize_ir(user,xinline.IMPORT_PASSES)
        # Address identity remains original; all direct helper calls disappear.
        assert '@xinline_keep = global ptr @xinline_bump, align 8' in user
        for helper in ('xinline_bump','xinline_zero_bump','xinline_addr','xinline_zero_addr'):
            assert not any('call ' in line and '@'+helper+'(' in line for line in user.splitlines()), user
        for tls in ('xinline_tls','xinline_zero'):
            assert '@'+tls+' = external thread_local global i64' in user
    verify_parsed_module(parse_self_backend_module(user))
    provider=tmp_path/'provider.o'; consumer=tmp_path/'consumer.o'
    with patch('subprocess.Popen',side_effect=AssertionError('external compiler/linker forbidden')):
        provider.write_bytes(emit_owned_object(PROVIDER,TARGET))
        consumer.write_bytes(emit_owned_object(user,TARGET))
        p=parse_relocatable(provider.read_bytes()); c=parse_relocatable(consumer.read_bytes())
        for tls in ('xinline_tls','xinline_zero'):
            definition=next(s for s in p.symbols if s.name==tls)
            assert definition.type==STT_TLS and definition.section_index!=0
            if imported:
                idx=next(i for i,s in enumerate(c.symbols) if s.name==tls)
                assert c.symbols[idx].type==STT_TLS and c.symbols[idx].section_index==0
                assert {r.type for s in c.sections for r in s.relocations if r.symbol_index==idx}=={22}
        assert not any(s.flags & SHF_TLS for s in c.sections)
        orig=next(i for i,s in enumerate(c.symbols) if s.name=='xinline_bump')
        assert c.symbols[orig].section_index==0
        assert any(r.symbol_index==orig for s in c.sections for r in s.relocations)
        evaluator=CEvaluator(backend='self',target_triple=TARGET)
        (tmp_path/'harness.c').write_text(C_HARNESS)
        units=evaluator.compile_translation_units([TranslationUnit('harness.c',str(tmp_path/'harness.c'),C_HARNESS)],
            use_system_cpp=False,use_compile_cache=False,
            include_dirs=[str(ROOT/'pcc/runtime/include'),str(ROOT/'utils/fake_libc_include')])
        executable=tmp_path/'xinline-threaded'
        with patch.dict(os.environ,{'PCC_RUNTIME_ARCHIVE':str(archive),'PCC_SELF_LINK':'pcc','PCC_SELF_OBJ':'pcc'}):
            evaluator.emit_executable(units,str(executable),link_args=[str(provider),str(consumer),str(archive)])
    assert parse_static_executable(executable.read_bytes())['tls_segments']==1
    dependency_receipt(executable)
    result=subprocess.run([str(executable)],capture_output=True,timeout=10)
    (tmp_path/'observation.json').write_text(json.dumps({'imported':imported,'exit':result.returncode,
        'stdout_hex':result.stdout.hex(),'stderr_hex':result.stderr.hex(),
        'hashes':{str(path.name):hashlib.sha256(path.read_bytes()).hexdigest() for path in (provider,consumer,executable,archive)},
        'provider_ir_sha256':hashlib.sha256(PROVIDER.encode()).hexdigest(),
        'consumer_ir_sha256':hashlib.sha256(user.encode()).hexdigest()},sort_keys=True))
    assert (result.returncode,result.stdout,result.stderr)==(0,b'',b'')
