"""What names mean: modules, imports, exports and nested scopes."""
from dataclasses import dataclass, field

from ..source_tree import SourceError
from .pattern_synonyms import BUILDER, FOUND, MATCHER
from .types import Class, ConstructorInfo, DataType, Polymorphic, Synonym


@dataclass(eq=False)
class Value:
    """A variable, function or method. Inside of its own group it has no scheme yet."""
    name: str  # Unique.
    scheme: Polymorphic | None
    type: object = None
    group: object = None
    local: bool = False
    klass: Class | None = None  # For a method, which is field `index` of the dictionary.
    index: int = 0
    fixity: tuple | None = None


@dataclass(eq=False)
class ConstructorName:
    info: ConstructorInfo
    fixity: tuple | None = None

    @property
    def name(self):
        return self.info.name


@dataclass(eq=False)
class FieldName(Value):
    constructors: tuple = ()  # Those with this field.


@dataclass(eq=False)
class PatternName:
    """A pattern synonym. Its functions are among the definitions of its module."""
    name: str
    short: str
    arity: int
    definitions: dict
    fixity: tuple | None = None

    @property
    def matcher(self):
        return self.definitions[MATCHER + self.short]

    @property
    def builder(self):
        return self.definitions.get(BUILDER + self.short)

    @property
    def carrier(self):
        """The constructor for the parts, when a match provides more than those."""
        return self.definitions.get(FOUND + self.short)


@dataclass(eq=False)
class Module:
    name: str
    values: dict = field(default_factory=dict)  # What it exports.
    types: dict = field(default_factory=dict)
    bundles: dict = field(default_factory=dict)  # The pattern synonyms that it exports with a type.

    def complete(self):
        """Load the modules of the names that were left for later."""
        for table in (self.values, self.types):
            table.update({name: item.load() for name, item in table.items() if isinstance(item, Later)})


class Later:
    """A name from a module that is loaded when a program first mentions it."""
    fixity = None

    def __init__(self, load):
        self.load = load


class Scope:
    """Names at one place of a module. A top-level name can have several meanings until it is used."""

    def __init__(self, parent=None):
        self.parent = parent
        self.values, self.types = {}, {}
        self.variables = {} if parent is None else parent.variables  # Type variables in scope.

    def child(self):
        return Scope(self)

    def find(self, table, name):
        scope = self
        while scope is not None:
            found = getattr(scope, table).get(name)
            if found is not None:
                return found
            scope = scope.parent
        return None

    def value(self, name, node):
        return self.only(self.find("values", name), name, node, "variable" if not _is_upper(name) else "constructor")

    def type(self, name, node):
        return self.only(self.find("types", name), name, node, "type")

    def field(self, name, node):
        """The field of an update, which a local variable of the same name does not hide."""
        scope = self
        while scope.parent is not None and (
                scope.values.get(name) is None or isinstance(scope.values[name], Value) and scope.values[name].local):
            scope = scope.parent
        found = scope.value(name, node)
        if not isinstance(found, FieldName):
            raise SourceError(node.position, f"{name} is not a field")
        return found

    @staticmethod
    def only(found, name, node, what):
        if found is None:
            raise SourceError(node.position, f"{what} not in scope: {name}")
        if isinstance(found, list):
            if isinstance(found[0], Later) or isinstance(found[-1], Later):
                found[:] = dict.fromkeys(item.load() if isinstance(item, Later) else item for item in found)
            if len(found) > 1:
                raise SourceError(node.position, f"{name} is ambiguous: " + ", ".join(item.name for item in found))
            return found[0]
        return found

    def add(self, table, name, item):
        """Add an imported or top-level meaning."""
        items = getattr(self, table).setdefault(name, [])
        if all(other is not item for other in items):
            items.append(item)


def _is_upper(name):
    last = name.rsplit(".", 1)[-1] or name
    return last[:1].isupper() or last[:1] in ":(["


def members(item, module):
    """The constructors, fields or methods that come with a type or class, by their short names."""
    found = dict(module.bundles.get(item, ()))
    for name, value in module.values.items():
        if isinstance(item, Class):
            if isinstance(value, Value) and value.klass is item:
                found[name] = value
        elif isinstance(item, DataType):
            if isinstance(value, ConstructorName) and value.info.data is item:
                found[name] = value
            elif isinstance(value, FieldName) and value.constructors[0].data is item:
                found[name] = value
    return found


