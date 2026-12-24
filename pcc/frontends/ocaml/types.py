"""Types, constructors and labels of OCaml programs, and the scopes that hold them."""
from dataclasses import dataclass, field

from pcc.frontends.inference import Constructed, Scheme, Variable, prune, replace, variables_of
from pcc.frontends.source_tree import SourceError

INT, CHAR, STRING, BYTES, FLOAT, BOOL, UNIT, EXCEPTION = (
    Constructed(name) for name in ("int", "char", "string", "bytes", "float", "bool", "unit", "exn"))
ARROWS = ("->",)  # A function with a labelled parameter has the name `~label->`.
BUILT_IN_TYPES = {"int": 0, "char": 0, "string": 0, "bytes": 0, "float": 0, "bool": 0, "unit": 0, "exn": 0,
                  "list": 1, "array": 1, "lazy_t": 1, "format": 2}


def unsupported(node, what, code):
    return SourceError(node.position, f"{what} is not supported yet", code="ocaml.unsupported." + code)


def arrow(parameter, result, label=None):
    return Constructed("->" if label is None else "~" + label + "->", (parameter, result))


def list_of(item):
    return Constructed("list", (item,))


def tuple_of(items):
    return Constructed("*", items)


@dataclass(frozen=True)
class Constructor:
    """`key` selects it in a match; `total` counts the constructors of its type, 0 for exceptions."""
    name: str
    parameters: tuple  # Type variables of the declaration.
    arguments: tuple
    result: object
    key: tuple
    total: int
    identity: object = None  # Of an exception: the term for its name.


@dataclass(frozen=True)
class Label:
    name: str
    index: int
    mutable: bool
    parameters: tuple
    type: object
    record: object
    names: tuple  # Every label of the record.


@dataclass(frozen=True)
class TypeDeclaration:
    name: str  # Unique in the program.
    parameters: tuple
    manifest: object = None  # The type that an abbreviation stands for.


@dataclass(frozen=True)
class Value:
    scheme: Scheme
    term: object  # A term, or an Operation.


@dataclass(frozen=True)
class Operation:
    """A primitive with its arity. `build(arguments, types, position)` gives its term."""
    arity: int
    build: object
    ordered: bool = True


@dataclass
class Scope:
    """Names of a structure or expression. Inner scopes hide outer ones."""
    parent: object = None
    values: dict = field(default_factory=dict)
    constructors: dict = field(default_factory=dict)  # name -> list of Constructor, the newest last
    labels: dict = field(default_factory=dict)  # name -> list of Label, the newest last
    types: dict = field(default_factory=dict)
    modules: dict = field(default_factory=dict)
    signatures: dict = field(default_factory=dict)

    def find(self, table, name):
        scope = self
        while scope is not None:
            found = getattr(scope, table).get(name)
            if found is not None:
                return found
            scope = scope.parent
        return None

    def candidates(self, table, name):
        """Every visible constructor or label of this name, the newest first."""
        scope, found = self, []
        while scope is not None:
            found.extend(reversed(getattr(scope, table).get(name, ())))
            scope = scope.parent
        return found

    def add(self, other):
        """What `open` and `include` do."""
        for table in ("values", "types", "modules", "signatures"):
            getattr(self, table).update(getattr(other, table))
        for table in ("constructors", "labels"):
            for name, entries in getattr(other, table).items():
                getattr(self, table).setdefault(name, []).extend(entries)

    def snapshot(self):
        """The same names, unaffected by later definitions in this scope."""
        copy = Scope(self.parent)
        copy.add(self)
        return copy


@dataclass(frozen=True)
class Functor:
    """A functor is a syntax tree: each application elaborates its body again."""
    parameter: str | None
    signature: object
    body: object
    scope: Scope
    path: tuple


@dataclass(frozen=True)
class Signature:
    node: object
    scope: Scope


