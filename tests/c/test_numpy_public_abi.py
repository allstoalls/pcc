"""The public NumPy header is a property of PCC's C implementation on the target."""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

import pytest

from pcc.backend import macho_obj as obj
from pcc.package.build_exec import _materialize_pcc_capi_include, _pcc_runtime_include_dir
from scripts import numpy_meson_renderer as meson, numpy_public_abi as abi
from scripts import numpy_source_config as config
from scripts.bootstrap_parity import native_environment
from scripts.numpy_source_frontier import digest

STOCK = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"
SIZES = bytes([2, 4, 8, 8, 4, 8, 8, 8, 8, 4, 8, 8, 8, 8, 16, 16])


def probe_object(data=SIZES + b"\1", *, hidden=True, function="_foo"):
    return obj.emit_object([
        obj.Section("__text", "__TEXT", b"\xc0\x03\x5f\xd6", 2, obj.TEXT_SECTION_FLAGS,
                    (obj.TextSymbol(function, 0, private_external=hidden),)),
        obj.Section("__data", "__DATA", b"lead" + data, 2, obj.DATA_SECTION_FLAGS,
                    (obj.TextSymbol("_pcc_numpy_sizes", 4),)),
    ])


def consumer_object(available=0):
    return obj.emit_object([
        obj.Section("__data", "__DATA", bytes([available, 1]), 2, obj.DATA_SECTION_FLAGS,
                    (obj.TextSymbol("_pcc_numpy_endian", 0),)),
    ])


def original_inputs(build):
    source = build.parents[2]
    for name in config.INPUTS:
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((STOCK / name).read_bytes())
    options = build / "meson-info/intro-buildoptions.json"
    options.parent.mkdir(parents=True, exist_ok=True)
    options.write_text(json.dumps([{"name": "disable-threading", "value": False}]))
    return options


@pytest.mark.parametrize("hidden", [False, True])
@pytest.mark.parametrize("endian", [0, 1])
@pytest.mark.parametrize("cpp", [0, 1])
def test_exact_public_configuration_matches_independent_meson(tmp_path, hidden, endian, cpp):
    build = tmp_path / "source/build/pcc-package/meson-build"
    original_inputs(build)
    image = probe_object(SIZES + bytes([endian]), hidden=hidden)
    rules, probe, available, inputs, header = abi._parameters(build, image, consumer_object(cpp))
    assert available == {"C": bool(endian), "C++": bool(cpp)}
    assert rules["visibility_source"].encode() in probe
    assert probe.count(b"sizeof(") == 16
    values = json.loads(inputs)
    assert values["NPY_ABI_VERSION"] == "0x02000000"
    assert values["NPY_API_VERSION"] == "0x00000015" and values["NPY_NO_SMP"] == 0
    assert values["NPY_SIZEOF_LONGDOUBLE"] == 8 and values["NPY_SIZEOF_COMPLEX_LONGDOUBLE"] == 16
    assert values.get("NPY_HAVE_ENDIAN_H") == (1 if endian and cpp else None)
    assert values["NPY_VISIBILITY_HIDDEN"] == (abi.HIDDEN if hidden else "")
    assert len(values) == 20 + (endian and cpp)
    reference = tmp_path / "independent.h"
    params = tmp_path / "inputs.json"
    params.write_bytes(inputs)
    subprocess.run(config.render_command(STOCK, STOCK / config.TEMPLATE, reference, params,
                                         interpreter=sys.executable),
                   env=native_environment({}, tmp_path), cwd=tmp_path, check=True, timeout=25)
    assert header == reference.read_bytes()


def test_mismatching_abi_evidence_is_not_a_negative_feature_test():
    for index, key in enumerate(config.SIZE_FIELDS):
        data = bytearray(SIZES)
        data[index] += 1
        with pytest.raises(ValueError, match=key):
            abi.facts(probe_object(bytes(data) + b"\1"))
    with pytest.raises(ValueError, match="endian.h"):
        abi.facts(probe_object(SIZES + b"\2"))
    with pytest.raises(ValueError, match="truncated"):
        abi.facts(probe_object(SIZES))
    with pytest.raises(ValueError, match="_foo"):
        abi.facts(probe_object(function="_unrelated"))
    image = bytearray(probe_object())
    image[4:8] = abi.macho.CPU_TYPE_X86_64.to_bytes(4, "little")
    with pytest.raises(ValueError, match="arm64"):
        abi.facts(bytes(image))


