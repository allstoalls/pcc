"""Ordinary Go caller of a managed producer, not a public foreign slice ABI."""
from hashlib import sha256
import re
from pathlib import Path

import pytest

from pcc.frontends.go import UnsupportedGo, compile_go_packages, GoDiagnostic
from pcc.frontends.go.scalar_slice_group import (
    compile_ordinary_scalar_slice_consumer, compile_locked_data_cache_consumer,
)
from pcc.support.managed_objects import ManagedContractError

TARGET = "x86_64-unknown-linux-gnu"
CPU = Path(__file__).resolve().parents[2] / "tests/go/upstream/go1.27.3/src/internal/cpu"
PRODUCER = """package owners
func Build(n uint32) []uintptr {
 var a []uintptr
 for i := uint32(0); i < n; i++ { a = append(a, uintptr(i+7)) }
 return a
}
"""
CONSUMER = """package consumer
import "owners"
func Observe(n uint32, index int) uintptr {
 a := owners.Build(n)
 if index == -2 { return uintptr(len(a)) }
 if index == -3 { return uintptr(cap(a)) }
 if index == -4 { return uintptr(len(a))+uintptr(cap(a))+a[0] }
 return a[index]
}
"""
CACHE = """package consumer
import "internal/cpu"
func Cache(index int) uintptr {
 a := cpu.DataCacheSizes()
 if index == -2 { return uintptr(len(a)) }
 if index == -3 { return uintptr(cap(a)) }
 if index == -4 { return uintptr(len(a))+uintptr(cap(a))+a[0] }
 return a[index]
}
"""


def compile_component(consumer=CONSUMER, producer=PRODUCER, *, target=TARGET):
    return compile_ordinary_scalar_slice_consumer(
        (("owners.go",producer),), (("consumer.go",consumer),),
        producer_path="owners", function_name="Observe", target_triple=target)


def locked_inputs():
    names=("datacache_x86.go","cpu_x86.go","cpu_x86.s")
    expected=(
        "bbd50f64070d9497f062de27710a17d1aead867054d7dd9143bf063cdcd4fbea",
        "395ce0d3004df63df376585519bc1b46303b206415c1915ab80b7bead155e26a",
        "ee4dca9916b29475e600d85f71f0dfd134496d153c77d20a643b139cc6e18fed",
    )
    raw=tuple((CPU/name).read_bytes() for name in names)
    assert tuple(sha256(value).hexdigest() for value in raw)==expected
    return raw


def compile_cache():
    return compile_locked_data_cache_consumer(*locked_inputs(), (("cache.go",CACHE),),
        function_name="Cache", target_triple=TARGET)


def check_consumer(module,symbol):
    ir=module.globals[symbol].render()
    assert ir.startswith("define i64 @"+symbol)
    assert re.search(r"slice_owner\.\d+ = alloca ptr",ir) and re.search(r"slice_length\.\d+ = alloca i64",ir)
    assert "store ptr null, ptr %slice_owner" in ir and "store i64 0, ptr %slice_length" in ir
    assert "scalar_consumer_acquire_failed" in ir and "scalar_consumer_index_bad" in ir
    assert "icmp ult i64" in ir
    assert "pcc_rt_managed_element_count" in ir and "phi i64 [0," in ir
    assert "pcc_rt_managed_data" in ir
    assert ir.count("@pcc_rt_managed_drop") == 7 # four returns, allocation failure, two bounds failures
    assert "{ptr, i64, i64}" not in ir
    return ir


def test_ordinary_consumer_owns_scalar_result_and_producer_is_private():
    module,symbol=compile_component()
    ir=check_consumer(module,symbol)
    producer=module.globals["__pcc_go_pkg_6f776e657273_4275696c64"].render()
    assert producer.startswith("define internal i32")
    assert "call i32 (i32, ptr, ptr) @__pcc_go_pkg_6f776e657273_4275696c64" in ir


def test_exact_original_data_cache_is_read_by_ordinary_go_not_foreign_consumer():
    module,symbol,cpuid=compile_cache()
    ir=check_consumer(module,symbol)
    assert "call i32 (ptr, ptr) @__pcc_go_pkg_696e7465726e616c2f637075_44617461436163686553697a6573" in ir
    assert sha256(cpuid).hexdigest()=="9622ab5281faa5b1f2536bc2e7d3e8b0b295371f9219b656d21a677a873d2bc4"


