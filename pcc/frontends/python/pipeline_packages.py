"""Installed-package and native-extension path discovery for the pipeline."""

from __future__ import annotations

import json
import os
from typing import Optional

from pcc.driver.paths import directory_entry_names, expanded_site_roots, resolve_module_src
from pcc.package.environment import package_environment_fingerprint as environment_fingerprint
from pcc.package.environment import package_site_roots as environment_site_roots
from pcc.package.schema import (
    NATIVE_EXTENSION_SUFFIXES,
    PACKAGE_MANIFEST_SCHEMA,
    PCC_NATIVE_ABI_TAG,
    PCC_NATIVE_PYTHON_TAG,
)
from pcc.frontends.python import module_lookup as _module_lookup
from pcc.frontends.python.module_inputs import note_native_extension

# Environment RESOLUTION is cached per fingerprint (the coordinator calls
# resolve_pcc_native_extension_path once per import edge, and every call was
# re-running the 13-env-var resolution plus an environment.json open/read/
# parse: 34% of a profiled stage2 coordinator window).  Filesystem PROBES
# (isdir here, isfile below) are kept only while one compile looks for its
# modules, so packages installed mid-process are still found; directory
# listings are reused only while the directory's mtime is unchanged
# (``directory_entry_names``).
_SITE_ROOTS_CACHE: dict = {}


def package_site_roots() -> list[str]:
    return list(_module_lookup.look("package sites", "", _find_package_site_roots))


def _find_package_site_roots(_name: str) -> list[str]:
    return [root for root in expanded_site_roots(_site_roots()) if os.path.isdir(root)]


def _site_roots() -> tuple:
    fingerprint = environment_fingerprint()
    roots = _SITE_ROOTS_CACHE.get(fingerprint)
    if roots is None:
        roots = tuple(environment_site_roots())
        _SITE_ROOTS_CACHE[fingerprint] = roots
    return roots


def is_installed_module(path: str) -> bool:
    """Whether a source file lies in a package site. The directory that a
    .pth file there names is a project's own."""
    place = os.path.abspath(path)
    for root in _site_roots():
        if place.startswith(os.path.join(os.path.abspath(root), "")):
            return True
    return False


def native_extension_name_uses_cpython_abi(path: str) -> bool:
    lower = os.path.basename(str(path or "")).lower()
    if ".cpython-" in lower or "-cpython-" in lower or "_cpython-" in lower:
        return True
    if ".abi3" in lower or "-abi3" in lower or "_abi3" in lower:
        return True
    first_cp = lower.find("-cp")
    return first_cp >= 0 and lower.find("-cp", first_cp + 3) >= 0


def resolve_pcc_native_extension_path(module_name: str) -> Optional[str]:
    """Return a pcc-native extension artifact for ``module_name`` if present."""
    path = _module_lookup.look("native extension", str(module_name or ""), _native_extension_path)
    note_native_extension(module_name, path is not None)
    return path


def _native_extension_path(module_name: str) -> Optional[str]:
    relative = str(module_name or "").replace(".", os.sep)
    if not relative:
        return None
    for site_root in package_site_roots():
        base = str(os.path.join(site_root, relative))
        for suffix in NATIVE_EXTENSION_SUFFIXES:
            candidate = base + suffix
            if os.path.isfile(candidate) and not native_extension_name_uses_cpython_abi(
                candidate
            ):
                return str(os.path.abspath(candidate))
        parent = str(os.path.dirname(base))
        leaf = str(os.path.basename(base))
        if not parent or not os.path.isdir(parent):
            continue
        try:
            names = directory_entry_names(parent)
        except OSError:
            names = ()
        # Filter by name before sorting and probing, so only candidate
        # artifacts are sorted and stat'ed; the first candidate in sorted
        # order that is a file wins, as before.
        prefix = leaf + "."
        candidates: list[str] = []
        for name in names:
            if not name.startswith(prefix):
                continue
            if not name.lower().endswith(NATIVE_EXTENSION_SUFFIXES):
                continue
            if native_extension_name_uses_cpython_abi(name):
                continue
            candidates.append(name)
        for name in sorted(candidates):
            full = str(os.path.join(parent, name))
            if not os.path.isfile(full):
                continue
            return str(os.path.abspath(full))
    return None