@pytest.mark.parametrize("change", ["threading", "duplicate", "type", "template", "rules"])
def test_abi_rules_and_options_are_bound_to_the_census(tmp_path, change):
    build = tmp_path / "source/build/pcc-package/meson-build"
    options = original_inputs(build)
    if change in ("template", "rules"):
        path = build.parents[2] / (config.TEMPLATE if change == "template" else config.BUILD)
        path.write_bytes(path.read_bytes() + b"\n")
    else:
        values = {"threading": [True], "duplicate": [False, False], "type": [0]}[change]
        options.write_text(json.dumps([{"name": "disable-threading", "value": item} for item in values]))
    with pytest.raises(ValueError, match="pin mismatch|disable-threading"):
        abi._parameters(build, probe_object(), consumer_object())


def test_original_numpy_endian_consumer_builds_in_both_languages(tmp_path):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
    from pcc.frontends.c.preprocessor import preprocess
    from pcc.frontends.cpp.driver import preprocess_cpp

    build = tmp_path / "source/build/pcc-package/meson-build"
    original_inputs(build)
    _, probe = abi.plan(STOCK)
    includes = [_materialize_pcc_capi_include(tmp_path, execute=True), _pcc_runtime_include_dir()]
    objects = []
    for name, code, reader in (("abi.c", probe, preprocess), ("consumer.cpp", abi.CPP_PROBE, preprocess_cpp)):
        source = reader(code.decode(), include_dirs=list(map(str, includes)), target_triple=abi.TARGET)
        result = _compile_preprocessed_translation_unit_artifact(name, source, target_triple=abi.TARGET)
        objects.append(emit_owned_object(result["ir_text"], abi.TARGET))
    values = abi.facts(objects[0])
    assert bytes(values[name] for name in config.SIZE_FIELDS) == SIZES
    _, _, available, _, header = abi._parameters(build, *objects)
    assert available == {"C": True, "C++": False}
    with pytest.raises(ValueError, match=r"C\+\+ endian"):
        abi._parameters(build, objects[0], consumer_object(2))
    output = tmp_path / abi.OUTPUT
    output.parent.mkdir(parents=True)
    output.write_bytes(header)
    include_dirs = [str(output.parent), str(STOCK / "numpy/_core/include/numpy")]
    program = """
#include <numpyconfig.h>
#include <npy_endian.h>
#if NPY_LITTLE_ENDIAN != 1234 || NPY_BIG_ENDIAN != 4321
#error wrong NumPy byte order
#endif
int endian_result(void) { return NPY_BYTE_ORDER; }
"""
    for name, reader in (("case.c", preprocess), ("case.cpp", preprocess_cpp)):
        source = reader(program, include_dirs=include_dirs, target_triple=abi.TARGET, line_markers=False)
        assert "return 1234;" in source
        result = _compile_preprocessed_translation_unit_artifact(name, source, target_triple=abi.TARGET)
        image = abi.macho.parse_object(emit_owned_object(result["ir_text"], abi.TARGET))
        assert any("endian_result" in symbol["name"] for symbol in image.symbols())


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: sys.platform == "darwin" and platform.machine() == "arm64")
@pytest.mark.parametrize("owner", ["pcc0", "pcc1"])
def test_real_public_abi_matches_the_selected_compiler_and_stock_renderer(tmp_path, pcc_runtime_archive, owner):
    work = tmp_path.resolve()
    build = work / "source/build/pcc-package/meson-build"
    original_inputs(build)
    from scripts.numpy_private_config_plan import PINS

    source = build.parents[2]
    for name in PINS:
        path = source / name
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(STOCK / name, path)
    package = Path(config.MESON_ROOT) / "mesonbuild"
    shutil.copytree(STOCK / package, source / package, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    compiler = Path(os.environ["PCC1_BINARY"]) if owner == "pcc1" else None
    _, cpu = meson.render_scalar_header(source, work / "cpu-renderer",
                                        compiler=compiler, archive=pcc_runtime_archive)
    output = work / "generated" / abi.OUTPUT
    output.parent.mkdir(parents=True)
    includes = [_materialize_pcc_capi_include(work, execute=True), _pcc_runtime_include_dir()]
    result = abi.generate(build, work, includes, compiler, cpu)
    assert result["compiler_sha256"] == (digest(compiler) if compiler else None)
    assert result["object_sha256"] == digest(work / "public-config/abi.o")
    assert result["consumer_object_sha256"] == digest(work / "public-config/consumer.o")
    assert result["endian_h"] == {"C": True, "C++": False}
    assert result == abi.evidence(build, work, cpu)
    reference = work / "independent.h"
    inputs = work / "public-config/values.json"
    subprocess.run(config.render_command(STOCK, source / config.TEMPLATE, reference, inputs,
                                         interpreter=sys.executable),
                   env=native_environment({}, work), cwd=work, check=True, timeout=25)
    assert result["header_sha256"] == digest(output) == digest(reference)
    assert not (build / abi.OUTPUT).exists()
