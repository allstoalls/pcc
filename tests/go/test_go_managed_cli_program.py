"""Actual typed managed Go main, not the bare syscall-only scalar startup."""
import subprocess

import pytest

from pcc.frontends.go import GO_MAIN_SYMBOL, GoDiagnostic, UnsupportedGo, compile_go
from pcc.frontends.go.scalar_slice_group import compile_ordinary_managed_go_program
from pcc.driver.cli_program_link import PROGRAM_TARGETS
from pcc.driver.cli_go_program import (
    compile_go_program,
    link_go_program, link_managed_go_program,
)

TARGET = "x86_64-unknown-linux-gnu"
SOURCE = """package main
func Build(n uint32) []uintptr {
 var a []uintptr
 for i := uint32(0); i < n; i++ { a=append(a, uintptr(i+7)) }
 return a
}
func Observe(n uint32, index int) uintptr {
 a := Build(n)
 if index == -2 { return uintptr(len(a)) }
 if index == -3 { return uintptr(cap(a)) }
 if index == -4 { return uintptr(len(a))+uintptr(cap(a))+a[0] }
 return a[index]
}
func main(){println(Observe(77,-4))}
"""


def compiled(source=SOURCE, *, target=TARGET):
    return compile_ordinary_managed_go_program((("main.go",source),), target_triple=target)


def test_same_package_managed_main_uses_scalar_wrapper_and_private_owner_abi():
    with pytest.raises(UnsupportedGo,match="slice types require"):
        compile_go(SOURCE)
    p=compiled(); text=str(p.module)
    entry=p.module.globals[GO_MAIN_SYMBOL].render()
    assert entry.startswith("define void @"+GO_MAIN_SYMBOL)
    assert "call i64 (i32, i64) @__pcc_go_main_4f627365727665" in entry
    assert "pcc_rt_managed" not in entry
    producer=p.module.globals["__pcc_go_main_4275696c64"].render()
    consumer=p.module.globals["__pcc_go_main_4f627365727665"].render()
    assert producer.startswith("define internal i32")
    assert consumer.startswith("define internal i64")
    assert "scalar_consumer_acquire_failed" in consumer
    assert "pcc_rt_managed_element_count" in consumer
    assert "pcc_rt_managed_data" in consumer
    assert consumer.count("@pcc_rt_managed_drop")==7
    assert "{ptr, i64, i64}" not in producer and "{ptr, i64, i64}" not in consumer


def test_managed_program_rejects_bare_link_and_another_target():
    p=compiled()
    with pytest.raises(ValueError,match="owned runtime startup and companion"):
        link_go_program(p.module,TARGET)
    with pytest.raises(ValueError,match="no qualified managed Go program"):
        link_managed_go_program(p,"arm64-apple-darwin",archive="a",companion="b")


@pytest.mark.integration
def test_managed_program_runs_on_this_host(tmp_path,pcc_runtime_archive,capsys,monkeypatch):
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE",str(pcc_runtime_archive))
    source=tmp_path/"slices.go"; source.write_text(SOURCE)
    output=tmp_path/"slices"
    assert compile_go_program(str(source),str(output),print)==0,capsys.readouterr()
    ran=subprocess.run([str(output)],capture_output=True,timeout=30)
    assert (ran.returncode,ran.stdout,ran.stderr)==(0,b"",b"212\n")


@pytest.mark.parametrize("target",PROGRAM_TARGETS)
def test_managed_program_compiles_for_every_target(target):
    p=compiled(target=target)
    assert p.target==target and "pcc_rt_managed_alloc" in p.module.globals


@pytest.mark.parametrize("old,new",[
    ("return a[index]", "b := a; return b[index]"),
    ("return a[index]", "a = Build(n); return a[index]"),
    ("return a[index]", "a[index] = 8; return a[index]"),
    ("return a[index]", "return a"),
    ("return a[index]", "return a[-1]"),
    ("a := Build(n)", "a := Missing(n)"),
    ("func main(){println(Observe(77,-4))}", "func main(){a := Build(77); println(len(a))}"),
])
def test_same_package_owner_refuses_escape_or_direct_ordinary_slice_use(old,new):
    with pytest.raises((UnsupportedGo,GoDiagnostic)):
        compiled(SOURCE.replace(old,new))
