"""Install a complete Darwin NumPy source build into one isolated application site.

The host prepares a private wheel from this census's products. Installation
uses the same compiler's ordinary offline pip command, including for pcc1.
With --wheel-dir, keep the verified public archive or reproduce it from the
same inputs and an existing installation. Legacy private builds can be
verified locally. Existing wheel files are never replaced.
"""
from __future__ import annotations

import argparse
import ast
import base64
import csv
from email.parser import BytesParser
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from pcc.driver.python_target import PYTHON_TARGET_VERSION_INFO
from pcc.package.metadata import current_platform_tag, pcc_native_wheel_tag
from pcc.package.schema import (
    NATIVE_EXTENSION_SUFFIXES, pcc_native_extension_suffix, pcc_native_wheel_tag as native_tag, wheel_tags,
)
from pcc.package.wheel_payload import installed_payloads_live
from scripts import numpy_api_targets as api, numpy_cython_inputs as cython
from scripts import numpy_build_info as info, numpy_census_parity as parity
from scripts import numpy_darwin_source as darwin
from scripts import numpy_meson_extensions as modules, numpy_meson_objects as objects
from scripts import numpy_public_abi as public
from scripts.bootstrap_parity import native_environment
from scripts.numpy_source_frontier import digest, inventory_digest, source_path
from scripts.verify_nolibpython import check_native_linkage

DIST = "numpy-2.4.4"
METADATA = DIST + ".dist-info"
MANIFEST = "numpy/pcc-package.json"
_INCLUDE_RULE = "numpy/_core/include/meson.build"
_INCLUDE_SHA256 = "33d611fe974ce0a08629888577ee3dbfb63618bf94259e436a46213df3dc69f5"
# All destinations and contents of NumPy's Python/test install declarations,
# plus PKG-INFO and its license files. No binary may enter from the source tree.
_SOURCE_SHA256 = "b5e51fba7bb9f7a9406a352fc748e02f37fef2bdb8106a556499d12c0d63c440"
_SOURCE_CALL = re.compile(r"^( *)py\.install_sources\((.*?)^\1\)$", re.M | re.S)


def _list(text, name):
    literal, = re.findall(r"^" + name + r" = (\[.*?^\])$", text, re.M | re.S)
    return ast.literal_eval(literal)


def source_payload(source):
    """Expand only the pinned sdist's Python runtime, tests and license declarations."""
    rules = modules.source_rules(source)
    headers = source / _INCLUDE_RULE
    if headers.resolve() != headers or digest(headers) != _INCLUDE_SHA256:
        raise ValueError("changed NumPy include installation rule")
    rules[_INCLUDE_RULE] = headers.read_text()
    files = {}

    def add(name, path):
        if name in files or path.resolve() != path or not path.is_file():
            raise ValueError(f"duplicate, missing or indirect NumPy package member: {name}")
        files[name] = path

    for rule, text in rules.items():
        if not rule.startswith("numpy/") or not rule.endswith("/meson.build"):
            continue
        directory = source / Path(rule).parent
        calls = list(_SOURCE_CALL.finditer(text))
        if len(calls) != text.count("py.install_sources("):
            raise ValueError(f"incomplete NumPy install_sources rules: {rule}")
        for call in calls:
            (names,), options = objects._arguments(call[2])
            entries = _list(text, names.id) if isinstance(names, ast.Name) else ast.literal_eval(names)
            subdir = ast.literal_eval(options["subdir"])
            for entry in entries:
                add(subdir + "/" + Path(entry).name, directory / entry)

        subdirs = re.findall(r"^install_subdir\('([^']+)',", text, re.M)
        if rule == "numpy/meson.build":
            # Meson installs each pure subdirectory and its tests separately.
            subdirs.extend(_list(text, "pure_subdirs"))
            if PYTHON_TARGET_VERSION_INFO < (3, 12):
                subdirs.append("distutils")
            if (directory / "_distributor_init_local.py").exists():
                raise ValueError("unexpected distributor override in stock NumPy")
        for subdir in subdirs:
            for path in (directory / subdir).rglob("*"):
                if "__pycache__" in path.parts:
                    continue
                if path.is_symlink() or not path.is_dir():
                    add(path.relative_to(source).as_posix(), path)

    metadata = source / "PKG-INFO"
    add(METADATA + "/METADATA", metadata)
    fields = BytesParser().parsebytes(metadata.read_bytes(), headersonly=True)
    if f'{fields["Name"]}-{fields["Version"]}' != DIST:
        raise ValueError("wrong NumPy source distribution")
    for name in fields.get_all("License-File", []):
        add(METADATA + "/licenses/" + name, source_path(source, name))
    if inventory_digest({name: digest(path) for name, path in files.items()}) != _SOURCE_SHA256:
        raise ValueError("changed NumPy installation sources")
    return files


