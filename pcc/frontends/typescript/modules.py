"""The files of a program: which ones it imports, in which order they run and what they export."""
import os.path

from ..source_tree import SourceError
from . import commonjs
from .builtins import HOST
from .module_paths import is_commonjs, of_node, project_imports
from .namespaces import exported_names
from .statements import parse_source
from .tree import Binding


AMBIGUOUS = "ambiguous"  # Two files of `export * from` have different exports with one name.


class Start:
    """The place in the order where a CommonJS file runs because a module imports it."""

    def __init__(self, file):
        self.file = file


class Required:
    """An import from a CommonJS file: a property of its `module.exports`, which `binding` holds.

    The name `*` stands for the namespace and `=` for the value itself. `source` is the CommonJS file
    and `owner` the file with the import.
    """

    def __init__(self, binding, name, owner, source):
        self.binding, self.name, self.owner, self.source = binding, name, owner, source
        self.interop = owner.interop


class File:
    """One source file. It runs after the files that it imports, unless one of those imports it too."""

    def __init__(self, filename, node):
        self.filename, self.node = filename, node
        self.require = None  # Of a CommonJS file: the syntax node of its parameter `require`.
        self.interop = "default"  # What an import from a CommonJS file gives, see `Project.interop`.
        self.globals, self.mentioned = global_names(node)
        self.captures = {}  # The name of a CommonJS file in an import -> the Binding of its exports
        self.links = {}  # What an import names -> the File, if there is one. `import()` has keys (DYNAMIC, name).
        self.exports = {}  # name -> a name at the top of this file, or (File, name) with "*" for a namespace
        self.stars = []  # The files of `export * from`.
        self.names = {}  # name -> Binding, at the top of the file
        self.active = True  # Its imports are being read.
        self.shared = False  # Its functions can run before its own statements do.
        self.library = False  # It belongs to a module of Node.
        self.spaces = {}  # The functions of `namespaces.py` that the program needs of it -> their Bindings
        self.stars_used = []  # (File, name of such a function) of CommonJS files that it imports as a namespace.

    def exported(self, name, visited=()):
        """The Binding of an export, a File for a namespace, AMBIGUOUS or None."""
        found = self.exports.get(name)
        if isinstance(found, Required):
            return found
        if isinstance(found, tuple):
            file, name = found
            return file if name == "*" else file.exported(name)
        if found is not None:
            return self.follow(self.names.get(found))
        if name != "default":
            for file in self.stars:
                other = file.exported(name, (*visited, self)) if file not in visited else None
                if other is not None and found is not None and other is not found:
                    return AMBIGUOUS
                found = found or other
        return found

    def exported_names(self, visited=()):
        """The names of all exports that have a value."""
        names = {name for name in self.exports if self.exported(name) is not None}
        for file in self.stars:
            if file not in visited:
                names.update(file.exported_names((*visited, self)) - {"default"})
        return {name for name in names if self.exported(name) not in (None, AMBIGUOUS)}

    def space(self, name):
        """The Binding of a function of `namespaces.py` in this file."""
        if name not in self.spaces:
            self.spaces[name] = Binding(name, "function", self.node.position, None, ready=True, outermost=True)
        return self.spaces[name]

    def follow(self, binding):
        """What an imported name stands for: a Binding, a File, a Required, or None for a type or an unknown file."""
        if binding is None or binding.kind != "import":
            return binding
        specifier, name = binding.origin
        file = self.links.get(specifier)
        if file is not None and file.require is not None:
            return Required(self.captures[specifier], name, self, file)
        if file is None or name in ("*", "="):
            return file
        return file.exported(name)


def read_import(specifier, filename):
    """Return (text, filename) of a local runtime import, or None."""
    return project_imports(filename)(specifier, filename)


def global_names(node):
    """The names that a file gives the global object with `globalThis.name = value`, and those of Node that it mentions."""
    found, mentioned, pending = set(), set(), [node]
    while pending:
        node = pending.pop()
        pending.extend(node.children)
        if node.kind == "identifier" and node.value in HOST:
            mentioned.add(node.value)
        if node.kind == "assignment" and node.value == "=" and node.children[0].kind == "member":
            first, name = node.children[0].children[:2]
            if is_global_object(first) and name.kind == "identifier":
                found.add(name.value)
    return found, mentioned


def is_global_object(node):
    """Whether an expression is the name `globalThis`, also in `(globalThis as any)`."""
    while node.kind in ("parenthesized", "as", "satisfies", "non_null"):
        node = node.children[0]
    return node.kind == "identifier" and node.value == "globalThis"


def imports(node):
    """The texts after `from` in the statements of a file that exist without types."""
    for child in node.children:
        if child.kind in ("import", "export") and child.value != "type":
            yield from (part.value for part in child.children if part.kind == "string")
        elif child.kind == "import_equals" and child.value != "type" and child.children[-1].kind == "external_module":
            yield child.children[-1].children[0].value


DYNAMIC = "import()"


def dynamic_imports(node):
    """The texts for which a file calls `import()`."""
    return list(dict.fromkeys(name for child in commonjs.nodes(node) if (name := dynamic_name(child)) is not None))


def dynamic_name(node):
    """The text in `import("text")`, or None for any other node."""
    first = node.children[0].children[0] if node.kind == "import_call" else None
    return first.value if first is not None and first.kind == "string" else None


