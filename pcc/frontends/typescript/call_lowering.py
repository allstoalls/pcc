"""Calls, chains with `?.` and the standard library as terms of the functional layer."""
from pcc.ir.functional import Call, Global, If, Int, Special, Switch
from pcc.ir.functional.memory import c_function
from pcc.ir.stdlib_bindings import PROVIDERS

from ..source_tree import SourceError
from . import builtins, tree
from .blocks import CLASS, FALSE, FUNCTION, NOTHING, PACKED, REGISTERS, SYMBOL, UNDEFINED, Value, number_of, primitive, text_of
from .expression_lowering import ExpressionLowering
from .names import SYSTEM, number_text, unsupported
from .tree import Constant, Name

SYSTEM_CALL = SYSTEM + ".call"
SYSTEM_KINDS = ("i8", "i16", "i32", "i64", "u8", "u16", "u32", "f32", "f64", "address")


class CallLowering(ExpressionLowering):

    # Optional chains.

    def lower_chain(self, node, removed=False):
        """The value of a chain. With `removed` it is that of `delete`, which removes the last member."""
        links, base = [], node.expression
        while isinstance(base, (tree.Property, tree.Call)):
            links.append(base)
            base = base.object if isinstance(base, tree.Property) else base.callee
        links.reverse()
        # What is before the first `?.` is an expression like any other. A call needs the object of its method too.
        start = next(index for index, link in enumerate(links) if link.optional)
        if start and isinstance(links[start], tree.Call) and isinstance(links[start - 1], tree.Property):
            start -= 1
        link = links[start]
        first = self.atom(self.expression(link.object if isinstance(link, tree.Property) else link.callee))
        return self.links(links[start:], first, NOTHING, removed)

    def links(self, links, value, receiver, removed=False):
        """The rest of a chain from an evaluated value, which was read from `receiver`."""
        for index, link in enumerate(links):
            if link.optional:
                rest = tree.Property(link.position, link.object, link.key) if isinstance(link, tree.Property) else \
                    tree.Call(link.position, link.callee, link.arguments)
                return self.select(self.is_nullish(value), lambda: Value(Int(1), "condition") if removed else NOTHING,
                                   lambda: self.links([rest, *links[index + 1:]], value, receiver, removed))
            if removed and index == len(links) - 1:
                return self.let(self.runtime("delete_property", value.term, self.property_key(link.key)), "condition")
            if isinstance(link, tree.Property):
                key = None
                if isinstance(link.key, tree.Expression):
                    key = self.atom(self.expression(link.key)).term
                value, receiver = self.let(self.get_term(link, value.term, key)), value
            else:
                value, receiver = self.call_value(link, value, receiver), NOTHING
        return value

    # Calls.

    def describe(self, node):
        """The callee in a message."""
        if isinstance(node, Name):
            return node.binding.name
        if isinstance(node, tree.GlobalName):
            return node.name
        if isinstance(node, tree.This):
            return "this"
        if isinstance(node, tree.Property):
            holder = self.describe(node.object)
            if isinstance(node.key, tree.PrivateName):
                return holder + "." + node.key.name
            if isinstance(node.key, Constant) and isinstance(node.key.value, str) or isinstance(node.key, str):
                return holder + "." + (node.key if isinstance(node.key, str) else node.key.value)
            return f"{holder}[{self.describe(node.key)}]"
        if isinstance(node, Constant):
            return self.describe_constant(node.value)
        if isinstance(node, tree.Call):
            return self.describe(node.callee) + "(...)"
        if isinstance(node, tree.Chain):
            return self.describe(node.expression)
        if isinstance(node, tree.Sequence):
            return "(" + " , ".join(self.describe(item) for item in node.items) + ")"
        return "(intermediate value)"

    def describe_constant(self, value):
        if value is tree.UNDEFINED:
            return "undefined"
        if value is None or isinstance(value, bool):
            return "null" if value is None else str(value).lower()
        return number_text(value) if isinstance(value, float) else f'"{value}"'

    def arguments(self, nodes):
        """(atoms, None), or (None, an array of the layer) if there is a spread."""
        if not any(isinstance(node, tree.Spread) for node in nodes):
            return self.atoms(nodes), None
        array = self.lower_arrayliteral(tree.ArrayLiteral(None, nodes))
        return None, self.let(self.runtime("exact_elements", array.term)).term

    def passed(self, name, first, nodes):
        """A call of the routine `name0` to `name3`, or `name_packed` for more arguments or a spread."""
        return self.passed_atoms(name, first, *self.arguments(nodes))

    def passed_atoms(self, name, first, atoms, packed):
        if atoms is not None and len(atoms) <= REGISTERS:
            return self.runtime(name + str(len(atoms)), *first, *atoms)
        if packed is None:
            packed = self.raw_array(atoms)
        return self.runtime(name + "_packed", *first, packed)

    def call_value(self, node, function, receiver):
        """Call an evaluated function. It must be one only after the arguments are evaluated."""
        atoms, packed = self.arguments(node.arguments)
        if atoms is not None and len(atoms) > REGISTERS:
            atoms, packed = None, self.raw_array(atoms)
        call = self.passed_atoms("call", (function.term, receiver.term), atoms, packed)
        of_class = self.passed_atoms("class_call", (function.term,), atoms, packed)
        failure = self.runtime("not_callable", function.term, text_of(self.describe(node.callee)))
        return self.let(Switch(function.term, ((("tag", FUNCTION), call), (("tag", CLASS), of_class)), failure))

    def lower_call(self, node):
        callee = node.callee
        if isinstance(callee, Name) and self.is_known(callee.binding):
            return self.call_known(node, callee)
        found = self.builtin_path(callee)
        if found is not None:
            return self.builtin_call(node, found)
        if isinstance(callee, tree.Property):
            self.check_method(callee)
            place = self.place(callee)
            return self.call_value(node, self.let(self.get_term(callee, *place)), Value(place[0]))
        receiver = self.this if isinstance(callee, tree.SuperProperty) else NOTHING
        return self.call_value(node, self.atom(self.expression(callee)), receiver)

    def call_known(self, node, callee):
        """Call a function of the program by its code."""
        binding = callee.binding
        if callee.unready or callee.early:
            self.read(callee)
        code = self.program.code(binding)
        return self.let(self.call_code(code, binding.code, UNDEFINED, node.arguments))

    def call_code(self, code, function, this, nodes):
        atoms, packed = self.arguments(nodes)
        kind = self.kind_of(function)
        if kind == PACKED:
            return Call(code, (this, self.raw_array(atoms) if packed is None else packed))
        if atoms is None:
            atoms = [self.let(self.runtime("argument", packed, Int(index))).term for index in range(kind)]
        return Call(code, (this, *(atoms + [UNDEFINED] * kind)[:kind]))

    def kind_of(self, function):
        """How the code takes its arguments: their number, or PACKED."""
        if function.rest is not None or function.arguments is not None or len(function.parameters) > REGISTERS:
            return PACKED
        return len(function.parameters)

    def lower_new(self, node):
        if isinstance(node.callee, tree.GlobalName) and node.callee.name not in builtins.CLASSES and \
                not self.is_program_global(node.callee):
            return self.builtin_new(node)
        callee = self.atom(self.expression(node.callee))
        call = self.passed("construct", (callee.term,), node.arguments)
        failure = self.runtime("not_constructor", callee.term, text_of(self.describe(node.callee)))
        function = If(self.runtime("constructs", callee.term), call, failure)
        return self.let(Switch(callee.term, ((("tag", CLASS), call), (("tag", FUNCTION), function)), failure))

    # The standard library.

    def builtin_path(self, node):
        """`Math.floor` for a member of an object of the standard library, `parseInt` for a function, or None."""
        names = []
        while isinstance(node, tree.Property) and isinstance(node.key, str) and not node.optional:
            names.append(node.key)
            node = node.object
        if not isinstance(node, tree.GlobalName) or node.name in self.program.globals:
            return None
        names.append(node.name)
        names.reverse()
        path = ".".join(names)
        if path == SYSTEM_CALL or path in builtins.VALUES or path in builtins.SYMBOLS or builtins.function(path) is not None or \
                self.library and path.startswith("$"):
            return path
        for count in range(2, len(names)):
            part = ".".join(names[:count])
            if part in builtins.VALUES or builtins.function(part) is not None:
                return None  # A property of this value.
        if names[1:] and node.name in builtins.STATIC_MEMBERS or node.name in builtins.CLASSES:
            if names[1:] and (names[1] not in builtins.STATIC_MEMBERS.get(node.name, ()) or names[1] in
                              builtins.CLASS_MEMBERS.get(node.name, ())):
                return None  # A property of the value with this name.
        if names[1:] and (node.name in builtins.NAMESPACES or node.name in builtins.CLASSES):
            raise unsupported(node.position, "builtin", f"'{path}'")
        return None

    def builtin_value(self, node, path):
        if path in builtins.VALUES:
            return number_of(builtins.VALUES[path])
        if path in builtins.SYMBOLS:
            self.program.symbols.add(builtins.SYMBOLS[path])
            return Value(Special(SYMBOL, builtins.SYMBOLS[path]))
        return Value(Global(self.program.library_function(path)))

    def builtin_call(self, node, path):
        if path.startswith("$"):
            return self.let(self.runtime(path[1:], *self.atoms(node.arguments)))
        if path == SYSTEM_CALL:
            return self.system_call(node)
        if path not in builtins.FUNCTIONS:
            raise unsupported(node.position, "builtin", f"a call of '{path}'")
        routine, kind, result = builtins.FUNCTIONS[path]
        atoms, packed = self.arguments(node.arguments)
        if kind == PACKED:
            array = self.raw_array(atoms) if packed is None else packed
            return self.let(self.runtime(routine, UNDEFINED, array), result)
        if atoms is None:
            atoms = [self.let(self.runtime("argument", packed, Int(index))).term for index in range(kind)]
        return self.let(self.runtime(routine, UNDEFINED, *(atoms + [UNDEFINED] * kind)[:kind]), result)

    def system_call(self, node):
        """A call of a function of C. The kinds of its parameters and its result are texts in the source."""
        texts = [item.value if isinstance(item, Constant) else None for item in node.arguments[:3]]
        if len(texts) < 3 or not all(isinstance(text, str) for text in texts):
            raise SourceError(node.position, "the name and the kinds of a function of C must be texts")
        if any(system in self.program.target for system in ("windows", "wasm")):
            raise unsupported(node.position, "system", f"'{texts[0]}' of the C library on this system")
        kinds = tuple(texts[1].split(",")) if texts[1] else ()
        spec = PROVIDERS.get(texts[0])
        if spec is not None:
            expected = tuple("bytes" if arg.endswith("_bytes") else arg for arg in spec.arguments)
            if kinds != expected or texts[2] != ("" if spec.result == "void" else spec.result):
                raise SourceError(node.position, f"incompatible standard library ABI for '{spec.symbol}'")
        for kind in (*kinds, *([texts[2]] if texts[2] else [])):
            if kind not in SYSTEM_KINDS and (kind not in ("bytes", "...") or kind == texts[2]):
                raise SourceError(node.position, f"a function of C has no '{kind}'")
        passed, values = [kind for kind in kinds if kind != "..."], node.arguments[3:]
        if len(passed) != len(values) or any(isinstance(value, tree.Spread) for value in values):
            raise SourceError(node.position, f"'{texts[0]}' takes {len(passed)} values")
        atoms, holders = [], []
        given = [self.plain(self.expression(value)).term for value in values]
        for kind, value in zip(passed, given):
            if kind == "bytes":
                holders.append(self.let(self.runtime("system_holder", value)).term)
                atoms.append(self.let(self.runtime("system_address", value, holders[-1])).term)
            else:
                atoms.append(self.let(self.runtime("system_float" if kind in ("f32", "f64") else "system_whole", value)).term)
        operation = c_function(texts[0], tuple("address" if kind == "bytes" else kind for kind in kinds), texts[2] or None)
        found = self.let(primitive(operation, *atoms))
        for holder in holders:
            self.do(self.runtime("system_keep", holder))
        if not texts[2]:
            return NOTHING
        return self.let(self.runtime("number" if texts[2] in ("f32", "f64") else "from_integer", found.term), "number")

    def builtin_new(self, node):
        name = node.callee.name
        if name not in builtins.CONSTRUCTORS:
            raise unsupported(node.position, "builtin", f"'new {name}'")
        atoms, packed = self.arguments(node.arguments)
        return self.let(self.runtime(builtins.CONSTRUCTORS[name],
                                     self.raw_array(atoms) if packed is None else packed))

    def builtin_instance(self, node):
        name = node.right.name
        value = self.atom(self.expression(node.left))
        if name in builtins.CLASSES:
            return self.operate("instanceof", value, self.expression(node.right))
        if name in builtins.WRAPPERS:
            return Value(FALSE, "boolean")
        if name not in builtins.INSTANCES:
            raise unsupported(node.position, "builtin", f"'instanceof {name}'")
        return self.let(self.runtime(builtins.INSTANCES[name], value.term), "condition")

    def text_key(self, key):
        return number_text(key) if isinstance(key, float) else key
