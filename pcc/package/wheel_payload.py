"""Shared PEP 427 import layout for local installs in both compilers."""

import os


def _site_member(member: str) -> str:
    """Map archive names to paths relative to the target site."""
    parts = member.rstrip("/").split("/")
    for part in parts:
        if part in ("", ".", "..") or "\\" in part or ":" in part:
            raise ValueError("invalid wheel member " + member)
    if parts[0].endswith(".data"):
        if len(parts) == 1:
            return ""
        if parts[1] not in ("purelib", "platlib"):
            raise ValueError("unsupported wheel install scheme " + parts[1])
        parts = parts[2:]
    return "/".join(parts)


def _stage_wheel(source: str, stage: str) -> list[str]:
    """Fully read the members, including CRC checks, before publication."""
    import shutil
    import zipfile

    members = []
    seen = set()
    with zipfile.ZipFile(source) as archive:
        for info in archive.infolist():
            member = _site_member(info.filename)
            if info.is_dir():
                continue
            if not member or member in seen:
                raise ValueError("invalid or duplicate wheel path " + info.filename)
            seen.add(member)
            path = os.path.join(stage, member)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with archive.open(info) as reader:
                with open(path, "xb") as writer:
                    shutil.copyfileobj(reader, writer)
            members.append(member)
    if not members:
        raise ValueError("wheel has no payload")
    return members


def install_wheel_payload(source: str, site: str, name: str):
    """Publish each member under its original import name, including metadata.

    Shared namespace directories can hold files from several distributions.
    The receipt needs its own directory even for a single-file module.
    """
    import tempfile

    os.makedirs(site, exist_ok=True)
    paths = []
    directories = set()
    preferred = name.replace("-", "_").lower()
    root = ""
    metadata = ""
    with tempfile.TemporaryDirectory(prefix=".pcc-wheel-", dir=site) as stage:
        members = _stage_wheel(source, stage)
        for member in members:
            parts = member.split("/")
            top = os.path.join(site, parts[0])
            if top not in paths:
                paths.append(top)
            if len(parts) > 1:
                if parts[0].lower() == preferred:
                    root = top
                elif parts[0].endswith(".dist-info") and parts[1] == "METADATA":
                    metadata = top
            parent = site
            for part in parts[:-1]:
                parent = os.path.join(parent, part)
                if parent not in directories:
                    if os.path.islink(parent):
                        raise ValueError("linked wheel directory " + parent)
                    os.makedirs(parent, exist_ok=True)
                    directories.add(parent)
            if os.path.isdir(os.path.join(site, member)):
                raise ValueError("wheel member collides with directory " + member)
        for member in members:
            os.replace(os.path.join(stage, member), os.path.join(site, member))
    if not root:
        root = metadata
    if not root:
        # Some local development archives have no metadata directory.
        root = os.path.join(site, ".pcc-" + os.path.basename(name))
        os.makedirs(root, exist_ok=True)
    # A top-level namespace can be shared. Only these members belong to
    # this distribution, for both the linkage check and later reinstalls.
    files = []
    for member in members:
        files.append(os.path.join(site, member.replace("/", os.sep)))
    return root, paths, files


def installed_payloads_live(manifest, name: str, digest: str, abi: str, root: str) -> bool:
    """Only the site containing this receipt can satisfy the install."""
    if not isinstance(manifest, dict) or not digest:
        return False
    if (manifest.get("artifact_sha256") != digest or manifest.get("name") != name
            or manifest.get("abi_mode") != abi or manifest.get("install_success") is not True):
        return False
    # A copied environment may still point at an intact original. The
    # import roots and wheel members must live in the selected site, even
    # when a distribution spans several top-level namespace packages.
    if manifest.get("installed_path") != root or not os.path.isdir(root):
        return False
    site = os.path.join(os.path.dirname(root), "")
    # Older wheel receipts may describe a wrapped module or omit the metadata.
    source = str(manifest.get("source_path") or "")
    if source.lower().endswith(".whl"):
        files = manifest.get("wheel_files")
        if manifest.get("wheel_layout") != "site" or not isinstance(files, list) or not files:
            return False
        for filename in files:
            if (not isinstance(filename, str) or not os.path.abspath(filename).startswith(site)
                    or not os.path.isfile(filename)):
                return False
    paths = manifest.get("installed_payloads")
    if not isinstance(paths, list) or not paths:
        return False
    for path in paths:
        if (not isinstance(path, str) or not os.path.abspath(path).startswith(site)
                or not os.path.exists(path)):
            return False
        if path.endswith(".dist-info") and not os.path.isfile(os.path.join(path, "METADATA")):
            return False
    return True