def _products(folder, source, report, runtime):
    """Use the source plan to admit products. Never collect libraries by glob."""
    native_suffix = pcc_native_extension_suffix(current_platform_tag())
    if native_suffix != pcc_native_extension_suffix("macosx_12_0_arm64"):
        raise ValueError("expected PCC's Darwin arm64 extension ABI")
    if (report["numpy"] != DIST or source.name != DIST or report["defines"]
            or report["configuration"] != "scalar" or not report["links"]
            or report["target"] != "arm64-apple-darwin"):
        raise ValueError("expected a scalar Darwin NumPy source build")
    plan = darwin.source_plan(source, report["cython"]["limited_api"])
    units = report["units"]
    replay = report["cython"]["outputs"]
    if (report["extension_plan"] != objects.evidence(plan)
            or len(units) != len(plan.inputs) or {u["output"] for u in units} != set(plan.inputs)
            or any(u["status"] != "object" or u["implicit"] or u["error"] for u in units)
            or len(replay) != len(plan.cython)
            or {Path(row["output"]) for row in replay} != set(plan.cython)):
        raise ValueError("incomplete NumPy source build")
    artifacts = set()
    parity.verify_linked_images(folder / "site", report["links"], plan.links,
                                report["compiler"] is not None, runtime, artifacts)
    parity._build_information(folder, source, report, artifacts)
    files = {}
    for target, (name, _, _) in plan.links.items():
        member = (Path(target).parent / (name + native_suffix)).as_posix()
        files[member] = (folder / "site" / member, report["links"][target]["image_sha256"])

    generated = folder / "generated"
    files[info.PRODUCT] = generated / info.PRODUCT, report["build_info"]["output_sha256"]
    # np.get_include() also exposes the public headers generated by these
    # targets. Leave private headers and static libraries out of the site.
    include = api.CORE + "include/numpy/"
    files[include + Path(public.OUTPUT).name] = generated / public.OUTPUT, report["public_abi"]["header_sha256"]
    hashes = report["api_targets"]["products"]
    if inventory_digest(hashes) != api.RESULT_SHA256:
        raise ValueError("changed NumPy API tables")
    for generator in (api.api.MULTIARRAY, api.UFUNC):
        for name in api.TARGETS[generator]:
            files[include + name] = generated / api.CORE / name, hashes[name]
    for name, expected in cython.TEMPLATES.items():
        if name.endswith(".pxd"):
            files[name] = folder / "cython/build/pcc-package/meson-build" / name, expected
    return files


# This Darwin source plan links Accelerate's macOS 13.3 LAPACK ABI.
# For macOS 11 and later the wheel tag must use a zero minor version.
ACCELERATE_WHEEL_TAG = native_tag("macosx_14_0_arm64")
WHEEL_NAME = f"{DIST}-{ACCELERATE_WHEEL_TAG}.whl"


