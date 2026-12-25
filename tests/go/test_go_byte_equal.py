"""Actual ordinary Go Equal over separately owned initialized full byte storage."""
from hashlib import sha256
from pathlib import Path
import json
import os
import subprocess

import pytest

from pcc.frontends.go import GoDiagnostic, UnsupportedGo
from pcc.frontends.go.byte_equal import EQUAL_SOURCE,EQUAL_SOURCE_SHA256,checked_byte_equal
from pcc.frontends.go.native_bytealg import BYTEALG_SOURCE,BYTEALG_SOURCE_SHA256,source_bytealg_binding
from pcc.frontends.go.native_byte_compare import COMPARE_SOURCE,COMPARE_ASSEMBLY,COMPARE_SOURCE_SHA256,COMPARE_ASSEMBLY_SHA256,source_compare_binding
from pcc.frontends.go.scalar_slice_group import compile_ordinary_scalar_slice_consumer
from pcc.frontends.go.source_plan import GoSourcePlanError
from tests.go.test_go_ordinary_managed_slice import COMPARE_CONSUMER,COMPARE_NIL_LEFT,COMPARE_NIL_RIGHT,COMPARE_NIL_BOTH

TARGET="x86_64-unknown-linux-gnu"
UPSTREAM=Path(__file__).parent/"upstream/go1.27.3"
EQUAL_CONSUMER=COMPARE_CONSUMER.replace("ObserveCompare","ObserveEqual").replace(") int {",") bool {").replace("bytealg.Compare","bytealg.Equal")
EQUAL_NIL_LEFT=COMPARE_NIL_LEFT.replace("ObserveNilLeft","ObserveEqualNilLeft").replace(") int {",") bool {").replace("bytealg.Compare","bytealg.Equal")
EQUAL_NIL_RIGHT=COMPARE_NIL_RIGHT.replace("ObserveNilRight","ObserveEqualNilRight").replace(") int {",") bool {").replace("bytealg.Compare","bytealg.Equal")
EQUAL_NIL_BOTH=COMPARE_NIL_BOTH.replace("ObserveNilBoth","ObserveEqualNilBoth").replace(") int {",") bool {").replace("bytealg.Compare","bytealg.Equal")


def equal_inputs():
    raw=tuple((UPSTREAM/name).read_bytes() for name in (BYTEALG_SOURCE,COMPARE_SOURCE,COMPARE_ASSEMBLY,EQUAL_SOURCE))
    assert tuple(sha256(v).hexdigest() for v in raw)==(BYTEALG_SOURCE_SHA256,COMPARE_SOURCE_SHA256,COMPARE_ASSEMBLY_SHA256,EQUAL_SOURCE_SHA256)
    return raw


def compile_equal_component(source=EQUAL_CONSUMER,*,function="ObserveEqual",owners=None):
    raw,decl,asm,equal=equal_inputs()
    make,make_obj=source_bytealg_binding(raw,target=TARGET)
    compare,compare_obj=source_compare_binding(decl,asm,target=TARGET)
    bindings={"MakeNoZero":make,"Compare":compare} if owners is None else owners
    module,symbol=compile_ordinary_scalar_slice_consumer(
        ((BYTEALG_SOURCE,raw.decode()),(COMPARE_SOURCE,decl.decode()),(EQUAL_SOURCE,equal.decode())),
        (("observe_equal.go",source),),producer_path="internal/bytealg",
        function_name=function,target_triple=TARGET,native=bindings,native_assembly=asm)
    return module,symbol,make,make_obj,compare,compare_obj


