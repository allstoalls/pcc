"""A Haskell program as a program of the functional layer.

Modules are checked in the order of their imports. The base library is one
module; the standard modules are selections of its names. Only what `main`
needs is lowered.
"""
from pcc.ir.functional import Call, Global, Int, Program

from ..inference import Inference
from ..source_tree import Node, SourceError
from . import parse_source, resolve_fixities
from .core import Abstraction, Operation, Variable
from .declarations import Declarations
from .evaluation import apply
from .library import SOURCE
from .library_modules import EXPORTS
from .library_sources import SOURCES
from .lowering import lower
from .names import ConstructorName, Module, Scope, Value, export, import_into, members
from .solving import DEFAULTS, Solver
from .types import (
    INTEGER, LIST, UNIT, ConstructorInfo, DataType, Polymorphic, Synonym, TypeReader, applied, constant, spine, tuple_of,
    unsupported,
)

BASE = "Prelude"
# What CPP conditions of libraries ask about: GHC 9.14 with base 4.22, as far as the syntax goes.
MACROS = {
    "__GLASGOW_HASKELL__": "914",
    "MIN_VERSION_base(a,b,c)": "((a) < 4 || (a) == 4 && (b) <= 22)",
    "MIN_VERSION_GLASGOW_HASKELL(a,b,c,d)": "((a) < 9 || (a) == 9 && (b) <= 14)",
}
UNSUPPORTED = {"RebindableSyntax": "rebindable-syntax", "Strict": "strict"}  # They would change what a program means.


