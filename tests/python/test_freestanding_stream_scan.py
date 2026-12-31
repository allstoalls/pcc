"""Owned token input and one-byte pushback without seeking or draining."""
from pathlib import Path
import re
import subprocess
import sys

import pytest

from tests.owned_runtime_c_fixture import runtime_ir, object_symbols, link_c_harness

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/"pcc/runtime/py/freestanding_stdio.py"


@pytest.mark.parametrize("target",(
    "x86_64-unknown-linux-gnu","aarch64-unknown-linux-gnu",
    "arm64-apple-darwin","x86_64-pc-windows-msvc",
))
def test_stream_scanner_exact_abi_and_owned_object(tmp_path,target):
    text=runtime_ir(SOURCE,tmp_path/"stdio.ll",target).read_text()
    for symbol,ret,args in (
        ("ungetc","i32",["i32","ptr"]),("feof","i32",["ptr"]),
        ("clearerr","void",["ptr"]),("fscanf","i32",["ptr","ptr","..."]),
        ("vfscanf","i32",["ptr","ptr","ptr"]),
    ):
        match=re.search(r"^define (?:external )?"+ret+" @"+symbol+r"\(([^\n]*)\)",text,re.M)
        assert match,symbol
        assert [arg.strip().split()[0] for arg in match[1].split(",")]==args
    from pcc.frontends.python.runtime_object_step import emit_runtime_object
    obj=tmp_path/"stdio.o"
    obj.write_bytes(emit_runtime_object(text,target,SOURCE.stem))
    names=object_symbols(obj).stdout.splitlines()
    assert any(line.endswith(" T fscanf") or line.endswith(" T _fscanf") for line in names)


def test_pushback_reserves_existing_flag_bits():
    from pcc.runtime.freestanding_abi_spec import ABI_SPEC as a
    mask=a["stdio.flag.pushback_mask"]
    present=a["stdio.flag.pushback_present"]
    shift=a["stdio.flag.pushback_shift"]
    assert mask == present | (255 << shift)
    assert present & (255 << shift) == 0
    for flag in ("readable","writable","error","eof","standard","append","borrowed_descriptor"):
        assert mask & a["stdio.flag."+flag]==0
    assert a["stdio.file.size"]==64


PROGRAM=r'''
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <unistd.h>
extern int vfscanf(FILE *, const char *, va_list);
#ifdef PCC_OWNED
extern FILE *pcc_stdio_fdopen(long long, const char *, long long, long long);
#define OPEN_PIPE(fd) pcc_stdio_fdopen(fd,"r",1,0)
#else
#define OPEN_PIPE(fd) fdopen(fd,"r")
#endif
static int scan(FILE *f,const char *fmt,...) {
    va_list ap;
    va_start(ap,fmt);
    int n=vfscanf(f,fmt,ap);
    va_end(ap);
    return n;
}
int main(int argc,char **argv) {
    if (argc != 2) return 1;
    FILE *f=fopen(argv[1],"w");
    if (!f || fwrite("ab cd 123456789!",1,16,f)!=16 || fclose(f)) return 2;
    f=fopen(argv[1],"r");
    char word[16]={0}, data[4]={0};
    if (!f || fscanf(f,"%s",word)!=1 || strcmp(word,"ab")) return 3;
    if (ftell(f)!=2 || fgetc(f)!=' ' || ftell(f)!=3) return 4;
    if (ungetc('X',f)!='X' || ftell(f)!=2) return 5;
    if (fread(data,1,3,f)!=3 || memcmp(data,"Xcd",3)) return 6;
    if (fgetc(f)!=' ' || ungetc('Y',f)!='Y' || fseek(f,0,SEEK_CUR)) return 7;
    if (fgetc(f)!=' ' || fscanf(f,"%9s",word)!=1 || strcmp(word,"123456789")) return 8;
    if (fgetc(f)!='!' || fgetc(f)!=EOF || !feof(f)) return 9;
    if (ungetc(255,f)!=255 || feof(f) || fgetc(f)!=255 || fgetc(f)!=EOF || !feof(f)) return 10;
    clearerr(f);
    if (feof(f) || ferror(f) || fclose(f)) return 11;

    int ends[2];
    if (pipe(ends) || write(ends[1],"alpha beta\nrest",15)!=15 || close(ends[1])) return 12;
    f=OPEN_PIPE(ends[0]);
    if (!f || fscanf(f,"%3s",word)!=1 || strcmp(word,"alp")) return 13;
    if (scan(f,"%s",word)!=1 || strcmp(word,"ha")) return 14;
    if (fgetc(f)!=' ' || scan(f,"%*2c%2s",word)!=1 || strcmp(word,"ta")) return 15;
    if (fgetc(f)!='\n') return 16;
    if (fscanf(f,"%s",word)!=1 || strcmp(word,"rest") || !feof(f)) return 17;
    if (fscanf(f,"%s",word)!=EOF || fclose(f)) return 18;

    static const char numbers[]="12 -7,0x1fz 1.5e2 +.25 123456 9 e5 0x 8";
    f=fopen(argv[1],"w");
    if (!f || fputs(numbers,f)<0 || fclose(f)) return 19;
    f=fopen(argv[1],"r");
    int one=0, two=0, high=0, low=0;
    unsigned hexadecimal=0;
    double wide=0;
    float narrow=0;
    long whole=0;
    if (!f || fscanf(f,"%d %d,%x",&one,&two,&hexadecimal)!=3) return 20;
    if (one!=12 || two!=-7 || hexadecimal!=0x1f || fgetc(f)!='z') return 21;
    if (fscanf(f,"%lf%f",&wide,&narrow)!=2 || wide!=150.0 || narrow!=0.25f) return 22;
    if (fscanf(f," %3d%2d",&high,&low)!=2 || high!=123 || low!=45) return 23;
    if (fscanf(f,"%ld %i",&whole,&one)!=2 || whole!=6 || one!=9) return 24;
    if (fscanf(f,"%d",&two)!=0 || two!=-7 || fscanf(f,"%s",word)!=1 || strcmp(word,"e5")) return 25;
    if (fclose(f)) return 26;
    if (sizeof(long double)==sizeof(double)) {
        long double extended=0;
        f=fopen(argv[1],"w");
        if (!f || fputs("2.5",f)<0 || fclose(f)) return 27;
        f=fopen(argv[1],"r");
        if (!f || fscanf(f,"%Lf",&extended)!=1 || extended!=2.5L || fclose(f)) return 28;
    }
    return 0;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux","darwin"))
def test_owned_stream_scans_preserve_delimiter_and_logical_position(tmp_path,pcc_runtime_archive):
    source=tmp_path/"stream.c"
    source.write_text(PROGRAM)
    output=tmp_path/"stream"
    link_c_harness(source,output,defines=("PCC_OWNED",),runtime_archive=pcc_runtime_archive)
    run=subprocess.run([str(output),str(tmp_path/"payload")],capture_output=True,timeout=30)
    assert run.returncode==0,(run.returncode,run.stdout,run.stderr)