def test_exact_equal_real_owned_source_body_and_prior_compare_object():
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.elf_x86_64 import parse_relocatable
    from pcc.frontends.go.lowering import function_symbol
    from tests.owned_ir_validation import verify_ir_text
    module,symbol,make,_,compare,compare_obj=compile_equal_component()
    equal_symbol=function_symbol("Equal","internal/bytealg")
    body=module.globals[equal_symbol].render()
    caller=module.globals[symbol].render()
    assert sha256(compare_obj).hexdigest()==compare.object_sha256=="60e046563c898778d5775d901f0878ccd308190f83810b33390f9f9147a84b6b"
    assert "call i64 (ptr, ptr) @"+compare.symbol in body and "icmp eq i64" in body
    assert "store " not in body and "alloca " not in body and "memequal" not in body and "{ ptr, i64 }" not in body
    assert "call i1 (ptr, ptr) @"+equal_symbol in caller and "call i32 (i64, ptr, ptr) @"+make.symbol in caller
    assert "pcc_rt_managed_drop" in caller and "store i8" in caller and "icmp ult i64" in caller
    verify_ir_text(str(module));parse_relocatable(emit_owned_object(str(module),TARGET))


@pytest.mark.parametrize("source,name",[(EQUAL_NIL_LEFT,"ObserveEqualNilLeft"),(EQUAL_NIL_RIGHT,"ObserveEqualNilRight"),
    (EQUAL_NIL_BOTH,"ObserveEqualNilBoth")])
def test_equal_explicit_nil_is_a_full_borrow(source,name):
    module,symbol,*_=compile_equal_component(source,function=name)
    assert "ptr null" in module.globals[symbol].render()


@pytest.mark.parametrize("old,new",[
    ("return bytealg.Equal(a,b)","return bytealg.Equal(a,a)"),
    ("return bytealg.Equal(a,b)","return bytealg.Equal(a[:],b)"),
    ("return bytealg.Equal(a,b)","return bytealg.Equal(a,nil)"),
    ("return bytealg.Equal(a,b)","return !bytealg.Equal(a,b)"),
    ("b:=bytealg.MakeNoZero(m)","b:=a"),
])
def test_equal_keeps_unproved_full_owner_path_closed(old,new):
    with pytest.raises((GoDiagnostic,UnsupportedGo)):
        compile_equal_component(EQUAL_CONSUMER.replace(old,new))


def test_equal_original_source_identity_and_general_slice_conversion_still_closed():
    from dataclasses import replace
    from pcc.frontends.go.syntax import GoParser
    from pcc.frontends.go.sema import Analyzer
    _,decl,asm,raw=equal_inputs()
    compare,_=source_compare_binding(decl,asm,target=TARGET)
    def proof(source,provided=raw,owner=compare):
        program=GoParser().parse(source.decode(),EQUAL_SOURCE,require_main=False)
        return checked_byte_equal(program,provided,decl,asm,target=TARGET,compare=owner)
    real=proof(raw)
    assert real.function.token.text=="Equal"
    with pytest.raises(GoSourcePlanError):
        proof(raw,provided=raw+b"\n")
    for old,new in ((b"string(a) == string(b)",b"string(a) != string(b)"),
                    (b"string(a) == string(b)",b"string(a) == string(a)")):
        with pytest.raises(GoSourcePlanError):
            proof(raw.replace(old,new))
    with pytest.raises(GoSourcePlanError):
        proof(raw,owner=replace(compare,object_sha256="0"*64))
    original=GoParser().parse(raw.decode(),EQUAL_SOURCE,require_main=False)
    with pytest.raises(UnsupportedGo) as error:
        Analyzer(original,require_main=False,package_path="internal/bytealg").analyze()
    assert error.value.code=="go.unsupported.slice-storage"
    assert (error.value.filename,error.value.line,error.value.column)==(EQUAL_SOURCE,14,17)


