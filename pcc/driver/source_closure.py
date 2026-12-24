"""Which compiler sources can reach a build step, read from the sources.

A cache key that hashes the whole compiler tree is safe and useless: every
edit anywhere makes everything stale. This module follows the imports
instead. ``import_closure`` starts at the modules a step calls and returns
every module they can load, including imports inside functions, imports
spelled in code strings that a child interpreter runs, and literal
``import_module("...")`` calls.

The scan reads text, not an AST. pcc1 computes the same identities as pcc0
from the same sources, and pcc1 has no ``ast`` module for Python source. The
scan may report an import that no code performs (one shown in a docstring
example). It must never miss one: tests compare it with CPython's ``ast``
over the whole tree. Two cases have no answer in the text:

* a dynamic import whose name is computed can load anything, so the closure
  becomes every module of the tree;
* a missing root means that the tree is not a compiler source tree, and
  raises ``FileNotFoundError``.

A package's module-level ``__getattr__`` runs only for a name the package
does not define. Its imports count when a module of the closure asks for such
a name, and then only the branches that name can reach.
"""

from __future__ import annotations

import hashlib
import os

_WORD = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
_DOTTED = _WORD + "."
_QUOTES = "\"'"
_ASCII_ONLY = bytes(range(128)) + b"?" * 128
_STDLIB = "pcc.stdlib"
_RUNTIME = "pcc/runtime"
_RUNTIME_MODULES = "pcc.runtime.py"
_LAZY_EXPORTS = "\ndef __getattr__("
_DYNAMIC_IMPORT_CALLS = ("import_module(", "__import__(", "run_module(")
_MODULE_ARGUMENTS = ("\"-m\", ", "'-m', ")


def _file_state(path: str) -> tuple:
    state = os.stat(path)
    return state.st_ino, state.st_size, state.st_mtime_ns, state.st_ctime_ns