@pytest.mark.parametrize("old,new",[
    ("return a[index]", "return a[index+1] / 2"),
    ("return a[index]", "a[index]=8; return a[index]"),
    ("return a[index]", "b := a; return b[index]"),
    ("return a[index]", "a = owners.Build(n); return a[index]"),
    ("return a[index]", "return uintptr(len(a[:1]))"),
    ("return a[index]", "return a[-1]"),
    ("return a[index]", "return a"),
    ("a := owners.Build(n)", "a := owners.NotDeclared(n)"),
    ("a := owners.Build(n)", "a := owners.Build(n,n)"),
    ("return a[index]", "return uintptr(cap(a))+uintptr(len(owners.Build(n)))"),
])
def test_closed_ordinary_owner_rejects_alias_mutation_escape_and_invalid_source(old,new):
    with pytest.raises((GoDiagnostic, UnsupportedGo)):
        compile_component(CONSUMER.replace(old,new))


def test_default_raw_ordinary_path_still_rejects_managed_slice_and_unsupported_target():
    main=CONSUMER.replace("package consumer","package main")+"\nfunc main(){}"
    with pytest.raises(UnsupportedGo):
        compile_go_packages({"main":(("main.go",main),),"owners":(("owners.go",PRODUCER),)})
    with pytest.raises(ManagedContractError):
        compile_component(target="riscv64-unknown-linux-gnu")


def test_ordinary_managed_source_changes_select_exact_shared_native_owner():
    import json
    from scripts import ci_validation_plan as plan
    from scripts.ci_validation_owners import read_manifest
    root=Path(__file__).resolve().parents[2]
    manifest=read_manifest(root)
    shared=json.loads((root/"scripts/data/ci_validation_shared.json").read_text())
    owner="tests/runtime_shared/test_go_ordinary_managed_slice.py"
    previous="tests/runtime_shared/test_go_scalar_slice_owner_group.py"
    assert shared["groups"]["abi"].count(owner)==1
    assert sum(group.count(owner) for group in shared["groups"].values())==1
    assert shared["groups"]["abi"].count(previous)==1
    assert (root/owner).is_file()
    for path in ("pcc/frontends/go/native_bytealg.py", "pcc/frontends/go/records.py",
                 "pcc/frontends/go/scalar_slice_group.py","pcc/frontends/go/sema.py",
                 "pcc/frontends/go/slice_proof.py","pcc/frontends/go/syntax.py",
                 "tests/go/test_go_ordinary_managed_slice.py"):
        selection=plan.select([("M",path)],ownership_manifest=manifest)
        assert selection["domains"]==["go","shared"] and not selection["legacy"]


def test_managed_component_cannot_replace_runtime_owned_package():
    with pytest.raises(UnsupportedGo):
        compile_ordinary_scalar_slice_consumer(
            (("owners.go",PRODUCER),),
            (("consumer.go",CONSUMER.replace('import "owners"','import owners "runtime"')),),
            producer_path="runtime", function_name="Observe", target_triple=TARGET)


BYTEALG = Path(__file__).resolve().parents[2] / "tests/go/upstream/go1.27.3/src/internal/bytealg/bytealg.go"
BYTEALG_SOURCE = "src/internal/bytealg/bytealg.go"
BYTEALG_CONSUMER = """package bytealg_test
import "internal/bytealg"
func ObserveMakeNoZero(n int, index int, value uint8) int {
 a := bytealg.MakeNoZero(n)
 if a == nil { return -1 }
 if cap(a) < len(a) { return -2 }
 if index == -2 { return len(a) }
 a[index] = value
 return int(a[index])
}
"""


def compile_bytealg_component(consumer=BYTEALG_CONSUMER, source=None, *, target=TARGET):
    from pcc.frontends.go.native_bytealg import source_bytealg_binding
    raw = BYTEALG.read_bytes() if source is None else source
    binding, obj = source_bytealg_binding(raw, target=target)
    module, symbol = compile_ordinary_scalar_slice_consumer(
        ((BYTEALG_SOURCE, raw.decode()),), (("observe_bytealg.go", consumer),),
        producer_path="internal/bytealg", function_name="ObserveMakeNoZero",
        target_triple=target, native={"MakeNoZero":binding})
    return module, symbol, binding, obj


