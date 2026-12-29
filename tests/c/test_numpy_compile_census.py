"""The census must not count a failed or a silently wrong unit as compiled."""
import hashlib
import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python.pipeline_targets import host_target_triple
from scripts import numpy_compile_census as census

KEPT = ["-DKEPT=1", "-DNPY_MTARGETS_CURRENT=ASIMD"]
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
                   "-DNPY_MTARGETS_CURRENT=ASIMD",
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
    # The target name stays: it is part of the function names that other units call.
    assert units[0]["defines"] == KEPT
    rows = [census.compile_unit(unit, tmp_path / "objects", [], host_target_triple()) for unit in units]
    assert [row["status"] for row in rows] == ["object", "implicit", "failed", "object"], rows
    assert rows[1]["implicit"] == ["no_such_prototype"]
    for row in rows:
        assert row["source_sha256"] == hashlib.sha256(Path(row["source"]).read_bytes()).hexdigest()
        if row["status"] == "failed":
            assert row["object_sha256"] is None
        else:
            data = (tmp_path / "objects" / row["output"]).read_bytes()
            assert row["object_sha256"] == hashlib.sha256(data).hexdigest()
    assert "missing_name" in rows[2]["error"]
    assert census.summarize(rows) == {
        "core C": {"object": 1, "total": 3}, "other C": {"object": 1, "total": 1}}


def test_host_objects_cannot_come_from_a_tool_on_path_or_a_stale_file(recorded_build, tmp_path, monkeypatch):
    unit = census.read_units(recorded_build, tmp_path)[0]
    directory = tmp_path / "objects"
    product = directory / unit["output"]

    def compiler(command, env, **kwargs):
        assert command[:3] == [sys.executable, "-m", "pcc"]
        assert env["PATH"] == env["CC"] == env["CXX"] == "/nonexistent"
        assert env["PYTHONPATH"] == env["PCC_REPO_ROOT"] == env["PCC_SOURCE_ROOT"] == str(census.ROOT)
        product.write_bytes(b"")
        return subprocess.CompletedProcess(command, 0, stderr="")

    monkeypatch.setattr(census.subprocess, "run", compiler)
    row = census.compile_unit(unit, directory, [], host_target_triple())
    assert row["status"] == "failed" and "no fresh object" in row["error"]
    product.write_bytes(b"stale object")
    with pytest.raises(ValueError, match="already exists"):
        census.compile_unit(unit, directory, [], host_target_triple())
    assert product.read_bytes() == b"stale object"


def test_census_defines_the_requested_macros_in_every_unit(recorded_build, tmp_path):
    units = census.read_units(recorded_build, tmp_path, ["KEPT=2", "ADDED"])
    assert [unit["defines"] for unit in units] == [[*KEPT, "-DKEPT=2", "-DADDED"]] * 4


def test_census_refuses_to_reuse_an_output_directory(recorded_build, tmp_path):
    with pytest.raises(FileExistsError):
        census.main(["--build-dir", str(recorded_build), "--out", str(tmp_path)])


def test_census_observes_implicit_calls_through_the_c_frontend(tmp_path):
    census.require_implicit_diagnostics(tmp_path / "probe", host_target_triple(), None)


