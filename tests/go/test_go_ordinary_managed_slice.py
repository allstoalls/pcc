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
        compile_component(target="aarch64-unknown-linux-gnu")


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
    for path in ("pcc/frontends/go/scalar_slice_group.py","pcc/frontends/go/sema.py",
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