def test_locked_make_no_zero_has_real_typed_owner_not_borrowed_slice():
    module, symbol, binding, obj = compile_bytealg_component()
    assert sha256(obj).hexdigest() == binding.object_sha256
    assert binding.result_carrier == "managed-byte-slice-v1"
    ir = module.globals[symbol].render()
    assert "call i32 (i64, ptr, ptr) @" + binding.symbol in ir
    assert "pcc_rt_managed_element_count" in ir
    assert "pcc_rt_managed_data" in ir and "icmp ult i64" in ir
    assert "store i8" in ir and "load i8" in ir
    assert "pcc_rt_managed_drop" in ir
    assert "{ptr, i64, i64}" not in ir


@pytest.mark.parametrize("old,new", [
    ("a[index] = value", "b := a; b[index] = value"),
    ("a[index] = value", "a = bytealg.MakeNoZero(n)"),
    ("a[index] = value", "a[index] += value"),
    ("a[index] = value", "p:= &a[index]; *p=value"),
    ("return int(a[index])", "return int(a[:1][0])"),
    ("return int(a[index])", "return a"),
    ("bytealg.MakeNoZero(n)", "bytealg.MakeNoZero(n,n)"),
    ("bytealg.MakeNoZero(n)", "bytealg.Unknown(n)"),
])
def test_locked_make_no_zero_refuses_unproved_owner_uses(old,new):
    with pytest.raises((GoDiagnostic, UnsupportedGo)):
        compile_bytealg_component(BYTEALG_CONSUMER.replace(old,new))


def test_locked_make_no_zero_source_and_target_are_exact():
    from pcc.frontends.go.source_plan import GoSourcePlanError
    with pytest.raises(GoSourcePlanError):
        compile_bytealg_component(source=BYTEALG.read_bytes().replace(b"MakeNoZero(n int)",b"MakeNoZero(n uint)"))
    with pytest.raises(GoSourcePlanError):
        compile_bytealg_component(target="aarch64-unknown-linux-gnu")


@pytest.mark.integration
@pytest.mark.xdist_group(name="go-reference")
@pytest.mark.pcc_gate(env="PCC_GO_REFERENCE", platforms=("linux",), machines=("x86_64","amd64"))
def test_exact_bytealg_make_no_zero_ordinary_consumer_official_go(tmp_path):
    """Reference the actual pinned internal/bytealg source through Go's overlay.

    The same consumer source bytes are compiled by PCC in its managed carrier
    integration lane. Never use the unrelated /usr/bin/go or edit GOROOT.
    """
    import json
    import os
    import subprocess
    from pcc.frontends.go.native_bytealg import BYTEALG_SOURCE_SHA256

    compiler=Path(os.environ["PCC_GO_REFERENCE"]).resolve(strict=True)
    env=dict(os.environ, GOTOOLCHAIN="local", GOOS="linux", GOARCH="amd64",
             GOAMD64="v1", CGO_ENABLED="0", GOPROXY="off", GOSUMDB="off",
             GO111MODULE="off", GOFLAGS="")
    env["GOCACHE"]=os.environ["PCC_GO_REFERENCE_CACHE"]
    version=subprocess.run([str(compiler),"version"],env=env,capture_output=True,timeout=10,check=True)
    assert version.stdout==b"go version go1.27.3 linux/amd64\n" and not version.stderr
    root=Path(subprocess.check_output([str(compiler),"env","GOROOT"],env=env,text=True,timeout=10).strip()).resolve(strict=True)
    source=root/BYTEALG_SOURCE
    assert sha256(source.read_bytes()).hexdigest()==BYTEALG_SOURCE_SHA256
    consumer=tmp_path/"observe.go"
    consumer.write_bytes(BYTEALG_CONSUMER.encode())
    wrapper=tmp_path/"probe_test.go"
    wrapper.write_text("""package bytealg_test
import ("testing"; "fmt")
func TestPCCMakeNoZeroContract(t *testing.T) {
 for _, n := range []int{0,1,7,8,9,63,257,4096} {
  if got:=ObserveMakeNoZero(n,-2,0); got!=n { t.Fatalf("length: %d != %d",got,n) }
  if n>0 {
   for _, i:=range []int{0,n/2,n-1} {
    v:=uint8(i*17+n)
    if got:=ObserveMakeNoZero(n,i,v); got!=int(v) { t.Fatalf("value: %d != %d",got,v) }
   }
  }
 }
 for _, n := range []int{-1,281474976710657} {
  func() {
   defer func(){ if got:=fmt.Sprint(recover()); got!="runtime error: makeslice: len out of range" { t.Fatalf("invalid length: %s",got) } }()
   _=ObserveMakeNoZero(n,-2,0)
  }()
 }
}
""")
    overlay=tmp_path/"overlay.json"
    package=source.parent
    virtual=(package/"pcc_make_no_zero_observe_test.go",package/"pcc_make_no_zero_probe_test.go")
    assert not any(p.exists() for p in virtual)
    overlay.write_text(json.dumps({"Replace":{str(virtual[0]):str(consumer),str(virtual[1]):str(wrapper)}}))
    result=subprocess.run([str(compiler),"test","-overlay",str(overlay),
        "-run","^TestPCCMakeNoZeroContract$","-count=1","-v","internal/bytealg"],
        cwd=tmp_path,env=env,capture_output=True,timeout=120)
    (tmp_path/"reference-receipt.json").write_text(json.dumps({
        "version":version.stdout.decode(),"compiler_sha256":sha256(compiler.read_bytes()).hexdigest(),
        "original_source_sha256":sha256(source.read_bytes()).hexdigest(),
        "consumer_source_sha256":sha256(consumer.read_bytes()).hexdigest(),
        "wrapper_sha256":sha256(wrapper.read_bytes()).hexdigest(),
        "status":result.returncode,"stdout":result.stdout.hex(),"stderr":result.stderr.hex(),
    },indent=2))
    assert result.returncode==0 and b"--- PASS: TestPCCMakeNoZeroContract" in result.stdout, result.stderr
    assert not any(p.exists() for p in virtual)