@pytest.mark.integration
@pytest.mark.xdist_group(name="go-reference")
@pytest.mark.pcc_gate(env="PCC_GO_REFERENCE",platforms=("linux",),machines=("x86_64","amd64"))
def test_equal_ordinary_exact_official_go(tmp_path):
    go=Path(os.environ["PCC_GO_REFERENCE"]).resolve(strict=True)
    env=dict(os.environ,GOTOOLCHAIN="local",GOOS="linux",GOARCH="amd64",GOAMD64="v1",CGO_ENABLED="0",
        GOPROXY="off",GOSUMDB="off",GO111MODULE="off",GOFLAGS="",GOCACHE=os.environ["PCC_GO_REFERENCE_CACHE"])
    assert subprocess.check_output([str(go),"version"],env=env,timeout=10)==b"go version go1.27.3 linux/amd64\n"
    root=Path(subprocess.check_output([str(go),"env","GOROOT"],env=env,text=True,timeout=10).strip()).resolve(strict=True)
    assert [(root/file).read_bytes() for file in (BYTEALG_SOURCE,COMPARE_SOURCE,COMPARE_ASSEMBLY,EQUAL_SOURCE)]==list(equal_inputs())
    driver='''package bytealg_test
import ("testing";"internal/bytealg")
func TestPCCEqual(t *testing.T) {
    if !ObserveEqual(0,0,-1,-1,0,0) || ObserveEqual(0,1,-1,0,0,255) ||
        ObserveEqual(1,0,0,-1,255,0) || ObserveEqual(1,1,0,0,255,128) ||
        !ObserveEqual(1,1,0,0,255,255) || ObserveEqual(2,2,1,1,255,0) ||
        ObserveEqual(1,2,0,0,42,42) || !ObserveEqual(2,2,1,1,255,255) {t.Fatal("ordinary Equal")}
    if !ObserveEqualNilLeft(0,0) || ObserveEqualNilLeft(1,255) || !ObserveEqualNilRight(0,0) ||
        ObserveEqualNilRight(1,255) || !ObserveEqualNilBoth() {t.Fatal("nil versus empty")}
    for _,n:=range []int{1,7,8,16,63,64,257,4096} {
        a,b:=make([]byte,n),make([]byte,n)
        for i:=0;i<n;i++ {a[i]=byte(i*37);b[i]=a[i]}
        if !bytealg.Equal(a,b) || bytealg.Equal(a,nil) || bytealg.Equal(nil,b) {t.Fatal("full bytes")}
        for _,i:=range []int{0,n/2,n-1} {
            old:=a[i]; for v:=0;v<256;v++ {b[i]=byte(v)
                if bytealg.Equal(a,b)!=(b[i]==old) {t.Fatal("different byte")}
            };b[i]=old
        }
    }
}
'''
    sources=(EQUAL_CONSUMER,EQUAL_NIL_LEFT,EQUAL_NIL_RIGHT,EQUAL_NIL_BOTH)
    mapping={}
    for i,source in enumerate((*sources,driver)):
        filename="pcc_equal_"+str(i)+"_test.go";virtual=(root/EQUAL_SOURCE).parent/filename
        assert not virtual.exists()
        actual=tmp_path/filename;actual.write_text(source);mapping[str(virtual)]=str(actual)
    overlay=tmp_path/"overlay.json";overlay.write_text(json.dumps({"Replace":mapping}))
    result=subprocess.run([str(go),"test","-overlay",str(overlay),"-run","^TestPCCEqual$","-count=1","-v","internal/bytealg"],
                          cwd=tmp_path,env=env,capture_output=True,timeout=120)
    (tmp_path/"equal-official.json").write_text(json.dumps({"go_sha256":sha256(go.read_bytes()).hexdigest(),
        "original_source":EQUAL_SOURCE_SHA256,"compare_source_sha256":COMPARE_SOURCE_SHA256,
        "compare_assembly_sha256":COMPARE_ASSEMBLY_SHA256,"consumer_sha256":[sha256(s.encode()).hexdigest() for s in sources],
        "status":result.returncode,"stdout":result.stdout.hex(),"stderr":result.stderr.hex()},indent=2))
    assert result.returncode==0 and b"--- PASS: TestPCCEqual" in result.stdout,result.stderr
    assert not any(Path(name).exists() for name in mapping)
