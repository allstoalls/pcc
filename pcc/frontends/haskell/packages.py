"""The library of a package, from its `.cabal` file: its modules, how to read them, and its C code.

`read_package` answers the conditions of the file for one target. What it
returns gives `programs.elaborate` the sources, and the caller compiles the C
files. Test suites, programs and dependencies are not looked at.
"""
import re
from pathlib import Path

from ..source_tree import SourceError, SourceText

COMPILER = (9, 14)  # What `impl(ghc >= …)` compares with.
# Headers of GHC itself, for machines with words of 64 bits and the low byte first.
C_HEADERS = Path(__file__).with_name("include")
MACHINE_HEADERS = {
    "MachDeps.h": (C_HEADERS / "MachDeps.h").read_text(encoding="utf-8"), "ghcautoconf.h": "", "HsFFI.h": "",
}
_SYSTEMS = {"darwin": ("osx", "darwin"), "windows": ("windows", "mingw32")}
_MACHINES = {"arm64": ("aarch64", "arm64"), "aarch64": ("aarch64", "arm64"), "x86_64": ("x86_64", "amd64")}
_LINE = re.compile(r"([A-Za-z][\w-]*)\s*:(.*)")
_TOKEN = re.compile(r"\s*(\|\||&&|[!()]|[<>]=?|==|\^>=|[\w.*-]+)")
_SECTIONS = ("library", "common", "flag", "test-suite", "benchmark", "executable", "source-repository",
             "foreign-library", "custom-setup")
_LISTS = ("exposed-modules", "other-modules", "default-extensions", "extensions", "hs-source-dirs", "include-dirs",
          "c-sources", "cxx-sources", "cpp-options", "cc-options", "autogen-modules")


class Options:
    """How the build reads a module: its language, extensions, macros and included files."""

    def __init__(self, language=None, extensions=(), definitions=None, headers=None):
        self.language, self.extensions = language, tuple(extensions)
        self.definitions, self.headers = definitions or {}, headers


class Headers:
    """The included files of a package, looked for in its folders."""

    def __init__(self, folders):
        self.folders = folders

    def get(self, name, default=None):
        for folder in self.folders:
            if (folder / name).is_file():
                return (folder / name).read_text(encoding="utf-8")
        return MACHINE_HEADERS.get(name, default)


class Package:
    """The library of a package: its Haskell modules, and its C files with what they need."""

    def __init__(self, folder, name, fields):
        self.folder, self.name = folder, name
        roots = [folder / item for item in fields["hs-source-dirs"] or ["."]]
        self.include_folders = [folder / item for item in fields["include-dirs"]]
        self.c_sources = [folder / item for item in fields["c-sources"]]
        self.cxx_sources = [folder / item for item in fields["cxx-sources"]]
        self.c_options = [item for item in fields["cc-options"] if item.startswith(("-D", "-U"))]
        definitions = {}
        for option in fields["cpp-options"]:
            if option.startswith("-D"):
                word, _, body = option[2:].partition("=")
                definitions[word] = body or "1"
        self.reading = ((fields["default-language"] or [None])[-1],
                        fields["default-extensions"] + fields["extensions"], definitions)
        self.roots = roots
        self.modules = {}  # Name: its file.
        for module in fields["exposed-modules"] + fields["other-modules"]:
            path = next((found for root in roots for end in (".hs", ".lhs")
                         if (found := root / (module.replace(".", "/") + end)).is_file()), None)
            if path is not None:  # A generated module has no file.
                self.modules[module] = path

    def sources(self):
        """What `programs.elaborate` takes: the text, the filename and the options of every module."""
        return {name: (path.read_text(encoding="utf-8"), path.name, Options(*self.reading, Headers(
            [path.parent, *self.include_folders, *self.roots]))) for name, path in self.modules.items()}

    def c_code(self):
        """The C files, and the options of `compile_translation_units` for them.

        A file for the vector instructions of one machine, in a folder with its name,
        gives way to the one for every machine: PCC's C compiler has no vector types.
        """
        files = []
        for path in self.c_sources:
            common = path.parent.parent / path.name
            files.append(common if path.parent.name in _MACHINES and common.is_file() else path)
        return files, {"include_dirs": [str(item) for item in (*self.include_folders, C_HEADERS)],
                       "cpp_args": list(self.c_options)}


class _Line:
    def __init__(self, indent, text, offset):
        self.indent, self.text, self.offset = indent, text, offset