def lookup(scope, table, name, path, node, what):
    """Resolve `A.B.name`; `path` is the syntax node of `A.B`, or None."""
    if path is not None:
        found = getattr(module_at(scope, path), table).get(name)
    else:
        found = scope.find(table, name)
    if not found:
        raise SourceError(node.position, f"unbound {what} {name}")
    return found


def module_at(scope, path):
    parts = path_names(path)
    found = scope.find("modules", parts[0])
    for part in parts[1:]:
        found = found.modules.get(part) if isinstance(found, Scope) else None
    if found is None:
        raise SourceError(path.position, "unbound module " + ".".join(parts))
    return found


def path_names(path):
    if path.kind not in ("path", "module_name"):
        raise unsupported(path, "a functor application in a path", "functor")
    names = [name for child in path.children for name in path_names(child)]
    return [*names, path.value]


def path_of(node):
    """(name, node of the module path or None) of a var, constructor, path or type_name."""
    path = next((child for child in node.children if child.kind in ("path", "module_name", "module_apply")), None)
    return node.value, path


def type_name(type_):
    """The spelling of a type in a message."""
    names = {}

    def spell(item, inner):
        item = prune(item)
        if isinstance(item, Variable):
            return "'" + names.setdefault(item, "abcdefghijklmnopqrstuvwxyz"[len(names) % 26])
        if item.name in ARROWS or item.name.startswith("~"):
            label = item.name[1:-2] + ":" if item.name.startswith("~") else ""
            text = label + spell(item.arguments[0], 2) + " -> " + spell(item.arguments[1], 1)
            return "(" + text + ")" if inner > 1 else text
        if item.name == "*":
            text = " * ".join(spell(part, 3) for part in item.arguments)
            return "(" + text + ")" if inner > 2 else text
        name = item.name.split("/")[0]
        if not item.arguments:
            return name
        if len(item.arguments) == 1:
            return spell(item.arguments[0], 3) + " " + name
        return "(" + ", ".join(spell(part, 0) for part in item.arguments) + ") " + name
    return spell(type_, 0)