def test_implicit_diagnostics_are_unconditional_and_do_not_change_the_object(tmp_path, monkeypatch):
    source = tmp_path / "call.c"
    source.write_text("int f(int x) { return unknown(x); }\n")
    product = tmp_path / "call.o"
    command = [sys.executable, "-m", "pcc", "--backend=self", "--no-cache",
               "--emit-obj", str(product), str(source)]
    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.delenv("PCC_C_WARN_IMPLICIT_DECLARATIONS", raising=False)
    first = subprocess.run(command, check=True, text=True, capture_output=True, timeout=30)
    assert first.stderr.splitlines().count(census.IMPLICIT + "unknown") == 1
    expected = product.read_bytes()
    assert expected
    for legacy in ("0", "1"):
        product.unlink()
        monkeypatch.setenv("PCC_C_WARN_IMPLICIT_DECLARATIONS", legacy)
        result = subprocess.run(command, check=True, text=True, capture_output=True, timeout=30)
        assert result.stderr == first.stderr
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


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("fault", ["none", "compiler", "render", "changed"])
def test_scalar_census_binds_header_to_each_compiler(
    recorded_build, tmp_path, monkeypatch, native, fault,
):
    from pcc.package import build_exec
    from scripts import numpy_meson_renderer as renderer, verify_nolibpython

    original = recorded_build / "meson_cpu" / census.CPU_HEADER
    original.parent.mkdir()
    original.write_bytes(b"configured")
    out = tmp_path / "census"
    header = out / "generated" / "meson_cpu" / census.CPU_HEADER
    binary = tmp_path / "pcc1" if native else None
    if native:
        binary.write_bytes(b"native compiler")
    calls = []

    def render(source, directory, *, compiler, archive):
        assert source == recorded_build.parents[2]
        assert directory == out / "cpu-renderer" and compiler == binary and archive is None
        calls.append(compiler)
        if fault == "render":
            raise RuntimeError("renderer failed")
        owner = renderer.digest(compiler) if compiler else None
        return b"owned", {
            "owner": "pcc1" if compiler else "pcc0",
            "compiler_sha256": "other" if fault == "compiler" else owner,
            "header_sha256": renderer.sha(b"owned"),
        }

    def compile_unit(unit, directory, includes, target, compiler):
        assert compiler == binary
        if unit["group"] == "probe":
            return dict(status="implicit", implicit=["undeclared_probe"])
        assert header.read_bytes() == b"owned"
        if fault == "changed":
            header.write_bytes(b"stale")
        return dict(unit, status="object")

    monkeypatch.setattr(verify_nolibpython, "check_native_linkage", lambda _: [])
    monkeypatch.setattr(build_exec, "_materialize_pcc_capi_include", lambda path, execute: path)
    monkeypatch.setattr(renderer, "render_scalar_header", render)
    monkeypatch.setattr(census, "compile_unit", compile_unit)
    monkeypatch.setattr(census, "revision", lambda: "test")
    argv = ["--build-dir", str(recorded_build), "--out", str(out), "--only", CORE + "good.c.o"]
    if native:
        argv.extend(["--compiler", str(binary)])
    if fault == "none":
        census.main(argv)
        receipt = json.loads((out / "census.json").read_text())["cpu_renderer"]
        assert receipt["owner"] == ("pcc1" if native else "pcc0")
        assert receipt["headers"] == ["meson_cpu/" + census.CPU_HEADER]
        assert receipt["header_sha256"] == renderer.digest(header)
    else:
        expected = {"render": "renderer failed", "changed": "changed generated NumPy header",
                    "compiler": "renderer compiler changed"}[fault]
        with pytest.raises((ValueError, RuntimeError), match=expected):
            census.main(argv)
        assert not (out / "census.json").exists()
        if fault == "render":
            assert header.read_bytes() == b"configured"
    assert calls == [binary] and original.read_bytes() == b"configured"


def test_scalar_configuration_preserves_the_requested_blas_abi(recorded_build, tmp_path):
    database = recorded_build / "compile_commands.json"
    rows = json.loads(database.read_text())
    flags = ["-DHAVE_CBLAS", "-DACCELERATE_NEW_LAPACK", "-DBLAS_SYMBOL_SUFFIX=$NEWLAPACK"]
    rows[0]["command"] += " " + shlex.join(flags)
    database.write_text(json.dumps(rows))
    first = census.read_units(recorded_build, tmp_path)[0]
    assert first["defines"] == [*KEPT, *flags]