def load_files(text, filename, load):
    """The Files of a program in the order in which they run. `load` is a function like `read_import`.

    If the project has a source for the module `node:globals`, that runs before all others. A source for
    `node:globals/name`, in lower case, follows it if the program mentions a name of Node that `node:globals`
    does not define.
    The CommonJS files come first. They run where a Start stands or where another file requires them.
    """
    files, order, early, wrapped, later = {}, [], [], [], []
    if load is read_import:
        filename = os.path.realpath(filename)
        load = project_imports(filename)

    def visit(text, filename, library=False):
        file = files[os.path.normpath(filename)] = read_file(text, filename)
        file.library = library
        file.interop = getattr(load, "interop", lambda _: "default")(filename)
        common = file.require is not None
        names = commonjs.required(file.node) if common else imports(file.node)
        for specifier in names if load is not None else ():
            found = load(specifier, filename)
            if found is None:
                continue
            other = files.get(os.path.normpath(found[1]))
            if other is None:
                other = visit(*found, library or of_node(specifier))
            elif other.active and other.require is None:
                early.append(other)
            file.links[specifier] = other
            if other.require is not None and not common:
                order.append(Start(other))
        file.active = False
        for specifier in dynamic_imports(file.node) if load is not None else ():
            found = getattr(load, "dynamic", load)(specifier, filename)
            if found is not None:
                later.append((file, specifier, found))
        (wrapped if common else order).append(file)
        return file

    prelude = load("node:globals", filename) if hasattr(load, "interop") else None
    if prelude is not None:
        visit(*prelude, True)
    entry = files.get(os.path.normpath(filename)) or visit(text, filename)
    if entry.require is not None:
        order.append(Start(entry))
    first, tried = len(order), set()
    while True:
        known = list(files.values())
        wanted = set().union(*(file.mentioned for file in known)).difference(tried, *(file.globals for file in known))
        for name in sorted(wanted) if prelude is not None else ():
            tried.add(name)
            found = load("node:globals/" + name.lower(), filename)
            if found is not None and os.path.normpath(found[1]) not in files:
                visit(*found, True)
        if not later and len(files) == len(known):
            break
        if not later:
            continue
        file, specifier, found = later.pop(0)
        other = files.get(os.path.normpath(found[1])) or visit(*found, of_node(specifier))
        if other.require is None and not other.library and any(other is late for late in order[first:]):
            raise SourceError(file.node.position, f"import() of '{specifier}', a module that no file imports at its start, "
                              "cannot be compiled yet", code="typescript.unsupported.import")
        file.links[DYNAMIC, specifier] = other
    if len(order) > first:
        # What only `import()` or a global name needs of Node's modules runs before the program.
        ready = [file for file in order if not isinstance(file, Start) and file.library]
        order = ready + [file for file in order if isinstance(file, Start) or not file.library]
    # A cycle lets a file call functions of one that has not run, and through them those of all its imports.
    while early:
        file = early.pop()
        if not file.shared:
            file.shared = True
            early.extend(file.links.values())
    return wrapped + order


def read_file(text, filename):
    """The File of a text. One without imports and exports is CommonJS if its name says so."""
    if filename.endswith(".json"):
        node = commonjs.json_module(text, filename)
    else:
        common = is_commonjs(filename)
        node = parse_source(text, filename, returns=common)
        if node.value == "module" or not common:
            return File(filename, node)
    node, parameter = commonjs.wrap(node, filename)
    file = File(filename, node)
    file.require = parameter
    return file


def declared_names(node, pattern_names):
    """The names that a statement with `export` declares, each with the name that others see."""
    modifiers = [child.value for child in node.children if child.kind == "modifier"]
    if "export" not in modifiers or "declare" in modifiers:
        return []
    if node.kind == "variables":
        names = [name.value for child in node.children if child.kind == "variable"
                 for name in pattern_names(child.children[0])]
        return [(name, name) for name in names]
    if node.kind not in ("function_declaration", "class_declaration", "enum"):
        return []
    name = next((child.value for child in node.children if child.kind == "identifier"), DEFAULT)
    return [("default" if "default" in modifiers else name, name)]


DEFAULT = "*default*"  # The name of a default export that has none.


def note_exports(file, pattern_names, capture):
    """Fill the table of exports from the syntax of the file. `capture` gives the Binding of a CommonJS file."""
    copied = []
    for node in file.node.children:
        file.exports.update(declared_names(node, pattern_names))
        if node.kind == "export_default":
            file.exports["default"] = DEFAULT
        if node.kind != "export" or node.value == "type":
            continue
        specifier = next((child.value for child in node.children if child.kind == "string"), None)
        source = file.links.get(specifier)
        common = source is not None and source.require is not None
        first = node.children[0]
        if first.kind == "named_exports":
            for child in first.children:
                if child.value != "type":
                    name, seen = child.children[0].value, child.children[-1].value
                    if specifier is None:
                        file.exports[seen] = name
                    elif common:
                        file.exports[seen] = Required(capture(specifier), name, file, source)
                    elif source is not None:
                        file.exports[seen] = (source, name)
        elif common:
            if first.children:
                file.exports[first.children[0].value] = Required(capture(specifier), "*", file, source)
            else:
                copied.append((capture(specifier), source))
        elif source is not None and first.children:
            file.exports[first.children[0].value] = (source, "*")
        elif source is not None:
            file.stars.append(source)
    for binding, source in copied:
        for name in exported_names(source):
            file.exports.setdefault(name, Required(binding, name, file, source))


def missing_export(position, specifier, name):
    return SourceError(position, f"'{specifier}' does not provide an export named '{name}'")
