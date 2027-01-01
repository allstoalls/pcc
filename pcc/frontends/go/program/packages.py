"""Finds and parses the packages of a program: those of Go's own source tree, of modules, and pcc's replacements.

Nothing is downloaded, and no other Go tool runs. A `go.mod` since Go 1.17 names every module that the packages of
its module need, so its list is the whole choice of versions.
"""
from __future__ import annotations

import os
import re

from pcc.frontends.go.build_constraints import _header, filename_matches, platform

from . import objects
from . import syntax as s
from .parser import parse_file
from .tokens import File, GoError
from .universe import unsafe_package

LIBRARY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library")

# No assembler takes part, so packages with a choice get their versions in Go.
_TAGS = ("gc", "purego", "noasm", "math_big_pure_go", "netgo", "osusergo", "goexperiment.aliastypeparams",
         "goexperiment.swissmap", "goexperiment.jsonv2")
_LAST = 27

# The `init` functions of these files of the runtime start or check what pcc's own runtime does not have.
_WITHOUT_INIT = frozenset(("preempt.go", "arena.go", "mgcstack.go", "mgcwork.go"))

# These packages have files with functions in assembler for the machine. Those for another one are all in Go.
_MACHINES = {"internal/bytealg": "any", "internal/chacha8rand": "any", "internal/runtime/maps": "riscv64",
             "hash/crc32": "any", "math": "any"}

_DIRECTIVE = re.compile(r"^[ \t]*//go:(linkname(?:std)?|cgo_import_dynamic|embed)[ \t]+([^\n]*)$", re.MULTILINE)
_REQUIRE = re.compile(r"^\s*(?:require\s+)?([^\s()]+)\s+(v[^\s]+)", re.MULTILINE)
_REPLACE = re.compile(r"^\s*(?:replace\s+)?([^\s()]+)(?:\s+(v\S+))?\s+=>\s+(\S+)(?:\s+(v\S+))?", re.MULTILINE)


def _escape(path):
    return re.sub("[A-Z]", lambda found: "!" + found[0].lower(), path)


def selected(name, text, tags, system, arch):
    """Whether a file belongs to the program (https://pkg.go.dev/cmd/go#hdr-Build_constraints)."""
    if name.endswith("_test.go") or name[0] in "_." or not filename_matches(name, system, arch):
        return False
    if "build" not in text:
        return True
    legacy, separated = [], 0
    for line in _header(text):
        if line.startswith("go:build "):
            return _holds(line[9:], tags)
        words = line.split()
        if not line:
            separated = len(legacy)
        elif words and words[0] == "+build":
            legacy.append(" || ".join("(" + one.replace(",", " && ") + ")" for one in words[1:]))
    return all(_holds(line, tags) for line in legacy[:separated])


def _holds(condition, tags):
    words = re.findall(r"[\w.]+|&&|\|\||[!()]", condition)
    text = " ".join({"&&": "and", "||": "or", "!": "not", "(": "(", ")": ")"}.get(w) or str(w in tags) for w in words)
    return bool(eval(text, {"__builtins__": {}}))  # Only the words above are in it.


class Module:
    def __init__(self, path, directory, version=(1, 27)):
        self.path, self.directory, self.version = path, directory, version


def _go_version(text):
    found = re.search(r"^go\s+(\d+)\.(\d+)", text, re.MULTILINE)
    return (int(found[1]), int(found[2])) if found else (1, 16)