def test_mac_sdk_availability_follows_meson_framework_path(recorded_build, tmp_path):
    sdk = tmp_path / "Platform SDKs" / "MacOSX.sdk"
    sdk.mkdir(parents=True)
    settings = sdk / "SDKSettings.json"
    settings.write_text(json.dumps({"Version": "14.2", "CanonicalName": "macosx14.2"}))
    framework = sdk / "System/Library/Frameworks/Accelerate.framework"
    database = recorded_build / "compile_commands.json"
    rows = json.loads(database.read_text())
    flags = ["-F" + str(framework), "-DACCELERATE_NEW_LAPACK", "-DBLAS_SYMBOL_SUFFIX=$NEWLAPACK"]
    rows[0]["command"] += " " + shlex.join(flags)
    rows[1]["command"] += " " + shlex.join([*flags, "-D__MAC_OS_X_VERSION_MAX_ALLOWED=120000"])
    database.write_text(json.dumps(rows))
    first, override, unrelated, _ = census.read_units(recorded_build, tmp_path)
    assert first["defines"] == [*KEPT, *flags[1:], "-D__MAC_OS_X_VERSION_MAX_ALLOWED=140200"]
    assert override["defines"] == [*KEPT, *flags[1:], "-D__MAC_OS_X_VERSION_MAX_ALLOWED=120000"]
    assert unrelated["defines"] == KEPT


def test_sdk_versions_are_local_to_the_requested_target(tmp_path):
    for version in ("12.3", "14.0"):
        root = tmp_path / f"MacOSX{version}.sdk"
        root.mkdir()
        (root / "SDKSettings.json").write_text(json.dumps({
            "Version": version, "CanonicalName": "macosx" + version,
        }))
    flags = ["-F", "MacOSX12.3.sdk/System/Library/Frameworks", "-FMacOSX14.0.sdk"]
    with pytest.raises(ValueError, match="conflicting macOS SDK"):
        census._macos_sdk_defines(flags, tmp_path)
    assert census._macos_sdk_defines([*flags, "-isysroot", "MacOSX12.3.sdk"], tmp_path) == [
        "-D__MAC_OS_X_VERSION_MAX_ALLOWED=120300"]
    assert census._macos_sdk_defines([*flags, "-U__MAC_OS_X_VERSION_MAX_ALLOWED"], tmp_path) == []


def test_linalg_inputs_follow_their_own_meson_target_and_math_archive(tmp_path):
    from scripts.numpy_head_gate import module_link_inputs

    info = tmp_path / "meson-info"
    info.mkdir()
    names = ("_multiarray_umath", "_umath_linalg")
    (info / "intro-targets.json").write_text(json.dumps([
        {"name": name + ".test", "type": "shared module", "filename": [str(tmp_path / (name + ".so"))]}
        for name in names
    ]))
    (tmp_path / "build.ninja").write_text(
        "build _multiarray_umath.so: link core.o | math.a\n"
        "build _umath_linalg.so: link linalg.o xerbla.o | math.a\n"
        "build math.a: archive half.o math.o\n")
    assert module_link_inputs(tmp_path, "_umath_linalg") == (
        "_umath_linalg.so", ("linalg.o", "xerbla.o", "half.o", "math.o"))
    assert census.extension_modules(tmp_path) == [(name + ".so", name) for name in names]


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
        data = row["output"].encode()
        (tmp_path / row["output"]).write_bytes(data)
        row["object_sha256"] = hashlib.sha256(data).hexdigest()
    inputs = ["second", "implicit", "first", "failed"]
    assert census.core_inputs(inputs, rows, tmp_path) == ([b"second", b"first"], ["implicit", "failed"])
    with pytest.raises(ValueError, match="not measured"):
        census.core_inputs(["absent"], rows, tmp_path)
    with pytest.raises(ValueError, match="duplicate"):
        census.core_inputs(inputs, rows + rows, tmp_path)
    (tmp_path / "first").write_bytes(b"substitution")
    with pytest.raises(ValueError, match="differs from emitted object: first"):
        census.core_inputs(inputs, rows, tmp_path)


