"""Darwin's private NumPy header must follow the original checks and observed providers."""
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys

import pytest

from pcc.package.build_exec import _materialize_pcc_capi_include, _pcc_runtime_include_dir
from scripts import numpy_build_info, numpy_private_abi as private
from scripts import numpy_source_config as config
from scripts.bootstrap_parity import native_environment
from scripts.numpy_source_frontier import digest

STOCK = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"


def original_inputs(root):
    build = root / "source/build/pcc-package/meson-build"
    source = build.parents[2]
    for name in (*private.stock.PINS, private.CONSUMER):
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(STOCK / name, source / name)
    options = build / "meson-info/intro-buildoptions.json"
    options.parent.mkdir(parents=True)
    options.write_text(json.dumps([dict(name=k, value=v) for k, v in private.OPTIONS.items()]))
    targets = [{"type": "shared module", "filename": [str(build / "numpy/linalg/test.so")], "name": "test",
                "target_sources": [{"linker": ["pcc"], "parameters": ["-framework", "Accelerate"]}]}]
    options.with_name("intro-targets.json").write_text(json.dumps(targets))
    return build


def test_original_options_template_and_conditional_locale_include(tmp_path):
    build = original_inputs(tmp_path.resolve())
    proof = private.plan(build)
    assert len(proof["probes"]) == 134
    assert sum(p["mandatory"] for p in proof["probes"]) == 47
    macros = [p for p in proof["probes"] if "macro_symbol" in p]
    assert [p["name"] for p in macros] == ["isfinite", "isinf", "isnan", "signbit"]
    for probe in macros:
        header = private.stock.macro_header(probe)
        assert "#include <Python.h>" in header["source"]
        assert f"#ifndef {probe['name']}" in header["source"]
        assert private.stock.fallback_witness(probe)["kind"] == "builtin"
    ordinary = proof["probes"][0]
    assert private.stock.fallback_witness(ordinary) == ordinary
    locale, = [p for p in proof["probes"] if p["name"] == "strtold_l"]
    for variant in ("source", "fallback"):
        assert b"xlocale.h" not in private._code(locale, {}, variant)
        assert b"#include <xlocale.h>\n" in private._code(locale, {"HAVE_XLOCALE_H": 1}, variant)
    data, header = private._parameters(build, proof, {"HAVE_XLOCALE_H": 1})
    assert json.loads(data) == {"HAVE_XLOCALE_H": 1, "HAVE_EXTERNAL_LAPACK": 1}
    assert b"#define HAVE_EXTERNAL_LAPACK 1" in header and b"/* #undef HAVE_LIBUNWIND_H */" in header
    assert b"#mesondefine" not in header
    with pytest.raises(ValueError, match="absent"):
        private._parameters(build, proof, {"HAVE_BOGUS": 1})
    (build / "meson-info/intro-targets.json").write_text("[]")
    with pytest.raises(ValueError, match="targets"):
        private._parameters(build, proof, {})
    (build / "meson-info/intro-buildoptions.json").write_text("[]")
    with pytest.raises(ValueError, match="options"):
        private.plan(build)


@pytest.mark.parametrize("fault", ["ok", "unknown", "source", "target", "command", "exit", "signal",
                                   "stale"])
def test_unavailable_header_requires_the_exact_compiler_diagnostic(tmp_path, fault):
    build = original_inputs(tmp_path.resolve())
    proof = private.plan(build)
    work = tmp_path.resolve() / "proof"
    work.mkdir()
    src = work / "115-source.c"
    probe = proof["probes"][115]
    assert probe["name"] == "libunwind.h"
    code = probe["source"].encode()
    src.write_bytes(code)
    product = src.with_suffix(".o")
    log = src.with_suffix(".o.log")
    command = ["pcc1", "--target=arm64-apple-darwin", "--backend=self", "--no-cache",
               "--emit-obj", str(product), str(src)]
    error = 'Error: owned preprocessor: #error "Header \'libunwind.h\' could not be found"'
    state = dict(source=digest(src), object=None, status="failed", exit=1, error=error)
    if fault == "unknown":
        state["error"] = error = "Error: runtime not found"
    elif fault == "source":
        src.write_text("#include <other.h>\n")
    elif fault == "target":
        command[1] = "--target=x86_64-unknown-linux-gnu"
    elif fault == "command":
        command[0] = "cc"
    elif fault == "exit":
        state["exit"] = 0
    elif fault == "signal":
        state["exit"] = -9
    elif fault == "stale":
        product.write_bytes(b"previous")
    log.write_text(shlex.join(command) + "\n" + error + "\n")
    args = src.with_suffix(""), code, probe, [], ["pcc1"], state
    if fault == "ok":
        assert private._attempt(*args) is False
    else:
        with pytest.raises(ValueError):
            private._attempt(*args)


