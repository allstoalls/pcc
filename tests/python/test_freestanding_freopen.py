"""Named-path C stream reassociation preserves FILE identity and ownership."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import runtime_ir, object_symbols, link_c_harness

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/"pcc/runtime/py/freestanding_stdio.py"


@pytest.mark.parametrize("target",(
    "x86_64-unknown-linux-gnu","aarch64-unknown-linux-gnu",
    "arm64-apple-darwin","x86_64-pc-windows-msvc",
))
def test_freopen_owned_abi(tmp_path,target):
    text=runtime_ir(SOURCE,tmp_path/"stdio.ll",target).read_text()
    assert "define external ptr @freopen(ptr " in text
    from pcc.frontends.python.runtime_object_step import emit_runtime_object
    obj=tmp_path/"stdio.o"
    obj.write_bytes(emit_runtime_object(text,target,SOURCE.stem))
    assert any(line.endswith(" T freopen") or line.endswith(" T _freopen")
               for line in object_symbols(obj).stdout.splitlines())


PROGRAM=r'''
#include <stdio.h>
#include <string.h>
#include <fcntl.h>
#include <errno.h>
#include <unistd.h>

static int check(const char *path,const char *want) {
    FILE *f=fopen(path,"r");
    char text[32]={0};
    if(!f)return 0;
    size_t n=fread(text,1,sizeof(text)-1,f);
    return fclose(f)==0 && n==strlen(want) && !strcmp(text,want);
}
int main(int argc,char **argv) {
    if(argc!=6)return 1;
    FILE *f=fopen(argv[1],"w");
    if(!f||fprintf(f,"first")!=5)return 2;
    if(freopen(argv[2],"w+",f)!=f)return 3;
    if(!check(argv[1],"first")||fprintf(f,"second")!=6||fseek(f,0,SEEK_SET))return 4;
    if(fgetc(f)!='s'||ungetc('X',f)!='X')return 5;
    if(freopen(argv[1],"rb",f)!=f||fgetc(f)!='f'||feof(f)||ferror(f))return 6;
    if(fclose(f)||!check(argv[2],"second"))return 7;
    /* Failure closes the previous association and does not fabricate a FILE. */
    f=fopen(argv[1],"r");
    if(!f)return 8;
    int fd=fileno(f);
    if(freopen(argv[4],"r",f)!=NULL)return 9;
    if(fcntl(fd,F_GETFD)!=-1||errno!=EBADF)return 10;
    /* Same standard FILE storage is retained, new buffered writes flush, and
       fclose releases only the newly owned descriptor/buffer. */
    FILE *original=stdout;
    if(freopen(argv[3],"w",stdout)!=original||stdout!=original)return 11;
    if(printf("redirected")!=10||fflush(NULL)||!check(argv[3],"redirected")||fclose(stdout))return 12;
    if(!check(argv[3],"redirected"))return 13;
    FILE *input=stdin;
    if(freopen(argv[5],"w",stdin)!=input||stdin!=input)return 14;
    if(fprintf(stdin,"new-input")!=9||fflush(NULL)||!check(argv[5],"new-input")||fclose(stdin))return 15;
    return 0;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux","darwin"))
def test_freopen_owned_file_and_standard_stream(tmp_path,pcc_runtime_archive):
    source=tmp_path/"reopen.c"
    source.write_text(PROGRAM)
    output=tmp_path/"reopen"
    link_c_harness(source,output,runtime_archive=pcc_runtime_archive)
    run=subprocess.run([str(output),str(tmp_path/"first"),str(tmp_path/"second"),
        str(tmp_path/"redirected"),str(tmp_path/"missing"/"file"),str(tmp_path/"input") ],capture_output=True,timeout=30)
    assert run.returncode==0,(run.returncode,run.stdout,run.stderr)
