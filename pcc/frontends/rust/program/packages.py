"""Cargo packages: manifests, features and the crates that a library consists of (the Cargo Book).

Only what decides which code is compiled is read: the library target, dependencies for the target, features, and the
versions of the lock file. Cargo itself is not run, and neither are build scripts: what a script tells the compiler
(configuration options and environment variables) comes in as `outputs`.
"""
from __future__ import annotations

import os
import tomllib

from .expansion import Context
from .interfaces import HEADERS, Interface
from .names import Crate
from .target import configuration
from .tokens import RustError, tokenize


class Dependency:
    """One entry of a dependency table. `name` is what the code calls it."""

    def __init__(self, name, spec, condition):
        spec = {"version": spec} if isinstance(spec, str) else spec
        self.name, self.condition = name, condition
        self.package = spec.get("package", name)
        self.version, self.path = spec.get("version"), spec.get("path")
        self.features, self.optional = spec.get("features", ()), spec.get("optional", False)
        self.default = spec.get("default-features", spec.get("default_features", True))


class Package:
    """A directory with a manifest."""

    def __init__(self, directory):
        self.directory = directory
        with open(os.path.join(directory, "Cargo.toml"), "rb") as stream:
            manifest = tomllib.load(stream)
        root = workspace(directory)
        if root is not None:
            manifest = _inherited(manifest, *root)
        package = manifest["package"]
        self.name, self.version = package["name"], package.get("version", "0.0.0")
        self.edition = int(package.get("edition", 2015))
        library = manifest.get("lib", {})
        self.crate = library.get("name", self.name.replace("-", "_"))
        self.file = os.path.join(directory, library.get("path", "src/lib.rs"))
        self.is_macro = library.get("proc-macro", library.get("proc_macro", False))
        script = package.get("build", os.path.exists(os.path.join(directory, "build.rs")))
        script = script if isinstance(script, str) else "build.rs" if script else None
        self.script = script and os.path.join(directory, script)
        self.dependencies = _dependencies(manifest, "dependencies")
        self.tools = _dependencies(manifest, "build-dependencies") if script else []  # What the build script uses.
        self.features = dict(manifest.get("features", {}))
        named = {entry[4:] for entries in self.features.values() for entry in entries if entry.startswith("dep:")}
        for dependency in self.dependencies + self.tools:
            if dependency.optional and dependency.name not in named:
                self.features.setdefault(dependency.name, ["dep:" + dependency.name])
        self.links = package.get("links")

    def __repr__(self):
        return self.name + " " + self.version

    def environment(self):
        """The variables that Cargo sets for the compiler."""
        numbers, _, pre = self.version.partition("-")
        major, minor, patch = (numbers.partition("+")[0].split(".") + ["0", "0"])[:3]
        return {
            "CARGO_PKG_NAME": self.name, "CARGO_PKG_VERSION": self.version, "CARGO_PKG_VERSION_MAJOR": major,
            "CARGO_PKG_VERSION_MINOR": minor, "CARGO_PKG_VERSION_PATCH": patch, "CARGO_PKG_VERSION_PRE": pre,
            "CARGO_CRATE_NAME": self.crate, "CARGO_MANIFEST_DIR": self.directory,
        }


def workspace(directory):
    """The directory and the `[workspace]` table of the workspace that a package belongs to, or None."""
    directory = os.path.abspath(directory)
    while True:
        file = os.path.join(directory, "Cargo.toml")
        if os.path.exists(file):
            with open(file, "rb") as stream:
                found = tomllib.load(stream).get("workspace")
            if found is not None:
                return directory, found
        parent = os.path.dirname(directory)
        if parent == directory:
            return None
        directory = parent


def _from_workspace(value):
    return isinstance(value, dict) and value.get("workspace") is True


