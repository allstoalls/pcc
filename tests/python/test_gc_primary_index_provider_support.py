"""Independent provider/source ABI checks; never execute a GC probe or collector."""

import ast
from pathlib import Path
import shutil

import pytest

from tests.python.gc_primary_index_provider_support import (
    CONSTANTS,
    FUNCTIONS,
    STORAGE,
    canonical_provider_source,
    emit_provider_object,
)

RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime"


def test_provider_uses_exact_canonical_functions_constants_and_storage():
    source, receipt = canonical_provider_source(RUNTIME)
    selected = ast.parse(source)
    tracking = ast.parse((RUNTIME / "py/freestanding_gc_tracking.py").read_text())
    state = ast.parse((RUNTIME / "py/freestanding_gc_state.py").read_text())
    functions = {node.name: node for node in tracking.body if isinstance(node, ast.FunctionDef)}
    actual_functions = [node for node in selected.body if isinstance(node, ast.FunctionDef)]
    assert [node.name for node in actual_functions] == list(FUNCTIONS)
    assert [ast.dump(node) for node in actual_functions] == [ast.dump(functions[name]) for name in FUNCTIONS]
    constants = {node.target.id: node for node in tracking.body
                 if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)}
    assert [ast.dump(node) for node in selected.body if isinstance(node, ast.AnnAssign)] == [
        ast.dump(constants[name]) for name in CONSTANTS
    ]
    def storage_nodes(tree):
        return [node for node in tree.body if isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id == "define_global_i64_array"
                and node.value.args[0].value == STORAGE]
    assert [ast.dump(node) for node in storage_nodes(selected)] == [ast.dump(node) for node in storage_nodes(state)]
    assert receipt["storage_bytes"] == 4224
    assert (receipt["shard_count"], receipt["shard_stride"], receipt["primary_offset"]) == (32, 128, 32)
    assert receipt["storage_bytes"] == (receipt["shard_count"] + 1) * receipt["shard_stride"]


@pytest.mark.parametrize("name", FUNCTIONS)
def test_provider_rejects_new_unselected_function_dependencies(tmp_path, name):
    py = tmp_path / "py"
    py.mkdir()
    tracking = (RUNTIME / "py/freestanding_gc_tracking.py").read_text()
    tree = ast.parse(tracking)
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
    lines = tracking.splitlines(keepends=True)
    lines.insert(function.body[0].lineno - 1, "    unselected_provider_dependency()\n")
    (py / "freestanding_gc_tracking.py").write_text("".join(lines))
    shutil.copyfile(RUNTIME / "py/freestanding_gc_state.py", py / "freestanding_gc_state.py")
    with pytest.raises(ValueError, match="dependencies changed.*unselected_provider_dependency"):
        canonical_provider_source(tmp_path)


def test_provider_rejects_nonzero_canonical_storage(tmp_path):
    py = tmp_path / "py"
    py.mkdir()
    state = (RUNTIME / "py/freestanding_gc_state.py").read_text()
    tree = ast.parse(state)
    storage = next(node for node in tree.body if isinstance(node, ast.Expr)
                   and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
                   and node.value.func.id == "define_global_i64_array"
                   and node.value.args[0].value == STORAGE)
    storage.value.args[1] = ast.Constant(1)
    (py / "freestanding_gc_state.py").write_text(ast.unparse(tree))
    shutil.copyfile(RUNTIME / "py/freestanding_gc_tracking.py", py / "freestanding_gc_tracking.py")
    with pytest.raises(ValueError, match="storage/layout contract changed"):
        canonical_provider_source(tmp_path)


def test_owned_provider_object_has_exact_independent_abi_closure(tmp_path):
    # Cross-emission is host-only. No linker, generated executable, runtime
    # archive, GC copy/index mutation, thread, reentry or collector is invoked.
    from pcc.backend import elf_x86_64 as elf

    path = emit_provider_object(RUNTIME, tmp_path, "x86_64-unknown-linux-gnu")
    symbols = elf.parse_relocatable(path.read_bytes()).symbols[1:]
    assert {symbol.name for symbol in symbols if symbol.section_index == elf.SHN_UNDEF} == set()
    assert {symbol.name for symbol in symbols
            if symbol.binding != elf.STB_LOCAL and symbol.section_index != elf.SHN_UNDEF} == {
        "pcc_gc_tracked_shard_address", "pcc_gc_tracked_shard_index",
        "pcc_gc_tracked_primary_index_cells", "pcc_gc_tracked_shards",
    }
    storage = next(symbol for symbol in symbols if symbol.name == "pcc_gc_tracked_shards")
    assert storage.size == 4224
    ir = (tmp_path / "primary-index-provider.ll").read_text()
    assert "define external ptr @pcc_gc_tracked_primary_index_cells(ptr " in ir


def test_isolated_dependencies_match_the_current_index_and_staging_abi():
    index = ast.parse((RUNTIME / "py/freestanding_gc_index_table.py").read_text())
    stage = ast.parse((RUNTIME / "py/freestanding_gc_alloc_stage.py").read_text())
    imports = {node.targets[0].id: ast.unparse(node.value)
               for node in index.body if isinstance(node, ast.Assign)
               and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)}
    assert imports["pcc_platform_abort"] == "extern('pcc_platform_abort', (), c_void)"
    enabled = [node for node in stage.body if isinstance(node, ast.Expr)
               and isinstance(node.value, ast.Call) and node.value.args
               and isinstance(node.value.args[0], ast.Constant)
               and node.value.args[0].value == "pcc_gc_alloc_stage_enabled"]
    assert len(enabled) == 1
    assert ast.unparse(enabled[0]) == "define_global_i32('pcc_gc_alloc_stage_enabled', 0)"
    header = (Path(__file__).with_name("fixtures") / "gc_index_native_dependencies.h").read_text()
    assert "extern int32_t pcc_gc_alloc_stage_enabled;" in header
    assert "_Noreturn void pcc_platform_abort(void);" in header


@pytest.mark.parametrize("standalone", (False, True))
def test_only_standalone_index_harness_links_isolated_dependencies(
    tmp_path, monkeypatch, standalone,
):
    import subprocess

    from tests.python import test_freestanding_gc_index_table as harness

    commands = []

    def record_command(argv, **kwargs):
        commands.append(argv)
        return subprocess.CompletedProcess(argv, 0, "gc-index-ok\n", "")

    monkeypatch.setattr(harness.subprocess, "run", record_command)
    monkeypatch.setattr(harness, "run_c_build", record_command)
    harness._build_and_run_harness(
        tmp_path, "index", ["index-or-runtime.o"], standalone=standalone,
    )
    assert (str(harness.INDEX_DEPENDENCIES) in commands[0]) is standalone
    assert ("-DPCC_INDEX_STANDALONE_STORAGE=1" in commands[0]) is standalone
    assert commands[0].count("index-or-runtime.o") == 1
    assert len(commands) == 2
