"""Compare two full scalar NumPy censuses against the configured build.

Run as python -m scripts.numpy_census_parity BUILD RUNTIME CYTHON_REFERENCE HOST NATIVE.
Read the local artifacts without running either compiler or trusting summary
counts. Import, execution and a clean Meson setup have separate checks.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shlex

from pcc.package.build_exec import (
    _materialize_pcc_capi_include,
    _pcc_capi_source_dir,
    _pcc_runtime_include_dir,
)
from pcc.package.metadata import current_platform_tag
from pcc.package.schema import PCC_CAPI_HEADERS, pcc_native_extension_suffix
from scripts import numpy_build_info as info, numpy_compile_census as census, numpy_cython_replay as cython
from scripts import numpy_cython_inputs as inputs, numpy_head_gate as head, numpy_meson_renderer as meson
from scripts import numpy_api_targets as api, numpy_meson_dispatch as dispatch, numpy_public_abi as abi
from scripts import numpy_configured_headers as platform_headers, numpy_source_templates as templates
from scripts import numpy_meson_extensions as modules, numpy_meson_objects as plans
from scripts import numpy_private_abi as private
from scripts.numpy_source_frontier import digest, inventory_digest
from scripts.verify_nolibpython import check_native_linkage, linked_libraries


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _verified(path, expected, artifacts=None):
    _require(path.is_file() and path.resolve() == path and path.stat().st_size > 0,
             f"expected a regular nonempty file: {path}")
    if artifacts is not None:
        info = path.stat()
        key = info.st_dev, info.st_ino
        _require(key not in artifacts, f"reused output: {path}")
        artifacts.add(key)
    _require(digest(path) == expected, f"file differs from receipt: {path}")


def _header(folder, build, report, compiler, runtime, artifacts):
    cpu = report["cpu_renderer"]
    source = build.parents[2]
    expected = [platform_headers.CPU]
    _require("configured_headers" not in report, "unexpected copied NumPy platform headers")
    proof = meson.plan(source, json.loads(meson.MANIFEST.read_bytes()))
    _require(cpu["source_sha256"] == proof["source_sha256"]
             and cpu["driver_sha256"] == meson.sha(meson.STOCK_RENDER.encode())
             and cpu["values_sha256"] == meson.sha(json.dumps(proof["cpu_values"], sort_keys=True).encode()),
             "Meson renderer inputs differ")
    _require(cpu["headers"] == expected, "CPU header inventory differs")
    _require(cpu["owner"] == ("pcc1" if compiler else "pcc0")
             and cpu["compiler_sha256"] == compiler and cpu["runtime_sha256"] == runtime,
             "wrong CPU renderer owner or runtime")
    _require(cpu["header_sha256"] == meson.CPU_SHA256
             and cpu["mesonbuild_sha256"] == meson.MESONBUILD_SHA256,
             "CPU header or Meson package differs from pinned inputs")
    work = folder / "cpu-renderer"
    _verified(work / "render", cpu["renderer_sha256"], artifacts)
    _require(check_native_linkage(work / "render") == cpu["libraries"], "renderer linkage differs")
    _verified(work / "render.py", cpu["driver_sha256"])
    _verified(work / "values.json", cpu["values_sha256"])
    _verified(work / meson.CPU_HEADER, meson.CPU_SHA256, artifacts)
    for path in expected:
        _verified(folder / "generated" / path, meson.CPU_SHA256, artifacts)
    return {key: cpu[key] for key in ("source_sha256", "driver_sha256", "values_sha256", "header_sha256")}


def _templates(folder, build, report, compiler, runtime, artifacts):
    jobs = templates.destinations(build)
    record = report.get("source_templates")
    _require(isinstance(record, dict) and record.get("sources") == templates.SOURCE_SHA256
             and record.get("destinations") == jobs, "NumPy template rules differ")
    hashes = record.get("products")
    _require(isinstance(hashes, dict) and set(hashes) == set(jobs.values())
             and inventory_digest(hashes) == templates.RESULT_SHA256,
             "NumPy template product inventory differs")
    source = templates.source_files(build.parents[2])
    work = folder / "source-renderer"
    _require(templates.source_files(work) == source, "NumPy template inputs differ")
    renderer = record.get("renderer")
    _require(meson.is_renderer_record(renderer) and renderer.get("owner") == ("pcc1" if compiler else "pcc0")
             and renderer.get("driver_sha256") == source[templates.GENERATOR]
             and renderer.get("compiler_sha256") == compiler and renderer.get("runtime_sha256") == runtime,
             "wrong NumPy template renderer owner or inputs")
    tool = (work / templates.GENERATOR).with_name("render")
    _verified(tool, renderer["renderer_sha256"], artifacts)
    _require(check_native_linkage(tool) == renderer["libraries"], "template renderer linkage differs")
    for name, expected in hashes.items():
        _verified(work / "build/pcc-package/meson-build" / Path(name).stem, expected, artifacts)
    for dest, name in jobs.items():
        _verified(folder / "generated" / dest, hashes[name], artifacts)
    return jobs


def _api_targets(folder, build, report, compiler, runtime, artifacts):
    record = report.get("api_targets")
    _require(isinstance(record, dict) and record.get("sources") == api.SOURCE_SHA256,
             "missing or different NumPy API source inventory")
    api.check_rules(build)
    work = folder / "api-renderers"
    source = api.source_files(build.parents[2])
    _require(api.source_files(work / "source") == source, "NumPy API input copy differs")
    tools = record.get("renderers")
    _require(isinstance(tools, dict) and set(tools) == set(api.TARGETS),
             "missing or extra NumPy API generator")
    for script, tool in tools.items():
        _require(meson.is_renderer_record(tool) and tool["owner"] == ("pcc1" if compiler else "pcc0")
                 and tool["compiler_sha256"] == compiler and tool["runtime_sha256"] == runtime
                 and tool["driver_sha256"] == source[script], "wrong NumPy API generator or inputs")
        image = work / Path(script).stem / "render"
        _verified(image, tool["renderer_sha256"], artifacts)
        _require(check_native_linkage(image) == tool["libraries"], "API generator linkage differs")
    hashes = record.get("products")
    _require(isinstance(hashes, dict) and set(hashes) == set(api.PRODUCTS)
             and inventory_digest(hashes) == api.RESULT_SHA256, "NumPy API product inventory differs")
    for name, expected in hashes.items():
        for directory in (work / "products", folder / "generated" / api.CORE):
            path = directory / name
            _verified(path, expected, artifacts)
            _require(path.stat().st_nlink == 1, f"reused API product: {name}")
    return hashes


def _generated(folder, build, reference, replay, artifacts, compiler, runtime):
    tool = Path(replay["tool"])
    _verified(tool, replay["sha256"], artifacts)
    _require(check_native_linkage(tool) == replay["libraries"], "Cython linkage differs")
    _require(replay["limited_api"] == "0x030e0000", "wrong Cython limited API")
    jobs = cython._jobs(build)
    rows = replay["outputs"]
    _require(jobs and len(jobs) == len(rows) and {Path(r["output"]) for r in rows} == set(jobs),
             "Cython job inventory differs")
    root = folder / "cython"
    directory = root / build.relative_to(build.parents[2])
    sources = replay.get("inputs")
    _require(isinstance(sources, dict), "missing Cython source inventory")
    inputs.verify_inputs(build.parents[2], root, directory, sources)
    for name, digest_value in sources["copies"].items():
        _verified(directory / name, digest_value, artifacts)
        if name.endswith("/__init__.py"):
            _verified(folder / "generated" / name, digest_value, artifacts)
    if sources["templates"]:
        renderer = sources["renderer"]
        _require(renderer["owner"] == ("pcc1" if compiler else "pcc0")
                 and renderer["compiler_sha256"] == compiler and renderer["runtime_sha256"] == runtime,
                 "wrong Tempita renderer owner or runtime")
        tool = root / "tempita/render"
        _verified(tool, renderer["renderer_sha256"], artifacts)
        _require(check_native_linkage(tool) == renderer["libraries"], "Tempita renderer linkage differs")
        for name, expected in sources["templates"].items():
            _verified(directory / name, expected, artifacts)
            _verified(reference / name, expected)
            _require(not (directory / name).samefile(reference / name), "reused Tempita reference")
    outputs = {}
    for row in rows:
        name = Path(row["output"])
        flags, source = jobs[name]
        staged = root / source.relative_to(build.parents[2]) if source.is_absolute() else directory / source
        _require(row["status"] == "generated" and row["options"] == flags
                 and directory / row["source"] == staged
                 and row.get("reference_sha256") == row["sha256"], f"Cython job differs: {name}")
        if source.is_absolute():
            _verified(source, row["source_sha256"])
        else:
            _require(source.as_posix() in sources["copies"] or source.as_posix() in sources["templates"],
                     f"unrecognized Cython input: {source}")
        _verified(staged, row["source_sha256"])
        key = ("source/" + source.relative_to(build.parents[2]).as_posix()
               if source.is_absolute() else "configured/" + source.as_posix())
        _require("-M" in flags or "--depfile" in flags, f"missing Cython dependency rule: {name}")
        depfile = name.with_suffix(name.suffix + ".dep")
        _verified(directory / depfile, row.get("depfile_sha256"), artifacts)
        _require(not (directory / depfile).samefile(reference / depfile),
                 f"reused Cython dependency file: {name}")
        actual = inputs.dependencies(directory, name, key)
        _require(actual == row.get("dependencies") == inputs.dependencies(reference, name, key),
                 f"Cython dependencies differ: {name}")
        _verified(reference / name, row["sha256"])
        _verified(directory / name, row["sha256"], artifacts)
        _require(not (reference / name).samefile(directory / name), f"reused Cython reference: {name}")
        outputs[name] = directory / name
    return outputs


def _check_includes(directory, source, names):
    _require(directory and source and directory.is_dir() and directory.resolve() == directory,
             f"missing or indirect include directory: {directory}")
    _require({path.name for path in directory.iterdir()} == set(names),
             f"unexpected include inventory: {directory}")
    for name in names:
        _verified(directory / name, digest(source / name))


def _object_command(product, source, compiler, capi, runtime, includes, defines):
    log = product.with_name(product.name + ".log")
    with log.open() as stream:
        argv = shlex.split(stream.readline())
    if compiler:
        _require(argv and argv[0] == compiler["path"], f"unexpected native compiler: {product}")
        args = argv[1:]
    else:
        _require(argv[1:3] == ["-m", "pcc"], f"expected host pcc: {product}")
        args = argv[3:]
    prefix = ["--target=arm64-apple-darwin", "--backend=self", "--no-cache",
              "--emit-obj", str(product), "--cpp-arg=-I" + str(capi)]
    _require(args[:len(prefix)] == prefix and len(args) > len(prefix),
             f"wrong compile command: {product}")
    if runtime is None:
        # The first command binds the producer's checkout for the whole
        # census. Verify its actual header set before accepting that path.
        runtime = Path(args[len(prefix)].removeprefix("--cpp-arg=-I"))
        local = _pcc_runtime_include_dir()
        _require(local and runtime.is_absolute() and runtime.parts[-3:] == local.parts[-3:],
                 f"wrong runtime include path: {runtime}")
        _check_includes(runtime, local, [p.name for p in local.iterdir()])
    expected = [*prefix, "--cpp-arg=-I" + str(runtime), *("--cpp-arg=-I" + str(p) for p in includes),
                *("--cpp-arg=" + flag for flag in defines), str(source)]
    _require(args == expected, f"wrong compile command: {product}")
    return runtime


def _dispatch(folder, source, expected, report, runtime, artifacts):
    directory = folder / "generated"
    jobs = dispatch.plan(source, directory, expected)
    params = meson.sha(json.dumps(jobs, sort_keys=True).encode())
    record = report.get("dispatch")
    _require(isinstance(record, dict) and record.get("rules") == dispatch.RULES_SHA256
             and record.get("variants") == dispatch.UNITS_SHA256 and record.get("jobs_sha256") == params,
             "missing or incorrect NumPy dispatch plan")
    compiler = report["compiler"]
    renderer = record.get("renderer")
    driver = meson.sha(dispatch.DRIVER.encode())
    _require(meson.is_renderer_record(renderer) and renderer["driver_sha256"] == driver
             and renderer["compiler_sha256"] == (compiler and compiler["sha256"])
             and renderer["owner"] == ("pcc1" if compiler else "pcc0") and renderer["runtime_sha256"] == runtime,
             "wrong NumPy dispatch renderer or inputs")
    work = folder / "dispatch-renderer"
    _verified(work / "dispatch.py", driver, artifacts)
    _verified(work / "jobs.json", params, artifacts)
    _verified(work / "render", renderer["renderer_sha256"], artifacts)
    _require(check_native_linkage(work / "render") == renderer["libraries"], "dispatch renderer linkage differs")
    hashes = dispatch.products(directory, jobs)
    _require(record.get("products") == hashes, "NumPy dispatch receipts differ")
    dispatch.check_consumers(source, directory, expected, hashes)
    for name, expected_hash in hashes.items():
        _verified(directory / dispatch.CORE / name, expected_hash, artifacts)
    return hashes


def _objects(folder, build, report, generated, artifacts, runtime_sha256, plan):
    rows = report["units"]
    directory = folder / "generated"
    expected = census.read_units(build, directory)
    _require(len(rows) == len(expected) and rows, "incomplete compile inventory")
    source_root = build.parents[2]
    probe_build = build
    profile = None
    if "source_configuration" in report:
        from scripts import numpy_darwin_source as darwin

        record = report["source_configuration"]
        source_root = Path(record["source"]).resolve(strict=True)
        profile = darwin.configure(source_root, report["cython"]["limited_api"])
        _require(profile.evidence() == record and profile.plan.links == plan.links,
                 "unverified NumPy source configuration")
        expected = darwin.compare_units(profile, directory, build.parents[2], expected)
        # Meson supplies the reference inventory. Replay the producer's
        # probes with its verified source paths and configuration options.
        probe_build = source_root / census.SOURCE_BUILD_DIR
    plans.check_sources(plan, source_root, directory, expected)
    api.check_consumers(source_root, directory, expected)
    headers = _dispatch(folder, source_root, expected, report, runtime_sha256, artifacts)
    objects = {}
    used = set()
    capi = _materialize_pcc_capi_include(folder, execute=False)
    _check_includes(capi, _pcc_capi_source_dir(), PCC_CAPI_HEADERS)
    runtime = None
    for unit, row in zip(expected, rows):
        name = unit["output"]
        _require(name == row["output"] and name not in objects
                 and not Path(name).is_absolute() and ".." not in Path(name).parts,
                 f"unexpected or duplicate object: {name}")
        source = Path(unit["source"])
        defines = list(unit["defines"])
        if source.name.endswith(".pyx.c"):
            key = source.relative_to(directory)
            _require(key in generated, f"unmeasured Cython input: {source}")
            source = generated[key]
            used.add(key)
            defines.append("-DPy_LIMITED_API=" + report["cython"]["limited_api"])
        if unit["language"] == "C++" and "public_values_sha256" in report.get("build_info", {}):
            defines.append(info.assertion_define(source_root))
        _require(source == Path(row["source"]) and row["status"] == "object"
                 and row["implicit"] == [] and not row["error"]
                 and row["language"] == unit["language"] and row["group"] == unit["group"],
                 f"invalid compile: {name}")
        _verified(source, row["source_sha256"])
        product = folder / "objects" / name
        _verified(product, row["object_sha256"], artifacts)
        runtime = _object_command(product, source, report["compiler"], capi, runtime,
                                  unit["includes"], defines)
        objects[name] = row["source_sha256"], row["object_sha256"]
    _require(used == set(generated), "uncompiled Cython output")
    platform_headers.check_consumers(source_root, directory, expected, [capi, runtime])
    probe = folder / "public-config"
    for name, obj, _ in abi.PROBES:
        _object_command(probe / obj, probe / name, report["compiler"], capi, runtime, [], [])
    public = abi.evidence(probe_build, folder, report["cpu_renderer"], profile=profile)
    _require(public == report.get("public_abi"), "NumPy public ABI evidence differs")
    _verified(probe / "abi.o", public["object_sha256"], artifacts)
    _verified(probe / "consumer.o", public["consumer_object_sha256"], artifacts)
    _verified(directory / abi.OUTPUT, public["header_sha256"], artifacts)
    configuration = private.evidence(
        probe_build, folder, [capi, runtime], info._driver(folder, report),
        report["cpu_renderer"], profile=profile,
    )
    _require(configuration == report.get("private_abi"), "NumPy private configuration evidence differs")
    _verified(directory / private.OUTPUT, configuration["header_sha256"], artifacts)
    return objects, headers


def _links(folder, build, rows, objects, native, runtime, artifacts, extensions):
    targets = census.extension_modules(build)
    _require(targets and list(extensions) == [t for t, _ in targets] and set(rows) == set(extensions),
             "extension inventory differs")
    for target, name in targets:
        output, inputs = head.module_link_inputs(build, name)
        arguments = census.core_framework_args(build, target)
        _require(output == target and inputs and all(key in objects for key in inputs)
                 and extensions[target] == (name, inputs, tuple(arguments)),
                 f"link inputs differ: {target}")
    return verify_linked_images(folder / "site", rows, extensions, native, runtime, artifacts)


def verify_linked_images(site, rows, extensions, native, runtime, artifacts):
    """Verify the same links for the independent comparison and local installer."""
    _require(extensions and set(rows) == set(extensions), "extension inventory differs")
    suffix = pcc_native_extension_suffix(current_platform_tag())
    images = {}
    for target, (name, inputs, arguments) in extensions.items():
        row = rows[target]
        _require(len(inputs) == row["objects"] and row["runtime_sha256"] == runtime
                 and row["framework_args"] == list(arguments)
                 and row["owner"] == ("native pcc" if native else "host pcc")
                 and (not native or row.get("matches_host_link") is True)
                 and row["status"] == "linked" and row["defines_init"] is True
                 and row["missing"] == row["archive_unresolved"] == row["unavailable_imports"] == [],
                 f"invalid extension link: {target}")
        image = site / Path(target).parent / (name + suffix)
        _verified(image, row["image_sha256"], artifacts)
        # PCC extension symbols resolve from the executable, so check the
        # libraries here. The executable linkage rule is stricter.
        libraries = linked_libraries(image.read_bytes())
        _require(not any("python" in lib.lower() for lib in libraries), f"libpython in {name}")
        images[target] = row["image_sha256"]
    return images


def _build_information(folder, source, report, artifacts):
    record = report.get("build_info")
    publishing = bool(record and "public_values_sha256" in record)
    values, expected = info.configuration(folder, source, report, publishing=publishing)
    evidence = dict(template_sha256=info.TEMPLATE_SHA256,
                    renderer_sha256=report["cpu_renderer"]["renderer_sha256"],
                    values_sha256=meson.sha(values))
    if publishing:
        public, expected, driver_sha = info.public_configuration(source, values, report)
        evidence.update(public_values_sha256=meson.sha(public), driver_sha256=driver_sha)
        _verified(folder / "cpu-renderer/public-build-info.json", evidence["public_values_sha256"], artifacts)
    _require(record == dict(evidence, output_sha256=meson.sha(expected)),
             "NumPy build information differs from its toolchain")
    _verified(folder / "cpu-renderer/build-info.json", record["values_sha256"], artifacts)
    path = folder / "generated" / info.PRODUCT
    _verified(path, record["output_sha256"], artifacts)
    _require(path.stat().st_nlink == 1, "reused NumPy build information")


def compare(build: Path, archive: Path, reference: Path, host: Path, native: Path):
    build, archive, reference, host, native = (p.resolve(strict=True) for p in (
        build, archive, reference, host, native))
    head.validate_plan(head.build_plan(build.parents[2], generated_root=host / "generated"))
    plan = plans.configured_plan(build)
    _require(plan.links == modules.ninja_plan(build), "ordered NumPy objects differ from Ninja")
    _require(meson._mesonbuild_digest(build.parents[2]) == meson.MESONBUILD_SHA256,
             "Meson package changed")
    runtime = digest(archive)
    artifacts = set()
    sides = []
    for folder, is_native in ((host, False), (native, True)):
        report = json.loads((folder / "census.json").read_bytes())
        _require(report.get("extension_plan") == plans.evidence(plan),
                 "NumPy source extension plan differs")
        compiler = report["compiler"]
        _require((isinstance(compiler, dict) if is_native else compiler is None), "wrong compiler owner")
        if is_native:
            path = Path(compiler["path"])
            _verified(path, compiler["sha256"])
            check_native_linkage(path)
        _require(report["numpy"] == build.parents[2].name
                 and report["configuration"] == "scalar" and report["defines"] == []
                 and report["target"] == "arm64-apple-darwin"
                 and re.fullmatch("[0-9a-f]{40}", report["revision"]), "unexpected configuration")
        header = _header(folder, build, report, compiler and compiler["sha256"], runtime, artifacts)
        jobs = _templates(folder, build, report, compiler and compiler["sha256"], runtime, artifacts)
        products = _api_targets(folder, build, report, compiler and compiler["sha256"], runtime, artifacts)
        replay = report["cython"]
        generated = _generated(folder, build, reference, replay, artifacts,
                               compiler and compiler["sha256"], runtime)
        objects, headers = _objects(folder, build, report, generated, artifacts, runtime, plan)
        compiled = {Path(row["source"]) for row in report["units"]}
        expected = {folder / "generated" / dest for dest in jobs if dest.endswith((".c", ".cpp"))}
        _require({p for p in compiled if p.is_relative_to(folder / "generated")} == expected,
                 "compiled NumPy source template inventory differs")
        links = _links(folder, build, report["links"], objects, is_native, runtime, artifacts, plan.links)
        private.check_lapack(folder, report["links"])
        _build_information(folder, build.parents[2], report, artifacts)
        platform_headers.check_products(folder / "generated", report)
        sides.append(dict(revision=report["revision"], numpy=report["numpy"], header=header,
                          private_abi={k: report["private_abi"][k] for k in (
                              "inputs", "products_sha256", "values_sha256", "header_sha256",
                          )},
                          public_abi={k: report["public_abi"][k] for k in (
                              "object_sha256", "consumer_object_sha256", "header_sha256", "endian_h",
                          )},
                          limited_api=replay["limited_api"], cython=replay["sha256"],
                          api=products, dispatch=headers, objects=objects, extensions=links))
    for key in sides[0]:
        _require(sides[0][key] == sides[1][key], f"pcc0 and pcc1 disagree on {key}")
    return dict(revision=report["revision"], cpu_header_sha256=header["header_sha256"],
                public_abi_sha256=report["public_abi"]["header_sha256"],
                private_abi_sha256=report["private_abi"]["header_sha256"],
                source_templates=len(set(jobs.values())), template_destinations=len(jobs),
                api_products=len(products), dispatch_headers=len(headers), cython_outputs=len(generated),
                objects=len(objects), extensions=len(links))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("build", "archive", "reference", "host", "native"):
        parser.add_argument(name, type=Path)
    print(json.dumps(compare(**vars(parser.parse_args())), indent=2))
