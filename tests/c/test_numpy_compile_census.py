"""The census must not count a failed or a silently wrong unit as compiled."""
import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python.pipeline_targets import host_target_triple
from scripts import numpy_compile_census as census

CORE = "numpy/_core/libcensus.a.p/"


@pytest.fixture
def recorded_build(tmp_path):
    build = tmp_path / "source/build/pcc-package/meson-build"
    (build / "generated").mkdir(parents=True)
    (tmp_path / "source/include").mkdir()
    (tmp_path / "source/include/api.h").write_text("int api(int value);\n")
    (build / "generated/width.h").write_text("#define WIDTH 4\n")
    sources = {
        "good.c": '#include "api.h"\n#include "width.h"\n'
                  "#if defined(NPY_HAVE_NEON) || !defined(KEPT)\n#error wrong definitions\n#endif\n"
                  "int good(void) { return api(WIDTH); }\n",
        "implicit.c": "double implicit(double x) { return no_such_prototype(x); }\n",
        "broken.c": "int broken(void) { return missing_name; }\n",
    }
    entries = []
    for name, text in sources.items():
        (tmp_path / "source" / name).write_text(text)
        command = ["cc", "-Igenerated", "-I../../../include", "-DNPY_HAVE_NEON", "-DKEPT=1",
                   "-c", f"../../../{name}", "-o", CORE + name + ".o"]
        entries.append({"command": shlex.join(command), "file": f"../../../{name}",
                        "output": CORE + name + ".o"})
    entries.append({"command": "cython module.pyx", "file": "module.pyx", "output": "module.pyx.c"})
    entries.append({**entries[0], "output": "numpy/_core/_tests.so.p/good.c.o"})
    (build / "compile_commands.json").write_text(json.dumps(entries))
    return build


def test_census_separates_objects_implicit_calls_and_failures(recorded_build, tmp_path):
    generated = tmp_path / "generated"
    census.copy_generated(recorded_build, generated)
    units = census.read_units(recorded_build, generated)
    assert [unit["group"] for unit in units] == ["core", "core", "core", "other"]
    assert units[0]["includes"] == [str(generated / "generated"), str(tmp_path / "source/include")]
    assert units[0]["defines"] == ["-DKEPT=1"]
    rows = [census.compile_unit(unit, tmp_path / "objects", [], host_target_triple()) for unit in units]
    assert [row["status"] for row in rows] == ["object", "implicit", "failed", "object"], rows
    assert rows[1]["implicit"] == ["no_such_prototype"]
    assert "missing_name" in rows[2]["error"]
    assert census.summarize(rows) == {
        "core C": {"object": 1, "total": 3}, "other C": {"object": 1, "total": 1}}


def test_census_refuses_to_reuse_an_output_directory(recorded_build, tmp_path):
    with pytest.raises(FileExistsError):
        census.main(["--build-dir", str(recorded_build), "--out", str(tmp_path)])


def test_census_observes_implicit_calls_through_the_c_frontend(tmp_path):
    census.require_implicit_diagnostics(tmp_path / "probe", host_target_triple(), None)


def test_implicit_diagnostics_are_opt_in_and_do_not_change_the_object(tmp_path, monkeypatch):
    source = tmp_path / "call.c"
    source.write_text("int f(int x) { return unknown(x); }\n")
    product = tmp_path / "call.o"
    command = [sys.executable, "-m", "pcc", "--backend=self", "--no-cache",
               "--emit-obj", str(product), str(source)]
    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.delenv("PCC_C_WARN_IMPLICIT_DECLARATIONS", raising=False)
    quiet = subprocess.run(command, check=True, text=True, capture_output=True, timeout=30)
    assert census.IMPLICIT not in quiet.stderr
    expected = product.read_bytes()
    assert expected
    product.unlink()
    monkeypatch.setenv("PCC_C_WARN_IMPLICIT_DECLARATIONS", "1")
    diagnostic = subprocess.run(command, check=True, text=True, capture_output=True, timeout=30)
    assert census.IMPLICIT + "unknown" in diagnostic.stderr.splitlines()
    assert product.read_bytes() == expected