def _inherited(manifest, directory, root):
    """A manifest with what it takes from the workspace by `workspace = true`."""
    manifest = dict(manifest)
    shared = root.get("package", {})
    manifest["package"] = {name: shared[name] if _from_workspace(value) else value
                           for name, value in manifest["package"].items()}

    def merged(name, spec):
        if not _from_workspace(spec):
            return spec
        common = root["dependencies"][name]
        common = {"version": common} if isinstance(common, str) else dict(common)
        if "path" in common:
            common["path"] = os.path.join(directory, common["path"])
        if common.get("default-features", True) is False and spec.get("default-features") is True:
            common["default-features"] = True
        common["features"] = [*common.get("features", ()), *spec.get("features", ())]
        common["optional"] = spec.get("optional", False)
        return common

    def tables(place):
        place = dict(place)
        for kind in ("dependencies", "build-dependencies"):
            if kind in place:
                place[kind] = {name: merged(name, spec) for name, spec in place[kind].items()}
        return place
    manifest = tables(manifest)
    if "target" in manifest:
        manifest["target"] = {condition: tables(place) for condition, place in manifest["target"].items()}
    return manifest


def lock_file(directory):
    """The `Cargo.lock` of a package: that of its workspace if it belongs to one."""
    root = workspace(directory)
    return os.path.join(directory if root is None else root[0], "Cargo.lock")


def _dependencies(manifest, table):
    found = [Dependency(n, s, None) for n, s in manifest.get(table, {}).items()]
    for condition, tables in manifest.get("target", {}).items():
        found += [Dependency(n, s, condition) for n, s in tables.get(table, {}).items()]
    return found


class Lock:
    """The versions that `Cargo.lock` chose, or the newest ones in the store without it."""

    def __init__(self, file=None):
        self.packages = {}
        if file is not None:
            with open(file, "rb") as stream:
                for entry in tomllib.load(stream).get("package", ()):
                    self.packages.setdefault(entry["name"], []).append(entry)

    def version(self, owner, name):
        """The version of the dependency `name` of a package, None if the file does not say."""
        entries = self.packages.get(name, ())
        if len(entries) == 1:
            return entries[0]["version"]
        for entry in self.packages.get(owner.name, ()):
            if entry["version"] == owner.version:
                for wanted in entry.get("dependencies", ()):
                    parts = wanted.split(" ")
                    if parts[0] == name and len(parts) > 1:
                        return parts[1]
        return None


class Store:
    """Unpacked packages by name and version. Of versions that differ in the last number any one will do."""

    def __init__(self, directories):
        self.found, self.loaded = {}, {}
        for directory in directories:
            for entry in sorted(os.listdir(directory)):
                path = os.path.join(directory, entry)
                name, _, version = entry.rpartition("-")
                while name and not version[:1].isdigit() or "-" in name and name.rpartition("-")[2][:1].isdigit() and (
                        "." in name.rpartition("-")[2]):
                    name, _, more = name.rpartition("-")
                    version = more + "-" + version
                if name and os.path.exists(os.path.join(path, "Cargo.toml")):
                    self.found.setdefault(name, {}).setdefault(version, path)

    def at(self, directory):
        directory = os.path.normpath(directory)
        found = self.loaded.get(directory)
        if found is None:
            found = self.loaded[directory] = Package(directory)
        return found

    def package(self, name, version, wanted):
        """The package in the version of the lock file, or in a compatible newer one."""
        versions = self.found.get(name, {})
        if version in versions:
            return self.at(versions[version])
        fitting = [v for v in versions if _fits(v, version or wanted or "*")]
        if not fitting:
            raise RustError("the package `" + name + " " + str(version or wanted) + "` is not in the store")
        return self.at(versions[max(fitting, key=_numbers)])


def _numbers(version):
    return tuple([int("".join(filter(str.isdigit, part)) or 0)
                  for part in version.partition("+")[0].partition("-")[0].split(".")])


