"""A matching summary does not establish independent NumPy products."""
import json
from pathlib import Path
import shlex
import shutil

import pytest

from scripts import numpy_census_parity as parity


def _write(path, data=b"test"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return parity.digest(path)


def _fixture(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    build = root / "numpy-2.4.4/build/pcc-package/meson-build"
    reference, archive = root / "reference", root / "runtime.a"
    host, native = root / "host", root / "native"
    runtime = _write(archive)
    target = "numpy/_sample.test.so"
    header = "meson_cpu/" + parity.meson.CPU_HEADER
    module, generated, output = "numpy/input.pyx", "numpy/input.pyx.c", "numpy/input.o"
    _write(build / module, b"stale configured copy")
    package = {module: _write(build.parents[2] / module)}
    monkeypatch.setattr(parity.inputs, "source_plan", lambda root: (package, package, {}, {}))
    _write(reference / generated, b"source")
    _write(reference / module)
    dependencies = (generated + ": " + chr(92) + "\n  " + module + "\n").encode()
    _write(reference / (generated + ".dep"), dependencies)
    _write(build / header, b"original")
    _write(build / "compile_commands.json", json.dumps([
        dict(file=module, directory=str(build), output=generated, command=f"cython -M -3 {module} -o {generated}"),
        dict(file=generated, output=output, command=f"cc -c {generated} -o {output}"),
    ]).encode())
    _write(build / "meson-info/intro-targets.json", json.dumps([
        dict(type="shared module", name="_sample.test", target_sources=[], filename=[str(build / target)])
    ]).encode())
    _write(build / "build.ninja", f"build {target}: link {output}\n".encode())
    src = "numpy/_core/src/common/example.h.src"
    out = "numpy/_core/example.h"
    jobs = {out: src}
    monkeypatch.setattr(parity.templates, "destinations", lambda build: jobs)
    monkeypatch.setattr(parity.templates, "source_files",
                        lambda root: {parity.templates.GENERATOR: "a" * 64})
    monkeypatch.setattr(parity.head, "build_plan", lambda root: root)
    monkeypatch.setattr(parity.head, "validate_plan", lambda plan: None)
    monkeypatch.setattr(parity.meson, "plan", lambda *_: dict(cpu_values={}, source_sha256={}))
    monkeypatch.setattr(parity.meson, "_mesonbuild_digest", lambda _: parity.meson.MESONBUILD_SHA256)
    monkeypatch.setattr(parity.meson, "CPU_SHA256", parity.meson.sha(b"header"))
    monkeypatch.setattr(parity, "check_native_linkage", lambda path: [])
    monkeypatch.setattr(parity, "linked_libraries", lambda data: ["libpython"] if data == b"foreign" else [])
    monkeypatch.setattr(parity, "pcc_native_extension_suffix", lambda tag: ".test.so")
    rules = {name: "c" * 64 for name in parity.api.TARGETS}
    monkeypatch.setattr(parity.api, "check_rules", lambda build: None)
    monkeypatch.setattr(parity.api, "source_files", lambda source: rules)
    monkeypatch.setattr(parity.api, "check_consumers", lambda *_: None)
    for directory in (host, native):
        owner = "pcc0" if directory == host else "pcc1"
        compiler = None
        if directory == native:
            compiler = dict(path=str(root / "pcc1"), sha256=_write(root / "pcc1"))
        render = directory / "cpu-renderer"
        header_sha = _write(render / parity.meson.CPU_HEADER, b"header")
        _write(directory / "generated" / header, b"header")
        cpu = dict(owner=owner, compiler_sha256=compiler and compiler["sha256"],
                   runtime_sha256=runtime, headers=[header], header_sha256=header_sha,
                   mesonbuild_sha256=parity.meson.MESONBUILD_SHA256, source_sha256={},
                   driver_sha256=_write(render / "render.py", parity.meson.STOCK_RENDER.encode()),
                   values_sha256=_write(render / "values.json", b"{}"),
                   renderer_sha256=_write(render / "render"), libraries=[])
        tool = directory / "cython-bin"
        work = directory / "cython/build/pcc-package/meson-build"
        _write(directory / "cython" / module)
        dep_sha = _write(work / (generated + ".dep"), dependencies)
        source_sha = _write(work / generated, b"source")
        replay = dict(tool=str(tool), sha256=_write(tool), libraries=[], limited_api="0x030e0000", outputs=[
            dict(source=module, source_sha256=_write(work / module), output=generated, status="generated",
                 sha256=source_sha, reference_sha256=source_sha, options=["-M", "-3"],
                 depfile_sha256=dep_sha, dependencies={"configured/" + module: package[module]})
        ])
        replay["inputs"] = dict(package_sha256=parity.inventory_digest(package),
                                rules_sha256=parity.inventory_digest({}), copies=package, templates={})
        parity._materialize_pcc_capi_include(directory, execute=True)
        product = directory / "objects" / output
        row = dict(output=output, source=str(work / generated), language="C", group="other",
                   implicit=[], error="", status="object", source_sha256=source_sha,
                   object_sha256=_write(product, b"object"))
        driver = [compiler["path"]] if compiler else ["python", "-m", "pcc"]
        argv = [*driver, "--target=arm64-apple-darwin", "--backend=self", "--no-cache", "--emit-obj",
                str(product), f"--cpp-arg=-I{directory / 'pcc-capi-include'}",
                f"--cpp-arg=-I{parity._pcc_runtime_include_dir()}",
                "--cpp-arg=-DPy_LIMITED_API=0x030e0000", row["source"]]
        _write(product.with_name(product.name + ".log"), shlex.join(argv).encode())
        link = dict(owner="native pcc" if compiler else "host pcc", matches_host_link=bool(compiler),
                    status="linked", objects=1, defines_init=True, missing=[], unavailable_imports=[],
                    archive_unresolved=[], runtime_sha256=runtime, framework_args=[],
                    image_sha256=_write(directory / "site" / target, b"image"))
        stage = directory / "source-renderer"
        product = _write(stage / "build/pcc-package/meson-build/example.h", b"ready")
        _write(directory / "generated" / out, b"ready")
        source_renderer = dict(owner=owner, compiler_sha256=compiler and compiler["sha256"],
                               runtime_sha256=runtime, driver_sha256="a" * 64, libraries=[],
                               renderer_sha256=_write((stage / parity.templates.GENERATOR).with_name("render")))
        src_record = dict(renderer=source_renderer, products={src: product}, destinations=jobs,
                          sources=parity.templates.SOURCE_SHA256)
        monkeypatch.setattr(parity.templates, "RESULT_SHA256", parity.inventory_digest(src_record["products"]))
        api_work = directory / "api-renderers"
        generators = {}
        for script in parity.api.TARGETS:
            generators[script] = dict(runtime_sha256=runtime, owner=owner, libraries=[],
                                      compiler_sha256=compiler and compiler["sha256"],
                                      driver_sha256=rules[script],
                                      renderer_sha256=_write(api_work / Path(script).stem / "render"))
        products = {}
        for name in parity.api.PRODUCTS:
            products[name] = _write(api_work / "products" / name)
            _write(directory / "generated" / parity.api.CORE / name)
        monkeypatch.setattr(parity.api, "RESULT_SHA256", parity.inventory_digest(products))
        api_targets = dict(sources=parity.api.SOURCE_SHA256, products=products, renderers=generators)
        record = dict(compiler=compiler, configuration="scalar", target="arm64-apple-darwin",
                      defines=[], revision="b" * 40, numpy=build.parents[2].name, cpu_renderer=cpu,
                      source_templates=src_record, api_targets=api_targets, cython=replay,
                      units=[row], links={target: link})
        _write(directory / "census.json", json.dumps(record).encode())
    return build, archive, reference, host, native


def test_comparison_uses_the_configured_compile_and_link_sets(tmp_path, monkeypatch):
    args = _fixture(tmp_path, monkeypatch)
    result = parity.compare(*args)
    assert result["source_templates"] == result["template_destinations"] == 1
    assert result["api_products"] == 6
    assert result["cython_outputs"] == result["objects"] == result["extensions"] == 1


@pytest.mark.parametrize("change", ["none", "runtime", "extra", "capi", "misplaced"])
def test_producer_includes_are_checked_by_layout_and_content(tmp_path, monkeypatch, change):
    args = _fixture(tmp_path, monkeypatch)
    *_, host, native = args
    local = parity._pcc_runtime_include_dir()
    producer = tmp_path.resolve() / "producer" / "pcc" / "runtime" / "include"
    if change == "misplaced":
        producer = producer.with_name("unrelated")
    shutil.copytree(local, producer)
    for folder in (host, native):
        log = folder / "objects/numpy/input.o.log"
        old, new = (f"--cpp-arg=-I{p}" for p in (local, producer))
        argv = shlex.split(log.read_text())
        assert argv.count(old) == 1
        argv[argv.index(old)] = new
        log.write_text(shlex.join(argv))

    if change == "none":
        assert parity.compare(*args)["objects"] == 1
        return
    if change == "runtime":
        _write(producer / "py_runtime.h", b"stale")
    elif change == "extra":
        _write(producer / "math.h", b"shadow")
    elif change == "capi":
        _write(native / "pcc-capi-include/Python.h", b"stale")
    with pytest.raises(ValueError, match="include|file differs"):
        parity.compare(*args)


@pytest.mark.parametrize("fault, message", [
    ("compiler", "file differs"), ("owner", "CPU renderer owner"),
    ("inventory", "CPU header inventory"), ("header", "file differs"),
    ("deps", "Cython dependencies differ"), ("input", "Cython input inventory"),
    ("no-inputs", "missing Cython source inventory"), ("depfile", "file differs"),
    ("same-deps", "reused output"), ("reference-deps", "reused Cython dependency"),
    ("reference", "file differs"), ("generator", "Cython job inventory"),
    ("implicit", "invalid compile"), ("stale", "file differs"),
    ("src-header", "file differs"), ("src-owner", "template renderer owner"),
    ("src-rule", "template rules differ"), ("src-no-proof", "template rules differ"),
    ("src-copy", "reused output"), ("src-products", "template product inventory"),
    ("src-incomplete", "template renderer owner"), ("src-injected", "template renderer owner"),
    ("api-missing", "source inventory"), ("api-driver", "API generator or inputs"),
    ("api-compiler", "API generator or inputs"), ("api-product", "file differs"),
    ("api-copy", "reused API product"), ("api-table", "product inventory"),
    ("api-partial", "extra NumPy API generator"), ("api-runtime", "API generator or inputs"),
    ("alias", "reused output"), ("command", "unexpected native compiler"),
    ("include", "wrong compile command"), ("different", "disagree on objects"),
    ("link", "invalid extension link"), ("link-owner", "invalid extension link"),
    ("foreign", "libpython"), ("omitted", "extension inventory"),
])
def test_mismatch_or_partial_census_cannot_qualify(tmp_path, monkeypatch, fault, message):
    args = _fixture(tmp_path, monkeypatch)
    build, archive, reference, host, native = args
    data = json.loads((native / "census.json").read_bytes())
    unit = data["units"][0]
    link = data["links"]["numpy/_sample.test.so"]
    product = native / "objects" / unit["output"]
    if fault == "compiler":
        _write(Path(data["compiler"]["path"]), b"other")
    elif fault == "owner":
        data["cpu_renderer"]["owner"] = "pcc0"
    elif fault == "inventory":
        data["cpu_renderer"]["headers"] = []
    elif fault == "header":
        _write(native / "generated" / data["cpu_renderer"]["headers"][0], b"old")
    elif fault == "deps":
        data["cython"]["outputs"][0]["dependencies"] = {}
    elif fault == "depfile":
        data["cython"]["outputs"][0]["depfile_sha256"] = "0" * 64
    elif fault in ("same-deps", "reference-deps"):
        relative = Path("cython/build/pcc-package/meson-build")
        depfile = data["cython"]["outputs"][0]["output"] + ".dep"
        path = native / relative / depfile
        path.unlink()
        path.hardlink_to((host / relative if fault == "same-deps" else reference) / depfile)
    elif fault == "input":
        _write(native / "cython/build/pcc-package/meson-build/numpy/input.pyx", b"wrong input")
    elif fault == "no-inputs":
        del data["cython"]["inputs"]
    elif fault == "reference":
        _write(reference / data["cython"]["outputs"][0]["output"], b"old")
    elif fault == "generator":
        data["cython"]["outputs"] *= 2
    elif fault == "implicit":
        unit["implicit"] = ["undeclared"]
    elif fault == "stale":
        _write(product, b"modified")
    elif fault == "src-incomplete":
        del data["source_templates"]["renderer"]["renderer_sha256"]
    elif fault == "src-injected":
        data["source_templates"]["renderer"]["compiler_path"] = "other"
    elif fault == "src-owner":
        data["source_templates"]["renderer"]["owner"] = "pcc0"
    elif fault == "src-rule":
        data["source_templates"]["destinations"] = {}
    elif fault == "src-no-proof":
        del data["source_templates"]
    elif fault == "src-products":
        data["source_templates"]["products"] = {}
    elif fault == "src-copy":
        path = native / "generated/numpy/_core/example.h"
        path.unlink()
        path.hardlink_to(host / "generated/numpy/_core/example.h")
    elif fault == "api-missing":
        del data["api_targets"]
    elif fault in ("api-driver", "api-compiler", "api-runtime"):
        field = fault.removeprefix("api-") + "_sha256"
        data["api_targets"]["renderers"][parity.api.UFUNC][field] = "f" * 64
    elif fault == "api-product":
        _write(native / "generated/numpy/_core/__multiarray_api.c", b"old")
    elif fault == "api-copy":
        name = "generated/numpy/_core/__ufunc_api.h"
        (native / name).unlink()
        (native / name).hardlink_to(host / name)
    elif fault == "api-table":
        del data["api_targets"]["products"]["__ufunc_api.h"]
    elif fault == "api-partial":
        del data["api_targets"]["renderers"][parity.api.DOC]
    elif fault == "src-header":
        _write(native / "generated/numpy/_core/example.h", b"old")
    elif fault == "alias":
        product.unlink()
        product.hardlink_to(host / "objects" / unit["output"])
    elif fault == "command":
        _write(product.with_name(product.name + ".log"), b"wrong-driver -m pcc")
    elif fault == "include":
        log = product.with_name(product.name + ".log")
        log.write_bytes(log.read_bytes().replace(b"pcc-capi-include", b"foreign-include"))
    elif fault == "different":
        unit["object_sha256"] = _write(product, b"other")
    elif fault == "link":
        link["unavailable_imports"] = ["missing"]
    elif fault == "link-owner":
        link["owner"] = "host pcc"
    elif fault == "foreign":
        link["image_sha256"] = _write(native / "site/numpy/_sample.test.so", b"foreign")
    elif fault == "omitted":
        data["links"].clear()
        other = json.loads((host / "census.json").read_bytes())
        other["links"].clear()
        _write(host / "census.json", json.dumps(other).encode())
    _write(native / "census.json", json.dumps(data).encode())
    with pytest.raises(ValueError, match=message):
        parity.compare(*args)


@pytest.mark.parametrize("fault, message", [
    ("", ""), ("owner", "Tempita renderer owner"), ("runtime", "Tempita renderer owner"),
    ("provider", "Tempita provider"), ("binary", "file differs"),
    ("alias", "reused output"), ("reference", "file differs"),
    ("dependency", "Cython input inventory"), ("missing", "Tempita renderer"),
])
def test_template_receipt_covers_both_the_driver_and_dependency(tmp_path, monkeypatch, fault, message):
    args = _fixture(tmp_path, monkeypatch)
    build, archive, reference, host, native = args
    source = build.parents[2]
    dependency = "numpy/example.pxd"
    package = parity.inputs._package(source)
    templates = {dependency: _write(reference / dependency, b"product")}
    rules = {file: _write(source / file, b"generator") for file in parity.inputs.PROVIDER}
    monkeypatch.setattr(parity.inputs, "source_plan", lambda _: (package, package, templates, rules))
    for folder in (host, native):
        report = json.loads((folder / "census.json").read_bytes())
        work = folder / "cython/tempita"
        for name in rules:
            _write(work / Path(name).relative_to("numpy/_build_utils"), b"generator")
        _write(folder / "cython/build/pcc-package/meson-build" / dependency, b"product")
        data = report["cython"]["inputs"]
        data.update(rules_sha256=parity.inventory_digest(rules), templates=templates)
        data["renderer"] = dict(
            owner="pcc1" if folder == native else "pcc0", runtime_sha256=parity.digest(archive),
            compiler_sha256=report["compiler"] and report["compiler"]["sha256"],
            driver_sha256=rules[parity.inputs.DRIVER], renderer_sha256=_write(work / "render"),
            libraries=[],
        )
        if folder == native:
            if fault == "owner":
                data["renderer"]["owner"] = "pcc0"
            elif fault == "runtime":
                data["renderer"]["runtime_sha256"] = "f" * 64
            elif fault == "provider":
                _write(work / "tempita/_looper.py", b"other")
            elif fault == "binary":
                _write(work / "render", b"wrong executable")
            elif fault == "alias":
                (work / "render").unlink()
                (work / "render").hardlink_to(host / "cython/tempita/render")
            elif fault == "reference":
                _write(reference / dependency, b"stale")
            elif fault == "dependency":
                _write(native / "cython/build/pcc-package/meson-build" / dependency, b"old")
            elif fault == "missing":
                del data["renderer"]
        _write(folder / "census.json", json.dumps(report).encode())
    if fault:
        with pytest.raises(ValueError, match=message):
            parity.compare(*args)
    else:
        assert parity.compare(*args)["extensions"] == 1
