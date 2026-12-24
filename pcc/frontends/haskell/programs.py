"""A Haskell program as a program of the functional layer.

Modules are checked in the order of their imports. The base library is one
module; the standard modules are selections of its names. Only what `main`
needs is lowered.
"""
import sys

from pcc.ir.functional import Call, Global, Int, Program
from pcc.ir.functional.memory import c_address, c_function

from ..inference import Inference
from ..source_tree import Node, SourceError
from . import parse_source, resolve_fixities
from .core import Abstraction, Bang, Binder, Build, Match, Missing, Named, Operation, Variable
from .declarations import Declarations
from .evaluation import apply
from .extensions import DEFAULT_LANGUAGE
from .library import SOURCE, TUPLES
from .library_modules import EXPORTS, MORE
from .library_sources import SOURCES
from .lowering import lower
from .names import ConstructorName, Later, Module, PatternName, Scope, Value, export, import_into, members
from .packages import Options
from .pattern_synonyms import BUILT, functions_of
from .solving import DEFAULTS, Solver
from .strict_syntax import force_patterns
from .types import (
    INTEGER, LIST, STATE, UNIT, ConstructorInfo, DataType, Polymorphic, Synonym, TypeReader, applied, constant, is_state,
    same, spine, text_of, tuple_of, unboxed_of, unsupported,
)

BASE = "Prelude"
# What CPP conditions of libraries ask about: GHC 9.14 with base 4.22, as far as the syntax goes.
MACROS = {
    "__GLASGOW_HASKELL__": "914",
    "MIN_VERSION_base(a,b,c)": "((a) < 4 || (a) == 4 && (b) <= 22)",
    "MIN_VERSION_GLASGOW_HASKELL(a,b,c,d)": "((a) < 9 || (a) == 9 && (b) <= 14)",
}
# The libraries that GHC comes with, as far as sources ask for their versions.
MACROS.update({f"MIN_VERSION_{name}(a,b,c)": "1" for name in (
    "array", "bytestring", "containers", "deepseq", "ghc_prim", "mtl", "pretty", "template_haskell", "text", "transformers")})
# Types that C code knows: the names that the functional layer has for them.
C_KINDS = {
    "Prelude.Int": "u64", "Prelude.Char": "u32", "Prelude.Bool": "u8", "Prelude.Double": "f64", "Prelude.Float": "f32",
    "Data.Word.Word": "u64", "GHC.Prim.Addr#": "address", "GHC.Prim.ByteArray#": "text",
    "GHC.Prim.MutableByteArray#": "text",
    **{f"Data.{module}.{module}{size}": f"{'u' if module == 'Word' or size == 64 else 'i'}{size}"
       for module in ("Word", "Int") for size in (8, 16, 32, 64)},
}
UNSUPPORTED = {"RebindableSyntax": "rebindable-syntax"}  # It would change what a program means.