def _fits(version, wanted):
    """Whether a version meets a requirement such as `1.2`, `^0.6.7`, `=0.2.10` or `*`."""
    wanted = wanted.split(",")[0].strip()
    found = _numbers(version)
    if wanted.startswith("="):
        return found[:len(_numbers(wanted))] == _numbers(wanted)
    if wanted.startswith((">", "<")):
        return found >= _numbers(wanted) if wanted.startswith(">") else True
    if "*" in wanted:
        least = _numbers(wanted.partition("*")[0].rstrip(".") or "0")
        return wanted == "*" or found[:len(least)] == least
    least = _numbers(wanted)
    significant = next((n for n, part in enumerate(least) if part), len(least) - 1) + 1
    return found[:significant] == least[:significant] and found >= least


class _Node:
    """A package with the features that everything together asks for."""

    def __init__(self, package, host):
        self.package, self.features, self.active, self.waiting = package, set(), {}, []
        self.tools = {}  # What the build script uses, like `active`.
        self.output = None  # See `Graph.output`.
        self.host = host  # Whether the compiler itself runs it: a crate of procedural macros, or what one uses.

    def __repr__(self):
        return repr(self.package)


class Graph:
    """The packages that a library needs on a target, and their crates."""

    def __init__(self, triple, store, lock, outputs=None, patches=None, sysroot=None, debug=False, macros=None,
                 host=None, scripts=None):
        self.macros = macros  # What gives the crate of a node with procedural macros. See `procedural.Builder`.
        self.scripts = scripts  # What runs build scripts. See `scripts.Scripts`.
        self.triple, self.store, self.lock, self.debug = triple, store, lock, debug
        self.host = host or triple  # The machine that the compiler runs on.
        self.outputs, self.patches, self.sysroot = outputs or {}, patches or {}, sysroot
        self.nodes, self.crates, self.plain = {}, {}, {}
        self.order = []

    # Which packages, with which features

    def require(self, package, features=(), default=True, host=False):
        node = self.nodes.get((package.directory, host))
        if node is None:
            node = self.nodes[package.directory, host] = _Node(package, host)
            for dependency in package.dependencies:
                if not dependency.optional:
                    self.activate(node, dependency)
            for dependency in self.tools(package):
                if not dependency.optional:
                    self.activate(node, dependency, True)
        if default:
            self.enable(node, "default")
        for feature in features:
            self.enable(node, feature)
        return node

    def enable(self, node, feature):
        """Turn on a feature, which can also be written `dep:a`, `a/b` or `a?/b`."""
        package = node.package
        if feature.startswith("dep:"):
            for dependency in package.dependencies:
                if dependency.name == feature[4:]:
                    self.activate(node, dependency)
            for dependency in self.tools(package):
                if dependency.name == feature[4:]:
                    self.activate(node, dependency, True)
        elif "/" in feature:
            name, inner = feature.split("/", 1)
            weak = name.endswith("?")
            name = name.rstrip("?")
            node.waiting.append((name, inner))
            for dependency in package.dependencies + self.tools(package):
                if dependency.name == name:
                    tool = dependency in package.tools
                    if dependency.optional and not weak:
                        if name in package.features:
                            self.enable(node, name)
                        self.activate(node, dependency, tool)
                    active = node.tools if tool else node.active
                    if dependency in active:
                        self.enable(active[dependency], inner)
        elif feature not in node.features:
            if feature not in package.features:
                if feature == "default":
                    return
                raise RustError("the package `" + repr(package) + "` has no feature `" + feature + "`")
            node.features.add(feature)
            for inner in package.features[feature]:
                self.enable(node, inner)

    def tools(self, package):
        """What the build script of a package uses, if the script is to run."""
        return [] if self.scripts is None or package.name in self.outputs else package.tools

    def activate(self, node, dependency, tool=False):
        active = node.tools if tool else node.active
        if dependency in active or not self.applies(dependency.condition, node.host or tool):
            return
        package = self.find(node.package, dependency)
        host = node.host or tool or package.is_macro
        active[dependency] = self.nodes.get((package.directory, host)) or _Node(package, host)
        active[dependency] = self.require(package, dependency.features, dependency.default, host)
        for name, inner in node.waiting:
            if name == dependency.name:
                self.enable(active[dependency], inner)

    def find(self, owner, dependency):
        if dependency.path is not None:
            path = os.path.join(owner.directory, dependency.path)
            if os.path.exists(os.path.join(path, "Cargo.toml")):
                return self.store.at(path)
        patched = self.patches.get(dependency.package)
        if patched is not None:
            return self.store.at(patched)
        return self.store.package(dependency.package, self.lock.version(owner, dependency.package), dependency.version)

    def applies(self, condition, host):
        """Whether a table `[target.'...'.dependencies]` counts."""
        if condition is None:
            return True
        triple = self.host if host else self.triple
        if not condition.startswith("cfg("):
            return condition == triple
        plain = self.plain.get(triple)
        if plain is None:
            plain = self.plain[triple] = Crate("", "", 2024, configuration(triple, debug=self.debug), {})
        tokens = tokenize("<condition>", condition)
        return Context(plain, None, None, 2024, 0).predicate(tokens[1].items)

    # Their crates

    def output(self, node):
        """What the build script of a package says: `cfg`, `env`, `link` and `metadata`."""
        if node.output is None:
            package = node.package
            found = self.outputs.get(package.name)
            if found is None and package.script and self.scripts is not None:
                found = self.scripts.output(self, node)
            node.output = {"cfg": (), "env": {}, "link": [], "metadata": {}} | (found or {})
        return node.output

    def crate(self, node, prelude):
        """Read the crate of a package after the crates that it uses."""
        package = node.package
        found = self.crates.get(node)
        if found is None:
            externs, procedural = {}, False
            for dependency, other in node.active.items():
                name = other.package.crate if dependency.name == dependency.package else dependency.name
                if other.package.is_macro:
                    if self.macros is None:
                        continue
                    crate, procedural = self.macros.crate(self, other), True
                else:
                    crate = self.crate(other, prelude)
                    procedural = procedural or crate.procedural
                externs[name.replace("-", "_")] = crate
            output = self.output(node)
            if package.is_macro:
                externs["proc_macro"] = prelude.hidden["proc_macro"]
            options = set(output["cfg"])
            cfg = configuration(self.host if node.host else self.triple, node.features, self.debug, extra=options)
            environment = package.environment() | output["env"]
            found = Crate(package.crate, package.file, package.edition, cfg, externs, environment)
            found.procedural = procedural
            if package.links in HEADERS and not node.host:
                found.interface = Interface(package.links, self.triple, found)
            self.crates[node] = found
            if not node.host:
                self.order.append(found)
            found.read(None if package.name == "core" else prelude or externs.get("core"))
        return found


def standard_library(triple, directory, stores, debug=False, macros=False):
    """The crate `std` with all below it, and the graph that has them. `macros` adds what procedural macros use."""
    patches = {"rustc-std-workspace-" + n: os.path.join(directory, "rustc-std-workspace-" + n)
               for n in ("core", "alloc", "std")}
    machine = triple.partition("-")[0]
    outputs = {  # What their build scripts say.
        "std": {"cfg": {("backtrace_in_libstd", None)},
                "env": {"STD_ENV_ARCH": "aarch64" if machine == "arm64" else machine}},
        "compiler_builtins": {"cfg": {("intrinsics_enabled", None), ("arch_enabled", None)}},
    }
    graph = Graph(triple, Store(stores), Lock(os.path.join(directory, "Cargo.lock")), outputs, patches, None, debug)
    node = graph.require(graph.store.at(os.path.join(directory, "std")), ("panic-unwind",), False)
    found = graph.crate(node, None)
    if macros:
        node = graph.require(graph.store.at(os.path.join(directory, "proc_macro")), (), False)
        found.hidden["proc_macro"] = graph.crate(node, found)
    return found, graph