PROJECT_ROOT_MARKERS = (
    "pcc-package.json",
    "pyproject.toml",
    "setup.py",
    ".git",
)

_PROJECT_ROOT_WALK_LIMIT = 24


def project_root_search_dirs(start_dir: str) -> list[str]:
    """Directories to search for a sibling package, nearest first.

    ``pcc app.py`` resolves imports from the entry file's own directory.  A
    project normally keeps its package at the repository root and its programs
    in a subdirectory (``examples/probe/app.py`` importing ``mypkg``), so this
    walks up from the entry directory and stops at the first directory holding
    a project-root marker -- that directory is included, its parent is not.
    Bounding the walk at the project root is what keeps an unrelated package
    from ``$HOME`` out of a program's closure.  It needs no environment
    variable; ``PCC_PACKAGE_SITE`` and the installed package site remain for
    packages that live outside the project.
    """
    start_dir = str(start_dir or "").strip()
    if not start_dir:
        return []
    current = os.path.abspath(start_dir)
    out: list[str] = []
    steps = 0
    while steps < _PROJECT_ROOT_WALK_LIMIT:
        steps += 1
        out.append(current)
        found_root = False
        for marker in PROJECT_ROOT_MARKERS:
            if os.path.exists(os.path.join(current, marker)):
                found_root = True
                break
        if found_root:
            return out
        parent = os.path.dirname(current)
        if not parent or parent == current:
            return out
        current = parent
    return out


def resolve_module_src_for_import(
    root_dir: str, dotted_name: str
) -> Optional[str]:
    return _module_lookup.look(
        "module below " + str(root_dir), dotted_name,
        lambda name: _find_module_src_for_import(root_dir, name),
    )


def _find_module_src_for_import(
    root_dir: str, dotted_name: str
) -> Optional[str]:
    target = resolve_module_src(root_dir, dotted_name)
    if target is not None:
        return target
    # Nearest-first walk up to the project root: a program in a subdirectory
    # imports its project's package without any configuration.
    search_dirs = _module_lookup.look("project directories", str(root_dir), project_root_search_dirs)
    index = 1 if search_dirs else 0
    while index < len(search_dirs):
        target = resolve_module_src(search_dirs[index], dotted_name)
        if target is not None:
            return target
        index += 1
    for site_root in package_site_roots():
        target = resolve_module_src(site_root, dotted_name)
        if target is not None:
            return target
    return None


def package_site_package_root_for_src(src_path: str) -> Optional[str]:
    absolute_source = str(os.path.abspath(src_path))
    for site_root in package_site_roots():
        absolute_site = str(os.path.abspath(site_root))
        prefix = absolute_site if absolute_site.endswith(os.sep) else absolute_site + os.sep
        if not absolute_source.startswith(prefix):
            continue
        relative = absolute_source[len(prefix) :]
        first = relative.split(os.sep, 1)[0]
        if not first:
            continue
        package_root = str(os.path.join(absolute_site, first))
        if os.path.isfile(os.path.join(package_root, "pcc-package.json")):
            return package_root
    return None


# Source receipts have no per-file wheel inventory. Bound even a wheel read:
# unknown or oversized evidence keeps the ordinary one-worker policy.
_SOURCE_RECEIPT_LIMIT = 65536
_WHEEL_RECEIPT_LIMIT = 2 * 1024 * 1024


def _installed_source_receipt(root: str):
    """A completed native-mode installation with no pending build work."""
    try:
        with open(os.path.join(root, "pcc-package.json"), encoding="utf-8") as stream:
            text = stream.read(_WHEEL_RECEIPT_LIMIT + 1)
        if len(text) > _WHEEL_RECEIPT_LIMIT:
            return None
        receipt = json.loads(text)
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(receipt, dict):
        return None
    build = receipt.get("build_report")
    if not (
        receipt.get("manifest_schema") == PACKAGE_MANIFEST_SCHEMA
        and receipt.get("abi_mode") == "pcc-native"
        and receipt.get("install_success") is True
        and receipt.get("links_libpython") is False
        and receipt.get("uses_cpython_extension_abi") is False
        and receipt.get("no_libpython_runtime") is True
        and isinstance(build, dict)
        and build.get("ok") is True
        and build.get("actions") == []
        and build.get("build_ownership") == "not-required"
    ):
        return None
    if len(text) > _SOURCE_RECEIPT_LIMIT and receipt.get("wheel_layout") != "site":
        return None
    return receipt


