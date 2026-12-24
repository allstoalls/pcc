"""The files of a program: which ones it imports, in which order they run and what they export."""
import os.path

from ..source_tree import SourceError
from .statements import parse_source


AMBIGUOUS = "ambiguous"  # Two files of `export * from` have different exports with one name.


class File:
    """One source file. It runs after the files that it imports, unless one of those imports it too."""

    def __init__(self, filename, node):
        self.filename, self.node = filename, node
        self.links = {}  # What an import names -> the File, if there is one.
        self.exports = {}  # name -> a name at the top of this file, or (File, name) with "*" for a namespace
        self.stars = []  # The files of `export * from`.
        self.names = {}  # name -> Binding, at the top of the file
        self.active = True  # Its imports are being read.
        self.shared = False  # Its functions can run before its own statements do.

    def exported(self, name, visited=()):
        """The Binding of an export, a File for a namespace, AMBIGUOUS or None."""
        found = self.exports.get(name)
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

    def follow(self, binding):
        """What an imported name stands for: a Binding, a File, or None for a type or an unknown file."""
        if binding is None or binding.kind != "import":
            return binding
        specifier, name = binding.origin
        file = self.links.get(specifier)
        if file is None or name == "*":
            return file
        return file.exported(name)


def read_import(specifier, filename):
    """(text, filename) of a relative import, or None. TypeScript also lets a `.js` name mean the `.ts` file."""
    if not specifier.startswith(("./", "../")):
        return None
    path = os.path.normpath(os.path.join(os.path.dirname(filename), specifier))
    names = (path, path[:-3] + ".ts") if path.endswith(".js") else (path,)
    for name in names:
        if name.endswith((".ts", ".mts")) and os.path.isfile(name):
            with open(name, encoding="utf-8") as file:
                return file.read(), name
    return None


def imports(node):
    """The texts after `from` in the statements of a file that exist without types."""
    for child in node.children:
        if child.kind in ("import", "export") and child.value != "type":
            yield from (part.value for part in child.children if part.kind == "string")


def load_files(text, filename, load):
    """The Files of a program in the order in which they run. `load` is a function like `read_import`."""
    files, order, early = {}, [], []

    def visit(text, filename):
        file = files[os.path.normpath(filename)] = File(filename, parse_source(text, filename))
        for specifier in imports(file.node) if load is not None else ():
            found = load(specifier, filename)
            if found is None:
                continue
            other = files.get(os.path.normpath(found[1]))
            if other is None:
                other = visit(*found)
            elif other.active:
                early.append(other)
            file.links[specifier] = other
        file.active = False
        order.append(file)
        return file

    visit(text, filename)
    # A cycle lets a file call functions of one that has not run, and through them those of all its imports.
    while early:
        file = early.pop()
        if not file.shared:
            file.shared = True
            early.extend(file.links.values())
    return order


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


def note_exports(file, pattern_names):
    """Fill the table of exports from the syntax of the file."""
    for node in file.node.children:
        file.exports.update(declared_names(node, pattern_names))
        if node.kind == "export_default":
            file.exports["default"] = DEFAULT
        if node.kind != "export" or node.value == "type":
            continue
        specifier = next((child.value for child in node.children if child.kind == "string"), None)
        source = file.links.get(specifier)
        first = node.children[0]
        if first.kind == "named_exports":
            for child in first.children:
                if child.value != "type":
                    name, seen = child.children[0].value, child.children[-1].value
                    if specifier is None:
                        file.exports[seen] = name
                    elif source is not None:
                        file.exports[seen] = (source, name)
        elif source is not None and first.children:
            file.exports[first.children[0].value] = (source, "*")
        elif source is not None:
            file.stars.append(source)


def missing_export(position, specifier, name):
    return SourceError(position, f"'{specifier}' does not provide an export named '{name}'")