def test_make_no_zero_binding_never_qualifies_a_forged_native_result():
    from dataclasses import replace
    from pcc.frontends.go.native_bytealg import source_bytealg_binding, verify_bytealg_source_binding
    from pcc.frontends.go.source_plan import GoSourcePlanError
    from pcc.frontends.go.types import SliceType
    raw=BYTEALG.read_bytes()
    binding,_=source_bytealg_binding(raw,target=TARGET)
    inputs=((BYTEALG_SOURCE,raw.decode()),)
    for mutant in (replace(binding,object_sha256="0"*64),
                   replace(binding,result_carrier="raw-pointer"),
                   replace(binding,source_sha256="0"*64),
                   replace(binding,results=(SliceType("uintptr"),))):
        with pytest.raises(GoSourcePlanError):
            verify_bytealg_source_binding(inputs,"internal/bytealg",{"MakeNoZero":mutant},TARGET)
    with pytest.raises(GoSourcePlanError):
        verify_bytealg_source_binding(inputs,"unrelated",{"MakeNoZero":binding},TARGET)
    with pytest.raises(GoSourcePlanError):
        verify_bytealg_source_binding((("other.go",raw.decode()),),"internal/bytealg",{"MakeNoZero":binding},TARGET)



def test_bytealg_consumer_source_proof_allows_only_the_locked_byte_owner_shapes():
    from pcc.frontends.go.slice_proof import scalar_slice_consumer
    from pcc.frontends.go.syntax import GoParser
    def proof(source,element):
        program=GoParser().parse(source,"observe_bytealg.go",require_main=False)
        return scalar_slice_consumer(program.functions[0],element=element)
    assert proof(BYTEALG_CONSUMER,"uint8").owner=="a"
    assert proof(BYTEALG_CONSUMER,"uintptr") is None
    for old,new in (("a[index] = value","b:=a; b[index]=value"),
                    ("a[index] = value","a[index],a[0]=value,value"),
                    ("a[index] = value","a[index]=a[0]"),
                    ("a[index] = value","a[index]=uint8(len(a))"),
                    ("return int(a[index])","return int(a[:1][0])")):
        assert proof(BYTEALG_CONSUMER.replace(old,new),"uint8") is None