class Elaborator(Declarations):
    integer = INTEGER

    def __init__(self, sources, headers=None):
        self.headers = headers
        self.inference = Inference()
        self.types = TypeReader(self.inference)
        self.solver = Solver(self.inference, self.fresh)
        self.solver.further = self.larger_tuple
        self.sources = {name: (text, name + ".hs") for name, text in {**SOURCES, **TUPLES}.items()}
        self.sources.update(sources)  # Module name: (text, filename).
        self.modules, self.loading, self.defined = {}, [], {}
        self.globals, self.dictionaries = [], []
        self.used, self.basis = set(), {}
        self.serial = 0
        self.unclear = []  # Arguments whose types were open when they were checked.
        self.fixities, self.module_name, self.extensions = {}, "", frozenset()
        self.root = Scope()
        self.root_types()
        self.base = self.load_text(SOURCE, "Prelude.hs", BASE, None)
        for name, words in EXPORTS.items():
            if name not in sources:
                self.modules[name] = self.selection(name, words)
        for name, (origin, words) in MORE.items():
            if name in self.modules:
                self.more(self.modules[name], origin, words)
        self.root.types[BUILT + "Maybe"] = self.base.types["Maybe"]
        self.types.equal = self.solver.equal = self.base.types["Equal#"]
        self.solver.coercible = self.base.types["Coercible"]
        self.solver.nothing = Named(self.solver.equal.instances[0].name)
        self.modules["Pcc.Base"] = self.base
        self.modules["Prelude"].types["Word"] = Later(lambda: self.load("Data.Word", None).types["Word"])

    # Names ---------------------------------------------------------------

    def all_of(self, module, node):
        """Everything that a module defines, also what it does not export."""
        if module not in self.defined:
            self.load(module, node)
        return self.defined[module]

    def from_module(self, module, name, node):
        """A name that syntax needs from a module that the program may not import."""
        return self.load(module, node).values[name]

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
        # What an action gives: an unboxed pair that needs no word for the state.
        state, a = self.outer_variable(), self.outer_variable()
        self.result = ConstructorInfo(
            "Result", self.unboxed_constructor(2).data, 0, ("tag", 0), (state, a), (), (a,),
            unboxed_of((applied(constant(STATE), state), a)), (False,), short="Result")
        self.constructor_function(self.result)
        values["Result"] = ConstructorName(self.result)

    def tuple_constructor(self, size, whole=tuple_of):
        found = self.tuples.get((size, whole))
        if found is None:
            variables = tuple(self.outer_variable() for _ in range(size))
            name = spine(whole(variables))[0].name
            data = DataType(name, variables)
            found = self.tuples[size, whole] = ConstructorInfo(
                name, data, 0, ("tag", 0), variables, (), variables, whole(variables), (False,) * size, short=name)
            data.constructors = [found]
        return found

    def unboxed_constructor(self, size):
        return self.tuple_constructor(size, unboxed_of)

    def without_states(self, size):
        """The constructor of what is left of an unboxed tuple."""
        return self.result if size == 1 else self.unboxed_constructor(size)

    def constructor_function(self, info):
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

    def more(self, module, origin, words):
        """Names of another module, which is loaded when a program mentions one of them."""
        def later(table, name):
            return Later(lambda: getattr(self.load(origin, None), table)[name])
        for word in words.split():
            word, _, parts = word.rstrip(")").partition("(")
            if word[0].isupper():
                module.types[word] = later("types", word)
            else:
                parts = word
            for name in parts.split(",") if parts else ():
                module.values[name] = later("values", name)

    def larger_tuple(self, item):
        """Load the instances of a tuple of more than seven parts."""
        head = spine(item.types[-1])[0]
        name = getattr(head, "name", "")
        size = len(name) - 1 if isinstance(name, str) and name.startswith("(,") else 0
        name = f"Pcc.Tuple{size}"
        if name not in TUPLES or name in self.modules or name in self.loading:
            return False
        self.load(name, None)
        return True

    def load(self, name, node):
        if name in self.modules:
            return self.modules[name]
        if name in self.loading:
            raise unsupported(node, "a cycle of imports", "import-cycle")
        if name not in self.sources:
            raise unsupported(node, f"the module {name}", "module")
        text, filename, *options = self.sources[name]
        return self.load_text(text, filename, name, node, *options)

    def load_text(self, text, filename, name, node, options=Options()):
        """The module of a text. `options` is what the build description of its package says about it."""
        self.loading.append(name)
        tree = parse_source(text, filename, options.language or DEFAULT_LANGUAGE, options.extensions,
                            {**MACROS, **options.definitions}, options.headers or self.headers)
        if name != BASE and tree.value != name and name != "Main":
            raise SourceError(tree.position, f"the file contains the module {tree.value}")
        module = self.module(tree, name, options.extensions)
        self.loading.pop()
        self.modules[name] = module
        if name in MORE:
            self.more(module, *MORE[name])
        return module

    def module(self, tree, name, given=()):
        parts = {part.kind: part for part in tree.children}
        scope, own = Scope(self.root), Module(name)
        imports = list(parts["imports"].children) if "imports" in parts else []
        loaded = [(item, self.load(item.value, item)) for item in imports]
        pragmas = parts["pragmas"].children if "pragmas" in parts else ()
        extensions = frozenset(given) | {item.value for pragma in pragmas if pragma.kind == "language"
                                         for item in pragma.children}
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
        if "Strict" in extensions:
            force_patterns(declarations)
        self.defined[name] = own.values
        outside = self.solver.wanted, self.solver.givens, self.inference.level
        self.solver.wanted, self.solver.givens, self.inference.level = [], [], 0
        self.declare(declarations, scope, own)
        self.solver.wanted, self.solver.givens, self.inference.level = outside
        self.module_name, self.fixities, self.extensions = saved
        result = Module(name)
        export(result, scope, own, parts.get("exports"), None)
        return result

    def declare(self, nodes, scope, own):
        if self.module_name == BASE:
            self.basis, self.base_types = own.values, own.types
        synonyms, functions, carriers = functions_of(nodes)
        nodes = [*nodes, *carriers]
        derived = self.declare_types(nodes, scope, own)
        if self.module_name == BASE:
            self.solver.typeable, self.solver.describe = own.types["Typeable"], self.describe
        self.solver.defaults = next((tuple(self.types.read(item, scope, {}) for item in node.children)
                                     for node in nodes if node.kind == "default"), DEFAULTS)
        for node in nodes:
            if node.kind == "foreign-import":
                self.foreign(node, scope, own)
        for node in nodes:
            if node.kind == "type-instance":
                self.equation(node, scope)
            elif node.kind == "type-family":
                for item in next((part.children for part in node.children if part.kind == "equations"), ()):
                    self.equation(item, scope)
        instances = [self.read_instance(node, scope) for node in nodes if node.kind == "instance"]
        instances += self.derive(derived, scope, own)
        for short, arity in synonyms.items():
            self.enter_value(own, scope, short, PatternName(self.module_name + "." + short, short, arity, own.values))
        plain = [node for node in nodes if node.kind in ("function", "pattern-binding", "signature")] + functions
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
        for type_, node in self.unclear:
            if is_state(type_):
                raise unsupported(node, "a state whose type is known only later", "late-state")
        self.unclear = []

    def definitions_of(self, nodes, scope):
        return super().definitions(nodes, scope, False, lambda name: self.module_name + "." + name)

    def foreign(self, node, scope, own):
        convention, _, operation = node.value
        name, written = node.children
        scheme, _ = self.types.signature(written, scope)
        if convention != "prim":
            unique = self.module_name + "." + name.value
            self.define(unique, self.c_code(node, (operation or name.value).split(), name.value, scheme.type))
            self.enter_value(own, scope, name.value, Value(unique, scheme))
            return
        parameters, type_ = [], scheme.type
        while getattr(spine(type_)[0], "name", None) == "->" and len(spine(type_)[1]) == 2:
            parameter, type_ = spine(type_)[1]
            parameters.append(self.fresh("world" if is_state(parameter) else "operand"))
        dictionaries = tuple(self.fresh("dictionary") for _ in scheme.context)
        body = Operation(operation, tuple(Variable(item) for item in parameters if not item.startswith("world.")))
        if len(body.arguments) < len(parameters) and not is_state(type_) and operation != "catch":
            found = self.fresh("found")
            body = Match((body,), (((Bang(Binder(found)),), Build(self.result, (Variable(found),))),))
        unique = self.module_name + "." + name.value
        self.define(unique, Abstraction((*dictionaries, *parameters), body) if parameters else body)
        self.enter_value(own, scope, name.value, Value(unique, scheme))

    def c_code(self, node, entity, name, type_):
        """What a C function or the address of something in C code is to the program."""
        words = [item for item in entity if item != "static" and not item.endswith(".h")]
        if entity and entity[0] in ("dynamic", "wrapper", "value"):
            return Missing("a foreign import of this form is not supported yet", node.position, "foreign")
        if words and words[0].startswith("&"):
            return Operation(c_address(words[0][1:] or (words[1:] or [name])[0]), ())
        parameters = []
        while getattr(spine(type_)[0], "name", None) == "->" and len(spine(type_)[1]) == 2:
            parameter, type_ = spine(type_)[1]
            parameters.append(parameter)
        head, arguments = spine(type_)
        action = getattr(head, "name", None) == "Prelude.IO"
        result = arguments[0] if action else type_
        given = c_function(words[0] if words else name, tuple(self.c_kind(item, node) for item in parameters),
                           None if same(result, UNIT) else self.c_kind(result, node))
        names = tuple(self.fresh("operand") for _ in parameters)
        body = Operation(given, tuple(map(Variable, names)))
        if action:
            names, found = (*names, self.fresh("world")), self.fresh("found")
            body = Match((body,), (((Bang(Binder(found)),), Build(self.result, (Variable(found),))),))
        return Abstraction(names, body) if names else body

    def c_kind(self, type_, node):
        """How C code sees a value of the type. A newtype is what it wraps."""
        while True:
            head, arguments = spine(type_)
            kind = C_KINDS.get(getattr(head, "name", None))
            if kind is not None:
                return kind
            inner = self.solver.unwrapped(head, arguments) if hasattr(head, "name") else None
            if inner is None:
                raise unsupported(node, f"the type {text_of(type_)} in a foreign function", "foreign-type")
            type_ = inner

    # The program ----------------------------------------------------------

    def program(self, module):
        """The program that runs `main` of a module."""
        main = module.values.get("main")
        if main is None:
            raise SourceError("the program", "the module Main does not define main")
        result = self.outer_variable()
        self.inference.unify(main.scheme.type, applied(constant("Prelude.IO"), result))
        world = "world.0"
        entry = Abstraction((world,), apply(Named(self.basis["runMain"].name), (Named(main.name), Variable(world))))
        self.define("entry", entry)
        definitions = lower(self.globals, self.dictionaries, self.basis, self.without_states, "entry")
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

    `sources` maps the names of further modules to (text, filename) or to
    (text, filename, `packages.Options`), and `headers` the names of the files
    that CPP includes to their texts.
    """
    elaborator = Elaborator(dict(sources or {}), headers)
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, 100000))  # Every statement of a `do` is inside of the one before it.
    try:
        return elaborator.program(elaborator.load_text(text, filename, "Main", None))
    finally:
        sys.setrecursionlimit(limit)


__all__ = ("Synonym", "Polymorphic", "elaborate")