@pytest.mark.parametrize("status,symbols", [
    ("object", []), ("failed", []), ("implicit", ["declared", "undeclared_probe"]),
])
def test_census_refuses_missing_or_spurious_diagnostics(tmp_path, monkeypatch, status, symbols):
    compiler = tmp_path / "pcc1"

    def silent(unit, directory, includes, target, selected):
        assert selected == compiler
        return {"status": status, "implicit": symbols}

    monkeypatch.setattr(census, "compile_unit", silent)
    with pytest.raises(ValueError, match="implicit declaration probe"):
        census.require_implicit_diagnostics(tmp_path / "probe", host_target_triple(), compiler)


def test_scalar_configuration_preserves_the_requested_blas_abi(recorded_build, tmp_path):
    database = recorded_build / "compile_commands.json"
    rows = json.loads(database.read_text())
    flags = ["-DHAVE_CBLAS", "-DACCELERATE_NEW_LAPACK", "-DBLAS_SYMBOL_SUFFIX=$NEWLAPACK"]
    rows[0]["command"] += " " + shlex.join(flags)
    database.write_text(json.dumps(rows))
    first = census.read_units(recorded_build, tmp_path)[0]
    assert first["defines"] == ["-DKEPT=1", *flags]


def test_framework_args_belong_to_the_selected_link_only(tmp_path):
    (tmp_path / "meson-info").mkdir()
    info = tmp_path / "meson-info/intro-targets.json"

    def target(name, args):
        return {"type": "shared module", "filename": [str(tmp_path / name)],
                "target_sources": [{"linker": ["c++"], "parameters": args},
                                   {"compiler": ["cc"], "parameters": ["-framework", "Wrong"]}]}

    expected = ["-framework", "Accelerate"]
    info.write_text(json.dumps([target("first", ["-bundle", *expected]),
                                target("second", ["-bundle"]), target("third", ["-framework"])]))
    assert census.core_framework_args(tmp_path, "first") == expected
    assert census.core_framework_args(tmp_path, "second") == []
    with pytest.raises(ValueError, match="missing framework name"):
        census.core_framework_args(tmp_path, "third")


def test_core_inputs_follow_the_link_graph_and_never_use_failed_outputs(tmp_path):
    rows = [{"output": name, "status": status} for name, status in (
        ("first", "object"), ("second", "object"), ("other", "object"),
        ("failed", "failed"), ("implicit", "implicit"))]
    for row in rows:
        (tmp_path / row["output"]).write_bytes(row["output"].encode())
    inputs = ["second", "implicit", "first", "failed"]
    assert census.core_inputs(inputs, rows, tmp_path) == ([b"second", b"first"], ["implicit", "failed"])
    with pytest.raises(ValueError, match="not measured"):
        census.core_inputs(["absent"], rows, tmp_path)
    with pytest.raises(ValueError, match="duplicate"):
        census.core_inputs(inputs, rows + rows, tmp_path)


def test_link_rejects_a_partial_census(recorded_build, tmp_path, capsys):
    with pytest.raises(SystemExit) as error:
        census.main(["--build-dir", str(recorded_build), "--out", str(tmp_path / "out"),
                     "--only", "good.c", "--link-runtime", "unused.a"])
    assert error.value.code == 2
    assert "requires the entire census" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


@pytest.mark.pcc_gate(unavailable=None if host_target_triple() == "arm64-apple-darwin"
                      else "requires owned Darwin arm64 shared libraries")
