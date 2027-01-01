"""What a ``@dataclass`` body says in its annotations, before lifting drops it.

``x: ClassVar[int]`` declares no field, ``x: InitVar[int]`` a constructor
argument that only ``__post_init__`` receives, and ``_: KW_ONLY`` makes the
fields after it keyword only. The lifter keeps each as a dynamic type with the
marker's name. It also records how ``inspect.signature`` spells the other
annotations, which the generated docstring shows.
"""
from __future__ import annotations

from pcc.frontends.python import py_parse as pp
from pcc.frontends.python.private_names import mangle_private_name
from pcc.frontends.python.type_parameter_names import is_type_parameter, written_name
from pcc.frontends.python.typing_values import STAR_NAMES

# The module that defines each marker.
_MARKER_MODULES = {
    "ClassVar": ("typing", "typing_extensions"),
    "InitVar": ("dataclasses",),
    "KW_ONLY": ("dataclasses",),
}

# The class attribute that holds the annotation texts. Each line is
# ``name<TAB>text``. In a text, \x01 stands before a class of this module and
# \x02 before a class that this module imports; "?" is a text the compiler
# cannot know. A line named ``__init__`` holds the parameters of a constructor
# that the body defines itself.
TYPES_ATTRIBUTE = "__pcc_dataclass_types__"
LOCAL_CLASS = "\x01"
IMPORTED_CLASS = "\x02"
UNKNOWN = "?"

_BUILTIN_TYPES = (
    "int", "float", "bool", "str", "bytes", "bytearray", "complex", "object", "memoryview",
    "list", "dict", "set", "frozenset", "tuple", "type", "range", "slice",
)
_BUILTIN_GENERICS = ("list", "dict", "set", "frozenset", "tuple", "type")
_TYPING_GENERICS = ("List", "Dict", "Set", "FrozenSet", "Tuple", "Type")


# What `from module import *` binds of the names that this module looks for.
_STAR_MEMBERS = {
    "typing": tuple(sorted(STAR_NAMES)),
    "dataclasses": ("InitVar", "KW_ONLY", "dataclass", "field"),
}


class DataclassImports:
    """The local names of the typing and dataclasses modules and members."""

    def __init__(self):
        self.modules = {}
        self.members = {}
        self.others = set()  # names that imports of other modules bind
        self.future = False

    def note_import(self, module, alias):
        if module in ("typing", "typing_extensions", "dataclasses"):
            self.modules[alias or module] = module
        else:
            self.others.add(alias or module.split(".")[0])

    def note_import_from(self, module, name, alias):
        if name == "*" and module in _STAR_MEMBERS:
            for member in _STAR_MEMBERS[module]:
                self.members[member] = (module, member)
        elif module in ("typing", "typing_extensions", "dataclasses"):
            self.members[alias or name] = (module, name)
        elif module == "__future__":
            self.future = self.future or name == "annotations"
        else:
            self.others.add(alias or name)

    def is_foreign(self, node) -> bool:
        """Whether another module of the program defines what ``node`` names."""
        while isinstance(node, pp._Attr):
            node = node.obj
        return isinstance(node, pp._Name) and node.ident in self.others

    def member(self, node):
        """``(module, name)`` of the member that ``node`` names, or empty."""
        if isinstance(node, pp._Name):
            return self.members.get(node.ident, ("", ""))
        if isinstance(node, pp._Attr) and isinstance(node.obj, pp._Name):
            module = self.modules.get(node.obj.ident, "")
            if module:
                return (module, node.name)
        return ("", "")

    def text_member(self, text):
        """``member`` for the head of an annotation written as a string."""
        head = text.split("[")[0].strip()
        owner, dot, name = head.partition(".")
        if not dot:
            return self.members.get(head, ("", ""))
        module = self.modules.get(owner.strip(), "")
        return (module, name.strip()) if module else ("", "")


def _string_value(node):
    parts = []
    for part in node.parts:
        parts.append(part[0])
    return "".join(parts)