class SourceTree:
    """Module files of one checkout, by exact name.

    Directory listings decide what exists. A probe with ``isfile`` would
    accept the wrong case on macOS and Windows, and the same sources would
    then have a different closure on Linux.

    ``runtime_dir`` replaces ``pcc/runtime`` of the checkout: a runtime can
    be built from a tree of its own.

    A tree reads each file once and remembers its state, so that
    ``changed_files`` can say after a build whether the sources it was keyed
    on are still the ones on disk.
    """

    def __init__(self, root, runtime_dir: str = ""):
        self.root = str(root)
        self.runtime_dir = runtime_dir
        self._listings: dict = {}
        self._states: dict = {}
        self._directory_states: dict = {}
        self._digests: dict = {}
        self._imports: dict = {}

    def file_path(self, relative: str) -> str:
        """Where ``relative`` (with ``/`` separators) is on disk."""
        base = self.root
        if self.runtime_dir and (relative == _RUNTIME or relative.startswith(_RUNTIME + "/")):
            base = self.runtime_dir
            relative = relative[len(_RUNTIME) + 1:]
        if os.sep != "/":
            relative = relative.replace("/", os.sep)
        return os.path.join(base, relative) if relative else base

    def _listing(self, directory: str) -> set:
        found = self._listings.get(directory)
        if found is None:
            found = set()
            path = self.file_path(directory)
            self._directory_states[directory] = ()
            if os.path.isdir(path):
                self._directory_states[directory] = _file_state(path)
                found.update(os.listdir(path))
            self._listings[directory] = found
        return found

    def has_file(self, relative: str) -> bool:
        directory, _separator, name = relative.rpartition("/")
        return name in self._listing(directory)

    def module_path(self, module: str) -> str:
        """Checkout-relative file of ``module``, or "" when there is none."""
        parts = module.split(".")
        if parts[0] != "pcc" or "" in parts:
            return ""
        directory = ""
        for part in parts[:-1]:
            if directory and part not in self._listing(directory):
                return ""
            directory = part if not directory else directory + "/" + part
        name = parts[-1]
        if not directory:
            return "pcc/__init__.py" if "__init__.py" in self._listing("pcc") else ""
        names = self._listing(directory)
        if name in names and "__init__.py" in self._listing(directory + "/" + name):
            return directory + "/" + name + "/__init__.py"
        if name + ".py" in names:
            return directory + "/" + name + ".py"
        return ""

    def submodules(self, package: str) -> list:
        """Direct submodules of ``package``."""
        out = []
        for name in sorted(self._listing(package.replace(".", "/"))):
            module = package + "." + (name[:-3] if name.endswith(".py") else name)
            if name != "__init__.py" and self.module_path(module):
                out.append(module)
        return out

    def every_module(self) -> list:
        """Every module file under ``pcc``."""
        found = []
        pending = ["pcc"]
        while pending:
            directory = pending.pop()
            for name in sorted(self._listing(directory)):
                path = directory + "/" + name
                if name.endswith(".py"):
                    found.append(path)
                elif "." not in name and name != "__pycache__" and self._listing(path):
                    pending.append(path)
        return sorted(found)

    def read(self, relative: str) -> bytes:
        path = self.file_path(relative)
        if relative not in self._states:
            self._states[relative] = _file_state(path)
        with open(path, "rb") as stream:
            data = stream.read()
        self._digests[relative] = hashlib.sha256(data).hexdigest()
        return data

    def sha256(self, relative: str) -> str:
        """Content hash of one file."""
        if relative not in self._digests:
            self.read(relative)
        return self._digests[relative]

    def framed_sha256(self, paths) -> str:
        """One hash over the names and contents of ``paths``."""
        digest = hashlib.sha256()
        for relative in paths:
            name = relative.encode("utf-8")
            digest.update(len(name).to_bytes(8, "big"))
            digest.update(name)
            digest.update(self.sha256(relative).encode("ascii"))
        return digest.hexdigest()

    def changed_files(self) -> list:
        """Files read through this tree that have been written since.

        The change time is part of the state, so an edit that was undone
        still counts: a build may have read the version in between.
        """
        changed = []
        for relative in sorted(self._states):
            try:
                same = _file_state(self.file_path(relative)) == self._states[relative]
            except OSError:
                same = False
            if not same:
                changed.append(relative)
        return changed

    def observed(self) -> list:
        """``(kind, path, state)`` of all that was read: "f" is a file, "d" a
        directory listing, whose state is empty when there was no directory."""
        rows = [("d", path, self._directory_states[path]) for path in sorted(self._directory_states)]
        rows.extend(("f", path, self._states[path]) for path in sorted(self._states))
        return rows

    def still_observes(self, kind: str, relative: str, state: tuple) -> bool:
        """Whether reading ``relative`` again would find what ``state`` had."""
        path = self.file_path(relative)
        if kind == "d" and not state:
            return not os.path.isdir(path)
        try:
            return _file_state(path) == state
        except OSError:
            return False

    def imports(self, module: str, relative: str):
        """What the source of ``module`` loads, scanned once."""
        found = self._imports.get(relative)
        if found is None:
            text = _scan_text(self.read(relative))
            found = _ModuleImports(module, relative, text)
            self._imports[relative] = found
        return found


def _scan_text(data: bytes) -> str:
    """Source text for the scan, with ``?`` for every byte beyond ASCII.

    The scan compares only ASCII characters, so the others have no meaning to
    it. A native ``str`` is UTF-8: one such character makes every index walk
    the text from its start, which cost pcc1 nine seconds per compile.
    """
    text = data.decode("utf-8")
    if not data.isascii():
        text = data.translate(_ASCII_ONLY).decode("ascii")
    return text.replace("\r\n", "\n")


def _word_at(text: str, index: int) -> bool:
    return 0 <= index < len(text) and text[index] in _WORD


def _word_before(text: str, index: int) -> bool:
    """Whether a word ends at ``index``. The letter of a ``\\n`` escape in a
    code string ends none: the text after it starts a line."""
    return _word_at(text, index) and not _is_escape(text, index)


def _is_escape(text: str, index: int) -> bool:
    return index > 0 and text[index] in "nrt" and text[index - 1] == "\\"


def _skip_blank(text: str, index: int, newlines: bool) -> int:
    """Past spaces, continued lines and, inside parentheses, comments."""
    size = len(text)
    while index < size:
        character = text[index]
        if character == " " or character == "\t":
            index += 1
        elif character == "\\" and text[index + 1:index + 2] == "\n":
            index += 2
        elif newlines and character == "\n":
            index += 1
        elif newlines and character == "#":
            end = text.find("\n", index)
            index = size if end < 0 else end
        else:
            break
    return index


def _skip_blank_back(text: str, index: int) -> int:
    """Index of the last character before the blanks that end at ``index``."""
    while index >= 0:
        character = text[index]
        if character == " " or character == "\t":
            index -= 1
        elif character == "\n" and index > 0 and text[index - 1] == "\\":
            index -= 2
        else:
            break
    return index