def installed_source_kind(root: str) -> str:
    """Classify the remaining Python work, never authorize a package or link.

    A selected native wheel has already built its extensions. A source tree
    with outstanding or mixed native work does not have that guarantee.
    """
    receipt = _installed_source_receipt(root)
    if receipt is None:
        return ""
    build = receipt["build_report"]
    if (receipt.get("linkage_native_package_claim") is False and "wheel_layout" not in receipt
            and build.get("reason") in ("no_native_sources", "declarative_python_source")):
        return "source"
    if receipt.get("linkage_native_package_claim") is True and _installed_wheel_at(receipt, root):
        return "wheel"
    return ""


def _installed_wheel_at(receipt, root: str) -> bool:
    tags = receipt.get("wheel_tags")
    return (
        receipt["build_report"].get("reason") == "not_source_tree"
        and receipt.get("ok") is True and receipt.get("wheel_layout") == "site"
        and receipt.get("installed_path") == root
        and receipt.get("link_libpython_edges") == [] and receipt.get("cpython_extension_abi_paths") == []
        and isinstance(tags, dict) and tags.get("python_tag") == PCC_NATIVE_PYTHON_TAG
        and tags.get("abi_tag") == PCC_NATIVE_ABI_TAG
    )


def _wheel_inventory(root: str) -> tuple:
    """The wheel identity and the source members owned by this receipt."""
    receipt = _installed_source_receipt(root)
    if receipt is None or not _installed_wheel_at(receipt, root):
        return "", ()
    digest = receipt.get("artifact_sha256")
    files = receipt.get("wheel_files")
    if (not isinstance(digest, str) or len(digest) != 64 or not isinstance(files, list)
            or any(ch not in "0123456789abcdef" for ch in digest)):
        return "", ()
    members = set()
    for file in files:
        if not isinstance(file, str):
            return "", ()
        if file.endswith(".py"):
            if file in members:
                return "", ()
            members.add(file)
    return digest, members


def installed_wheel_file(path: str, inventories: dict) -> tuple:
    """Return (site, artifact digest) only for a named Python wheel member.

    Keep the inventory for this one graph. The source's bytes are checked
    separately for each cache key. Do not infer membership from a directory
    called site-packages or from an adjacent .dist-info directory.
    """
    if not path or not path.endswith(".py"):
        return "", ""
    path = os.path.abspath(path)
    root = package_site_package_root_for_src(path)
    if root is None:
        return "", ""
    if root not in inventories:
        inventories[root] = _module_lookup.look("wheel sources", root, _wheel_inventory)
    digest, members = inventories[root]
    if not digest or path not in members:
        return "", ""
    site = os.path.dirname(root)
    # Do not publish the target of a link as the wheel's source.
    if os.path.realpath(path) != os.path.join(os.path.realpath(site), os.path.relpath(path, site)):
        return "", ""
    return site, digest


def package_site_package_root_for_module_name(
    module_name: str,
) -> Optional[str]:
    top = str(module_name or "").split(".", 1)[0]
    if not top:
        return None
    return _module_lookup.look("installed package", top, _find_package_site_package_root)


def _find_package_site_package_root(top: str) -> Optional[str]:
    for site_root in package_site_roots():
        package_root = str(os.path.join(site_root, top))
        if os.path.isfile(os.path.join(package_root, "pcc-package.json")):
            return package_root
    return None


def package_root_no_libpython_diagnostic(
    root: str,
) -> Optional[tuple[str, str]]:
    queue = [str(root)]
    queue_index = 0
    while queue_index < len(queue):
        current = queue[queue_index]
        queue_index += 1
        try:
            names = os.listdir(current)
        except OSError:
            names = []
        for name in names:
            path = str(os.path.join(current, name))
            if os.path.isdir(path):
                queue.append(path)
                continue
            lower = name.lower()
            if not lower.endswith(NATIVE_EXTENSION_SUFFIXES):
                continue
            if native_extension_name_uses_cpython_abi(name):
                return ("PCC-PKG-004", path)
    return None
