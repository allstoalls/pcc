"""Select Go packages from a main module, declared dependencies and pinned standard sources."""

import os

from .build_constraints import filename_matches, platform, source_matches
from .module_files import cached_module, module_spec, read_module
from .source_plan import standard_source_loader


def _module(entry):
    directory = os.path.abspath(entry)
    if not os.path.isdir(directory):
        directory = os.path.dirname(directory)
    while True:
        manifest = os.path.join(directory, "go.mod")
        if os.path.isfile(manifest):
            name, dependencies = read_module(directory)
            return directory, name, dependencies
        parent = os.path.dirname(directory)
        if parent == directory:
            return None
        directory = parent


def _selected(name, system, arch):
    return (
        name.endswith(".go")
        and not name.startswith((".", "_"))
        and not name.endswith("_test.go")
        and filename_matches(name, system, arch)
    )


def _sources(directory, system, arch):
    units = []
    for name in sorted(os.listdir(directory)):
        if not _selected(name, system, arch):
            continue
        filename = os.path.join(directory, name)
        if not os.path.isfile(filename):
            continue
        if os.path.islink(filename):
            raise ValueError("Go source file is a symbolic link: " + filename)
        with open(filename, encoding="utf-8") as stream:
            source = stream.read()
        if source_matches(filename, source, system, arch):
            units.append((filename, source))
    return tuple(units)


def package_sources(directory, target):
    units = _sources(os.path.abspath(directory), *platform(target))
    if not units:
        raise ValueError("no Go source files for the target in " + directory)
    return units


def _local_package(directory, parts, system, arch):
    for part in parts:
        directory = os.path.join(directory, part)
        if (
            os.path.islink(directory)
            or not os.path.isdir(directory)
            or os.path.isfile(os.path.join(directory, "go.mod"))
        ):
            return None
    return _sources(directory, system, arch) or None


def _archived_package(archive, parts, system, arch):
    prefix, files = archive
    package = ""
    for part in parts:
        package += part + "/"
        if package + "go.mod" in files:
            return None
    units = []
    for filename in sorted(files):
        if not filename.startswith(package):
            continue
        name = filename[len(package) :]
        if "/" in name or not _selected(name, system, arch):
            continue
        source = files[filename].decode("utf-8")
        if source_matches(prefix + filename, source, system, arch):
            units.append((prefix + filename, source))
    return tuple(units) or None


def module_loader(entry, target):
    """Use the main module's explicit pins. Never run go or download dependencies."""
    module = _module(entry)
    system, arch = platform(target)
    standard = standard_source_loader(os.environ.get("GOROOT"), system, arch)
    if module is None and standard is None:
        return None
    cache = os.environ.get("GOMODCACHE", "")
    archives, replacements = {}, {}

    def dependency(root, name, source, parts):
        if len(source) == 1:
            if name not in replacements:
                directory = os.path.abspath(os.path.join(root, source[0]))
                if read_module(directory)[0] != name:
                    raise ValueError("replacement module path does not match " + name)
                replacements[name] = directory
            return _local_package(replacements[name], parts, system, arch)
        if not cache:
            return None
        if name not in archives:
            prefix, files = cached_module(root, cache, *source)
            if "go.mod" in files:
                declared, _ = module_spec(
                    files["go.mod"].decode("utf-8"), prefix + "go.mod"
                )
                if declared != name:
                    raise ValueError("cached module path does not match " + name)
            archives[name] = prefix, files
        return _archived_package(archives[name], parts, system, arch)

    def load(path):
        if standard is not None:
            supplied = standard(path)
            if supplied is not None:
                return supplied
        if module is None:
            return None
        root, main, dependencies = module
        parts = path.split("/")
        if any(p in ("", ".", "..", "vendor") or "\\" in p or ":" in p for p in parts):
            return None
        result = None
        for n in range(1, len(parts) + 1):
            name = "/".join(parts[:n])
            if name == main:
                units = _local_package(root, parts[n:], system, arch)
            elif name in dependencies:
                units = dependency(root, name, dependencies[name], parts[n:])
            else:
                continue
            if units:
                if result is not None:
                    raise ValueError("ambiguous Go import: " + path)
                result = units
        return result

    return load