class Elaborator(Declarations):
    integer = INTEGER

    def __init__(self, sources, headers=None):
        self.headers = headers
        self.inference = Inference()
        self.types = TypeReader(self.inference)
        self.solver = Solver(self.inference, self.fresh)
        self.sources = {name: (text, name + ".hs") for name, text in SOURCES.items()}
        self.sources.update(sources)  # Module name: (text, filename).
        self.modules, self.loading = {}, []
        self.globals, self.dictionaries = [], []
        self.used, self.basis = set(), {}
        self.serial = 0
        self.fixities, self.module_name, self.extensions = {}, "", frozenset()
        self.root = Scope()
        self.root_types()
        self.base = self.load_text(SOURCE, "Prelude.hs", BASE, None)
        for name, words in EXPORTS.items():
            if name not in sources:
                self.modules[name] = self.selection(name, words)
        self.modules["Pcc.Base"] = self.base

    # Names ---------------------------------------------------------------

    def fresh(self, name):
        self.serial += 1
        return name + "." + str(self.serial)

    def define(self, name, core):
        self.globals.append((name, core))

    def unique_global(self, name):
        full = name
        while full in self.used:
            full = self.fresh(name)
        self.used.add(full)
        return full

    def root_types(self):
        """Types with a syntax of their own: functions, lists, tuples and unit."""
        self.tuples = {}
        types, values = self.root.types, self.root.values
        types["->"] = DataType("->")
        a = self.outer_variable()
        data = types["[]"] = DataType("[]", (a,))
        items = applied(LIST, a)
        nil = ConstructorInfo("[]", data, 0, ("int", 0), (a,), (), (), items, (), short="[]")
        cons = ConstructorInfo(":", data, 1, ("tag", 0), (a,), (), (a, items), items, (False, False), short=":",
                               fixity=("infixr", 5))
        data.constructors = [nil, cons]
        self.list_constructors = nil, cons
        values["[]"], values[":"] = ConstructorName(nil), ConstructorName(cons, ("infixr", 5))
        data = types["()"] = DataType("()")
        unit = ConstructorInfo("()", data, 0, ("int", 0), (), (), (), UNIT, (), short="()")
        data.constructors = [unit]
        values["()"] = ConstructorName(unit)
        for info in (cons, *(self.tuple_constructor(size) for size in range(2, 16))):
            self.constructor_function(info)
            types.setdefault(info.data.name, info.data)
            values.setdefault(info.name, ConstructorName(info))

    def tuple_constructor(self, size):
        found = self.tuples.get(size)
        if found is None:
            name = "(" + "," * (size - 1) + ")"
            variables = tuple(self.outer_variable() for _ in range(size))
            data = DataType(name, variables)
            found = self.tuples[size] = ConstructorInfo(
                name, data, 0, ("tag", 0), variables, (), variables, tuple_of(variables), (False,) * size, short=name)
            data.constructors = [found]
        return found

    def constructor_function(self, info):
        from .core import Build
        names = tuple(self.fresh("field") for _ in info.parameters)
        self.define(info.name, Abstraction(names, Build(info, tuple(map(Variable, names)))))

    @property
    def rational(self):
        ratio = self.base_types["Ratio"]
        return applied(constant(ratio.name), INTEGER)

    # Modules -------------------------------------------------------------

    def selection(self, name, words):
        module = Module(name)
        for word in words.split():
            word, _, parts = word.partition("(") if word[0].isupper() else (word, "", "")
            if word in self.base.types and word[0].isupper():
                item = module.types[word] = self.base.types[word]
                own = members(item, self.base) if parts else {}
                wanted = own if parts == "..)" else parts.rstrip(")").split(",") if parts else ()
                module.values.update({key: own[key] for key in wanted if not key.endswith("#")})
            else:
                module.values[word] = self.base.values[word]
        return module

    def load(self, name, node):
        if name in self.modules:
            return self.modules[name]
        if name in self.loading:
            raise unsupported(node, "a cycle of imports", "import-cycle")
        if name not in self.sources:
            raise unsupported(node, f"the module {name}", "module")
        return self.load_text(*self.sources[name], name, node)

    def load_text(self, text, filename, name, node):
        self.loading.append(name)
        tree = parse_source(text, filename, definitions=MACROS, headers=self.headers)
        if name != BASE and tree.value != name and name != "Main":
            raise SourceError(tree.position, f"the file contains the module {tree.value}")
        module = self.module(tree, name)
        self.loading.pop()
        self.modules[name] = module
        return module

    def module(self, tree, name):
        parts = {part.kind: part for part in tree.children}
        scope, own = Scope(self.root), Module(name)
        imports = list(parts["imports"].children) if "imports" in parts else []
        loaded = [(item, self.load(item.value, item)) for item in imports]
        extensions = frozenset(item.value for pragma in parts["pragmas"].children if pragma.kind == "language"
                               for item in pragma.children) if "pragmas" in parts else frozenset()
        for extension, code in UNSUPPORTED.items():
            if extension in extensions:
                raise unsupported(tree, f"the extension {extension}", code)
        if name != BASE and "NoImplicitPrelude" not in extensions and all(item.value != "Prelude" for item in imports):
            loaded.append((Node("import", tree.position, "Prelude"), self.modules["Prelude"]))
        saved, self.module_name = (self.module_name, self.fixities, self.extensions), name
        self.extensions = extensions
        for item, module in loaded:
            import_into(scope, item, module)
        declarations = parts["declarations"].children if "declarations" in parts else []
        self.fixities = {operator.value: item.value for item in _fixities(declarations) for operator in item.children}
        imported = {written: items[0].fixity for written, items in scope.values.items() if items[0].fixity}
        resolve_fixities(tree, imported)
        self.declare(declarations, scope, own)
        self.module_name, self.fixities, self.extensions = saved
        result = Module(name)
        export(result, scope, own, parts.get("exports"), None)
        return result

    def declare(self, nodes, scope, own):
        if self.module_name == BASE:
            self.basis, self.base_types = own.values, own.types
        derived = self.declare_types(nodes, scope, own)
        self.solver.defaults = next((tuple(self.types.read(item, scope, {}) for item in node.children)
                                     for node in nodes if node.kind == "default"), DEFAULTS)
        for node in nodes:
            if node.kind == "foreign-import":
                self.foreign(node, scope, own)
        instances = [self.read_instance(node, scope) for node in nodes if node.kind == "instance"]
        instances += self.derive(derived, scope)
        plain = [node for node in nodes if node.kind in ("function", "pattern-binding", "signature")]
        top = _TopScope(self, scope, own)
        values, _ = self.definitions_of(plain, top)
        for name, core in values:
            self.define(name, core)
        for item in own.types.values():
            if hasattr(item, "bodies"):
                self.class_defaults(item)
        for instance, body, place, variables in instances:
            self.instance_methods(instance, body, place, variables)
        # Constrained types that nothing decided.
        self.solver.default(self.solver.wanted)
        self.solver.wanted = []

    def definitions_of(self, nodes, scope):
        return super().definitions(nodes, scope, False, lambda name: self.module_name + "." + name)

    def foreign(self, node, scope, own):
        convention = node.value[0]
        if convention != "prim":
            raise unsupported(node, "a foreign function", "foreign")
        name = next(item for item in node.children if item.kind == "var")
        written = node.children[-1]
        operation = node.value[2]
        scheme, _ = self.types.signature(written, scope)
        count, type_ = 0, scheme.type
        while getattr(spine(type_)[0], "name", None) == "->" and len(spine(type_)[1]) == 2:
            count, type_ = count + 1, spine(type_)[1][1]
        dictionaries = tuple(self.fresh("dictionary") for _ in scheme.context)
        parameters = tuple(self.fresh("operand") for _ in range(count))
        unique = self.module_name + "." + name.value
        values = dictionaries if operation == "same_dictionary" else parameters
        self.define(unique, Abstraction((*dictionaries, *parameters), Operation(operation, tuple(map(Variable, values)))))
        self.enter_value(own, scope, name.value, Value(unique, scheme))

    # The program ----------------------------------------------------------

    def program(self, module):
        """The program that runs `main` of a module."""
        from .core import Named
        main = module.values.get("main")
        if main is None:
            raise SourceError("the program", "the module Main does not define main")
        result = self.outer_variable()
        self.inference.unify(main.scheme.type, applied(constant("Prelude.IO"), result))
        world = "world.0"
        entry = Abstraction((world,), apply(Named(self.basis["runMain"].name), (Named(main.name), Variable(world))))
        self.define("entry", entry)
        definitions = lower(self.globals, self.dictionaries, self.basis, "entry")
        return Program((*definitions, (None, Call(Global("entry"), (Int(0),)))), curried=True, failure_status=1,
                       loop_message=b"<<loop>>\n")


class _TopScope(Scope):
    """Top-level definitions go to the scope of the module and to its own names."""

    def __init__(self, elaborator, scope, own):
        super().__init__(scope)
        self.values = _Entries(elaborator, scope, own)


class _Entries(dict):
    def __init__(self, elaborator, scope, own):
        super().__init__()
        self.enter = lambda name, value: elaborator.enter_value(own, scope, name, value)

    def __setitem__(self, name, value):
        super().__setitem__(name, value)
        self.enter(name, value)


def _fixities(nodes):
    for node in nodes:
        if node.kind == "fixity":
            yield node
        elif node.kind == "class":
            for part in node.children:
                if part.kind == "where":
                    yield from (item for item in part.children if item.kind == "fixity")


def elaborate(text, filename="Main.hs", sources=None, headers=None):
    """The program of one main module.

    `sources` maps the names of further modules to (text, filename), and
    `headers` the names of the files that CPP includes to their texts.
    """
    elaborator = Elaborator(dict(sources or {}), headers)
    return elaborator.program(elaborator.load_text(text, filename, "Main", None))


__all__ = ("Synonym", "Polymorphic", "elaborate")