COMPARE_BASE = BYTEALG.parent
COMPARE_CONSUMER = """package bytealg_test
import "internal/bytealg"
func ObserveCompare(n int,m int,i int,j int,x uint8,y uint8) int {
 a:=bytealg.MakeNoZero(n)
 b:=bytealg.MakeNoZero(m)
 if n>0 { a[0]=0 }
 if n>1 { a[1]=0 }
 if m>0 { b[0]=0 }
 if m>1 { b[1]=0 }
 if i>=0 { a[i]=x }
 if j>=0 { b[j]=y }
 return bytealg.Compare(a,b)
}
"""
COMPARE_NIL_LEFT = """package bytealg_test
import "internal/bytealg"
func ObserveNilLeft(n int,x uint8) int {
 b:=bytealg.MakeNoZero(n)
 if n>0 { b[0]=x }
 return bytealg.Compare(nil,b)
}
"""
COMPARE_NIL_RIGHT = """package bytealg_test
import "internal/bytealg"
func ObserveNilRight(n int,x uint8) int {
 a:=bytealg.MakeNoZero(n)
 if n>0 { a[0]=x }
 return bytealg.Compare(a,nil)
}
"""
COMPARE_NIL_BOTH = """package bytealg_test
import "internal/bytealg"
func ObserveNilBoth() int { return bytealg.Compare(nil,nil) }
"""


def locked_compare_inputs():
    from pcc.frontends.go.native_byte_compare import COMPARE_SOURCE_SHA256, COMPARE_ASSEMBLY_SHA256
    decl = (COMPARE_BASE / "compare_native.go").read_bytes()
    asm = (COMPARE_BASE / "compare_amd64.s").read_bytes()
    assert sha256(decl).hexdigest() == COMPARE_SOURCE_SHA256
    assert sha256(asm).hexdigest() == COMPARE_ASSEMBLY_SHA256
    return decl, asm


def compile_compare_component(consumer=COMPARE_CONSUMER, *, function="ObserveCompare", owners=None,
                              assembly=None, target=TARGET):
    from pcc.frontends.go.native_bytealg import source_bytealg_binding
    from pcc.frontends.go.native_byte_compare import COMPARE_SOURCE, source_compare_binding
    raw = BYTEALG.read_bytes()
    decl, asm = locked_compare_inputs()
    if assembly is not None:
        asm = assembly
    make, make_obj = source_bytealg_binding(raw, target=target)
    compare, compare_obj = source_compare_binding(decl, asm, target=target)
    bindings = {"MakeNoZero": make, "Compare": compare} if owners is None else owners
    module, symbol = compile_ordinary_scalar_slice_consumer(
        ((BYTEALG_SOURCE, raw.decode()), (COMPARE_SOURCE, decl.decode())),
        (("observe_compare.go", consumer),), producer_path="internal/bytealg",
        function_name=function, target_triple=target, native=bindings, native_assembly=asm)
    return module, symbol, make, make_obj, compare, compare_obj


def test_locked_compare_uses_real_full_owner_objects():
    from pcc.frontends.go.native_byte_compare import emit_locked_compare
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.elf_x86_64 import parse_relocatable
    from tests.owned_ir_validation import verify_ir_text
    module, symbol, make, make_obj, compare, compare_obj = compile_compare_component()
    assert sha256(make_obj).hexdigest() == make.object_sha256
    assert sha256(compare_obj).hexdigest() == compare.object_sha256
    assert compare.parameter_carrier == "managed-byte-full-read-v1"
    text = module.globals[symbol].render()
    assert text.count("call i32 (i64, ptr, ptr) @" + make.symbol) == 2
    assert "call i64 (ptr, ptr) @" + compare.symbol in text
    assert "{ptr, i64, i64}" not in text and "icmp ult i64" in text
    assert "pcc_rt_managed_drop" in text and "store i8" in text
    verify_ir_text(str(module)); parse_relocatable(emit_owned_object(str(module), TARGET))
    original, assembly = locked_compare_inputs()
    body, owner = emit_locked_compare(original, assembly, target=TARGET)
    ir = body.globals[owner].render()
    assert ir.count("call i64 (ptr) @pcc_rt_managed_element_count") == 2
    assert ir.count("call ptr (ptr) @pcc_rt_managed_data") == 2
    assert "icmp ult i8" in ir and "icmp ult i64" in ir and "store " not in ir
    assert "pcc_rt_managed_alloc" not in ir and "pcc_rt_managed_drop" not in ir
    # Separately pin the pre-existing typed IR and the current codegen object.
    # Requalified after the x86 select/register-allocation changes: the
    # 1d615124 object has 208 text bytes, this one 188; the symbol and all
    # four managed count/data relocation targets remain the same.
    assert sha256(str(body).encode()).hexdigest() == "78568e7aa293d4a46329ddbd882e6fd50d780bb11a68c9579d140d74df59f4c9"
    assert compare.object_sha256 == "c0ed583ca8961aadbfab7ac7f4fad6b7802aed1fc6651308e693ec4d219064be"
    verify_ir_text(str(body)); assert emit_owned_object(str(body), TARGET) == compare_obj