def annotation_marker(node, imports):
    """``ClassVar``, ``InitVar`` or ``KW_ONLY`` when the annotation is one."""
    head = node.obj if isinstance(node, pp._Subscript) else node
    if isinstance(node, pp._Str):
        module, name = imports.text_member(_string_value(node))
    else:
        module, name = imports.member(head)
    if name in _MARKER_MODULES and module in _MARKER_MODULES[name]:
        if name == "KW_ONLY" and isinstance(node, pp._Subscript):
            return ""
        return name
    return ""


def _arguments(node):
    return list(node.elems) if isinstance(node, pp._Tuple) else [node]


def _joined(nodes, separator, render):
    parts = []
    for node in nodes:
        text = render(node)
        if text == UNKNOWN or text in parts and separator == " | ":
            return UNKNOWN
        parts.append(text)
    return separator.join(parts)


class _Texts:
    def __init__(self, imports, lifter, classes):
        self.imports = imports
        self.lifter = lifter
        self.classes = classes

    def _builtin(self, node):
        if isinstance(node, pp._Name) and self.lifter.marker_binding(node.ident) is None:
            return node.ident if node.ident in _BUILTIN_TYPES else ""
        return ""

    def _class(self, node):
        """A class that the module binds: marked for its module's name."""
        if not isinstance(node, pp._Name) or self.imports.member(node)[0]:
            return UNKNOWN
        if self.lifter.function_depth or node.ident in self.lifter.marker_scopes[-1][1]:
            return UNKNOWN
        if self.lifter.marker_binding(node.ident) is None or is_type_parameter(node.ident):
            return UNKNOWN
        return (LOCAL_CLASS if node.ident in self.classes else IMPORTED_CLASS) + node.ident

    def value(self, node):
        """The repr of the annotation's value."""
        if isinstance(node, pp._None):
            return "None"
        if isinstance(node, pp._Str):
            return repr(_string_value(node))
        if isinstance(node, pp._Name) and node.ident == "...":
            return "..."
        builtin = self._builtin(node)
        if builtin:
            return builtin
        module, name = self.imports.member(node)
        if module == "typing" and name == "Any":
            return "typing.Any"
        if isinstance(node, pp._BinOp) and node.op == "|":
            return self.union(node)
        if isinstance(node, pp._Subscript):
            module, name = self.imports.member(node.obj)
            if module == "typing" and name == "Optional":
                inner = self.value(node.idx)
                return UNKNOWN if inner in (UNKNOWN, "None") else inner + " | None"
            if module == "typing" and name == "Union":
                return _joined(_arguments(node.idx), " | ", self.value)
            head = self._builtin(node.obj)
            if module == "typing" and name in _TYPING_GENERICS:
                head = "typing." + name
            elif head not in _BUILTIN_GENERICS:
                return UNKNOWN
            inside = _joined(_arguments(node.idx), ", ", self.value)
            return UNKNOWN if inside == UNKNOWN else head + "[" + inside + "]"
        return self._class(node)

    def union(self, node):
        nodes = [node.rhs]
        left = node.lhs
        while isinstance(left, pp._BinOp) and left.op == "|":
            nodes.insert(0, left.rhs)
            left = left.lhs
        nodes.insert(0, left)
        for item in nodes:
            if isinstance(item, pp._Str):
                return UNKNOWN
        return _joined(nodes, " | ", self.value)

    def source(self, node):
        """The annotation as ``ast.unparse`` writes it."""
        if isinstance(node, pp._None):
            return "None"
        if isinstance(node, pp._Name):
            return written_name(node.ident)
        if isinstance(node, pp._Str):
            return repr(_string_value(node))
        if isinstance(node, pp._Attr):
            owner = self.source(node.obj)
            return UNKNOWN if owner == UNKNOWN else owner + "." + node.name
        if isinstance(node, pp._BinOp) and node.op == "|":
            left = self.source(node.lhs)
            right = self.source(node.rhs)
            return UNKNOWN if UNKNOWN in (left, right) else left + " | " + right
        if isinstance(node, pp._Subscript):
            head = self.source(node.obj)
            inside = _joined(_arguments(node.idx), ", ", self.source)
            return UNKNOWN if UNKNOWN in (head, inside) else head + "[" + inside + "]"
        return UNKNOWN

    def signature(self, node, marker):
        """The annotation as a signature shows it."""
        if self.imports.future:
            text = self.source(node)
            return UNKNOWN if text == UNKNOWN else repr(text)
        if marker == "InitVar" and not isinstance(node, pp._Str):
            if not isinstance(node, pp._Subscript):
                return "dataclasses.InitVar"
            inner = self.value(node.idx)
            if inner[:1] in (LOCAL_CLASS, IMPORTED_CLASS):
                inner = node.idx.ident
            return UNKNOWN if inner == UNKNOWN else "dataclasses.InitVar[" + inner + "]"
        text = self.value(node)
        # inspect.formatannotation shortens what the typing module owns.
        owned = isinstance(node, pp._BinOp)
        if isinstance(node, pp._Subscript):
            owned = self.imports.member(node.obj)[0] == "typing"
        if owned or self.imports.member(node)[0] == "typing":
            text = text.replace("typing.", "")
        return text