def test_core_link_distinguishes_private_archive_symbols_and_host_exports(tmp_path):
    from pcc import build
    from pcc.backend.ar_writer import write_archive
    from pcc.backend.macho_codesign import parse_signature

    def compile_object(name, text):
        source = tmp_path / (name + ".c")
        source.write_text(text)
        artifact = build(source, kind="object", out_dir=tmp_path / name, use_compile_cache=False)
        return Path(artifact.output_path).read_bytes()

    provider = compile_object("provider", "int PyExample(void) { return 42; }")
    runtime = write_archive([("provider.o", provider)])
    caller = compile_object("caller", "int PyExample(void); int PyInit__multiarray_umath(void) { return PyExample(); }")
    image = tmp_path / "_multiarray_umath.dylib"

    def check(capi, missing=()):
        return census.check_core_link([caller], missing, host_target_triple(), runtime, capi, tmp_path)

    blocked = check(set())
    assert blocked["archive_unresolved"] == []
    assert blocked["unavailable_imports"] == ["_PyExample"]
    assert blocked["status"] == "blocked" and not image.exists()
    assert check({"_PyExample"}, ["missing.o"])["status"] == "blocked" and not image.exists()
    linked = check({"_PyExample"})
    assert linked["needs_host_capi"] == ["_PyExample"]
    assert linked["status"] == "linked"
    assert parse_signature(image.read_bytes()).exec_seg_flags == 0


@pytest.mark.pcc_gate(unavailable=None if host_target_triple() == "arm64-apple-darwin"
                      else "requires Darwin arm64 and Accelerate")
def test_core_link_separates_framework_from_capi_and_missing_symbols(tmp_path):
    from pcc import build
    from pcc.backend.ar_writer import write_archive
    from tests.test_macho_extension_symbols import _imports

    def compiled(name, source):
        path = tmp_path / (name + ".c")
        path.write_text(source)
        result = build(path, kind="object", out_dir=tmp_path / name, use_compile_cache=False)
        return Path(result.output_path).read_bytes()

    obj = compiled("matrix", """
        int PyExample(void);
        double cblas_ddot$NEWLAPACK(int, const double *, int, const double *, int);
        int PyInit__multiarray_umath(void) {
            double x[] = {1, 2};
            return PyExample() + (int)cblas_ddot$NEWLAPACK(2, x, 1, x, 1);
        }
    """)
    runtime = write_archive([("api.o", compiled("api", "int PyExample(void) { return 42; }"))])
    args = ([obj], [], host_target_triple(), runtime, {"_PyExample"}, tmp_path)
    blocked = census.check_core_link(*args)
    assert blocked["status"] == "blocked"
    assert blocked["archive_unresolved"] == blocked["unavailable_imports"] == ["_cblas_ddot$NEWLAPACK"]
    linked = census.check_core_link(*args, link_args=("-framework", "Accelerate"))
    assert linked["status"] == "linked"
    assert linked["framework_imports"] == ["_cblas_ddot$NEWLAPACK"]
    assert linked["needs_host_capi"] == ["_PyExample"]
    imports = _imports((tmp_path / "_multiarray_umath.dylib").read_bytes())
    assert imports["_cblas_ddot$NEWLAPACK"][0] == 2
    assert imports["_PyExample"][0] == -1


def test_census_runs_a_native_compiler_without_other_programs(recorded_build, tmp_path):
    generated = tmp_path / "generated"
    census.copy_generated(recorded_build, generated)
    good, _implicit, broken, _other = census.read_units(recorded_build, generated)
    # It writes the object it is asked for, unless the source is broken.c.
    compiler = tmp_path / "pcc1"
    compiler.write_text("""#!/bin/sh
for argument; do [ "$previous" = --emit-obj ] && object=$argument; previous=$argument; done
[ "$PCC_C_WARN_IMPLICIT_DECLARATIONS" = 1 ] || exit 2
case $argument in *broken.c) echo "Error: no such name" >&2; exit 1;; esac
echo "$PATH $CC ${PYTHONPATH-unset} $PCC_REPO_ROOT" > "$object"
""")
    compiler.chmod(0o755)
    rows = [census.compile_unit(unit, tmp_path / "objects", [], host_target_triple(), compiler)
            for unit in (good, broken)]
    assert [(row["status"], row["error"]) for row in rows] == [("object", ""), ("failed", "Error: no such name")]
    assert (tmp_path / "objects" / good["output"]).read_text().split() == [
        "/nonexistent", "/nonexistent", "unset", str(census.ROOT)]
