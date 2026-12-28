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

HELPERS = ("_iter_py_sources_under", "run_cache_identity")


def _repo_root() -> Path:
    cur = Path(__file__).resolve().parent
    while cur != cur.parent:
        if (cur / "AGENTS.md").exists():
            return cur
        cur = cur.parent
    raise RuntimeError("AGENTS.md not found above " + __file__)


@pytest.mark.parametrize("name", HELPERS)
def test_both_drivers_use_the_same_helper(name):
    assert getattr(cli_core, name) is getattr(shared, name)
    assert getattr(cli_bootstrap, name) is getattr(shared, name)


@pytest.mark.parametrize(
    "text", ["", "a", "pcc/driver/cli_core.py", "x" * 100, "é中文", "0" * 4096],
)
def test_text_hash_matches_the_request_encoding(tmp_path, text, monkeypatch):
    import hashlib
    import sys

    script = str(tmp_path / "program.py")
    for name in ("PCC_PYTHON_IR_PASSES", "PCC_PY_DEBUG_INFO", "PCC_SELF_LINK", "PCC_GPU_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    request = (shared._PY_RUN_CACHE_VERSION, script, "False", "on", "self", sys.platform, text, "", "")
    actual = shared.run_cache_identity(script, (), "", "", False, "on", "self", module_name=text)
    expected = hashlib.sha256(("\0".join(request) + "\0pcc\0\0False\0\0\0").encode("utf-8"))
    assert actual == expected.hexdigest()


@pytest.mark.parametrize(
    "data", [b"", b"abc", bytes(range(256)), b"\x00" * 1024, b"\xff" * 33, b"x" * 65536 + b"y"],
    ids=["empty", "short", "all-bytes", "zeros", "max-byte", "two-reads"],
)
def test_bytes_hash_matches_the_request_encoding(tmp_path, data, monkeypatch):
    import hashlib
    import sys

    script = str(tmp_path / "program.py")
    path = tmp_path / "object.o"
    args = (script, (), "", "", False, "on", "self")
    for name in ("PCC_PYTHON_IR_PASSES", "PCC_PY_DEBUG_INFO", "PCC_SELF_LINK", "PCC_GPU_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    path.write_bytes(data)
    key = shared.run_cache_identity(*args, link_args=(str(path),))
    assert key == shared.run_cache_identity(*args, link_args=(str(path),))
    path.write_bytes(data + b"\x00")
    assert key != shared.run_cache_identity(*args, link_args=(str(path),))
    assert key != shared.run_cache_identity(*args)
    request = (shared._PY_RUN_CACHE_VERSION, script, "False", "on", "self", sys.platform, "", "", "")
    expected = hashlib.sha256(("\0".join(request) + "\0").encode("utf-8"))
    expected.update(("link-arg\0" + str(path) + "\0" + str(path) + "\0").encode("utf-8"))
    expected.update(b"object\0" + hashlib.sha256(data).digest() + b"pcc\0\0False\0\0\0")
    assert key == expected.hexdigest()


import pcc.driver.cli_bootstrap_array_core as array_core

def test_package_and_array_search_share_the_string_cursor():
    from pcc.driver.cli_contract import _native_find_from

    assert cli_bootstrap._native_find_from is array_core._native_find_from is _native_find_from
    text = "π𐐀\0π𐐀α"
    assert _native_find_from(text, "π𐐀", 1) == 3
    assert _native_find_from(text, "\0π", 2) == 2
    assert _native_find_from(text, "𐐀", len(text)) == -1
    assert _native_find_from(text, "", 12) == 12
    assert cli_bootstrap._native_json_string_after('{"α":"略","id":"结果"}', '"id":"', 5) == "结果"
    assert array_core._native_array_literal_dtype("[False, True]") == "bool"


# These helpers still live in more than one translation unit.
OTHER_COPIES = (
    ("_json_int_list", cli_bootstrap, array_core),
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
        reference = sorted(str(path) for path in files)
        assert expected == reference and expected, root
        assert cli_bootstrap._iter_py_sources_under(target) == expected
        assert cli_core._iter_py_sources_under(target) == expected