def _starts_statement(text: str, start: int) -> bool:
    """Whether an import at ``start`` is one, rather than prose.

    It is one at the start of a line, after ``:`` or ``;``, and at the start
    of a line of a code string: behind its opening quote or a ``\\n`` escape.
    """
    line = text.rfind("\n", 0, start) + 1
    before = text[line:start].strip()
    if not before:
        return True
    if before.startswith("#"):
        return False
    return before[-1] in ":;" + _QUOTES or _is_escape(before, len(before) - 1)


def _imported_names(text: str, index: int) -> list:
    """The comma-separated names after ``import`` at ``index``."""
    names: list = []
    parenthesized = False
    size = len(text)
    index = _skip_blank(text, index, False)
    if text[index:index + 1] == "(":
        parenthesized = True
        index += 1
    while index < size:
        index = _skip_blank(text, index, parenthesized)
        end = index
        while end < size and text[end] in _DOTTED:
            end += 1
        if end == index:
            if text[index:index + 1] == "*":
                names.append("*")
            break
        names.append(text[index:end])
        index = _skip_blank(text, end, parenthesized)
        if text[index:index + 2] == "as" and not _word_at(text, index + 2):
            index = _skip_blank(text, index + 2, parenthesized)
            while _word_at(text, index):
                index += 1
            index = _skip_blank(text, index, parenthesized)
        if text[index:index + 1] != ",":
            break
        index += 1
    return names


def scan_imports(text: str) -> list:
    """``(base, names, indented)`` of each import statement.

    ``base`` is "" for ``import x``. A statement that is not indented runs
    when the module is loaded.
    """
    found: list = []
    size = len(text)
    position = text.find("import")
    while position >= 0:
        end = position + len("import")
        following = text[end:end + 1]
        if _word_before(text, position - 1) or following == "" or following not in " \t\\(*":
            position = text.find("import", end)
            continue
        start = position
        base = ""
        last = _skip_blank_back(text, position - 1)
        first = last
        while first >= 0 and text[first] in _DOTTED and not _is_escape(text, first):
            first -= 1
        token = text[first + 1:last + 1]
        if token.startswith("from."):
            base = token[len("from"):]
            start = first + 1
        elif token:
            keyword = _skip_blank_back(text, first)
            if text[max(0, keyword - 3):keyword + 1] == "from" and not _word_before(text, keyword - 4):
                base = token
                start = keyword - 3
        keyword = _skip_blank_back(text, start - 1)
        if text[max(0, keyword - 3):keyword + 1] == "lazy" and not _word_before(text, keyword - 4):
            start = keyword - 3
        if _starts_statement(text, start):
            names = _imported_names(text, end)
            # "from ... import *" is the text of a message, never a statement here.
            if (base or names) and not (base == "..." and names == ["*"]):
                indented = start > 0 and text[start - 1] != "\n"
                found.append((base, names, indented))
        position = text.find("import", end) if end < size else -1
    return found


def scan_dynamic_imports(text: str) -> tuple:
    """Names loaded by literal dynamic imports, and whether one is computed.

    A call quoted in backticks is prose; no Python statement contains one.
    """
    names: list = []
    computed = False
    for call in _DYNAMIC_IMPORT_CALLS + _MODULE_ARGUMENTS:
        is_call = call not in _MODULE_ARGUMENTS
        position = text.find(call)
        while position >= 0:
            end = position + len(call)
            line = text.rfind("\n", 0, position) + 1
            before = text[line:position].strip()
            prose = before.startswith("#") or before.endswith("def") or before.endswith("`")
            if prose or (is_call and _word_at(text, position - 1)):
                position = text.find(call, end)
                continue
            index = _skip_blank(text, end, True)
            quote = text[index:index + 1]
            if quote and quote in _QUOTES:
                close = text.find(quote, index + 1)
                literal = text[index + 1:close] if close >= 0 else ""
                following = text[_skip_blank(text, close + 1, True):][:1] if close >= 0 else ""
                plain = bool(literal)
                for character in literal:
                    if character not in _DOTTED:
                        plain = False
                if plain and (not is_call or following in (",", ")")):
                    names.append(literal)
                elif is_call and literal and literal[0] in _DOTTED + "%{":
                    computed = True
            elif is_call and quote and quote in _WORD:
                computed = True
            position = text.find(call, end)
    return names, computed


