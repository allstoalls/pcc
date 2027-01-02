"""TypeScript source as PCC IR, through the shared functional layer.

`compile_source` parses the text, removes the types, binds the names and
lowers the module and the routines of the runtime that it needs. Nothing here
checks types: a program means what JavaScript gives it after its types are
removed. What cannot be compiled is a SourceError at its position.
"""
import itertools
import struct
import sys

from pcc.ir.functional import Call, Global, If, Int, Lambda, Make, Program, Special, Switch, Text, Var, compile_program

from ..source_tree import Position
from . import builtins, runtime, tree
from .blocks import (
    BIGINT, BUILD, CELL, FUNCTION, KEY, MISSING, NOTHING, OBJECT_PROTOTYPE, SYMBOL, TEST, TUPLE, UNDEFINED, UNREADY, Block,
    number_of, text_of,
)
from .class_lowering import ClassLowering
from .module_paths import is_commonjs
from .modules import load_files
from .names import unsupported
from .resolution_statements import resolve, resolve_files
from .runtime_lowering import RuntimeLowering
from .statement_lowering import Frame
from .statements import parse_source


def text_hash(data):
    """The number by which `known_key` finds the name of a property."""
    value = 0
    for byte in data:
        value = value * 31 + byte & 0x3fffffff
    return value