@pytest.mark.parametrize("source,name", [(COMPARE_NIL_LEFT,"ObserveNilLeft"),
    (COMPARE_NIL_RIGHT,"ObserveNilRight"),(COMPARE_NIL_BOTH,"ObserveNilBoth")])
def test_locked_compare_explicit_nil_has_no_borrowed_header(source,name):
    module,symbol,_,_,compare,_ = compile_compare_component(source,function=name)
    text=module.globals[symbol].render()
    assert "call i64 (ptr, ptr) @" + compare.symbol in text and "ptr null" in text
    assert "{ptr, i64, i64}" not in text


@pytest.mark.parametrize("old,new", [
    ("return bytealg.Compare(a,b)","return bytealg.Compare(a,a)"),
    ("return bytealg.Compare(a,b)","return bytealg.Compare(a[:],b)"),
    ("return bytealg.Compare(a,b)","return bytealg.Compare(a,nil)"),
    ("b:=bytealg.MakeNoZero(m)","b:=a"),
    ("if n>0 { a[0]=0 }","if n>0 { a[0]=b[0] }"),
    ("if n>0 { a[0]=0 }","if n>0 { p:= &a[0]; *p=0 }"),
    ("return bytealg.Compare(a,b)","return bytealg.Unknown(a,b)"),
    ("b:=bytealg.MakeNoZero(m)","b:=bytealg.MakeNoZero(m); c:=bytealg.MakeNoZero(n)"),
    ("return bytealg.Compare(a,b)","return bytealg.Compare(a,b)+1"),
])
def test_locked_compare_refuses_unproved_owners_and_escapes(old,new):
    with pytest.raises((GoDiagnostic,UnsupportedGo)):
        compile_compare_component(COMPARE_CONSUMER.replace(old,new))


def test_locked_compare_binding_refuses_mutation_and_forgery():
    from dataclasses import replace
    from pcc.frontends.go.native_bytealg import source_bytealg_binding
    from pcc.frontends.go.native_byte_compare import source_compare_binding
    from pcc.frontends.go.source_plan import GoSourcePlanError
    decl, asm = locked_compare_inputs()
    make,_ = source_bytealg_binding(BYTEALG.read_bytes(),target=TARGET)
    compare,_ = source_compare_binding(decl,asm,target=TARGET)
    with pytest.raises(GoSourcePlanError):
        source_compare_binding(decl+b"\n",asm,target=TARGET)
    with pytest.raises(GoSourcePlanError):
        source_compare_binding(decl,asm+b"\n",target=TARGET)
    for mutant in (replace(compare,object_sha256="0"*64), replace(compare,assembly_sha256="0"*64),
                   replace(compare,parameter_carrier="borrowed-header"), replace(compare,source_sha256="0"*64)):
        with pytest.raises(GoSourcePlanError):
            compile_compare_component(owners={"MakeNoZero":make,"Compare":mutant})


