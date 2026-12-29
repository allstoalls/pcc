"""Exact original native byte count owners, ordinary callers and strict controls."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

import pytest
from pcc.frontends.go import GoDiagnostic, UnsupportedGo
from pcc.frontends.go.native_bytealg import BYTEALG_SOURCE, BYTEALG_SOURCE_SHA256, source_bytealg_binding
from pcc.frontends.go.native_byte_count import (COUNT_SOURCE, COUNT_ASSEMBLY, COUNT_SOURCE_SHA256,
    COUNT_ASSEMBLY_SHA256, COUNT_CARRIER, source_count_binding, emit_locked_count,
    compile_locked_countstring_component, verify_count_source_bindings)
from pcc.frontends.go.scalar_slice_group import compile_ordinary_scalar_slice_consumer
from pcc.frontends.go.source_plan import GoSourcePlanError

TARGET = "x86_64-unknown-linux-gnu"
UPSTREAM = Path(__file__).parent / "upstream/go1.27.3"
COUNT_CONSUMER = """package bytealg_test
import "internal/bytealg"
func ObserveCount(n int, a,b,c uint8) int {
    v:=bytealg.MakeNoZero(n)
    if n>0 {v[0]=a}
    if n>1 {v[1]=b}
    return bytealg.Count(v,c)
}
"""
COUNT_NIL = """package bytealg_test
import "internal/bytealg"
func ObserveCountNil(c uint8) int {return bytealg.Count(nil,c)}
"""
COUNT_BAD = """package bytealg_test
import "internal/bytealg"
func ObserveCountBad(n,i int,c uint8) int {v:=bytealg.MakeNoZero(n);v[i]=c;return bytealg.Count(v,c)}
"""
STRING_FIXTURE = Path(__file__).parent / "fixtures/countstring.go"


def count_inputs():
    values = tuple((UPSTREAM / path).read_bytes() for path in (BYTEALG_SOURCE, COUNT_SOURCE, COUNT_ASSEMBLY))
    assert tuple(sha256(x).hexdigest() for x in values) == (
        BYTEALG_SOURCE_SHA256, COUNT_SOURCE_SHA256, COUNT_ASSEMBLY_SHA256)
    return values


def compile_count_component(source=COUNT_CONSUMER, function="ObserveCount", owners=None):
    raw, declaration, assembly = count_inputs()
    make, make_obj = source_bytealg_binding(raw, target=TARGET)
    count, count_obj = source_count_binding(declaration, assembly, target=TARGET, name="Count")
    bindings = {"MakeNoZero": make, "Count": count} if owners is None else owners
    module, symbol = compile_ordinary_scalar_slice_consumer(
        ((BYTEALG_SOURCE, raw.decode()), (COUNT_SOURCE, declaration.decode())),
        (("consumer.go", source),), producer_path="internal/bytealg", function_name=function,
        target_triple=TARGET, native=bindings, native_count_assembly=assembly)
    return module, symbol, make, make_obj, count, count_obj


def compile_countstring(source=None):
    _, declaration, assembly = count_inputs()
    if source is None:
        source = STRING_FIXTURE.read_text()
    return compile_locked_countstring_component(declaration, assembly, (("countstring.go", source),), target=TARGET)


def test_count_actual_owned_ir_and_existing_full_owner():
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.elf_x86_64 import parse_relocatable
    from tests.owned_ir_validation import verify_ir_text
    _, declaration, assembly = count_inputs()
    module, symbol, make, _, count, obj = compile_count_component()
    assert count.parameter_carrier == COUNT_CARRIER and count.result_carrier == ""
    caller = module.globals[symbol].render()
    assert "call i64 (ptr, i8) @" + count.symbol in caller
    assert caller.count("@" + make.symbol) == 1
    assert "pcc_rt_managed_drop" in caller and "store i8" in caller and "icmp ult i64" in caller
    owner, native_symbol = emit_locked_count(declaration, assembly, target=TARGET, name="Count")
    body = owner.globals[native_symbol].render()
    from pcc.frontends.go.lowering import function_symbol
    from pcc.frontends.go.native_byte_count import emit_original_count_fallback
    fallback_symbol = function_symbol("countGeneric", "internal/bytealg")
    fallback = owner.globals[fallback_symbol].render()
    separate, checked = emit_original_count_fallback(declaration, assembly, target=TARGET)
    assert checked.name == fallback_symbol and fallback == separate.globals[fallback_symbol].render()
    assert "call i64 (ptr, i8) @" + fallback_symbol in body
    assert "pcc_rt_managed_data" not in body and "store " not in body
    assert fallback.startswith("define internal i64")
    assert fallback.count("call i64 (ptr) @pcc_rt_managed_element_count") == 1
    assert fallback.count("call ptr (ptr) @pcc_rt_managed_data") == 1
    assert "range_check" in fallback and "icmp ult i64" in fallback and "icmp eq i8" in fallback
    assert "count_fallback_data" in fallback and "count_fallback_range_ready" in fallback
    assert "pcc_rt_managed_alloc" not in fallback and "pcc_rt_managed_drop" not in fallback
    for item in (module, owner):
        verify_ir_text(str(item)); parse_relocatable(emit_owned_object(str(item), TARGET))
    assert emit_owned_object(str(owner),TARGET) == obj
    nil, nil_symbol, *_ = compile_count_component(COUNT_NIL,"ObserveCountNil")
    assert "ptr null" in nil.globals[nil_symbol].render()


def test_countstring_actual_ordinary_static_string_ir():
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.elf_x86_64 import parse_relocatable
    from tests.owned_ir_validation import verify_ir_text
    _, declaration, assembly = count_inputs()
    module = compile_countstring()
    body, symbol = emit_locked_count(declaration, assembly, target=TARGET, name="CountString")
    binding, obj = source_count_binding(declaration, assembly, target=TARGET, name="CountString")
    assert binding.parameters == ("string", "uint8") and binding.parameter_carrier == binding.result_carrier == ""
    text = module.globals[symbol].render()
    assert text == body.globals[symbol].render()
    assert "extractvalue { ptr, i64 }" in text and "icmp eq i8" in text and "icmp ult i64" in text
    assert "call " not in text and "store " not in text and "alloca" not in text
    for item in (module, body):
        verify_ir_text(str(item)); parse_relocatable(emit_owned_object(str(item),TARGET))
    assert emit_owned_object(str(body),TARGET) == obj
    # The original typed IR is unchanged since the prior qualification.
    # Bind the current x86 emitter object separately from that IR identity.
    assert sha256(str(body).encode()).hexdigest() == "5e712d0c18062d0beb274693a95d60e75eaadd5c5a38635fe8c3f706f4bbdc73"
    assert binding.object_sha256 == "e28b55f3a2fa8b917cfebb2e74657912a7c1cd83cee065e21699bfdddcfc8ffb"


@pytest.mark.parametrize("old,new",[
    ("return bytealg.Count(v,c)", "return bytealg.Count(v[:],c)"),
    ("return bytealg.Count(v,c)", "return bytealg.Count(nil,c)"),
    ("return bytealg.Count(v,c)", "return bytealg.Count(v,c)+1"),
    ("return bytealg.Count(v,c)", "return bytealg.Unknown(v,c)"),
    ("if n>1 {v[1]=b}", "if n>1 {x:=v;_=x}"),
    ("if n>1 {v[1]=b}", "if n>1 {p:=&v[1];*p=b}"),
    ("if n>1 {v[1]=b}", "if n>1 {v=bytealg.MakeNoZero(n)}"),
])
def test_count_rejects_unproved_owner_escapes(old,new):
    with pytest.raises((GoDiagnostic,UnsupportedGo)):
        compile_count_component(COUNT_CONSUMER.replace(old,new))


def test_count_locked_source_assembly_and_object_binding():
    raw, declaration, assembly = count_inputs()
    make,_ = source_bytealg_binding(raw,target=TARGET)
    for name in ("Count", "CountString"):
        count,_ = source_count_binding(declaration,assembly,target=TARGET,name=name)
        for changed in ((declaration+b"\n",assembly),(declaration,assembly+b"\n")):
            with pytest.raises(GoSourcePlanError):
                source_count_binding(*changed,target=TARGET,name=name)
        for mutant in (replace(count, object_sha256="0"*64), replace(count, assembly_sha256="0"*64),
                       replace(count, source_sha256="0"*64), replace(count, parameter_carrier="foreign")):
            with pytest.raises(GoSourcePlanError):
                verify_count_source_bindings(((COUNT_SOURCE,declaration.decode()),),"internal/bytealg",
                    {name:mutant},TARGET,assembly,names=(name,))
    with pytest.raises(GoSourcePlanError):
        source_count_binding(declaration,assembly,target="arm64-apple-darwin",name="Count")


def test_original_count_fallback_requires_exact_checked_typed_body():
    from pcc.frontends.go.native_byte_count import checked_count_fallback, locked_count_declarations
    from pcc.frontends.go.native_byte_compare import source_compare_binding,COMPARE_SOURCE,COMPARE_ASSEMBLY
    from pcc.frontends.go.sema import Analyzer
    from pcc.frontends.go.syntax import GoParser,Program
    _,raw,assembly=count_inputs()
    original,_,_=locked_count_declarations(raw,assembly,target=TARGET)
    proof=checked_count_fallback(original,raw,assembly,target=TARGET)
    chosen=Program(original.token,[proof.function],[])
    # Exact ordinary source without the source-bound full-owner proof still
    # lacks a general slice-parameter contract.
    with pytest.raises(UnsupportedGo) as gap:
        Analyzer(chosen,require_main=False,package_path="internal/bytealg").analyze()
    assert gap.value.code == "go.unsupported.slice-storage"
    assert (gap.value.filename,gap.value.line,gap.value.column)==(COUNT_SOURCE,16,21)
    # A parsed AST changed independently of the locked bytes cannot claim it.
    for old,new in ((b"n++",b"n--"),(b"x == c",b"x != c"),(b"n := 0",b"n := 1")):
        bad=GoParser().parse(raw.replace(old,new,1).decode(),COUNT_SOURCE,require_main=False)
        with pytest.raises(GoSourcePlanError):
            checked_count_fallback(bad,raw,assembly,target=TARGET)
    compare,_=source_compare_binding((UPSTREAM/COMPARE_SOURCE).read_bytes(),
                                     (UPSTREAM/COMPARE_ASSEMBLY).read_bytes(),target=TARGET)
    assert compare.object_sha256=="c0ed583ca8961aadbfab7ac7f4fad6b7802aed1fc6651308e693ec4d219064be"


def test_countstring_keeps_existing_string_and_alias_restrictions():
    for source in ('''package main
import "internal/bytealg"
func main(){a:="a";_=bytealg.CountString(a+"b",97)}''',
        '''package main
import "internal/bytealg"
import "unsafe"
func main(){b:=byte(97);s:=unsafe.String(&b,1);_=bytealg.CountString(s,97)}'''):
        with pytest.raises(UnsupportedGo):
            compile_countstring(source)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64","amd64"))
def test_countstring_owned_native(tmp_path, monkeypatch):
    from tests.go.owned_execution import compile_module
    from tests.go.test_strings import forbid_external_compiler, write_artifact, run, Execution
    with monkeypatch.context() as denied:
        forbid_external_compiler(denied)
        artifact = compile_module(compile_countstring())
    binary = tmp_path/"countstring-native"
    write_artifact(artifact,binary)
    result=run(binary)
    (tmp_path/"countstring-native.json").write_text(json.dumps({
        "source_sha256":COUNT_SOURCE_SHA256,"assembly_sha256":COUNT_ASSEMBLY_SHA256,
        "consumer_sha256":sha256(STRING_FIXTURE.read_bytes()).hexdigest(),
        "executable_sha256":sha256(artifact.executable).hexdigest(),"object_sha256":sha256(artifact.object).hexdigest(),
        "status":result.returncode,"stdout":result.stdout.hex(),"stderr":result.stderr.hex()},indent=2))
    assert result == Execution(0,b"",b"")


@pytest.mark.integration
@pytest.mark.xdist_group(name="go-reference")
@pytest.mark.pcc_gate(env="PCC_GO_REFERENCE",platforms=("linux",),machines=("x86_64","amd64"))
def test_count_original_official_go(tmp_path):
    go=Path(os.environ["PCC_GO_REFERENCE"]).resolve(strict=True)
    env=dict(os.environ,GOTOOLCHAIN="local",GOOS="linux",GOARCH="amd64",GOAMD64="v1",CGO_ENABLED="0",
        GOPROXY="off",GOSUMDB="off",GO111MODULE="off",GOFLAGS="",GOCACHE=os.environ["PCC_GO_REFERENCE_CACHE"])
    assert subprocess.check_output([str(go),"version"],env=env,timeout=10)==b"go version go1.27.3 linux/amd64\n"
    root=Path(subprocess.check_output([str(go),"env","GOROOT"],env=env,text=True,timeout=10).strip()).resolve(strict=True)
    assert [(root/file).read_bytes() for file in (BYTEALG_SOURCE,COUNT_SOURCE,COUNT_ASSEMBLY)] == list(count_inputs())
    driver='''package bytealg_test
import ("testing"; "internal/bytealg")
func TestPCCCount(t *testing.T) {
    if ObserveCount(0,1,2,0)!=0 || ObserveCount(1,255,0,255)!=1 ||
       ObserveCount(2,255,255,255)!=2 || ObserveCount(2,0,255,0)!=1 ||
       ObserveCount(2,128,255,0)!=0 || ObserveCountNil(255)!=0 {t.Fatal("ordinary Count")}
    for _,n:=range []int{1,7,8,16,63,64,257,4096} {
        b:=make([]byte,n); want:=0
        for i:=0;i<n;i++ {b[i]=byte(i*37);if b[i]==255 {want++}}
        if bytealg.Count(b,255)!=want {t.Fatal("full byte count")}
    }
}
'''
    # The reference test-only same-package wrapper calls the unchanged
    # private upstream function (the test itself is in an external package,
    # avoiding a testing -> internal/bytealg import cycle).
    fallback_export='''package bytealg
func PCCCountGenericForTest(b []byte,c byte) int {return countGeneric(b,c)}
'''
    fallback_driver='''package bytealg_test
import ("testing"; "internal/bytealg")
func TestPCCCountFallback(t *testing.T) {
    if bytealg.PCCCountGenericForTest(nil,255)!=0 || bytealg.PCCCountGenericForTest([]byte{},0)!=0 {t.Fatal("nil/empty fallback")}
    for _,n:=range []int{1,7,8,16,63,64,257,4096} {
        b:=make([]byte,n)
        for i:=range b { b[i]=byte(i*37) }
        for j:=0;j<256;j++ {
            want:=0
            for i:=range b {if b[i]==byte(j) {want++}}
            if bytealg.PCCCountGenericForTest(b,byte(j))!=want || bytealg.Count(b,byte(j))!=want {t.Fatal("original fallback")}
        }
    }
}
'''
    sources=(COUNT_CONSUMER,COUNT_NIL,driver,fallback_driver,fallback_export)
    mapping={}
    for i,source in enumerate(sources):
        filename="pcc_count_"+str(i)+"_test.go"
        virtual=(root/COUNT_SOURCE).parent/filename
        assert not virtual.exists()
        actual=tmp_path/filename;actual.write_text(source);mapping[str(virtual)]=str(actual)
    # Same unmodified ordinary CountString main, supplied as a named virtual
    # Go source under GOROOT/src; package internal import rules still apply.
    string_virtual=root/"src"/"pcc_owned_countstring_probe.go"
    assert not string_virtual.exists()
    mapping[str(string_virtual)]=str(STRING_FIXTURE.resolve())
    overlay=tmp_path/"overlay.json";overlay.write_text(json.dumps({"Replace":mapping}))
    inputs=(str(go),"test","-overlay",str(overlay),"-run","^TestPCCCount(Fallback)?$","-count=1","-v","internal/bytealg")
    first=subprocess.run(inputs,cwd=tmp_path,env=env,capture_output=True,timeout=120)
    second=subprocess.run([str(go),"run","-overlay",str(overlay),str(string_virtual)],
                          cwd=root/"src",env=env,capture_output=True,timeout=120)
    (tmp_path/"count-official.json").write_text(json.dumps({
        "go_sha256":sha256(go.read_bytes()).hexdigest(),"source_sha256":COUNT_SOURCE_SHA256,
        "assembly_sha256":COUNT_ASSEMBLY_SHA256,"consumer_sha256":[sha256(s.encode()).hexdigest() for s in sources[:2]],
        "countstring_consumer_sha256":sha256(STRING_FIXTURE.read_bytes()).hexdigest(),
        "fallback_reference_driver_sha256":sha256(fallback_driver.encode()).hexdigest(),
        "fallback_reference_wrapper_sha256":sha256(fallback_export.encode()).hexdigest(),
        "results":[{"status":r.returncode,"stdout":r.stdout.hex(),"stderr":r.stderr.hex()} for r in (first,second)]},indent=2))
    assert first.returncode==0 and b"--- PASS: TestPCCCount " in first.stdout,first.stderr
    assert b"--- PASS: TestPCCCountFallback " in first.stdout,first.stderr
    assert (second.returncode,second.stdout,second.stderr)==(0,b"",b"")
    assert not any(Path(name).exists() for name in mapping)
