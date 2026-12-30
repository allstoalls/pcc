"""Resolve local Go module imports and explicitly supplied standard-library sources."""

import os

from .build_constraints import filename_matches, platform, source_matches
from .source_plan import standard_source_loader


def _module(entry):
    directory = os.path.dirname(os.path.abspath(entry))
    while True:
        manifest = os.path.join(directory, "go.mod")
        if os.path.isfile(manifest):
            with open(manifest, encoding="utf-8") as stream:
                for line in stream:
                    fields = line.partition("//")[0].split()
                    if len(fields) == 2 and fields[0] == "module":
                        name = fields[1]
                        if name.startswith('"') and name.endswith('"'):
                            name = name[1:-1]
                        if name:
                            return directory, name
            raise ValueError("missing module directive in " + manifest)
        parent = os.path.dirname(directory)
        if parent == directory:
            return None
        directory = parent


def _sources(directory, system, arch):
    units = []
    for name in sorted(os.listdir(directory)):
        if name.startswith((".", "_")) or name.endswith("_test.go"):
            continue
        filename = os.path.join(directory, name)
        if not name.endswith(".go") or not os.path.isfile(filename):
            continue
        if not filename_matches(name, system, arch):
            continue
        if os.path.islink(filename):
            raise ValueError("Go source file is a symbolic link: " + filename)
        with open(filename, encoding="utf-8") as stream:
            source = stream.read()
        if source_matches(filename, source, system, arch):
            units.append((filename, source))
    return tuple(units)


def module_loader(entry, target):
    """Only the command-line entry opts in. Do not search a module cache or run go."""
    module = _module(entry)
    system, arch = platform(target)
    standard = standard_source_loader(os.environ.get("GOROOT"), system, arch)
    if module is None and standard is None:
        return None

    def load(path):
        if standard is not None:
            supplied = standard(path)
            if supplied is not None:
                return supplied
        if module is None:
            return None
        root, name = module
        if path == name:
            return _sources(root, system, arch)
        if not path.startswith(name + "/"):
            return None
        directory = root
        for part in path[len(name) + 1 :].split("/"):
            if part in ("", ".", "..", "vendor") or "\\" in part or ":" in part:
                return None
            directory = os.path.join(directory, part)
            if (
                os.path.islink(directory)
                or not os.path.isdir(directory)
                or os.path.isfile(os.path.join(directory, "go.mod"))
            ):
                return None
        return _sources(directory, system, arch)

    return load
