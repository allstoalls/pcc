"""Actual typed managed Go main, not the bare syscall-only scalar startup."""
import pytest

from pcc.frontends.go import GO_MAIN_SYMBOL, GoDiagnostic, UnsupportedGo, compile_go
from pcc.frontends.go.scalar_slice_group import compile_ordinary_managed_go_program
from pcc.driver.cli_program_link import PROGRAM_TARGETS
from pcc.driver.cli_go_program import link_go_program, link_managed_go_program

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


@pytest.mark.parametrize("target",PROGRAM_TARGETS)
def test_managed_program_compiles_for_every_target(target):
    p=compiled(target=target)
    assert p.target==target and "pcc_rt_managed_alloc" in p.module.globals


WITH_LIBRARY = SOURCE.replace("package main", """package main
import b "math/bits"
import "math"
import "hash/crc32"
""").replace("println(Observe(77,-4))", """
 println(b.OnesCount64(uint64(Observe(77,0))), math.Sqrt(4)==2, crc32.ChecksumIEEE([]byte("abc")))
""")


def test_standard_calls_preserve_managed_owner_release():
    module = compiled(WITH_LIBRARY).module
    assert {"pcc_rt_managed_alloc", "pcc_bits_ones", "sqrt", "pcc_zlib_crc32_update"} <= set(module.globals)
    consumer = module.globals["__pcc_go_main_4f627365727665"].render()
    assert consumer.count("@pcc_rt_managed_drop") == 7
    assert "pcc_bits_ones" not in consumer


@pytest.mark.parametrize("replacement", [
    'import . "math/bits"', 'import append "math/bits"', 'import b "example.org/bits"',
])
def test_library_imports_cannot_hide_owner_operations(replacement):
    with pytest.raises(UnsupportedGo, match="closed same-package"):
        compiled(WITH_LIBRARY.replace('import b "math/bits"', replacement))


@pytest.mark.integration
@pytest.mark.parametrize("index, status, error", [
    (0, 0, "3 true 891568578\n"),
    (77, 2, "panic: runtime error: index out of range [77] with length 77\n"),
])
def test_standard_calls_with_managed_backing(index, status, error, tmp_path, pcc_runtime_archive, monkeypatch):
    from tests.go.test_go_cli_program import build, run

    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("GOROOT", str(tmp_path / "absent"))
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = WITH_LIBRARY.replace("Observe(77,0)", f"Observe(77,{index})")
    built, binary = build(tmp_path, "managed", source)
    assert built == 0
    assert run(binary) == (status, "", error)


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