def store_wheel(source: str, cache: str, digest: str, checksum) -> None:
    """Keep the archive so later installs can resolve its full file list."""
    import shutil
    import tempfile

    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("missing wheel digest")
    folder = os.path.join(cache, ".pcc-wheels", digest)
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, os.path.basename(source))
    if os.path.isfile(dest) and checksum(dest) == digest:
        return
    with tempfile.TemporaryDirectory(prefix=".write-", dir=folder) as stage:
        copy = os.path.join(stage, "archive")
        with open(source, "rb") as reader:
            with open(copy, "xb") as writer:
                shutil.copyfileobj(reader, writer)
        if checksum(copy) != digest:
            raise ValueError("wheel changed while populating package cache")
        os.replace(copy, dest)


def _bundled_wheel_dir() -> str:
    """Use only the installed compiler, never a project or a search path."""
    import sys

    if sys.implementation.name != "pcc":
        package = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(package, "runtime", "wheels")

    from pcc.driver.paths import (
        bootstrap_append_install_prefix_candidates, native_executable_paths,
        pcc_dir_has_source_files,
    )

    candidates = []
    for executable in native_executable_paths():
        prefix = os.path.dirname(os.path.dirname(executable))
        bootstrap_append_install_prefix_candidates(candidates, prefix)
    for package in candidates:
        if pcc_dir_has_source_files(package):
            return os.path.join(package, "runtime", "wheels")
    return ""


def bundled_wheel_source(spec: str, abi: str, checksum):
    """Resolve one exact, compatible distribution provided by python-cc."""
    from pcc.package.environment import native_wheel_compatible
    from pcc.package.schema import distribution_filename_fields, wheel_tag_fields

    if abi != "pcc-native":
        return None
    root = _bundled_wheel_dir()
    if not root or not os.path.isdir(root):
        return None
    if os.path.islink(root):
        raise ValueError("linked PCC wheel directory")
    name, pin, version = spec.partition("==")
    key = name.lower().replace("_", "-")
    match = None
    for digest in os.listdir(root):
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            continue
        folder = os.path.join(root, digest)
        if os.path.islink(folder) or not os.path.isdir(folder):
            raise ValueError("invalid PCC wheel directory " + digest)
        for filename in os.listdir(folder):
            if not filename.endswith(".whl"):
                continue
            project, release = distribution_filename_fields(filename)
            if project.lower().replace("_", "-") != key or (pin and release != version):
                continue
            tags = wheel_tag_fields(filename)
            if not native_wheel_compatible(tags[1], tags[2], tags[3]):
                continue
            path = os.path.join(folder, filename)
            if match is not None:
                raise ValueError("ambiguous bundled wheel for " + spec)
            if os.path.islink(path) or not os.path.isfile(path) or checksum(path) != digest:
                raise ValueError("invalid bundled wheel " + filename)
            match = path
    return match


def cached_install_source(cache: str, spec: str, abi: str, checksum):
    """A wheel receipt names a wheel. Its folder is not a source project."""
    import json

    key = spec.lower().replace("_", "-")
    for spelling in (spec, key, key.replace("-", "_")):
        direct = os.path.join(cache, spelling)
        receipt = os.path.join(direct, "pcc-package.json")
        if not os.path.isfile(receipt):
            continue
        try:
            with open(receipt, "r", encoding="utf-8") as stream:
                record = json.loads(stream.read())
        except (OSError, ValueError):
            return None
        if not isinstance(record, dict):
            return None
        source = str(record.get("source_path") or "")
        if not source.lower().endswith(".whl"):
            continue
        digest = str(record.get("artifact_sha256") or "")
        if (record.get("wheel_layout") != "site" or record.get("abi_mode") != abi
                or record.get("install_success") is not True
                or str(record.get("name")).lower().replace("_", "-") != key
                or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)):
            return None
        path = os.path.join(cache, ".pcc-wheels", digest, os.path.basename(source))
        if os.path.isfile(path) and checksum(path) == digest:
            return path
        return None
    direct = os.path.join(cache, spec)
    return direct if os.path.exists(direct) else None