class Program:
    """The packages that `main` needs. `root` is the directory `src` of Go's sources, `directory` is in the main module,
    and each of `stores` is a module cache."""

    def __init__(self, triple, root, directory, stores=(), tags=(), go_mod=None):
        self.triple, self.root = triple, root
        self.system, self.arch = platform(triple)
        self.tags = frozenset(_TAGS + tuple(tags) + (self.system, self.arch, "unix") + tuple(
            "go1.%d" % n for n in range(1, _LAST + 1)))
        self.packages, self.order, self.reading = {}, [], []
        self.stores = stores
        self.definitions = {}  # Symbols that another package gives a body.
        self.dynamic = {}  # Names of functions in the system's libraries.
        self.modules, self.main = [], None
        if directory is not None:
            self._read_modules(directory, go_mod)
        self.packages["unsafe"] = unsafe_package(self)
        objects.use_program(self)

    # Modules

    def _read_modules(self, directory, go_mod):
        place = os.path.abspath(directory)
        while not os.path.exists(os.path.join(place, "go.mod")):
            above = os.path.dirname(place)
            if above == place:
                raise GoError("no go.mod in " + directory + " or above it")
            place = above
        with open(go_mod or os.path.join(place, "go.mod"), encoding="utf-8") as stream:
            text = re.sub(r"//[^\n]*", "", stream.read())
        name = re.search(r"^module\s+(\S+)", text, re.MULTILINE)[1].strip('"')
        self.main = Module(name, place, _go_version(text))
        self.modules.append(self.main)
        outside = text
        replaced = {}
        for old, _, new, version in _REPLACE.findall(text):
            replaced[old] = new, version
            outside = re.sub(r"^[^\n]*=>[^\n]*$", "", outside, flags=re.MULTILINE)
        outside = re.sub(r"^(exclude|retract|tool|godebug)\s*\([^)]*\)", "", outside, flags=re.MULTILINE)
        for path, version in _REQUIRE.findall(outside):
            if path in ("module", "go", "toolchain", "exclude", "retract"):
                continue
            new, chosen = replaced.get(path, (path, version))
            if new.startswith("."):
                self.modules.append(Module(path, os.path.normpath(os.path.join(place, new))))
                continue
            self.modules.append(Module(path, self._stored(new, chosen or version)))
        self.modules.sort(key=lambda m: -len(m.path))

    def _stored(self, path, version):
        for store in self.stores:
            found = os.path.join(store, _escape(path) + "@" + _escape(version))
            if os.path.isdir(found):
                return found
        return os.path.join(self.stores[0] if self.stores else "", _escape(path) + "@" + _escape(version))

    def _place(self, path, importer):
        """(directory, version of the language) of a package."""
        if "." not in path.partition("/")[0]:
            found = os.path.join(self.root, path)
            if os.path.isdir(found) or os.path.isdir(os.path.join(LIBRARY, path)):
                return found, (1, _LAST)
        elif importer is None or importer.standard:
            return os.path.join(self.root, "vendor", path), (1, _LAST)
        for module in self.modules:
            if path == module.path or path.startswith(module.path + "/"):
                found = os.path.join(module.directory, path[len(module.path) + 1:])
                if os.path.isdir(found):
                    if module is not self.main and module.version == (1, 27):
                        try:
                            with open(os.path.join(module.directory, "go.mod"), encoding="utf-8") as stream:
                                module.version = _go_version(stream.read())
                        except OSError:
                            module.version = (1, 16)
                    return found, module.version
        return None, None

    # Packages

    def import_from(self, importer, path, file=None, pos=None):
        name = path
        if importer is not None and importer.standard and "." in path.partition("/")[0]:
            name = "vendor/" + path
        found = self.packages.get(name)
        if found is None:
            directory, version = self._place(path, importer)
            if directory is None or not (os.path.isdir(directory) or os.path.isdir(os.path.join(LIBRARY, path))):
                raise GoError("no package " + path + (" in " + directory if directory else ""), file, pos)
            found = self._read(name, directory, version, standard=directory.startswith(self.root)
                               or os.path.isdir(os.path.join(LIBRARY, path)))
        elif name in self.reading:
            raise GoError("import cycle not allowed: " + " -> ".join(self.reading + [name]), file, pos)
        return found

    def main_package(self, directory):
        directory = os.path.abspath(directory)
        found = self._read(self.main.path + directory[len(self.main.directory):].replace(os.sep, "/"), directory,
                           self.main.version, standard=False)
        if found.name != "main":
            raise GoError("package " + found.path + " is not a main package")
        found.symbol = "main"
        return found

    def _files(self, directory, path):
        """(path, text) of the files of a package. A file of pcc's own library hides one with its name, and a directory
        with a file `REPLACES` the whole package."""
        found = {}
        own = os.path.join(LIBRARY, path)
        mine = sorted(os.listdir(own)) if os.path.isdir(own) else []
        if "REPLACES" not in mine and os.path.isdir(directory):
            for name in sorted(os.listdir(directory)):
                if name.endswith(".go"):
                    found[name] = os.path.join(directory, name)
        for name in mine:
            if name.endswith(".go"):
                found[name] = os.path.join(own, name)
        arch, tags = self.arch, self.tags
        if path in _MACHINES:
            arch, tags = _MACHINES[path], tags - {arch} | {_MACHINES[path]}
        for name, place in found.items():
            with open(place, encoding="utf-8", errors="surrogateescape") as stream:
                text = stream.read()
            if selected(name, text, tags, self.system, arch):
                yield place, text

    def _read(self, path, directory, version, standard):
        package = objects.Package(path, self, version)
        package.standard, package.directory = standard, directory
        self.packages[path] = package
        self.reading.append(path)
        parsed = []
        for place, text in self._files(directory, path):
            file = File(place, text)
            name, declarations = parse_file(file)
            file.package_name = name
            if name == "documentation" or name == "ignore":
                continue
            parsed.append((file, name, declarations))
        if not parsed:
            raise GoError("no Go files in " + directory)
        self._prefer_own(parsed)
        package.read(parsed)
        for file, _, _ in parsed:
            self._directives(package, file)
        self.reading.pop()
        self.order.append(package)
        return package

    @staticmethod
    def _prefer_own(parsed):
        """A function of pcc's library takes the place of one that the original package declares."""
        own = [declarations for file, _, declarations in parsed if file.path.startswith(LIBRARY)]
        if not own or len(own) == len(parsed):
            return

        def key(node):
            if isinstance(node, s.FuncDecl) and node.name != "init":
                type = None
                if node.receiver is not None:
                    type = node.receiver[1]
                    while not isinstance(type, s.Ident):
                        type = type.x
                    type = type.name
                return type, node.name
            if isinstance(node, (s.VarDecl, s.ConstDecl)) and len(node.names) == 1:
                return None, node.names[0].name
            return (None, node.name) if isinstance(node, s.TypeDecl) else None

        mine = {key(node) for declarations in own for node in declarations} - {None}
        for file, _, declarations in parsed:
            if file.path.startswith(LIBRARY):
                continue
            without = os.path.basename(file.path) in _WITHOUT_INIT
            declarations[:] = [node for node in declarations if key(node) not in mine and not (
                without and isinstance(node, s.FuncDecl) and node.name == "init")]

    def _directives(self, package, file):
        file.embeds = []
        if "//go:" not in file.text:
            return
        for found in _DIRECTIVE.finditer(file.text):
            kind, words = found[1], found[2].split()
            if kind == "embed":
                file.embeds.append([found.start(), found[2], False])
            elif kind == "cgo_import_dynamic":
                if len(words) >= 2:
                    self.dynamic[words[0]] = words[1].partition("#")[0]
                elif words and words[0] != "_":
                    self.dynamic[words[0]] = words[0]
            elif len(words) >= 2:
                own = package.names.get(words[0])
                if own is None:
                    continue
                remote = words[1]
                own.linkname = remote
                if isinstance(own, objects.FunctionName) and own.node.body is not None:
                    before = self.definitions.get(remote)
                    if before is None or file.path.startswith(LIBRARY):
                        self.definitions[remote] = own
                elif isinstance(own, objects.Variable) and own.node.values:
                    self.definitions[remote] = own

    def definition(self, symbol):
        """The object whose body or memory a symbol has, or None."""
        found = self.definitions.get(symbol)
        if found is None:
            path, dot, name = symbol.rpartition(".")
            package = self.packages.get(path)
            if package is None and dot and "." not in path.partition("/")[0]:
                return None
            found = package and package.names.get(name)
            if found is not None and isinstance(found, objects.FunctionName) and found.node.body is None:
                return None
        return found