def _literal(node):
    """The repr of a default value written as a literal."""
    sign = ""
    if isinstance(node, pp._UnaryOp) and node.op == "-" and isinstance(node.operand, pp._Num):
        sign = "-"
        node = node.operand
    if isinstance(node, pp._Num):
        digits = node.text.replace("_", "")
        if digits[-1:] in ("j", "J"):
            return UNKNOWN
        return sign + (repr(int(digits, 0)) if node.is_int else repr(float(digits)))
    if isinstance(node, pp._Str) and len(node.parts) and not node.parts[0][1]:
        return repr(_string_value(node))
    if isinstance(node, pp._Bool):
        return "True" if node.value else "False"
    return "None" if isinstance(node, pp._None) else UNKNOWN


def _constructor_text(function, texts):
    """The parameters after ``self`` as ``inspect.signature`` writes them."""
    parts = []
    for index, (kind, name, annotation, default) in enumerate(function.params):
        if index == 0:
            if kind not in ("pos", "pos_only"):
                return UNKNOWN
            continue
        if kind == "pos-only-sep":
            if parts:
                parts.append("/")
            continue
        if kind == "kwonly-sep":
            parts.append("*")
            continue
        text = name
        if kind == "*args":
            text = "*" + text
        elif kind == "**kwargs":
            text = "**" + text
        shown = ""
        if annotation is not None:
            shown = texts.signature(annotation, "")
            text += ": " + shown
        value = ""
        if default is not None:
            value = _literal(default)
            text += (" = " if annotation is not None else "=") + value
        if UNKNOWN in (shown, value):
            return UNKNOWN
        parts.append(text)
    return ", ".join(parts)


def annotation_texts(class_name, body, imports, lifter, classes):
    """The value of TYPES_ATTRIBUTE for a class body as parsed."""
    texts = _Texts(imports, lifter, classes)
    lines = []
    constructor = None
    for statement in body:
        if isinstance(statement, pp._FuncDef) and statement.name == "__init__":
            constructor = statement
        if (not isinstance(statement, pp._Assign) or statement.annotation is None
                or statement.annotation == "walrus" or not isinstance(statement.target, pp._Name)):
            continue
        marker = annotation_marker(statement.annotation, imports)
        if marker in ("ClassVar", "KW_ONLY"):
            continue
        name = mangle_private_name(class_name, statement.target.ident)
        text = texts.signature(statement.annotation, marker)
        if "\n" in text or "\t" in text:
            text = UNKNOWN
        lines.append(name + "\t" + text)
    if constructor is not None:
        text = UNKNOWN
        if not constructor.decorators:
            text = _constructor_text(constructor, texts)
        if "\n" in text or "\t" in text:
            text = UNKNOWN
        lines.append("__init__\t" + text)
    return "\n".join(lines)