def _success_rows(proof):
    rows = {f"{i:03d}-source": {} for i in range(len(proof["probes"]) + 1)}
    for index, probe in enumerate(proof["probes"]):
        if "macro_symbol" in probe:
            rows[f"{index:03d}-header"] = {}
        if "consumer" in probe:
            rows[f"{index:03d}-consumer"] = {}
    return rows


@pytest.mark.parametrize("c, cpp", [(True, False), (True, True), (False, False)])
def test_shared_headers_follow_both_languages_without_losing_c_only_headers(tmp_path, monkeypatch, c, cpp):
    build = original_inputs(tmp_path.resolve())
    proof = private.plan(build)
    rows = _success_rows(proof)
    assert [p["name"] for p in proof["probes"] if "consumer" in p] == ["features.h"]
    if not c:
        del rows["111-consumer"]

    def observe(path, code, probe, *args):
        if probe["kind"] == "cpp-header":
            assert c and b"#include <features.h>" in code
            return cpp
        return c if probe["name"] == "features.h" else probe["name"] not in ("HAVE_FTELLO", "HAVE_FSEEKO")

    monkeypatch.setattr(private, "_attempt", observe)
    values = private._probes(build, tmp_path, [], ["pcc1"], proof, rows=rows)
    assert ("HAVE_FEATURES_H" in values) == (c and cpp)
    assert values["HAVE_XLOCALE_H"] == 1
    if c:
        del rows["111-consumer"]
        with pytest.raises(ValueError, match="missing NumPy probe"):
            private._probes(build, tmp_path, [], ["pcc1"], proof, rows=rows)
    (build.parents[2] / private.CONSUMER).write_text("")
    with pytest.raises(ValueError, match="changed NumPy private header consumer"):
        private.plan(build)


@pytest.mark.parametrize("fault", ["missing", "extra", "duplicate", "fallback", "header"])
def test_probe_inventory_must_match_the_requested_checks(tmp_path, monkeypatch, fault):
    build = original_inputs(tmp_path.resolve())
    proof = private.plan(build)
    if fault == "duplicate":
        (tmp_path / "rows.jsonl").write_text((json.dumps(["115-source", {}]) + "\n") * 2)
        with pytest.raises(ValueError, match="duplicate"):
            private._read_rows(tmp_path)
        return
    rows = _success_rows(proof)
    if fault == "missing":
        del rows["115-source"]
    elif fault == "header":
        del rows["100-header"]
    else:
        rows["000-fallback" if fault == "fallback" else "old"] = {}
    monkeypatch.setattr(private, "_attempt", lambda path, code, probe, *args:
                        probe["name"] not in ("HAVE_FTELLO", "HAVE_FSEEKO"))
    with pytest.raises(ValueError, match="missing|inventory"):
        private._probes(build, tmp_path, [], ["pcc1"], proof, rows=rows)


def test_queries_and_semantic_witness_cover_distinct_cases(tmp_path, monkeypatch):
    build = original_inputs(tmp_path.resolve())
    proof = private.plan(build)
    rows = _success_rows(proof)
    probed = set()

    def observe(path, code, probe, includes, driver, state):
        probed.add(probe["name"])
        return probe["name"] not in ("HAVE_FTELLO", "HAVE_FSEEKO")

    monkeypatch.setattr(private, "_attempt", observe)
    values = private._probes(build, tmp_path, [], ["pcc1"], proof, rows=rows)
    assert values["HAVE_FTELLO"] == values["HAVE_FSEEKO"] == 1
    assert not any(name.startswith("HAVE_ATTRIBUTE_") for name in values)
    assert "builtin-operations" in probed and "longdouble" in probed
    assert values["HAVE_LDOUBLE_IEEE_DOUBLE_LE"] == 1
    monkeypatch.setattr(private, "_attempt", lambda path, *args: path.name != "134-source")
    with pytest.raises(ValueError, match="builtin-operations"):
        private._probes(build, tmp_path, [], ["pcc1"], proof, rows=rows)