def test_extension_with_no_successful_objects_retains_compile_failures(tmp_path):
    missing = ["fft.cpp.o", "helpers.cpp.o"]
    blocked = census.check_extension_link("_fft", [], missing, "arm64-apple-darwin", b"", set(), tmp_path)
    assert blocked["status"] == "blocked" and blocked["objects"] == 0
    assert blocked["missing"] == missing and all(name in blocked["error"] for name in missing)
    assert not list(tmp_path.iterdir())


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
        return census.check_extension_link("_multiarray_umath", [caller], missing, host_target_triple(),
                                           runtime, capi, tmp_path)

    blocked = check(set())
    assert blocked["archive_unresolved"] == []
    assert blocked["unavailable_imports"] == ["_PyExample"]
    assert blocked["status"] == "blocked" and not image.exists()
    assert check({"_PyExample"}, ["missing.o"])["status"] == "blocked" and not image.exists()
    linked = check({"_PyExample"})
    assert linked["needs_host_capi"] == ["_PyExample"]
    assert linked["status"] == "linked"
    assert parse_signature(image.read_bytes()).exec_seg_flags == 0
    linalg = tmp_path / "_umath_linalg.dylib"
    wrong = census.check_extension_link("_umath_linalg", [caller], [], host_target_triple(),
                                        runtime, {"_PyExample"}, tmp_path)
    assert wrong["status"] == "blocked" and not wrong["defines_init"] and not linalg.exists()
    umath = compile_object("linalg", "int PyInit__umath_linalg(void) { return 0; }")
    result = census.check_extension_link("_umath_linalg", [umath], [], host_target_triple(),
                                         runtime, set(), tmp_path)
    assert result["status"] == "linked"
    assert parse_signature(linalg.read_bytes()).exec_seg_flags == 0


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_census_and_direct_extension_link_share_errno_provider(tmp_path):
    from pcc.backend.macho_shared import link_shared_library
    from tests.test_macho_extension_symbols import _archive, _imports, _unit

    caller = _unit("_PyInit_probe", "___error").to_macho()
    archive = _archive([("provider.o", _unit("_unused"))])
    target = host_target_triple()
    result = census.check_extension_link("probe", [caller], [], target, archive, set(), tmp_path)
    assert result["status"] == "linked"
    actual = (tmp_path / "probe.dylib").read_bytes()
    expected = link_shared_library([caller], target=target, identity="probe", export_symbols=("_PyInit_probe",))
    assert actual == expected
    assert _imports(actual)["_pcc_errno_location"][:2] == (-1, False)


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
    blocked = census.check_extension_link("_multiarray_umath", *args)
    assert blocked["status"] == "blocked"
    assert blocked["archive_unresolved"] == blocked["unavailable_imports"] == ["_cblas_ddot$NEWLAPACK"]
    linked = census.check_extension_link("_multiarray_umath", *args, link_args=("-framework", "Accelerate"))
    assert linked["status"] == "linked"
    assert linked["framework_imports"] == ["_cblas_ddot$NEWLAPACK"]
    assert linked["needs_host_capi"] == ["_PyExample"]
    imports = _imports((tmp_path / "_multiarray_umath.dylib").read_bytes())
    assert imports["_cblas_ddot$NEWLAPACK"][0] == 2
    assert imports["_PyExample"][0] == -1


# The stand-in compiler is a shell script.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_census_runs_a_native_compiler_without_other_programs(recorded_build, tmp_path, monkeypatch):
    monkeypatch.delenv("PCC_C_WARN_IMPLICIT_DECLARATIONS", raising=False)
    generated = tmp_path / "generated"
    census.copy_generated(recorded_build, generated)
    good, _implicit, broken, _other = census.read_units(recorded_build, generated)
    # It writes the object it is asked for, unless the source is broken.c.
    compiler = tmp_path / "pcc1"
    compiler.write_text("""#!/bin/sh
for argument; do [ "$previous" = --emit-obj ] && object=$argument; previous=$argument; done
[ -z "$PCC_C_WARN_IMPLICIT_DECLARATIONS" ] || exit 2
case $argument in *broken.c) echo "Error: no such name" >&2; exit 1;; esac
echo "$PATH $CC ${PYTHONPATH-unset} $PCC_REPO_ROOT" > "$object"
""")
    compiler.chmod(0o755)
    rows = [census.compile_unit(unit, tmp_path / "objects", [], host_target_triple(), compiler)
            for unit in (good, broken)]
    assert [(row["status"], row["error"]) for row in rows] == [("object", ""), ("failed", "Error: no such name")]
    assert (tmp_path / "objects" / good["output"]).read_text().split() == [
        "/nonexistent", "/nonexistent", "unset", str(census.ROOT)]


