"""Bounded, self-host-safe discovery of an artifact's distribution metadata."""

import os


def _source_wrapper_marker(name: str) -> bool:
    return name in ("PKG-INFO", "pyproject.toml", "setup.py", "setup.cfg")


def _direct_importable_module(name: str) -> bool:
    if name.startswith("."):
        return False
    lower = name.lower()
    return (
        lower.endswith(".py")
        or lower.endswith(".pyi")
        or lower.endswith(".so")
        or lower.endswith(".pyd")
        or lower.endswith(".dll")
        or lower.endswith(".dylib")
    )


def _metadata_members_at_root(names: list[str], prefix: str) -> list[str]:
    paths: list[str] = []
    for original in names:
        name = original
        while name.startswith("./"):
            name = name[2:]
        if not name.startswith(prefix):
            continue
        relative = name[len(prefix) :]
        parts = relative.split("/")
        if relative == "METADATA" or relative == "PKG-INFO":
            paths.append(original)
        elif (
            len(parts) == 2
            and not parts[0].startswith(".")
            and (parts[0].endswith(".dist-info") or parts[0].endswith(".egg-info"))
            and parts[1] in ("METADATA", "PKG-INFO")
        ):
            paths.append(original)
    return paths


def package_metadata_member_paths(names: list[str]) -> list[str]:
    """Apply the same root/src/sdist-wrapper boundary to archive member names."""
    paths = _metadata_members_at_root(names, "")
    paths.extend(_metadata_members_at_root(names, "src/"))
    if paths:
        return paths
    directories: list[str] = []
    for original in names:
        name = original
        while name.startswith("./"):
            name = name[2:]
        if "/" not in name:
            if _source_wrapper_marker(name) or _direct_importable_module(name):
                return paths
            continue
        first = name.split("/", 1)[0]
        if first.startswith(".") or first in (
            "build",
            "dist",
            "venv",
            "env",
            "__pycache__",
            "",
        ):
            continue
        if first not in directories:
            directories.append(first)
    if len(directories) == 1:
        prefix = directories[0] + "/"
        for original in names:
            name = original
            while name.startswith("./"):
                name = name[2:]
            if name.startswith(prefix) and _source_wrapper_marker(name[len(prefix) :]):
                paths.extend(_metadata_members_at_root(names, prefix))
                paths.extend(_metadata_members_at_root(names, prefix + "src/"))
                break
    return paths


def _metadata_at_root(root: str, paths: list[str]) -> None:
    if not os.path.isdir(root):
        return
    for filename in ("METADATA", "PKG-INFO"):
        path = os.path.join(root, filename)
        if os.path.isfile(path) and path not in paths:
            paths.append(path)
    for name in sorted(os.listdir(root)):
        if name.startswith("."):
            continue
        if not (name.endswith(".dist-info") or name.endswith(".egg-info")):
            continue
        directory = os.path.join(root, name)
        if not os.path.isdir(directory):
            continue
        for filename in ("METADATA", "PKG-INFO"):
            path = os.path.join(directory, filename)
            if os.path.isfile(path) and path not in paths:
                paths.append(path)


def package_metadata_paths(root: str) -> list[str]:
    """Find root/src metadata and one unpacked-sdist wrapper, never a tree walk.

    A development venv, build directory or vendored project does not own the
    artifact's requirements. Bounded locations also avoid symlink recursion.
    """
    paths: list[str] = []
    _metadata_at_root(root, paths)
    _metadata_at_root(os.path.join(root, "src"), paths)
    if paths or not os.path.isdir(root):
        return paths
    directories: list[str] = []
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if os.path.isfile(path) and (
            _source_wrapper_marker(name) or _direct_importable_module(name)
        ):
            return paths
        if name.startswith(".") or name in (
            "build",
            "dist",
            "venv",
            "env",
            "__pycache__",
        ):
            continue
        if os.path.isdir(path):
            directories.append(path)
    if len(directories) == 1:
        for name in ("PKG-INFO", "pyproject.toml", "setup.py", "setup.cfg"):
            if os.path.isfile(os.path.join(directories[0], name)):
                _metadata_at_root(directories[0], paths)
                _metadata_at_root(os.path.join(directories[0], "src"), paths)
                break
    return paths


def _requires_dist_name(line: str):
    prefix = "Requires-Dist:"
    if not line.startswith(prefix):
        return None
    rest = line[len(prefix) :].strip()
    out = ""
    i = 0
    while i < len(rest):
        ch = rest[i]
        ok = (
            ("a" <= ch <= "z")
            or ("A" <= ch <= "Z")
            or ("0" <= ch <= "9")
            or ch == "_"
            or ch == "-"
            or ch == "."
        )
        if not ok:
            break
        out += ch
        i += 1
    return out or None


def _inactive_extra(marker: str) -> bool:
    """Recognize a single positive extra condition for a base install."""
    variable, op, literal = marker.partition("==")
    literal = literal.strip()
    return bool(op and variable.strip() == "extra" and len(literal) > 2
                and literal[0] in ("'", '"') and literal[-1] == literal[0]
                and literal[0] not in literal[1:-1])


def distribution_requirements(text: str, diagnostics=None) -> list[str]:
    """Read Core Metadata fields, excluding the description after the headers."""
    deps = []
    for line in text.splitlines():
        if not line:
            break
        dep = _requires_dist_name(line)
        if dep is None:
            continue
        rest = line[len("Requires-Dist:"):].strip()
        requirement, split, marker = rest.partition(";")
        if split and _inactive_extra(marker):
            continue
        if dep not in deps:
            deps.append(dep)
        if diagnostics is not None:
            kinds = []
            if "[" in requirement:
                kinds.append("unsupported_extras")
            if any(op in rest[len(dep):] for op in ("<", ">", "=", "!", "~")):
                kinds.append("unresolved_version_constraint")
            if split:
                kinds.append("unsupported_environment_marker")
            for kind in kinds:
                diagnostic = kind + ":" + dep
                if diagnostic not in diagnostics:
                    diagnostics.append(diagnostic)
    return deps


def archive_metadata_texts(source: str) -> list[str]:
    """Read selected headers without unpacking a package just to resolve it."""
    import tarfile
    import zipfile

    texts = []
    lower = source.lower()
    if lower.endswith((".whl", ".zip")):
        with zipfile.ZipFile(source) as archive:
            for name in package_metadata_member_paths(archive.namelist()):
                texts.append(archive.read(name).decode("utf-8", errors="replace"))
    elif lower.endswith((".tar.gz", ".tar.bz2", ".tar.xz", ".tgz")):
        with tarfile.open(source) as archive:
            members = archive.getmembers()
            selected = package_metadata_member_paths([item.name for item in members])
            for item in members:
                if item.isfile() and item.name in selected:
                    reader = archive.extractfile(item)
                    if reader is not None:
                        with reader:
                            texts.append(reader.read().decode("utf-8", errors="replace"))
    return texts