def _write_wheel(wheel, sources, products):
    """Write a local PEP 427 archive, recording the exact bytes as they enter it."""
    tag = ACCELERATE_WHEEL_TAG if products else pcc_native_wheel_tag()
    if wheel.name != f"{DIST}-{tag}.whl":
        raise ValueError("NumPy wheel filename does not match its deployment target")
    record = io.StringIO()
    rows = csv.writer(record)
    hashes = {}
    with zipfile.ZipFile(wheel, "x") as archive:
        def add(name, data):
            if name in hashes:
                raise ValueError(f"duplicate wheel entry: {name}")
            checksum = hashlib.sha256(data)
            hashes[name] = checksum.hexdigest()
            encoded = base64.urlsafe_b64encode(checksum.digest()).decode().rstrip("=")
            rows.writerow((name, "sha256=" + encoded, len(data)))
            archive.writestr(zipfile.ZipInfo(name), data)

        for name, path in sorted(sources.items()):
            add(name, path.read_bytes())
        if inventory_digest(hashes) != _SOURCE_SHA256:
            raise ValueError("NumPy installation sources changed during packaging")
        for name, (path, expected) in sorted(products.items()):
            if path.resolve() != path or path.stat().st_nlink != 1:
                raise ValueError(f"indirect NumPy product: {name}")
            add(name, path.read_bytes())
            if hashes[name] != expected:
                raise ValueError(f"changed NumPy product: {name}")
        add(METADATA + "/WHEEL", (
            f"Wheel-Version: 1.0\nGenerator: pcc\nRoot-Is-Purelib: false\nTag: {tag}\n"
        ).encode())
        name = METADATA + "/RECORD"
        rows.writerow((name, "", ""))
        data = record.getvalue().encode()
        archive.writestr(zipfile.ZipInfo(name), data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    return inventory_digest(hashes)


def _check_site(site, receipt, *, wheel_name=WHEEL_NAME):
    manifest = json.loads((site / MANIFEST).read_bytes())
    if (Path(manifest["source_path"]).name != wheel_name
            or manifest["wheel_tags"] != wheel_tags(wheel_name)):
        raise ValueError("NumPy installation used a different wheel")
    if (not installed_payloads_live(manifest, "numpy", receipt["wheel_sha256"], "pcc-native", str(site / "numpy"))
            or manifest["installed_path"] != str(site / "numpy")
            or manifest["pcc_native_wheel_tag"] != pcc_native_wheel_tag()
            or manifest["links_libpython"] is not False
            or manifest["no_libpython_runtime"] is not True):
        raise ValueError("wrong native NumPy installation")
    hashes = {}
    for path in site.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"linked site member: {path}")
        if path.is_dir():
            continue
        if not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError(f"reused site member: {path}")
        if path != site / MANIFEST:
            hashes[path.relative_to(site).as_posix()] = digest(path)
    if (inventory_digest(hashes) != receipt["payload_sha256"]
            or set(manifest["wheel_files"]) != {str(site / name) for name in hashes}):
        raise ValueError("NumPy site differs from the packaged payload")


def verify_installed(site):
    """Verify the installed site from its receipts without reading the source or build trees."""
    receipt = json.loads((site.parent / "installation.json").read_bytes())
    if (digest(site.parent / "census.json") != receipt["census_sha256"]
            or digest(site / MANIFEST) != receipt["manifest_sha256"]):
        raise ValueError("NumPy installation and census receipts differ")
    _check_site(site, receipt)


def _install(wheel, site, driver):
    work = wheel.parent
    env = native_environment(dict(
        HOME=str(work), TMPDIR=str(work), PYTHONPATH="", PCC_PACKAGE_SITE="",
        PCC_NO_AUTO_PCC1="1",
    ), work)
    command = [
        *driver, "-m", "pip", "install", "numpy", "--no-index", "--find-links", str(wheel),
        "--abi", "pcc-native",
        "--target", str(site), "--cache-dir", str(work / "cache"),
    ]
    process = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], env=env,
                             capture_output=True, text=True, timeout=300)
    if process.returncode or not json.loads(process.stdout).get("ok"):
        raise ValueError(f"offline NumPy installation failed ({process.returncode}): "
                         f"{process.stdout[-2000:]} {process.stderr[-2000:]}")


def _check_public_paths(wheel, roots):
    """A recorded source path must not survive in the archive or an assertion."""
    prefixes = [os.fsencode(root) + b"/" for root in roots if root.parent != root]
    with zipfile.ZipFile(wheel) as archive:
        for member in archive.infolist():
            data = archive.read(member)
            if any(prefix in data for prefix in prefixes):
                raise ValueError(f"private build path in NumPy wheel: {member.filename}")
            if member.filename == info.PRODUCT or member.filename.endswith(NATIVE_EXTENSION_SUFFIXES):
                if any(prefix in data for prefix in (b"/Users/", b"/home/", b"/private/var/folders/")):
                    raise ValueError(f"private build path in NumPy wheel: {member.filename}")


