"""The C side of a crate that writes down the interface of a library that pcc has itself.

`pyo3-ffi` declares the structs and repeats the macros of CPython's headers. An object of pcc begins otherwise, and pcc's
`Python.h` says how. So for a crate with `links = "python"` the header decides, not the crate:

- A `#[repr(C)]` struct that the header has too takes its size and the offsets of its fields from there, by name or,
  where both have as many fields, by place. A field that the header does not have cannot be used; only the head of a new
  object leaves such fields out. If the header does not show a struct of an object at all, no field beside its head can
  be used.
- A call of a function that the header has goes there, also if the crate has a body for it. A macro or an inline function
  becomes a function in a C unit of this module.
- The type and the reference count of an object are where its kind keeps them, and a small `int` is no address at all.
  So where a crate reads or changes them through a pointer, the functions of the library do it.
- A `#[repr(C)]` struct of any crate that begins with the two fields of an object, by name, begins as pcc's objects do.
"""
from __future__ import annotations

import os
import re

from .tokens import RustError, Unsupported

HEADERS = {
    "python": ("Python.h", "datetime.h", "structmember.h", "frameobject.h"),
}
# What an object begins with: the struct, its reference count and its type.
OBJECT, COUNT, KIND = "PyObject", "ob_refcnt", "ob_type"
# What a whole value has where the crate has no field, as (offset, size, number). A static object is immortal: see
# `PyObject_HEAD_INIT` in `Python.h`.
_REST = {OBJECT: ((0, 8, 1), (12, 4, 1))}
# Fields that have another name in the header.
_RENAMED = {(OBJECT, COUNT): "_pcc_ob_base.refcount"}
_HEADS = frozenset(("PyObject", "PyVarObject"))
_TEXT = """
#define PCC_TEXT_OF(...) #__VA_ARGS__
#define PCC_TEXT(...) PCC_TEXT_OF(__VA_ARGS__)
"""


def _directories():
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3)
    return [os.path.normpath(os.path.join(base, *path)) for path in (("include", "python"), ("runtime", "include"))]


class Record:
    """A struct of the header. `offsets` has the place of each of its fields by name."""
    __slots__ = ("size", "align", "offsets", "rest")

    def __init__(self, size, align, offsets, rest=()):
        self.size, self.align, self.offsets, self.rest = size, align, offsets, rest


class Function:
    """A function of the header under the name `symbol`. `call` is what a C function of this module contains, or None
    if the library has the function."""
    __slots__ = ("symbol", "call", "text")

    def __init__(self, symbol, call=None):
        self.symbol, self.call, self.text = symbol, call, None