def _split_lazy_exports(text: str) -> tuple:
    """A package source without its ``__getattr__``, and that function."""
    start = text.find(_LAZY_EXPORTS)
    if start < 0:
        return text, ""
    end = text.find("\n", start + 1)
    while end >= 0:
        following = text[end + 1:end + 2]
        if following and following not in " \t\n#)":
            break
        end = text.find("\n", end + 1)
    if end < 0:
        end = len(text)
    return text[:start] + text[end:], text[start:end]


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _lazy_export_source(function: str, name: str) -> str:
    """The part of a package ``__getattr__`` that a lookup of ``name`` can run.

    A branch ``if name == "a" or name == "b":`` that returns ends the lookup
    of its own names and is skipped for the others. Everything else counts.
    """
    lines = function.strip("\n").split("\n")
    if len(lines) < 2 or name == "*":
        return function
    level = -1
    out: list = []
    index = 1
    while index < len(lines):
        line = lines[index]
        if level < 0 and line.strip():
            level = _indent(line)
        if not line.strip() or _indent(line) != level or not line.lstrip().startswith("if name == "):
            out.append(line)
            index += 1
            continue
        end = index + 1
        while end < len(lines) and (not lines[end].strip() or _indent(lines[end]) > level):
            end += 1
        body = lines[index + 1:end]
        while body and not body[-1].strip():
            body.pop()
        condition = line.strip()
        only_equality = (condition.endswith(":") and " and " not in condition and " not " not in condition
                         and condition.count("name == ") == condition.count(" or ") + 1)
        named = "\"" + name + "\"" in condition or "'" + name + "'" in condition
        returns = bool(body) and body[-1].strip().startswith(("return", "raise"))
        if only_equality and not named:
            index = end
            continue
        out.extend(body)
        if only_equality and named and returns:
            break
        index = end
    return "\n".join(out)


class _ModuleImports:
    """What one module's source loads, before names are resolved."""

    def __init__(self, module: str, path: str, text: str):
        self.module = module
        self.is_package = path.endswith("/__init__.py")
        self.lazy = ""
        if self.is_package:
            text, self.lazy = _split_lazy_exports(text)
        self.text = text
        self.statements = scan_imports(text)
        # A standard-library provider imports on behalf of its caller; the
        # caller's own spelling is what this scan reads.
        self.dynamic: list = []
        self.computed = False
        if not module.startswith(_STDLIB):
            self.dynamic, self.computed = scan_dynamic_imports(text)


def _absolute(base: str, module: str, is_package: bool) -> str:
    if not base.startswith("."):
        return base
    level = len(base) - len(base.lstrip("."))
    parts = module.split(".")
    if not is_package:
        parts = parts[:-1]
    if level > 1:
        parts = parts[:len(parts) - (level - 1)]
    rest = base[level:]
    if rest:
        parts = parts + [rest]
    return ".".join(parts)


