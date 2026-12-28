"""Linux name-only temporary file ABI: checked entropy and caller storage."""
from pathlib import Path
import ast
import subprocess

import pytest

from tests.owned_runtime_c_fixture import runtime_ir, link_c_harness, object_symbols

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/"pcc/runtime/py/freestanding_linux_files.py"


@pytest.mark.parametrize("target",("x86_64-unknown-linux-gnu","aarch64-unknown-linux-gnu"))
def test_tmpnam_exact_owned_abi(tmp_path,target):
    text=runtime_ir(SOURCE,tmp_path/"files.ll",target).read_text()
    assert "define external ptr @tmpnam(ptr " in text
    from pcc.frontends.python.runtime_object_step import emit_runtime_object
    path=tmp_path/"files.o"
    path.write_bytes(emit_runtime_object(text,target,SOURCE.stem))
    symbols=object_symbols(path).stdout
    assert any(line.endswith(" T tmpnam") for line in symbols.splitlines())


def test_tmpnam_candidate_checks_short_entropy_and_does_not_publish_failure():
    tree=ast.parse(SOURCE.read_text())
    tree.body=[node for node in tree.body if isinstance(node,ast.FunctionDef)]
    for node in tree.body:
        node.decorator_list=[]
    calls=[]
    errors=[]
    blocks={}
    next_block=[0]
    def alloc(n):
        next_block[0]+=1
        p=(next_block[0],0)
        blocks[p[0]]=bytearray(n)
        return p
    def ptr_add(p,n):
        return (p[0],p[1]+n)
    def store(p,offset,v):
        blocks[p[0]][p[1]+offset]=v&255
    def load(p,offset):
        if isinstance(p,str):
            return ord(p[offset])
        return blocks[p[0]][p[1]+offset]
    def memcpy(dst,src,n):
        for k in range(n):
            store(dst,k,load(src,k))
    responses=iter((-4,5,8))
    def syscall(number,*args):
        calls.append((number,args[1]))
        result=next(responses)
        if result>0:
            for j in range(result):
                store(args[0],j,j)
        return result
    ns={"i64":int,"c_ptr":object,"stack_alloc":alloc,"ptr_add":ptr_add,
        "load_i8":load,"store_i8":store,"memcpy":memcpy,"cstr":lambda x:x,
        "target_platform_machine":lambda:"x86_64","syscall6":syscall,
        "pcc_errno_set":errors.append,"ptr_is_null":lambda p:p is None,
        "null":lambda:None}
    exec(compile(tree,str(SOURCE),"exec"),ns)
    output=alloc(20)
    assert ns["_tmpnam_candidate"](output)==0
    assert calls==[(318,13),(318,13),(318,8)]
    assert blocks[output[0]][:6]==b"/tmp/p"
    assert blocks[output[0]][19]==0
    assert errors==[]
    blocks[output[0]][:]=b"?"*20
    responses=iter((3,-5))
    assert ns["_tmpnam_candidate"](output)==-1
    assert errors==[5] and blocks[output[0]]==b"?"*20


PROGRAM=r'''
#include <stdio.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <sys/stat.h>
struct named { char name[L_tmpnam]; unsigned char guard; };
int main(void) {
    struct named a={{0}, 73}, b={{0}, 91};
    if (tmpnam(a.name)!=a.name || a.guard!=73 || strlen(a.name)>=L_tmpnam) return 1;
    if (tmpnam(b.name)!=b.name || b.guard!=91 || strlen(b.name)>=L_tmpnam) return 2;
    if (!strcmp(a.name,b.name)) return 3;
    struct stat st;
    if (lstat(a.name,&st)!=-1 || errno!=ENOENT) return 4;
    if (lstat(b.name,&st)!=-1 || errno!=ENOENT) return 5;
    /* tmpnam does not reserve a file. Use exclusive creation when consuming it. */
    int fd=open(a.name,O_WRONLY|O_CREAT|O_EXCL,0600);
    if(fd<0) return 6;
    if(close(fd)||unlink(a.name)) return 7;
    char *static_name=tmpnam(0);
    if(!static_name || strlen(static_name)>=L_tmpnam) return 8;
    if(lstat(static_name,&st)!=-1||errno!=ENOENT) return 9;
    return 0;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",))
def test_tmpnam_native_storage_and_absence(tmp_path,pcc_runtime_archive):
    source=tmp_path/"tmpnam.c"
    source.write_text(PROGRAM)
    output=tmp_path/"tmpnam"
    link_c_harness(source,output,runtime_archive=pcc_runtime_archive)
    result=subprocess.run([str(output)],capture_output=True,timeout=30)
    assert result.returncode==0,(result.returncode,result.stdout,result.stderr)