class Interface:
    def __init__(self, library, triple, crate):
        self.library, self.triple, self.crate = library, triple, crate
        self.start = "".join(["#include <" + name + ">\n" for name in HEADERS[library]])
        self.functions, self.records, self.used = None, None, {}

    def tree(self, text):
        """The syntax tree of the headers with more text after them."""
        from pcc.frontends.c.evaluator.c_evaluator import _preprocess_translation_unit_source
        from pcc.frontends.c.parse import make_c_parser

        return make_c_parser().parse(_preprocess_translation_unit_source(
            self.start + text, ".", False, include_dirs=_directories(), target_triple=self.triple))

    def compiled(self, name, text):
        """The intermediate language of the headers with more text after them."""
        from pcc.frontends.c.evaluator.c_evaluator import TranslationUnit, _compile_translation_unit_artifact_job

        unit = TranslationUnit(name, None, self.start + text)
        return _compile_translation_unit_artifact_job(
            unit, ".", False, _directories(), None, None, False, target_triple=self.triple)["ir_text"]

    # Functions

    def function(self, item):
        """The `Function` that stands for an item of the crate, or None."""
        if item.parent is not None:
            return None
        if self.functions is None:
            self.read()
        found = self.functions.get(item.name)
        if found is not None and found.call is not None and item.node.body is not None and self._has_values(item.node):
            return None
        return found

    def _has_values(self, node):
        """Whether a struct goes into the function or comes back as a value. The crate's own body fills in or reads
        the fields where the header has them, so no C function needs to pass it."""
        for type in [p.type for p in node.parameters] + [node.result]:
            segments = getattr(getattr(type, "path", None), "segments", None)
            if segments and segments[-1].name in self.records:
                return True
        return False

    def read(self):
        from pcc.frontends.c.ast import c_ast

        names = sorted({i.name for i in self.crate.items if i.kind == "fn" and i.parent is None})
        text = [_TEXT]
        for name in names:
            text.append("#ifdef " + name + "\nconst char pcc_macro_" + name + "[] = PCC_TEXT(" + name + ");\n#endif\n")
        macros, declared, inside = {}, set(), set()
        tags, types = {}, {}

        def look(type):
            """Note the fields of a struct."""
            if type.__class__ in (c_ast.Struct, c_ast.Union) and type.decls:
                if type.name:
                    tags[type.name] = type
        for node in self.tree("".join(text)).ext:
            if isinstance(node, c_ast.FuncDef):
                (inside if "static" in node.decl.storage or "inline" in node.decl.funcspec else declared).add(
                    node.decl.name)
            elif isinstance(node, c_ast.Typedef):
                if isinstance(node.type, c_ast.TypeDecl):
                    look(node.type.type)
                    types[node.name] = node.type.type
            elif isinstance(node, c_ast.Decl):
                if isinstance(node.type, c_ast.FuncDecl):
                    declared.add(node.name)
                elif node.name and node.name.startswith("pcc_macro_"):
                    macros[node.name[10:]] = node.init.value.strip('"')
                elif node.name in names:  # A function of the crate gives the value of a variable.
                    macros[node.name] = ""
                else:
                    look(node.type)
        self.functions = {}
        for name in names:
            if name in declared and macros.get(name, name) == name:
                self.functions[name] = Function(name)
            elif name in macros or name in inside:  # A macro without parameters gives another text than its name.
                self.functions[name] = Function("pcc_c_" + name, macros.get(name, name) == name)
        self.measure({name: (type if type.__class__ in (c_ast.Struct, c_ast.Union) and type.decls else
                             tags.get(getattr(type, "name", None))) for name, type in types.items()}, tags)

    def used_function(self, function, item, inputs, output):
        """Write the C function for a macro. The types are those of the parameters and of the result, as layouts."""
        if function.call is not None and function.text is None:
            names = ["a" + str(n) for n in range(len(inputs))]
            parameters = ", ".join([_c_type(t, item) + " " + n for t, n in zip(inputs, names)]) or "void"
            back = _c_type(output, item)
            call = item.name + ("(" + ", ".join(names) + ")" if function.call else "")
            function.text = back + " " + function.symbol + "(" + parameters + ") { " + (
                "" if back == "void" else "return ") + call + "; }\n"
            self.used[function.symbol] = function.text

    def unit(self):
        """The intermediate language of the C functions that calls need, or None."""
        if not self.used:
            return None
        return self.compiled("rust_" + self.library + ".c", "".join(self.used.values()))

    # Structs

    def measure(self, types, tags):
        wanted, table = [], []
        for item in self.crate.items:
            if item.kind != "struct":
                continue
            struct, spelling = types.get(item.name), item.name
            if struct is None:
                struct, spelling = tags.get(item.name), "struct " + item.name
            if struct is not None:
                known = {d.name for d in struct.decls if getattr(d, "name", None) and getattr(d, "bitsize", None) is None}
                names = {f.name: f.name for f in item.node.fields if f.name in known}
                names.update((f.name, _RENAMED[item.name, f.name]) for f in item.node.fields
                             if (item.name, f.name) in _RENAMED)
                if len(item.node.fields) == len(struct.decls):
                    # The crate has a name for a member without one. That starts where its own first member does.
                    names.update((f.name, _first_name(d)) for f, d in zip(item.node.fields, struct.decls)
                                 if f.name not in known and not getattr(d, "name", None) and _first_name(d))
                    # Some fields have another name at the same place, as `type_code` for `type`, a keyword of Rust.
                    given = {f.name for f in item.node.fields}
                    names.update((f.name, d.name) for f, d in zip(item.node.fields, struct.decls)
                                 if f.name not in names and getattr(d, "name", None) not in given | {None})
                wanted.append((item.name, names))
                table += ["sizeof(" + spelling + ")", "_Alignof(" + spelling + ")"]
                table += ["offsetof(" + spelling + ", " + n + ")" for n in names.values()]
        self.records = {}
        if not table:
            return
        text = self.compiled("rust_layout.c", "#include <stddef.h>\nconst unsigned long long pcc_layout[] = {" + (
            ", ".join(table)) + "};\n")
        found = re.search(r"@pcc_layout = [^\[]*\[\d+ x i64\] \[([^\]]*)\]", text)
        numbers = iter([int(n.split()[1]) for n in found[1].split(",")])
        for name, names in wanted:
            size, align = next(numbers), next(numbers)
            self.records[name] = Record(size, align, {n: next(numbers) for n in names}, _REST.get(name, ()))

    def record(self, item, head):
        """The `Record` for a struct of the crate, or None if the crate decides. `head` is the first field's type."""
        if self.records is None:
            self.read()
        found = self.records.get(item.name)
        if found is None and head is not None and head.kind == "adt" and head.item.crate is self.crate and (
                head.item.name in _HEADS):
            found = Record(None, None, {item.node.fields[0].name: 0})
        return found

    def object_record(self):
        """The `Record` of an object without anything of its own."""
        if self.records is None:
            self.read()
        return self.records[OBJECT]


def is_object(type):
    """Whether a type is the struct of an object in a crate that writes down the interface."""
    return type.kind == "adt" and type.item.name == OBJECT and type.item.kind == "struct" and (
        type.item.crate.interface is not None)


def object_interface(item):
    """The interface of an object that a crate describes with a struct of its own, or None."""
    fields = item.node.fields
    if len(fields) < 2 or (fields[0].name, fields[1].name) != (COUNT, KIND):
        return None
    for crate in (item.crate, *item.crate.externs.values()):
        if crate.interface is not None:
            return crate.interface
    return None


def _first_name(declaration):
    """The name of the first member of an anonymous struct or union, or None."""
    inner = getattr(getattr(declaration, "type", None), "decls", None)
    if not inner:
        return None
    return getattr(inner[0], "name", None) or _first_name(inner[0])


def _c_type(layout, item):
    form = layout.form
    if form[0] == "none":
        return "void"
    if form[0] != "scalar":
        raise Unsupported("a value in memory for the C function `" + item.name + "`", item.pos)
    scalar = form[1]
    if scalar.kind == "pointer":
        return "void *"
    if scalar.kind == "float":
        return {32: "float", 64: "double"}[scalar.bits]
    return ("" if scalar.signed else "unsigned ") + {8: "char", 16: "short", 32: "int", 64: "long long"}[scalar.bits]


def missing(type, number, pos):
    """The error for a field without a place."""
    raise RustError("pcc's header has no field `" + type.item.node.fields[number].name + "` in `" + type.item.name + (
        "`"), pos)
