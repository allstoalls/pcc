"""The CLI drivers must use the same request hash and source walk.

The standalone CLI gate checks for CPython calls. Stage2 exercises the
shared functions in the full native compiler.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

import pcc.driver.cli_bootstrap as cli_bootstrap
import pcc.driver.cli_core as cli_core
import pcc.driver.cli_shared_paths as shared

HELPERS = ("_fnv1a_update_u64", "_fnv1a_update_bytes_u64", "_iter_py_sources_under")
FNV_OFFSET = 1469598103934665603


def _repo_root() -> Path:
    cur = Path(__file__).resolve().parent
    while cur != cur.parent:
        if (cur / "AGENTS.md").exists():
            return cur
        cur = cur.parent
    raise RuntimeError("AGENTS.md not found above " + __file__)


@pytest.mark.parametrize("name", (*HELPERS, "run_cache_identity"))
def test_both_drivers_use_the_same_helper(name):
    assert getattr(cli_core, name) is getattr(shared, name)
    assert getattr(cli_bootstrap, name) is getattr(shared, name)


def _expected_hash(data):
    value = FNV_OFFSET
    for byte in data:
        value = ((value ^ byte) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return value


@pytest.mark.parametrize(
    "text",
    ["", "a", "pcc/driver/cli_core.py", "x" * 100, "é中文", "0" * 4096],
)
def test_text_hash_matches_the_request_encoding(text):
    expected = _expected_hash(ord(char) & 255 for char in text)
    assert cli_bootstrap._fnv1a_update_u64(FNV_OFFSET, text) == expected
    assert cli_core._fnv1a_update_u64(FNV_OFFSET, text) == expected


@pytest.mark.parametrize(
    "data", [b"", b"abc", bytes(range(256)), b"\x00" * 1024, b"\xff" * 33]
)
def test_bytes_hash_matches_the_request_encoding(data):
    expected = _expected_hash(data)
    assert cli_bootstrap._fnv1a_update_bytes_u64(FNV_OFFSET, data) == expected
    assert cli_core._fnv1a_update_bytes_u64(FNV_OFFSET, data) == expected


import pcc.driver.cli_bootstrap_array_core as array_core

# These helpers still live in more than one translation unit.
OTHER_COPIES = (
    ("_json_int_list", cli_bootstrap, array_core),
    ("_native_find_from", cli_bootstrap, array_core),
    ("_should_consume_emit_llvm_value", cli_bootstrap, cli_core),
    ("_write_text", array_core, cli_core),
)


@pytest.mark.parametrize(
    "name,first,second", OTHER_COPIES, ids=[entry[0] for entry in OTHER_COPIES]
)
def test_other_cli_helper_copies_are_source_identical(name, first, second):
    ours = ast.dump(ast.parse(inspect.getsource(getattr(first, name))))
    theirs = ast.dump(ast.parse(inspect.getsource(getattr(second, name))))
    assert ours == theirs, (
        f"{name} drifted between {first.__name__} and {second.__name__}"
    )


def test_source_walk_matches_both_entry_points():
    for root in ("pcc/backend", "pcc/frontends/python/codegen", "pcc/driver/cli_core.py"):
        target = str(_repo_root() / root)
        expected = shared._iter_py_sources_under(target)
        inputs = Path(target)
        files = inputs.rglob("*.py") if inputs.is_dir() else [inputs]
        reference = sorted(str(path) for path in files if "__pycache__" not in path.parts)
        assert expected == reference and expected, root
        assert cli_bootstrap._iter_py_sources_under(target) == expected
        assert cli_core._iter_py_sources_under(target) == expected