def test_owned_linux_options_reject_host_auto_configuration(recorded_build):
    info = recorded_build / "meson-info"
    info.mkdir()
    path = info / "intro-buildoptions.json"
    expected = {"blas": "none", "cpu-baseline-detect": "disabled"}
    rows = [{"name": name, "value": value} for name, value in expected.items()]
    path.write_text(json.dumps(rows))
    census.require_build_options(recorded_build, expected)
    rows[0]["value"] = "auto"
    path.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="matching Meson options: blas"):
        census.require_build_options(recorded_build, expected)


def test_owned_linux_configuration_verifies_both_headers_before_installing(tmp_path):
    proof = tmp_path / "proof"
    generated = tmp_path / "generated"
    public = proof / "public-config/_numpyconfig.h"
    private = proof / "private-config/config.h"
    cpu = proof / "private-config" / census.CPU_HEADER
    for path, data in [(public, b"target public"), (private, b"target private"), (cpu, b"target cpu")]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    public_report = {"status": "PUBLIC_HEADER_EMITTED", "header_sha256": digest(public)}
    private_report = {"status": "PRIVATE_HEADERS_EMITTED",
                      "generated_sha256": {path.name: digest(path) for path in (private, cpu)}}
    generated_headers = generated / "numpy/_core"
    pairs = {generated_headers / public.name: public, generated_headers / private.name: private,
             generated / "meson_cpu" / cpu.name: cpu}
    for target in pairs:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("host config")
    private.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="verified Linux configuration header changed"):
        census._install_linux_config_headers(generated, proof, public_report, private_report)
    assert all(path.read_text() == "host config" for path in pairs)
    private.write_bytes(b"target private")
    result = census._install_linux_config_headers(generated, proof, public_report, private_report)
    assert result == {target: digest(path) for target, path in pairs.items()}
    assert all(target.read_bytes() == path.read_bytes() for target, path in pairs.items())


@pytest.mark.parametrize("case", ["ok", "different", "missing", "failure", "symlink"])
def test_native_link_only_publishes_its_own_matching_image(tmp_path, monkeypatch, case):
    """An independent host image is an oracle and never a substitute."""
    compiler, runtime = tmp_path / "pcc1", tmp_path / "runtime.a"
    paths = [tmp_path / "first.o", tmp_path / "second.o"]
    destination = tmp_path / "demo.pcc3-pcc_native-macosx_arm64.so"
    target = "arm64-apple-darwin"
    reference = b"reference"
    monkeypatch.setenv("PYTHONPATH", "host")
    monkeypatch.setenv("PYTHONHOME", "host")
    emitted = []

    def run(command, *, env, **kwargs):
        assert command[:4] == [str(compiler), "--backend=self", f"--target={target}", "--emit-shared"]
        assert command[5:] == [f"--link-arg={paths[1]}", "--link-arg=-framework",
                               "--link-arg=Accelerate", str(paths[0])]
        assert "PYTHONPATH" not in env and "PYTHONHOME" not in env
        assert env["PCC_RUNTIME_ARCHIVE"] == str(runtime)
        assert env["CC"] == env["LD"] == env["PATH"] and not Path(env["PATH"]).exists()
        file = Path(command[4])
        assert file != destination and file.name == destination.name
        if case == "symlink":
            original = tmp_path / "prebuilt.so"
            original.write_bytes(reference)
            file.symlink_to(original)
        elif case != "missing":
            file.write_bytes(b"different" if case == "different" else reference)
            emitted.append(file.stat().st_ino)
        return subprocess.CompletedProcess(command, int(case == "failure"), "", "test link failure")

    monkeypatch.setattr(census.subprocess, "run", run)
    arguments = compiler, runtime, paths, destination, target, ["-framework", "Accelerate"], reference
    if case == "ok":
        census.native_link_image(*arguments)
        assert destination.read_bytes() == reference
        assert emitted == [destination.stat().st_ino]
    else:
        with pytest.raises(ValueError, match="native"):
            census.native_link_image(*arguments)
        assert not destination.exists()