def test_a_failed_macro_does_not_request_a_header_probe(tmp_path, monkeypatch):
    build = original_inputs(tmp_path.resolve())
    proof = private.plan(build)
    rows = _success_rows(proof)
    rows["100-fallback"] = {}
    seen = []

    def observe(path, code, probe, *args):
        seen.append(path.name)
        return probe["name"] not in ("isfinite", "HAVE_FTELLO", "HAVE_FSEEKO")

    monkeypatch.setattr(private, "_attempt", observe)
    with pytest.raises(ValueError, match="inventory"):
        private._probes(build, tmp_path, [], ["pcc1"], proof, rows=rows)
    del rows["100-header"]
    private._probes(build, tmp_path, [], ["pcc1"], proof, rows=rows)
    assert "100-header" not in seen and "101-header" in seen


def test_linux_macro_recheck_links_without_inventing_external_addresses(tmp_path):
    from pcc.backend.elf_x86_64 import emit_relocatable, parse_relocatable
    from pcc.backend.x86_64_asm_driver import assemble_file
    from scripts import numpy_source_private_config as linux

    proof = private.plan(original_inputs(tmp_path.resolve()))
    start = parse_relocatable(emit_relocatable(assemble_file(
        ".intel_syntax noprefix\n.text\n.globl _start\n_start:\n"
        "call main\nmov edi,eax\nmov eax,60\nsyscall\n"
    )))
    for probe in proof["probes"]:
        if "macro_symbol" not in probe:
            continue
        source = probe["fallback"]
        member = tmp_path / probe["name"]
        row = linux._compile_probe(source, member, private.stock.fallback_witness(probe),
                                   [], b"!<arch>\n", start)
        assert row["ok"] and not row["external_relocation"] and "image_sha256" in row, row
        assert linux._verified_result(row, source, tmp_path, member.name) is not None
        address = linux._compile_probe(source, tmp_path / (probe["name"] + "-address"),
                                       probe, [], b"!<arch>\n", start)
        assert not address["ok"] and "no exact external relocation" in address["error"]


@pytest.mark.parametrize("imports", [[], ["_cblas_ddot"], ["_gelsd_wrong"], ["_dgelsd$NEWLAPACK"]])
def test_header_requires_a_real_lapack_dependency(monkeypatch, tmp_path, imports):
    links = {"numpy/linalg/some_module": {}}
    monkeypatch.setattr(numpy_build_info, "_accelerate_imports", lambda *args: imports)
    if imports == ["_dgelsd$NEWLAPACK"]:
        private.check_lapack(tmp_path, links)
    else:
        with pytest.raises(ValueError, match="LAPACK"):
            private.check_lapack(tmp_path, links)


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: sys.platform == "darwin" and platform.machine() == "arm64")
@pytest.mark.parametrize("owner", ["pcc0", "pcc1"])
def test_original_checks_and_separate_meson_render(tmp_path, pcc_runtime_archive, owner):
    folder = tmp_path.resolve()
    build = original_inputs(folder)
    source = build.parents[2]
    package = Path(config.MESON_ROOT) / "mesonbuild"
    shutil.copytree(STOCK / package, source / package, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    compiler = Path(os.environ["PCC1_BINARY"]) if owner == "pcc1" else None
    _, cpu = private.meson.render_scalar_header(source, folder / "cpu-renderer",
                                               compiler=compiler, archive=pcc_runtime_archive)
    includes = [_materialize_pcc_capi_include(folder, execute=True), _pcc_runtime_include_dir()]
    result = private.generate(build, folder, includes, compiler, pcc_runtime_archive, cpu)
    assert result["probes"] == 134
    rows = private._read_rows(folder / "private-config")
    assert {name for name in rows if name.endswith("-header")} == {
        f"{index}-header" for index in range(100, 104)
    }
    assert all(rows[f"{index}-fallback"]["status"] == "object" for index in range(100, 104))
    assert rows["111-consumer"]["status"] == "object"
    values = json.loads((folder / "private-config/values.json").read_bytes())
    assert "HAVE_FEATURES_H" not in values and values["HAVE_XLOCALE_H"] == 1
    assert result["compiler_sha256"] == (digest(compiler) if compiler else None)
    assert not (build / private.OUTPUT).exists()
    output = folder / "generated" / private.OUTPUT
    work = folder / "private-config"
    reference = folder / "independent.h"
    command = config.render_command(source, source / private.PRIVATE_TEMPLATE,
                                    reference, work / "values.json", interpreter=sys.executable)
    subprocess.run(command, env=native_environment({}, folder), check=True, timeout=30)
    assert output.read_bytes() == reference.read_bytes()
    driver = [str(compiler)] if compiler else [sys.executable, "-m", "pcc"]
    assert private.evidence(build, folder, includes, driver, cpu) == result
    (work / "000-source.o").write_bytes((work / "001-source.o").read_bytes())
    with pytest.raises(ValueError, match="object"):
        private.evidence(build, folder, includes, driver, cpu)