class TypeReader:
    """Turns the syntax of types into types and declarations into scope entries."""

    def __init__(self, inference):
        self.inference = inference
        self.serial = 0
        self.constant = {"int", "char", "bool", "unit"}  # Types whose values are all integer words.

    def read(self, node, scope, variables, declare=False):
        """`variables` maps the names of type variables; `declare` allows no new ones."""
        kind = node.kind
        if kind == "type_var":
            found = variables.get(node.value)
            if found is None:
                if declare:
                    raise SourceError(node.position, f"unbound type parameter '{node.value}")
                # A named variable belongs to the whole definition, so it has the outermost level.
                found = variables[node.value] = Variable(1)
            return found
        if kind == "type_any":
            if declare:
                raise SourceError(node.position, "a declaration cannot contain _")
            return self.inference.fresh()
        read = lambda item: self.read(item, scope, variables, declare)
        if kind == "type_arrow":
            parameter, result = node.children
            if parameter.kind == "param_optional":
                raise unsupported(parameter, "an optional argument", "optional-argument")
            if parameter.kind == "param_labelled":
                return arrow(read(parameter.children[0]), read(result), parameter.value)
            return arrow(read(parameter), read(result))
        if kind == "type_tuple":
            return tuple_of(tuple(read(item) for item in node.children))
        if kind == "type_name":
            return self.named(node, (), scope)
        if kind == "type_apply":
            return self.named(node.children[0], tuple(read(item) for item in node.children[1:]), scope)
        raise unsupported(node, "this type", kind.replace("_", "-"))

    def named(self, node, arguments, scope):
        name, path = path_of(node)
        declaration = lookup(scope, "types", name, path, node, "type constructor")
        if len(arguments) != len(declaration.parameters):
            raise SourceError(node.position, f"the type constructor {name} expects "
                              f"{len(declaration.parameters)} argument(s), but is here applied to {len(arguments)}")
        if declaration.manifest is not None:
            return replace(declaration.manifest, dict(zip(declaration.parameters, arguments)))
        return Constructed(declaration.name, arguments)

    def declare(self, node, scope):
        """`type a = ... and b = ...`."""
        entries = []
        for item in node.children:
            if item.kind != "type_declaration":
                raise unsupported(item, "this type declaration", item.kind.replace("_", "-"))
            variables, body = {}, []
            for child in item.children:
                if child.kind == "type_param":
                    parameter = child.children[0]
                    variables[parameter.value if parameter.kind == "type_var" else len(variables)] = Variable(-1)
                else:
                    body.append(child)
            self.serial += 1
            entries.append((item, variables, body, TypeDeclaration(
                item.value + "/" + str(self.serial), tuple(variables.values()))))
            if self.is_constant(body):
                self.constant.add(entries[-1][3].name)
        abbreviations = [entry for entry in entries if entry[2] and entry[2][0].kind == "manifest"]
        for item, _, _, declaration in entries:
            scope.types[item.value] = declaration
        # An abbreviation may use one that follows it. A cycle would need a recursive type.
        pending = abbreviations
        names = {item.value for item, *_ in abbreviations}
        while pending:
            ready = [entry for entry in pending if not names & self.mentioned(entry[2][0])]
            if not ready:
                raise SourceError(pending[0][0].position, f"the type abbreviation {pending[0][0].value} is cyclic")
            for item, variables, body, declaration in ready:
                if len(body) != 1:
                    raise unsupported(item, "a re-exported type", "type-equation")
                manifest = self.read(body[0].children[0], scope, variables, declare=True)
                scope.types[item.value] = TypeDeclaration(declaration.name, declaration.parameters, manifest)
                names.discard(item.value)
            pending = [entry for entry in pending if entry[0].value in names]
        for item, variables, body, declaration in entries:
            if not body:
                continue
            result = Constructed(declaration.name, declaration.parameters)
            if body[0].kind == "constructors":
                self.constructors(body[0], result, scope, variables, declaration)
            elif body[0].kind == "record_type":
                self.labels(body[0], result, scope, variables, declaration)
            elif body[0].kind != "manifest":
                raise unsupported(item, "this type declaration", body[0].kind.replace("_", "-"))

    @staticmethod
    def is_constant(body):
        return bool(body) and body[0].kind == "constructors" and not any(
            item.children for item in body[0].children)

    def mentioned(self, node):
        names = {node.value} if node.kind == "type_name" and not node.children else set()
        for child in node.children:
            names |= self.mentioned(child)
        return names

    def arguments(self, node, scope, variables):
        """Argument types of a constructor declaration."""
        for child in node.children:
            if child.kind != "arguments":
                raise unsupported(child, "this constructor", {"record_type": "inline-record", "result": "gadt"}.get(
                    child.kind, child.kind.replace("_", "-")))
            if any(item.kind == "record_type" for item in child.children):
                raise unsupported(child, "an inline record", "inline-record")
            return tuple(self.read(item, scope, variables, declare=True) for item in child.children)
        return ()

    def constructors(self, node, result, scope, variables, declaration):
        total, constants, tags = len(node.children), 0, 0
        for item in node.children:
            arguments = self.arguments(item, scope, variables)
            if arguments:
                key, tags = ("tag", tags), tags + 1
            else:
                key, constants = ("int", constants), constants + 1
            scope.constructors.setdefault(item.value, []).append(
                Constructor(item.value, declaration.parameters, arguments, result, key, total))

    def labels(self, node, result, scope, variables, declaration):
        names = tuple(item.value for item in node.children)
        for index, item in enumerate(node.children):
            mutable = any(child.kind == "modifier" and child.value == "mutable" for child in item.children)
            type_ = self.read(item.children[-1], scope, variables, declare=True)
            scope.labels.setdefault(item.value, []).append(
                Label(item.value, index, mutable, declaration.parameters, type_, result, names))


def closed(type_):
    return Scheme(variables_of(type_), type_)
