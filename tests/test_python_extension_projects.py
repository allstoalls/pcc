"""Check the real extension inputs without installing a package or executing setup.py."""

from email.parser import BytesHeaderParser
import json
import tomllib

import pytest

from pcc.frontends.rust.cargo_config import cargo_environment
from pcc.frontends.rust.syntax import lex
from scripts.pinned_releases import PROJECTS, load_lock


@pytest.mark.parametrize("directory", [
    "asyncpg-0.32.0", "rpds-py-2026.12.2", "jiter-0.19.0", "pydantic-core-2.50.5", "grpcio-1.86.1",
])
def test_sdist_identity(directory):
    root = PROJECTS / directory
    lock = load_lock(directory)
    metadata = BytesHeaderParser().parsebytes((root / "PKG-INFO").read_bytes())
    assert directory == metadata["Name"].replace("_", "-") + "-" + metadata["Version"]
    assert (metadata["Version"], metadata["License-Expression"]) == (lock["version"], lock["license"])
    assert (root / "LICENSE").is_file()


@pytest.mark.parametrize("directory,generated,module", [
    ("asyncpg-0.32.0", "asyncpg/pgproto/pgproto.c", "asyncpg.pgproto.pgproto"),
    ("asyncpg-0.32.0", "asyncpg/protocol/protocol.c", "asyncpg.protocol.protocol"),
    ("grpcio-1.86.1", "src/python/grpcio/grpc/_cython/cygrpc.cpp", "grpc._cython.cygrpc"),
])
def test_cython_extension_inputs(directory, generated, module):
    root = PROJECTS / directory
    reference = root / generated
    text = reference.read_text(encoding="utf-8")
    metadata = json.loads(text.partition("BEGIN: Cython Metadata")[2].partition("END: Cython Metadata")[0])
    assert metadata["module_name"] == module
    assert "PyInit_" + module.split(".")[-1] + "(void)" in text
    sources = metadata["distutils"]["sources"]
    assert root / sources[0] == reference.with_suffix(".pyx")
    assert not [name for name in sources if not (root / name).is_file()]
    if module == "grpc._cython.cygrpc":
        assert any(name.startswith("src/core/") and name.endswith(".cc") for name in sources)


def test_asyncpg_record_is_a_separate_c_extension():
    record = PROJECTS / "asyncpg-0.32.0/asyncpg/protocol/record/recordobj.c"
    assert "PyInit_record(void)" in record.read_text(encoding="utf-8")


@pytest.mark.parametrize("directory,crate,entry", [
    ("orjson-3.13.0", "orjson", "PyInit_orjson"),
    ("rpds-py-2026.12.2", "rpds", "pymodule"),
    ("jiter-0.19.0", "jiter_python", "pymodule"),
    ("pydantic-core-2.50.5", "_pydantic_core", "pymodule"),
])
def test_rust_extension_crate(directory, crate, entry):
    root = PROJECTS / directory
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    manifest = root / project["tool"]["maturin"].get("manifest-path", "Cargo.toml")
    cargo = tomllib.loads(manifest.read_text(encoding="utf-8"))
    workspace = tomllib.loads((root / "Cargo.toml").read_text(encoding="utf-8")) if manifest.parent != root else None
    assert "cdylib" in cargo["lib"]["crate-type"]
    env = dict(cargo_environment(cargo, workspace_manifest=workspace).variables)
    assert env["CARGO_CRATE_NAME"] == crate
    assert env["CARGO_PKG_VERSION"] == load_lock(directory)["version"]
    source = manifest.parent / cargo["lib"].get("path", "src/lib.rs")
    assert entry in {token.text for token in lex(source.read_text(encoding="utf-8"))}


def test_pydantic_core_locks_the_pinned_jiter_version():
    lock = tomllib.loads((PROJECTS / "pydantic-core-2.50.5/Cargo.lock").read_text(encoding="utf-8"))
    jiter = tomllib.loads((PROJECTS / "jiter-0.19.0/Cargo.toml").read_text(encoding="utf-8"))
    assert [pkg["version"] for pkg in lock["package"] if pkg["name"] == "jiter"] == [
        jiter["workspace"]["package"]["version"]
    ]