class ProgramTerms:
    """The definitions of one program: its own, and those of the runtime that it needs."""

    def __init__(self, traits, target):
        self.target = target
        self.defined, self.catches, self.closes = traits.defined, traits.catches, traits.closes
        self.globals, self.bigints = traits.globals, traits.bigints
        self.codes = {}        # Binding of a known function inside of another -> the term that names its code
        self.names = {}        # Binding at the top of the module -> the name of its global
        self.keys = {}         # name of a property -> its number
        self.symbols = set()   # Numbers of the symbols of the language that the program mentions.
        self.values = []       # (prefix of its members, global, standard names) of objects of the library
        self.texts = set()     # Strings in the program that can be the names of properties.
        self.infos = {}        # (name, length, kind) of a function -> its number
        self.sources = {}      # SourceText -> its number
        self.places = []       # (number of the source, start, end) of the functions with a text
        self.privates = {}     # number of a private name -> its spelling
        self.definitions = []  # Of the module being lowered.
        self.library = []      # Values of the standard library.
        self.known = set()     # Names of routines and values that are defined or will be.
        self.pending = []      # Routines to lower.
        self.routines = []
        self.classes = {}
        self.serial = 0

    def define(self, name, term):
        self.definitions.append((name, term))

    def global_name(self, binding):
        if binding not in self.names:
            self.serial += 1
            self.names[binding] = f"{binding.name}.global{self.serial}"
        return self.names[binding]

    def code(self, binding):
        """The code of a known function."""
        if binding.outermost:
            return Global(self.global_name(binding) + ".code")
        return self.codes[binding]

    def key(self, name):
        return self.keys.setdefault(name, len(self.keys))

    def info(self, name, length, kind="", text=None):
        """Name, `length`, kind and text of a function in one integer. The kind is that of an unusual one."""
        number = self.infos.setdefault((name, length, kind), len(self.infos)) * 256 + min(length, 255)
        if text is not None:
            source, start, end = text
            self.places.append((self.sources.setdefault(source, len(self.sources)), start, end))
            number += len(self.places) << 40
        return number

    # The runtime.

    def need(self, name):
        if name not in self.known:
            self.known.add(name)
            if name in ("system_seal", "system_common"):
                self.symbols.add(4)  # Namespaces have a `Symbol.toStringTag`.
            if name == "identity_counter":
                self.library.append((name, Make(CELL, (Int(0),))))
            elif name == "random_state":
                self.library.append((name, Make(CELL, (Int(0),) * 4)))
            elif name == "global_object":
                self.library.append((name, self.call("new_object", OBJECT_PROTOTYPE)))
            elif name in ("symbol_registry", "end_calls"):
                self.library.append((name, self.call("new_list")))
            elif name == "job_queue":
                self.library.append((name, Make(TUPLE, (self.call("new_list"), Int(0), self.call("new_list"), UNDEFINED))))
            elif name not in runtime.GENERATED:
                self.pending.append(name)

    def proxies(self):
        """Whether the program can make a Proxy. Nothing asks before all of its files are lowered."""
        return "Proxy" in self.classes or "Proxy" in self.keys

    def bigint(self, value):
        """The object of a bigint literal, which is made once."""
        name = f"bigint {value}"
        if name not in self.known:
            self.known.add(name)
            held = Int(value) if abs(value) < 1 << 61 else Text(
                value.to_bytes(value.bit_length() // 8 + 1, "little", signed=True))
            self.library.append((name, Make(BIGINT, (held,))))
        return name

    def library_function(self, path):
        """The function object of a function or method of the standard library."""
        if path in builtins.VALUE_FUNCTIONS:
            return self.library_value(path)
        if path not in self.known:
            self.known.add(path)
            routine, kind, length = builtins.function(path)
            self.need(routine)
            info = self.info(path[path.index("["):] if "[" in path else path.split(".")[-1], length)
            self.library.append((path, Make(FUNCTION, (Global(routine), Int(kind), Int(info), UNDEFINED))))
        return path

    def library_value(self, name):
        """A function of the standard library with its members, or one of its objects such as Math."""
        members = "members of " + name
        if members not in self.known:
            self.known.add(members)
            self.values.append((name, members, builtins.STATIC_MEMBERS[name]))
            above = OBJECT_PROTOTYPE if name in builtins.OBJECTS else Special(1)
            self.library.append((members, self.call("new_members", above)))
            if name not in builtins.OBJECTS:
                routine, kind, length = builtins.function(name)
                self.need(routine)
                self.library.append((name, Make(FUNCTION, (Global(routine), Int(kind), Int(self.info(
                    name, length)), Global(members)))))
        return members if name in builtins.OBJECTS else name

    def library_prototype(self, name):
        """The prototype of a kind of values. Only reflection sees it, the values find their methods in tables."""
        members = name + ".prototype"
        if members not in self.known:
            self.known.add(members)
            kind = next(kind for kind, other in builtins.PROTOTYPES.items() if other == name)
            self.values.append((members, members, builtins.STANDARD_MEMBERS[kind]))
            self.library.append((members, self.call("new_members", Special(1) if name == "Object" else
                                                    OBJECT_PROTOTYPE)))
        return members

    def library_members(self):
        """The members of the library objects in use that have a name in the program."""
        result, done = [], 0
        while done < len(self.values):
            prefix, holder, standard = self.values[done]
            done += 1
            name = prefix.split(".")[0]
            for member, number in list(self.keys.items()):
                path, value = f"{prefix}.{member}", None
                if path in builtins.VALUES:
                    value = number_of(builtins.VALUES[path]).term
                elif path in builtins.SYMBOLS:
                    value = Special(SYMBOL, builtins.SYMBOLS[path])
                elif member == "constructor" and prefix != name:
                    value = Global(self.library_value(name))
                elif member == "prototype" and prefix in builtins.VALUE_FUNCTIONS:
                    value = Global(self.library_prototype(name))
                elif builtins.function(path) is not None:
                    value = Global(self.library_function(path))
                elif member in standard:
                    result.append((None, self.call("absent_value", Global(holder), Special(KEY, number), text_of(path))))
                if value is not None:
                    result.append((None, self.call("insert", Global(holder), Special(KEY, number), value)))
            if prefix != name and 0 in self.symbols:
                for kind, path in builtins.ITERATION.items():
                    if builtins.PROTOTYPES[kind] == name:
                        result.append((None, self.call("insert", Global(holder), Special(SYMBOL, 0), Global(
                            self.library_function(path)))))
            if prefix == "Function.prototype" and 2 in self.symbols:
                path = self.library_function("Function.prototype.[Symbol.hasInstance]")
                result.append((None, self.call("insert", Global(holder), Special(SYMBOL, 2), Global(path))))
            if prefix == name:
                for key, routines in ((BUILD, builtins.CONSTRUCTORS), (TEST, builtins.INSTANCES)):
                    if name in routines:
                        self.need(routines[name])
                        result.append((None, self.call("insert", Global(holder), key, Make(FUNCTION, (
                            Global(routines[name]), Int(0), Int(0), UNDEFINED)))))
            if prefix in builtins.TAGS:
                result.append((None, self.call("insert", Global(holder), Special(SYMBOL, 4), text_of(
                    builtins.TAGS[prefix]))))
            rest = " ".join(item for item in standard if item not in self.keys)
            result.append((None, self.call("finish_members", Global(holder), text_of(f"{prefix}. {rest} "), Int(
                256 if name == "console" else 64 if prefix != name else 0))))
        return result

    def library_class(self, name):
        """A class of the standard library that is written in TypeScript."""
        if name not in self.classes:
            if name == "Proxy":
                self.symbols.add(0)  # A loop asks for the method `Symbol.iterator` of what is behind it.
            module = resolve(parse_source(runtime.class_source(name), f"<{name}>"))
            saved, self.definitions = self.definitions, []
            # The parent of another error class comes first.
            lowering = ModuleLowering(self, library=True)
            lowering.begin_module(module)
            lowering.run_module(module)
            binding = next(binding for binding in module.bindings if binding.name == name)
            self.classes[name] = self.global_name(binding)
            self.library += self.definitions
            self.library.append((None, self.call("mark_class", Global(self.classes[name]), Int(
                builtins.CLASS_KINDS.get(name, 3 if name.endswith("Array") else 0)))))
            self.definitions = saved
        return self.classes[name]

    def finish(self):
        """Lower the routines in demand, until the tables of names need no further one."""
        for name in sorted(self.texts & builtins.STANDARD_NAMES):
            self.key(name)
        if "Symbol" in self.known:
            self.symbols.update(number for path, number in builtins.SYMBOLS.items() if path.split(".")[1] in self.keys)
        while True:
            while self.pending:
                name = self.pending.pop()
                function = runtime.routine(name)
                self.routines.append((name, RuntimeLowering(self).routine(function)))
            sizes = len(self.keys), len(self.infos), len(self.library), len(self.values)
            tables, late = self.tables(), self.standard_globals() + self.library_members()
            if not self.pending and sizes == (len(self.keys), len(self.infos), len(self.library), len(self.values)):
                return [*self.routines, *tables, *self.library, *late, *self.definitions]

    def standard_globals(self):
        """The properties of the global object that the language or Node defines, if the program mentions them."""
        if "global_object" not in self.known:
            return []
        result = []
        for name in list(self.keys):
            if name in self.globals or name not in builtins.KNOWN and name not in builtins.HOST:
                continue
            target = Global("global_object"), Special(KEY, self.keys[name])
            if name in builtins.CLASSES:
                result.append((None, self.call("define_hidden", *target, Global(self.library_class(name)))))
            elif name in builtins.OBJECTS:
                result.append((None, self.call("define_hidden", *target, Global(self.library_value(name)))))
            elif name in builtins.FUNCTIONS:
                result.append((None, self.call("define_hidden", *target, Global(self.library_function(name)))))
            elif name in builtins.VALUES:
                result.append((None, self.call("define_hidden", *target, number_of(builtins.VALUES[name]).term)))
            elif name == "globalThis":
                result.append((None, self.call("define_hidden", *target, target[0])))
            else:
                result.append((None, self.call("absent_global", *target, text_of(name))))
        return result

    # Tables that depend on the names in the program.

    def tables(self):
        result = [
            ("key_text", Lambda(("id",), Switch(Var("id"), tuple(
                (("int", number), text_of(name)) for name, number in self.keys.items()), text_of("")))),
            ("known_key", self.known_key()),
            ("function_name", Lambda(("id",), Switch(Var("id"), tuple(
                (("int", number), text_of(name)) for (name, _, _), number in self.infos.items()), text_of("")))),
            ("function_kind", Lambda(("id",), Switch(Var("id"), tuple(
                (("int", number), text_of(kind)) for (_, _, kind), number in self.infos.items()
                if kind not in ("", "constructor")), text_of("Function")))),
            ("function_constructs", Lambda(("id",), Switch(Var("id"), tuple(
                (("int", number), Int(1)) for (_, _, kind), number in self.infos.items() if kind == "constructor"),
                Int(0)))),
            *self.source_tables(),
            ("constructor_key", Special(KEY, self.keys["constructor"]) if "constructor" in self.keys else MISSING),
            ("private_name", Lambda(("id",), Switch(Var("id"), tuple(
                (("int", number), text_of(name)) for number, name in self.privates.items()), text_of("")))),
        ]
        for kind, members in builtins.MEMBERS.items():
            name = kind + "_member"
            cases, prototype = [], builtins.PROTOTYPES[kind]
            if name in self.known:
                if "constructor" in self.keys and prototype in builtins.VALUE_FUNCTIONS:
                    cases.append((("special", KEY, self.keys["constructor"]), Global(self.library_value(prototype))))
                for member in list(self.keys):
                    if member in members:
                        path = f"{builtins.PROTOTYPES[kind]}.prototype.{member}"
                        cases.append((("special", KEY, self.keys[member]), Global(self.library_function(path))))
                if kind == "function" and 2 in self.symbols:
                    path = self.library_function("Function.prototype.[Symbol.hasInstance]")
                    cases.append((("special", SYMBOL, 2), Global(path)))
                if 0 in self.symbols and kind in builtins.ITERATION:
                    path = self.library_function(builtins.ITERATION[kind])
                    cases.append((("special", SYMBOL, 0), Global(path)))
            # The other names that JavaScript defines here must not look undefined.
            known = {key for key, _ in cases}
            for member in sorted(set(builtins.STANDARD_MEMBERS[kind]) - set(members)):
                if member in self.keys and ("special", KEY, self.keys[member]) not in known:
                    cases.append((("special", KEY, self.keys[member]), self.call(
                        "absent", text_of(member), text_of(prototype))))
            # A text that the program makes can also be a name that is here, but not in the program.
            missing = " ".join(item for item in builtins.STANDARD_MEMBERS[kind]
                               if item not in members or item not in self.keys)
            self.need("absent_member")
            result.append((name, Lambda(("key",), Switch(Var("key"), tuple(cases), self.call(
                "absent_member", Var("key"), text_of(f" {missing} "), text_of(builtins.PROTOTYPES[kind]))))))
        return result

    def source_tables(self):
        """The files with functions, whose characters have one byte if all fit, and where each function stands."""
        if "function_to_text" not in self.known:
            return []
        texts, places = [], []
        for source in self.sources:
            wide = any(character > "\xff" for character in source.text)
            texts.append((text_of(source.text) if wide else Text(source.text.encode("latin-1")), wide))
        for number, start, end in self.places:
            wide = texts[number][1]
            if wide:
                text = next(source for source in itertools.islice(self.sources, number, None)).text
                start, end = (len(text_of(text[:offset]).data) // 2 for offset in (start, end))
            places.append(struct.pack(">III", number * 2 + wide, start, end))
        return [("function_places", Text(b"".join(places))), ("source_text", Lambda(("id",), Switch(Var("id"), tuple(
            (("int", number), text) for number, (text, _) in enumerate(texts)), text_of(""))))]

    def call(self, name, *arguments):
        self.need(name)
        return Call(Global(name), arguments)

    def known_key(self):
        """(hash, text) -> the constant of a name in the program, or the text itself."""
        groups = {}
        for name, number in self.keys.items():
            data = text_of(name).data
            groups.setdefault(text_hash(data), []).append((data, number))
        if "constructor" not in self.keys:
            # A name that the program computes. The prototypes have no such property yet.
            groups.setdefault(text_hash(text_of("constructor").data), []).append((text_of("constructor").data, None))
        cases = []
        for value, group in groups.items():
            term = Var("text")
            for data, number in group:
                key = Special(KEY, number) if number is not None else self.call(
                    "unsupported", text_of("computed-constructor: the computed name 'constructor'"))
                term = If(self.call("text_equal", Var("text"), Text(data)), key, term)
            cases.append((("int", value), term))
        return Lambda(("hash", "text"), Switch(Var("hash"), tuple(cases), Var("text")))


class ModuleLowering(ClassLowering):
    """The top level of a file, whose variables are globals of the layer."""

    def __init__(self, program, library=False):
        self.program = program
        self.library = library
        self.block, self.names, self.this, self.home = Block(), {}, NOTHING, None
        self.frame, self.landings, self.around, self.ends_function = Frame(), {}, frozenset(), False
        self.celled = frozenset()
        self.initialize = None

    # Names of the layer are unique in the whole program, so library classes can share its counter.

    @property
    def serial(self):
        return self.program.serial

    @serial.setter
    def serial(self, value):
        self.program.serial = value

    def begin_module(self, module):
        """What exists before any statement runs: cells, and the functions of the file."""
        for binding in module.bindings:
            storage = self.storage(binding)
            if storage == "global cell":
                first = UNDEFINED if binding.kind == "var" else UNREADY
                self.program.define(self.program.global_name(binding), Make(CELL, (first,)))
            elif binding.kind == "var":
                self.program.define(self.program.global_name(binding), UNDEFINED)
        for statement in module.statements:
            if isinstance(statement, tree.Functions):
                self.statement(statement)
                self.cut(None)

    def run_module(self, module):
        for statement in module.statements:
            if not isinstance(statement, tree.Functions):
                self.statement(statement)
                self.cut(None)

    def cut(self, name, term=None):
        """End a definition here and begin another one."""
        if name is not None or self.block.steps or self.block.last is not None:
            self.program.define(name, self.block.close(UNDEFINED if term is None else term))
        self.block = Block()

    def store(self, binding, value):
        if binding.outermost and self.storage(binding) == "global value":
            self.cut(self.program.global_name(binding), self.plain(value).term)
        else:
            super().store(binding, value)

    def run_functions(self, node):
        if not node.functions[0][0].outermost:
            super().run_functions(node)
            return
        for binding, function in node.functions:
            if not self.is_known(binding):
                self.store(binding, self.function_value(function))
                continue
            code = self.program.code(binding)
            self.program.define(code.name, self.code(function))
            if binding.valued or binding.checked:
                self.store(binding, self.function_object(code, function))


def lower_source(text, filename, load=None, target=""):
    """The Program of a source text."""
    modules, traits = resolve_files(load_files(text, filename, load))
    program = ProgramTerms(traits, str(target))
    if traits.catches:
        program.need("uncaught")
    lowerings = [(ModuleLowering(program), module) for module in modules]
    for lowering, module in lowerings:
        lowering.begin_module(module)
    for lowering, module in lowerings:
        lowering.run_module(module)
    ends = program.known & {"system_at_end", "pcc:system.atEnd"}
    if traits.promises and not (ends and is_commonjs(filename)):
        program.define(None, program.call("run_jobs"))
    if ends:
        program.define(None, program.call("run_end"))
    return Program(tuple(program.finish()), failure_status=1, uncaught="uncaught" if traits.catches else None)


def compile_source(text, filename, target, load=None):
    """The IR module of a TypeScript file for a target triple. Its entry is `run`.

    `load(name, filename)` gives the (text, filename) of a file that another one imports, or None. Such a
    function is `modules.read_import`, which reads files. Without one an import of a value is an error.
    """
    limit = sys.getrecursionlimit()
    try:
        program = lower_source(text, filename, load, target)
        # What follows an `await` or a `yield` is a function inside of what comes before it.
        sys.setrecursionlimit(max(limit, 30000))
        return compile_program(program, target, name=filename)
    except RecursionError:
        raise unsupported(Position(filename, 1, 1), "nesting-depth", "a program nested this deeply") from None
    finally:
        sys.setrecursionlimit(limit)
