"""Owned component proof, not complete internal/cpu or upstream math/bits."""
from hashlib import sha256
from pathlib import Path

import pytest

from pcc.frontends.go import UnsupportedGo, compile_go
from pcc.frontends.go.scalar_slice_group import (
    compile_locked_data_cache_entry, compile_scalar_slice_owner_group_entry,
)
from pcc.frontends.go.source_plan import GoSourcePlanError, TRIPLE
from pcc.support.managed_objects import ManagedContractError


ROOT = Path(__file__).resolve().parents[2]
CPU = ROOT / "tests/go/upstream/go1.27.3/src/internal/cpu"
SOURCE = """package p
func Entry(n uint32, mode uint32) []uintptr {
 if mode == 0 { return nil }
 return build(n, mode)
}
func build(n uint32, mode uint32) []uintptr {
 var data []uintptr
 for i := uint32(0); i < n; i++ {
  data = append(data, uintptr(i))
  if mode == 2 && len(data) == 1 { return nil }
 }
 if mode == 3 { return forward(uint32(len(data))) }
 return data
}
func forward(n uint32) []uintptr {
 var result []uintptr
 result = append(result, uintptr(n))
 return result
}
"""


def compile_component(source=SOURCE, *, target=TRIPLE):
    return compile_scalar_slice_owner_group_entry((("exclusive.go", source),),
        function_name="Entry", target_triple=target)


def locked_inputs():
    names = ("datacache_x86.go", "cpu_x86.go", "cpu_x86.s")
    expected = (
        "bbd50f64070d9497f062de27710a17d1aead867054d7dd9143bf063cdcd4fbea",
        "395ce0d3004df63df376585519bc1b46303b206415c1915ab80b7bead155e26a",
        "ee4dca9916b29475e600d85f71f0dfd134496d153c77d20a643b139cc6e18fed",
    )
    raw = tuple((CPU / name).read_bytes() for name in names)
    assert tuple(sha256(item).hexdigest() for item in raw) == expected
    return raw


def test_typed_group_emits_only_exclusive_foreign_owner_result():
    module, symbol = compile_component()
    assert symbol == "__pcc_go_main_456e747279"
    entry = module.globals[symbol].render()
    build = module.globals["__pcc_go_main_6275696c64"].render()
    assert "define i32 @" + symbol in entry and "i32" in entry and "ptr" in entry
    assert "scalar_group_invalid" in entry and "icmp ult i64" in entry
    assert "@__pcc_go_main_6275696c64" in entry
    assert "scalar_group_append_failed" in build and "@__pcc_go_scalar_append_owned_uintptr" in build
    assert "@pcc_rt_managed_drop" in build
    assert "@__pcc_go_main_666f7277617264" in build
    assert "slice_owner" in build and "slice_length" in build
    # No borrowed Go header, no array payload address escapes a frame.
    assert "{ptr, i64, i64}" not in entry and "{ptr, i64, i64}" not in build
    failed = build.split("scalar_group_append_failed:", 1)[1].split("\n\n", 1)[0]
    assert "@pcc_rt_managed_drop" in failed and "ret i32" in failed
    assert "store ptr" in failed and "store i64" in failed  # only reset private state


def test_exact_original_cpu_cache_component_uses_source_bound_native_cpuid():
    module, symbol, cpuid = compile_locked_data_cache_entry(*locked_inputs(), target_triple=TRIPLE)
    assert symbol == "__pcc_go_pkg_696e7465726e616c2f637075_44617461436163686553697a6573"
    assert sha256(cpuid).hexdigest() == "9622ab5281faa5b1f2536bc2e7d3e8b0b295371f9219b656d21a677a873d2bc4"
    assert cpuid.startswith(b"\x7fELF")
    ir = str(module)
    for name in ("44617461436163686553697a6573", "67657444617461436163686553697a6573496e74656c",
                 "67657444617461436163686553697a6573414d44", "6578747261637442697473"):
        assert "__pcc_go_pkg_696e7465726e616c2f637075_" + name in ir
    assert "declare" in module.globals["__pcc_go_pkg_696e7465726e616c2f637075_6370756964"].render()
    assert ir.count("call i32 (ptr, ptr, i64) @__pcc_go_scalar_append_owned_uintptr") == 4
    # Source panic guards and target scalar bit calculations are still emitted.
    assert "scalar_group_append_failed" in ir and "negative_shift_count" in ir


@pytest.mark.parametrize("old,new", (
    ("return build(n, mode)", "return Entry(n, mode)"),
    ("var data []uintptr", "var data []uintptr; copy := data; _ = copy"),
    ("data = append(data, uintptr(i))", "data = append(data, uintptr(i), 7)"),
    ("data = append(data, uintptr(i))", "data[0] = uintptr(i)"),
    ("return data", "return append(data, 2)"),
    ("return data", "return data[1:]"),
    ("return data", "var x []uintptr; return x"),
))
def test_unproved_other_slice_ownership_remains_rejected(old, new):
    assert old in SOURCE
    with pytest.raises(UnsupportedGo, match="closed exclusive owners"):
        compile_component(SOURCE.replace(old, new, 1))


def test_ordinary_go_and_unqualified_target_remain_closed():
    ordinary = SOURCE.replace("package p", "package main") + "\nfunc main(){}"
    with pytest.raises(UnsupportedGo, match="shared-runtime backing storage"):
        compile_go(ordinary)
    with pytest.raises(ManagedContractError, match="no Go slice storage for riscv64"):
        compile_component(target="riscv64-unknown-linux-gnu")
    with pytest.raises(UnsupportedGo, match="closed exclusive owners"):
        compile_component(SOURCE + "\nfunc external() uint32\n")


@pytest.mark.parametrize("index", (0, 1, 2))
def test_pinned_source_or_assembly_mutation_cannot_keep_native_owner(index):
    raw = list(locked_inputs())
    raw[index] = raw[index] + b"\n"
    with pytest.raises(GoSourcePlanError, match="identity differs"):
        compile_locked_data_cache_entry(*raw, target_triple=TRIPLE)


def test_new_go_managed_source_changes_keep_shared_native_obligation():
    import json
    from scripts import ci_validation_plan as plan
    from scripts.ci_validation_owners import read_manifest
    manifest = read_manifest(ROOT)
    shared = json.loads((ROOT / "scripts/data/ci_validation_shared.json").read_text())
    owner = "tests/runtime_shared/test_go_scalar_slice_owner_group.py"
    assert sum(group.count(owner) for group in shared["groups"].values()) == 1
    assert (ROOT / owner).is_file()
    for path in ("pcc/frontends/go/scalar_slice_group.py", "tests/go/test_scalar_slice_owner_group.py"):
        selected = plan.select([("M", path)], ownership_manifest=manifest)
        assert selected["domains"] == ["go", "shared"] and not selected["legacy"]
        assert {"domain": "shared", "lane": "integration"} in selected["matrix_native"]["include"]
    unrelated = plan.select([("M", "pcc/frontends/go/runes.py")], ownership_manifest=manifest)
    assert unrelated["domains"] == ["go"]


@pytest.mark.parametrize("index", (0, 1, 2))
def test_mutable_pinned_source_identity_is_never_admitted(index):
    raw = list(locked_inputs())
    raw[index] = bytearray(raw[index])
    with pytest.raises(GoSourcePlanError, match="identity differs"):
        compile_locked_data_cache_entry(*raw, target_triple=TRIPLE)