class _Reader:
    def __init__(self, text, filename, system, machine, flags):
        self.source = SourceText(text, filename)
        self.lines, offset = [], 0
        for raw in text.split("\n"):
            content = raw.strip()
            if content and not content.startswith("--"):
                self.lines.append(_Line(len(raw) - len(raw.lstrip()), content, offset + len(raw) - len(raw.lstrip())))
            offset += len(raw) + 1
        self.system, self.machine, self.flags = system, machine, dict(flags)
        self.given = frozenset(flags)
        self.commons = {}
        self.top = {}

    def refuse(self, line, message):
        return SourceError(self.source.position(line.offset), message)

    def read(self):
        """The fields of the library. Flags and common parts may follow their use, so sections are found first."""
        sections, index = [], 0
        while index < len(self.lines):
            line, end = self.lines[index], self.after(index)
            words = line.text.split()
            if words[0].lower() in _SECTIONS and not _LINE.fullmatch(line.text):
                sections.append((words[0].lower(), words[1:], index + 1, end))
            elif (match := _LINE.fullmatch(line.text)) is not None:
                self.top[match[1].lower()] = match[2].strip()
            index = end
        for kind, names, start, end in sections:
            if kind == "flag" and names[0].lower() not in self.given:
                default = next((line.text.partition(":")[2] for line in self.lines[start:end]
                                if line.text.lower().startswith("default:")), "True")
                self.flags[names[0].lower()] = default.strip().lower() == "true"
            elif kind == "common":
                self.commons[names[0]] = start, end
        found = [(start, end) for kind, names, start, end in sections if kind == "library" and not names]
        if not found:
            raise SourceError(self.source.position(0), "the package has no library")
        fields = {name: [] for name in (*_LISTS, "default-language")}
        self.block(*found[0], fields)
        return fields

    def after(self, index):
        """The first line past `index` that is not inside of it."""
        indent, index = self.lines[index].indent, index + 1
        while index < len(self.lines) and self.lines[index].indent > indent:
            index += 1
        return index

    def block(self, start, end, fields):
        index, taken = start, True  # `taken`: whether a branch of the last condition was.
        while index < end:
            line, following = self.lines[index], self.after(index)
            word = re.match(r"[\w-]*", line.text)[0].lower()
            match = _LINE.fullmatch(line.text)
            if match is not None:
                rest = " ".join([match[2], *(item.text for item in self.lines[index + 1:following])])
                name = match[1].lower()
                if name == "import":
                    for common in rest.replace(",", " ").split():
                        if common not in self.commons:
                            raise self.refuse(line, f"the common part {common} is missing")
                        self.block(*self.commons[common], fields)
                elif name in fields:
                    fields[name].extend(item.strip('"') for item in re.findall(r'"[^"]*"|[^\s,]+', rest))
            elif word in ("if", "elif"):
                holds = (word == "if" or not taken) and self.holds(line, line.text[len(word):])
                taken = holds if word == "if" else taken or holds
                if holds:
                    self.block(index + 1, following, fields)
            elif word == "else":
                if not taken:
                    self.block(index + 1, following, fields)
            else:
                raise self.refuse(line, "expected a field or a condition")
            index = following

    def holds(self, line, text):
        tokens, offset = [], 0
        while offset < len(text.rstrip()):
            match = _TOKEN.match(text, offset)
            if match is None:
                raise self.refuse(line, "this condition is not understood")
            tokens.append(match[1])
            offset = match.end()
        tokens.append("")

        def either(part):
            value = part()
            while tokens[0] == "||":
                tokens.pop(0)
                other = part()
                value = value or other
            return value

        def both(part):
            value = part()
            while tokens[0] == "&&":
                tokens.pop(0)
                other = part()
                value = value and other
            return value

        def one():
            token = tokens.pop(0)
            if token == "!":
                return not one()
            if token == "(":
                value = either(lambda: both(one))
            elif token.lower() in ("true", "false"):
                return token.lower() == "true"
            elif token in ("os", "arch", "flag", "impl") and tokens[0] == "(":
                tokens.pop(0)
                name = tokens.pop(0).lower()
                if token == "impl":
                    value = name == "ghc" and (tokens[0] == ")" or either(lambda: both(version)))
                elif token == "flag":
                    value = self.flags.get(name, False)
                else:
                    value = name in (self.system if token == "os" else self.machine)
            else:
                raise self.refuse(line, "this condition is not understood")
            if tokens.pop(0) != ")":
                raise self.refuse(line, "this condition is not understood")
            return value

        def version():
            operator, written = tokens.pop(0), tokens.pop(0)
            parts = tuple(int(part) for part in written.split(".") if part.isdigit())
            own = COMPILER[:len(parts)] + (0,) * (len(parts) - len(COMPILER))
            if operator == "==" and written.endswith("*"):
                return own == parts
            return {"==": own == parts, ">=": own >= parts, ">": own > parts, "<=": own <= parts, "<": own < parts,
                    "^>=": own[:2] == parts[:2] and own >= parts}.get(operator, False)

        value = either(lambda: both(one))
        if tokens != [""]:
            raise self.refuse(line, "this condition is not understood")
        return value


def read_package(path, system="linux", machine="aarch64", flags=None):
    """The library that a `.cabal` file describes, for one system and machine. `flags` overrides the defaults."""
    path = Path(path)
    reader = _Reader(path.read_text(encoding="utf-8"), path.name, _SYSTEMS.get(system, (system,)),
                     _MACHINES.get(machine, (machine,)), {name.lower(): value for name, value in (flags or {}).items()})
    fields = reader.read()
    return Package(path.parent, reader.top.get("name", path.stem), fields)


__all__ = ("Options", "Package", "read_package")
