"""Image literal completion is published only after exact registration."""
from __future__ import annotations
import re
from pathlib import Path
import pytest
from pcc.frontends.python.pipeline import compile_python

def check_initializer(text: str,register: str)->None:
    match=re.search(r"define [^\n]*@_pcc_py_static_literals_[^\n]*\{\n(.*?)\n\}",text,re.S)
    assert match,"initializer not emitted"
    body=match.group(1)
    assert re.search(r"load atomic i32, ptr @\.pcc\.static\.literals\.init\.[\w.]+ acquire, align 4",body)
    assert not re.search(r"\bstore i32 1, ptr @\.pcc\.static\.literals\.init\.",body)
    names=re.findall(r"(%[\w.]+) = call i64(?: \(ptr\))? @"+register+r"\(",body)
    assert names
    checked=dict((value,test) for test,value in re.findall(r"(%[\w.]+) = icmp slt i64 (%[\w.]+), 0",body))
    assert set(checked)==set(names)
    chain=re.findall(r"(%[\w.]+) = or i1 (0|%[\w.]+), (%[\w.]+)",body)
    assert len(chain)==len(names)
    prior="0"
    for (output,left,right),name in zip(chain,names):
        assert left==prior and right==checked[name]
        prior=output
    assert f"br i1 {prior}, label %registration_failed, label %registered" in body
    success=body.split("registered:\n",1)[1].split("registration_failed:",1)[0]
    assert "store atomic i32 1" in success and " release, align 4" in success
    assert body.count("store atomic i32 1")==1
    assert re.search(r"registration_failed:\n\s*call void(?: \(\))? @llvm\.trap\(\)\n\s*unreachable",body)

@pytest.mark.parametrize("target",["x86_64-unknown-linux-gnu","aarch64-unknown-linux-gnu","arm64-apple-darwin","x86_64-pc-windows-msvc"])
@pytest.mark.parametrize("library",[False,True])
def test_static_literal_guard_only_after_admission(tmp_path: Path,monkeypatch,target,library):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES","off")
    src=tmp_path/"admission.py"; out=tmp_path/"admission.ll"
    if library:
        src.write_text('''__pcc_runtime_port__ = True
from pcc.extern import c_abi_export
@c_abi_export("literal_check")
def literal_check(value: str) -> bool:
    return value == "registered"
''')
    else:
        src.write_text('''def main() -> None:
    print("registered", b"literal", 3.25, 123456789012345678901234567890)
main()
''')
    compile_python(str(src),str(out),backend="self",emit_llvm_only=True,target_triple=target,python_library=library)
    check_initializer(out.read_text(),"pcc_gc_pointer_register" if library else "pcc_gc_pointer_register_static_literal")


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_native_emitted_initializer_failure_and_concurrent_admission(tmp_path,monkeypatch):
    """Exercise the actual emitted initializer's machine code with a
    controlled registrar: rejection traps, a suspended first registrar
    cannot advertise ready, and the completed initializer is idempotent.
    The shim stands in for registry results, not the collector itself.
    """
    import shutil
    import subprocess
    from pcc.backend.owned_object_emit import emit_owned_object

    cc=shutil.which("cc")
    if not cc:
        pytest.skip("host C compiler required for the isolated registrar shim")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES","off")
    src=tmp_path/"probe.py";out=tmp_path/"probe.ll"
    src.write_text('def main() -> None:\n    print("native static object", b"literal", 3.25, 123456789012345678901234567890)\nmain()\n')
    target="x86_64-unknown-linux-gnu"
    compile_python(str(src),str(out),backend="self",emit_llvm_only=True,target_triple=target)
    text=out.read_text()
    check_initializer(text,"pcc_gc_pointer_register_static_literal")
    init=re.search(r"define [^\n]*@(_pcc_py_static_literals_[\w.]+)\(\)[^{]*\{\n(.*?)\n\}",text,re.S)
    assert init
    name,body=init.groups()
    literals=re.findall(r"@pcc_gc_pointer_register_static_literal\(ptr (@[.\w]+)\)",body)
    assert literals
    guard=re.search(r"ptr (@\.pcc\.static\.literals\.init\.[\w.]+)",body).group(1)
    # The extracted initializer is copied verbatim. The stand-in literal
    # addresses are never dereferenced by it or by the shim.
    globals_="\n".join(x+" = internal global i8 0" for x in sorted(set(literals)))
    ir='target triple = "x86_64-unknown-linux-gnu"\n'+globals_+"\n"+guard+" = internal global i32 0\n"
    ir+="declare i64 @pcc_gc_pointer_register_static_literal(ptr)\ndeclare void @llvm.trap()\n"
    ir+=f"define internal void @{name}() {{\n{body}\n}}\ndefine void @run_literal_init() {{\nentry:\n  call void @{name}()\n  ret void\n}}\n"
    obj=tmp_path/"init.o";obj.write_bytes(emit_owned_object(ir,target))
    shim=tmp_path/"shim.c"
    shim.write_text(r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <pthread.h>
#include <sched.h>
#include <string.h>
#include <sys/resource.h>
extern void run_literal_init(void);
static atomic_int calls, first_entered, allow_first;
static _Thread_local int first_thread;
static int fail_index=-1;
int64_t pcc_gc_pointer_register_static_literal(void *p){
    (void)p;
    if(first_thread && atomic_exchange(&first_entered,1)==0){
        while(!atomic_load(&allow_first))sched_yield();
    }
    int n=atomic_fetch_add(&calls,1);
    return n==fail_index?-1:1;
}
static void *first(void *arg){(void)arg;first_thread=1;run_literal_init();return NULL;}
static void *second(void *arg){(void)arg;run_literal_init();return NULL;}
int main(int argc,char **argv){
    struct rlimit no_core={0,0};setrlimit(RLIMIT_CORE,&no_core);
    if(argc>1&&strcmp(argv[1],"concurrent")==0){
        pthread_t a,b;
        if(pthread_create(&a,NULL,first,NULL))return 3;
        while(!atomic_load(&first_entered))sched_yield();
        if(pthread_create(&b,NULL,second,NULL))return 4;
        pthread_join(b,NULL);
        int before=atomic_load(&calls);
        atomic_store(&allow_first,1);
        pthread_join(a,NULL);
        printf("accepted_before_second_return=%d\n",before);
        return 0;
    }
    if(argc>1)fail_index=atoi(argv[1]);
    run_literal_init();run_literal_init();
    printf("calls=%d\n",atomic_load(&calls));return 0;
}
''')
    binary=tmp_path/"init"
    linked=subprocess.run([cc,"-std=c11","-pthread","-no-pie",str(obj),str(shim),"-o",str(binary)],
        capture_output=True,text=True,timeout=30)
    assert linked.returncode==0,linked.stderr
    normal=subprocess.run([binary],capture_output=True,text=True,timeout=10)
    assert (normal.returncode,normal.stdout)==(0,f"calls={len(literals)}\n")
    rejected=subprocess.run([binary,"3"],capture_output=True,text=True,timeout=10)
    assert rejected.returncode!=0 and not rejected.stdout
    concurrent=subprocess.run([binary,"concurrent"],capture_output=True,text=True,timeout=10)
    assert (concurrent.returncode,concurrent.stdout)==(0,f"accepted_before_second_return={len(literals)}\n")