def _export_wheel(wheel, directory, expected, *, roots=()):
    """Publish a complete, verified copy without clobbering an existing file."""
    if wheel.name != WHEEL_NAME or wheel.resolve() != wheel or wheel.stat().st_nlink != 1:
        raise ValueError("unexpected NumPy wheel path")
    directory.mkdir(parents=True, exist_ok=True)
    # Stage on the destination filesystem, even for a cross-volume export.
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".numpy-", suffix=".tmp") as staged:
        with wheel.open("rb") as source:
            shutil.copyfileobj(source, staged)
        staged.flush()
        if digest(staged.name) != expected:
            raise ValueError("NumPy wheel changed after packaging")
        _check_public_paths(staged.name, roots)
        os.link(staged.name, directory / WHEEL_NAME, follow_symlinks=False)


def install_site(folder, *, wheel_dir=None):
    folder = folder.resolve(strict=True)
    site = folder / "installed"
    marker = folder / "installation.json"
    census = folder / "census.json"
    reuse = wheel_dir is not None and site.is_dir() and marker.is_file()
    if any(path.is_symlink() for path in (census, site, marker)):
        raise ValueError("indirect NumPy installation or receipt")
    if not reuse and (site.exists() or marker.exists()):
        raise ValueError("expected a fresh NumPy installation destination")
    raw = census.read_bytes()
    report = json.loads(raw)
    source = Path(report["source_configuration"]["source"])
    if wheel_dir is not None:
        if "public_values_sha256" not in report.get("build_info", {}):
            raise ValueError("private NumPy build information requires a fresh build before export")
        if wheel_dir.is_symlink():
            raise ValueError("linked NumPy wheel directory")
        wheel_dir = wheel_dir.resolve()
        if any(wheel_dir.is_relative_to(p) for p in (source, site, folder / "site", folder / "generated")):
            raise ValueError("keep exported wheels outside the NumPy inputs and sites")
        if os.path.lexists(wheel_dir / WHEEL_NAME):
            raise FileExistsError(wheel_dir / WHEEL_NAME)
    runtime = digest(os.environ["PCC_RUNTIME_ARCHIVE"])
    sources = source_payload(source)
    products = _products(folder, source, report, runtime)
    compiler = report["compiler"]
    driver = [sys.executable, "-m", "pcc"]
    if compiler is not None:
        binary = Path(os.environ["PCC1_BINARY"]).resolve(strict=True)
        check_native_linkage(binary)
        if digest(binary) != compiler["sha256"]:
            raise ValueError("wrong compiler for this NumPy source build")
        driver = [str(binary)]
    with tempfile.TemporaryDirectory(dir=folder, prefix="local-install-") as work:
        wheel = Path(work) / WHEEL_NAME
        payload = _write_wheel(wheel, sources, products)
        receipt = dict(census_sha256=hashlib.sha256(raw).hexdigest(),
                       payload_sha256=payload, wheel_sha256=digest(wheel))
        if not reuse:
            site.mkdir()
            _install(wheel, site, driver)
        if compiler is not None and digest(binary) != compiler["sha256"]:
            raise ValueError("compiler changed while installing NumPy")
        receipt["manifest_sha256"] = digest(site / MANIFEST)
        if (digest(census) != receipt["census_sha256"]
                or (reuse and json.loads(marker.read_bytes()) != receipt)):
            raise ValueError("NumPy wheel differs from the original installation")
        _check_site(site, receipt)
        if not reuse:
            with marker.open("x") as stream:
                json.dump(receipt, stream, indent=2)
        if wheel_dir is not None:
            _export_wheel(wheel, wheel_dir, receipt["wheel_sha256"],
                          roots=(source, folder, Path.home(), Path(__file__).resolve().parents[1]))
    return site


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="complete --source --link-runtime --cython output")
    parser.add_argument("--wheel-dir", type=Path, help="retain the exact installed wheel in this directory")
    print(install_site(**vars(parser.parse_args())))