@pytest.mark.integration
@pytest.mark.xdist_group(name="go-reference")
@pytest.mark.pcc_gate(env="PCC_GO_REFERENCE", platforms=("linux",), machines=("x86_64","amd64"))
def test_exact_full_byte_compare_ordinary_official_go(tmp_path):
    import json, os, subprocess
    from pcc.frontends.go.native_byte_compare import COMPARE_ASSEMBLY, COMPARE_ASSEMBLY_SHA256, COMPARE_SOURCE, COMPARE_SOURCE_SHA256
    from pcc.frontends.go.native_bytealg import BYTEALG_SOURCE_SHA256
    go=Path(os.environ["PCC_GO_REFERENCE"]).resolve(strict=True)
    env=dict(os.environ,GOTOOLCHAIN="local",GOOS="linux",GOARCH="amd64",GOAMD64="v1",CGO_ENABLED="0",
        GOPROXY="off",GOSUMDB="off",GO111MODULE="off",GOFLAGS="",GOCACHE=os.environ["PCC_GO_REFERENCE_CACHE"])
    version=subprocess.check_output([str(go),"version"],env=env,timeout=10)
    assert version==b"go version go1.27.3 linux/amd64\n"
    root=Path(subprocess.check_output([str(go),"env","GOROOT"],env=env,text=True,timeout=10).strip()).resolve(strict=True)
    assert sha256((root/COMPARE_SOURCE).read_bytes()).hexdigest()==COMPARE_SOURCE_SHA256
    assert sha256((root/COMPARE_ASSEMBLY).read_bytes()).hexdigest()==COMPARE_ASSEMBLY_SHA256
    assert sha256((root/BYTEALG_SOURCE).read_bytes()).hexdigest()==BYTEALG_SOURCE_SHA256
    # Official MakeNoZero does not promise zeroed bytes. Source programs fill
    # *every* potentially read byte before invoking Compare (lengths <= 2).
    inputs=(COMPARE_CONSUMER,COMPARE_NIL_LEFT,COMPARE_NIL_RIGHT,COMPARE_NIL_BOTH)
    wrapper='''package bytealg_test
import ("testing"; "internal/bytealg")
func TestPCCFullByteCompare(t *testing.T) {
 cases:=[]struct{n,m,i,j int; x,y uint8; want int}{
  {0,0,-1,-1,0,0,0},{0,1,-1,0,0,255,-1},{1,0,0,-1,255,0,1},
  {1,1,0,0,255,128,1},{1,1,0,0,128,255,-1},{1,1,0,0,255,255,0},
  {2,2,1,1,255,0,1},{2,2,1,1,0,255,-1},{1,2,0,0,42,42,-1},{2,1,0,0,42,42,1},
 }
 for _,c:=range cases {if got:=ObserveCompare(c.n,c.m,c.i,c.j,c.x,c.y);got!=c.want {t.Fatalf("compare %v: %d",c,got)}}
 if ObserveNilLeft(0,0)!=0 || ObserveNilLeft(1,255)!=-1 || ObserveNilRight(0,0)!=0 || ObserveNilRight(1,255)!=1 || ObserveNilBoth()!=0 {t.Fatal("nil/empty")}
 for _,n:=range []int{1,7,8,16,63,64,257,4096} {
  a,b:=make([]byte,n),make([]byte,n)
  for i:=0;i<n;i++ {a[i]=byte(i*37);b[i]=a[i]}
  if bytealg.Compare(a,b)!=0 {t.Fatal("equal")}
  for _,i:=range []int{0,n/2,n-1} {old:=a[i];a[i]=0;b[i]=255
   if bytealg.Compare(a,b)!=-1 || bytealg.Compare(b,a)!=1 {t.Fatal("unsigned order")}
   a[i]=old;b[i]=old
  }
 }
}
'''
    mapping={}
    for i,value in enumerate((*inputs,wrapper)):
        name="pcc_compare_"+str(i)+"_test.go"
        virtual=(root/COMPARE_SOURCE).parent/name
        assert not virtual.exists()
        actual=tmp_path/name; actual.write_text(value); mapping[str(virtual)]=str(actual)
    overlay=tmp_path/"overlay.json"; overlay.write_text(json.dumps({"Replace":mapping}))
    result=subprocess.run([str(go),"test","-overlay",str(overlay),"-run","^TestPCCFullByteCompare$","-count=1","-v","internal/bytealg"],
                          cwd=tmp_path,env=env,capture_output=True,timeout=120)
    (tmp_path/"compare-reference.json").write_text(json.dumps({"go_sha256":sha256(go.read_bytes()).hexdigest(),
        "source_sha256":COMPARE_SOURCE_SHA256,"assembly_sha256":COMPARE_ASSEMBLY_SHA256,
        "consumer_sha256":[sha256(text.encode()).hexdigest() for text in inputs],
        "returncode":result.returncode,"stdout":result.stdout.hex(),"stderr":result.stderr.hex()},indent=2))
    assert result.returncode==0 and b"--- PASS: TestPCCFullByteCompare" in result.stdout,result.stderr
    assert not any(Path(name).exists() for name in mapping)