class _Closure:
    def __init__(self, tree: SourceTree, outside=(), host_library: bool = False, known=()):
        self.tree = tree
        self.outside = tuple(outside)
        self.host_library = host_library
        self.known = known
        self.owners: dict = {}
        self.modules: dict = {}
        self.pending: list = []
        self.requested: dict = {}
        self.computed: list = []

    def is_outside(self, module: str, relative: str) -> bool:
        if relative in self.known:
            return True
        for prefix in self.outside:
            if module == prefix or module.startswith(prefix + "."):
                return True
        return False

    def add(self, name: str) -> bool:
        """Load ``name`` and its packages; whether ``name`` itself is a module."""
        found = False
        dot = 0
        while dot >= 0:
            dot = name.find(".", dot)
            module = name if dot < 0 else name[:dot]
            known = module in self.modules
            relative = "" if known else self.tree.module_path(module)
            if relative and not self.is_outside(module, relative):
                self.modules[module] = relative
                self.pending.append(module)
            if dot < 0:
                found = known or bool(relative)
            else:
                dot += 1
        return found

    def request(self, package: str, name: str) -> None:
        """A closure module reads ``package.name``, which is not a submodule."""
        names = self.requested.setdefault(package, set())
        if name in names:
            return
        names.add(name)
        owner = self.owners.get(package)
        if owner is not None:
            self.follow_lazy_export(owner, name)

    def follow_lazy_export(self, owner: _ModuleImports, name: str) -> None:
        if owner.lazy:
            self.follow(owner, scan_imports(_lazy_export_source(owner.lazy, name)))

    def follow(self, owner: _ModuleImports, statements) -> None:
        for base, names, _indented in statements:
            if not base:
                for name in names:
                    self.follow_absolute(name)
                continue
            package = _absolute(base, owner.module, owner.is_package)
            self.follow_absolute(package)
            for name in names:
                if name == "*":
                    if package.startswith("pcc"):
                        for submodule in self.tree.submodules(package):
                            self.add(submodule)
                        self.request(package, name)
                elif not self.follow_absolute(package + "." + name) and package != owner.module:
                    self.request(package, name)

    def follow_absolute(self, name: str) -> bool:
        if name == "pcc" or name.startswith("pcc."):
            return self.add(name)
        if self.host_library and name and self.tree.module_path(_STDLIB + "." + name.split(".")[0]):
            return self.add(_STDLIB + "." + name)
        return False

    def visit(self, owner: _ModuleImports) -> None:
        self.owners[owner.module] = owner
        self.follow(owner, owner.statements)
        for name in owner.dynamic:
            self.follow_absolute(name)
        if owner.computed:
            self.computed.append(owner.module)
        self.follow_attribute_reads(owner)
        for name in sorted(self.requested.get(owner.module, ())):
            self.follow_lazy_export(owner, name)

    def finish(self) -> list:
        while self.pending:
            module = self.pending.pop()
            self.visit(self.tree.imports(module, self.modules[module]))
        if self.computed:
            return self.tree.every_module()
        return sorted(set(self.modules.values()))

    def follow_attribute_reads(self, owner: _ModuleImports) -> None:
        """``import pcc`` and ``pcc.build(...)`` ask the package for ``build``."""
        for base, names, _indented in owner.statements:
            if base or "pcc" not in names:
                continue
            position = owner.text.find("pcc.")
            while position >= 0:
                end = position + len("pcc.")
                if not _word_at(owner.text, position - 1) and owner.text[position - 1:position] != ".":
                    stop = end
                    while _word_at(owner.text, stop):
                        stop += 1
                    name = owner.text[end:stop]
                    if name and not self.tree.module_path("pcc." + name):
                        self.request("pcc", name)
                position = owner.text.find("pcc.", end)
            return


def _add_roots(closure: _Closure, roots) -> None:
    for root in roots:
        if not closure.tree.module_path(root):
            raise FileNotFoundError("compiler source tree has no module " + root)
        closure.add(root)


def import_closure(tree: SourceTree, roots, outside=(), host_library: bool = False) -> list:
    """Checkout-relative files of every module ``roots`` can load.

    ``outside`` names modules and packages whose edges are not followed; the
    caller states why they cannot matter and checks it. ``host_library`` also
    follows standard-library imports into ``pcc/stdlib``, which is what a
    native compiler runs.
    """
    closure = _Closure(tree, outside, host_library)
    _add_roots(closure, roots)
    return closure.finish()


def computed_imports(tree: SourceTree, roots, outside=()) -> list:
    """Closure modules whose dynamic imports name a computed module."""
    closure = _Closure(tree, outside)
    _add_roots(closure, roots)
    closure.finish()
    return sorted(closure.computed)


def loaded_modules(tree: SourceTree, module: str) -> tuple:
    """Modules ``module`` imports: when it is loaded, and inside functions."""
    owner = tree.imports(module, tree.module_path(module))
    loaded: list = []
    deferred: list = []
    for base, names, indented in owner.statements:
        package = _absolute(base, module, owner.is_package) if base else ""
        for name in names:
            full = package + "." + name if package else name
            target = full if tree.module_path(full) else package
            if target and tree.module_path(target):
                (deferred if indented else loaded).append(target)
    return loaded, deferred


def runtime_module_imports(tree: SourceTree, name: str, compiler_files) -> list:
    """Files that compiling runtime module ``name`` reads besides its source.

    ``compiler_files`` are left out: the compiler's identity already covers
    them. The runtime's own files never are, because the tree they come from
    can differ from the compiler's.
    """
    module = _RUNTIME_MODULES + "." + name
    known = {path for path in compiler_files if not path.startswith(_RUNTIME + "/")}
    closure = _Closure(tree, (), True, known)
    owner = tree.imports(module, _RUNTIME + "/py/" + name + ".py")
    closure.visit(owner)
    for base, names, _indented in owner.statements:
        for imported in ([base] if base else names):
            # A plain name can also be a neighbour of the module.
            if imported and not imported.startswith((".", "pcc")):
                closure.add(_RUNTIME_MODULES + "." + imported)
    return [path for path in closure.finish() if path != _RUNTIME + "/py/" + name + ".py"]