def selected(module, names, position, strict):
    """The values and types that an import list names. `strict` complains about missing names."""
    values, types = {}, {}
    for node in names:
        name, known = node.value, False
        if strict and isinstance(module.values.get(name) or module.types.get(name), Later):
            module.complete()
        space = next((part.value for part in node.children if part.kind == "namespace"), None)
        if space == "pattern":
            if isinstance(module.values.get(name), (PatternName, ConstructorName)):
                values[name] = module.values[name]
            elif strict:
                raise SourceError(node.position, f"the module {module.name} does not export the pattern {name}")
            continue
        if name in module.types and _is_upper(name):
            item = types[name] = module.types[name]
            known = True
            for part in node.children:
                if part.kind != "members":
                    continue
                own = members(item, module)
                families = {short: found for short, found in module.types.items() if found in getattr(item, "families", ())}
                for member in part.children:
                    if member.kind == "all":
                        values.update(own)
                        types.update(families)
                    elif member.value in families:
                        types[member.value] = families[member.value]
                    elif member.value in own:
                        values[member.value] = own[member.value]
                    elif strict:
                        raise SourceError(member.position, f"{name} has no member {member.value}")
        if name in module.values and (not _is_upper(name) or not strict):
            values[name] = module.values[name]
            known = True
        if not known and strict:
            raise SourceError(node.position, f"the module {module.name} does not export {name}")
    return values, types


def import_into(scope, node, module):
    """Bring the names of one import declaration into the scope of a module."""
    alias, names, hiding, qualified = node.value, None, False, False
    for child in node.children:
        if child.kind == "as":
            alias = child.value
        elif child.kind == "qualified":
            qualified = True
        elif child.kind in ("names", "hiding"):
            names, hiding = child.children, child.kind == "hiding"
    values, types = module.values, module.types
    if names is not None:
        chosen_values, chosen_types = selected(module, names, node.position, not hiding)
        if hiding:
            values = {name: item for name, item in values.items() if name not in chosen_values}
            types = {name: item for name, item in types.items() if name not in chosen_types}
        else:
            values, types = chosen_values, chosen_types
    for table, items in (("values", values), ("types", types)):
        for name, item in items.items():
            if not qualified:
                scope.add(table, name, item)
            scope.add(table, alias + "." + name, item)


def export(module, scope, own, exports, aliases):
    """Fill the module with what its export list names, or with its own definitions."""
    if exports is None:
        module.values.update(own.values)
        module.types.update(own.types)
        return
    everything = Module(module.name)
    for table in ("values", "types"):
        for name, items in getattr(scope, table).items():
            getattr(everything, table)[name] = items[0]
    for node in exports.children:
        if node.kind == "module-export":
            for table in ("values", "types"):
                for name, items in getattr(scope, table).items():
                    if "." not in name.strip(".") and any(
                            item in getattr(scope, table).get(node.value + "." + name, ()) for item in items):
                        getattr(module, table)[name] = items[0]
            continue
        name = node.value
        short = name.rsplit(".", 1)[-1] if name[0].isupper() and name[-1] != "." else name
        if any(part.kind == "namespace" and part.value == "pattern" for part in node.children):
            module.values[short] = scope.value(name, node)
        elif _is_upper(short) and not short.startswith(":") or any(part.kind == "members" for part in node.children):
            item = module.types[short] = scope.type(name, node)
            own_members = {key.rsplit(".", 1)[-1] if key[0].isupper() and "." in key else key: value
                           for key, value in members(item, everything).items()}
            for part in node.children:
                for member in part.children if part.kind == "members" else ():
                    if member.kind == "all":
                        module.values.update(own_members)
                        module.types.update({key.rsplit(".", 1)[-1]: found for key, found in everything.types.items()
                                             if found in getattr(item, "families", ())})
                        continue
                    if scope.find("types", member.value) and scope.type(member.value, member) in getattr(
                            item, "families", ()):
                        module.types[member.value] = scope.type(member.value, member)
                        continue
                    value = own_members.get(member.value) or scope.value(member.value, member)
                    module.values[member.value] = value
                    if isinstance(value, PatternName):
                        module.bundles.setdefault(item, {})[member.value] = value
        else:
            module.values[short] = scope.value(name, node)


__all__ = ("ConstructorName", "DataType", "FieldName", "Module", "Scope", "Synonym", "Value", "export", "import_into")
