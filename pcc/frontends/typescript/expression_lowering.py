"""Expressions as terms of the functional layer.

Every operation that can have an effect, or see one, is bound to a name where
it stands. So the order of the bindings is the order of the evaluation, and a
variable that a program assigns is a new name for its new value.
"""
from pcc.ir.functional import Float, Global, If, Int, Make, Special, Switch, Text

from . import builtins, tree
from .blocks import (
    FALSE, HOLE, MISSING, NOTHING, NULL, OBJECT, OBJECT_PROTOTYPE, TRUE, UNDEFINED, Value, is_atom, negated, number_of,
    primitive, text_of,
)
from .names import SYSTEM, unsupported
from .tree import Constant, Name
from .variable_lowering import VariableLowering

# operator -> (routine, kind of the result)
OPERATORS = {
    "+": ("add", None), "-": ("subtract", "number"), "*": ("multiply", "number"), "/": ("divide", "number"),
    "%": ("remainder", "number"), "**": ("power", "number"), "&": ("bit_and", "integer"), "|": ("bit_or", "integer"),
    "^": ("bit_xor", "integer"), "<<": ("shift_left", "integer"), ">>": ("shift_right", "integer"),
    ">>>": ("shift_right_logical", "integer"), "<": ("less", "condition"), "<=": ("less_equal", "condition"),
    ">": ("greater", "condition"), ">=": ("greater_equal", "condition"), "==": ("loosely_equal", "condition"),
    "===": ("strictly_equal", "condition"), "instanceof": ("instance_of", "condition"),
}
NEGATED = {"!=": "==", "!==": "==="}


class ExpressionLowering(VariableLowering):

    # Expressions.

    def expression(self, node):
        return getattr(self, "lower_" + type(node).__name__.lower())(node)

    def effect(self, node):
        """Evaluate an expression whose value nobody uses."""
        if isinstance(node, tree.Update):
            self.update(node, False)
            return
        value = self.expression(node)
        if not is_atom(value.term) and not isinstance(value.term, (Text, Float, Global)):
            self.do(value.term)

    def lower_constant(self, node):
        value = node.value
        if value is tree.UNDEFINED:
            return NOTHING
        if value is None:
            return Value(NULL)
        if isinstance(value, bool):
            return Value(TRUE if value else FALSE, "boolean")
        if isinstance(value, str):
            if not self.library and len(value) < 40:
                self.program.texts.add(value)
            return Value(text_of(value), "string")
        if isinstance(value, int):
            return Value(Global(self.program.bigint(value)))
        return number_of(value)

    def lower_name(self, node):
        return self.read(node)

    def lower_globalname(self, node):
        if node.name == "globalThis":
            self.program.need("global_object")
            return Value(Global("global_object"))
        if node.name.startswith(SYSTEM):
            return self.system_value(node)
        if self.is_program_global(node):
            return self.let(self.runtime("get_member" if node.member else "get_global", self.key(node.name)))
        if node.name in builtins.VALUES:
            return number_of(builtins.VALUES[node.name])
        if node.name in builtins.CLASSES or self.library and node.name == "TypedArray":
            return Value(Global(self.program.library_class(node.name)))
        if node.name in builtins.OBJECTS:
            return Value(Global(self.program.library_value(node.name)))
        if node.name in builtins.FUNCTIONS:
            return Value(Global(self.program.library_function(node.name)))
        raise unsupported(node.position, "global", f"the global '{node.name}'")

    def system_value(self, node):
        """Something of `pcc:system` that is not called on the spot."""
        name = node.name.removeprefix(SYSTEM + ".")
        target = self.program.target
        if name == "platform":
            system = ("win32" if "windows" in target else "darwin" if "apple" in target or "darwin" in target
                      else "linux" if "linux" in target else "unknown")
            return Value(text_of(system), "string")
        if name == "arch":
            return Value(text_of("arm64" if target.startswith(("arm64", "aarch64")) else "x64"
                                 if target.startswith("x86_64") else target.split("-")[0]), "string")
        if name == "call":
            raise unsupported(node.position, "system", "a use of 'call' other than a call")
        return Value(Global(self.program.library_function(node.name)))

    def is_program_global(self, node):
        """Whether the value is a property of the global object that only the running program knows."""
        name = node.name
        if self.library:
            return False
        return name in self.program.globals or name not in builtins.KNOWN and name not in builtins.HOST

    def lower_this(self, node):
        return self.this

    def lower_template(self, node):
        value = Value(text_of(node.texts[0]), "string")
        empty = node.texts[0] == ""
        for text, part in zip(node.texts[1:], node.values):
            found = self.expression(part)
            piece = found.term if found.kind == "string" else self.runtime("to_text", self.plain(found).term)
            value = self.let(piece if empty else self.runtime("concat", value.term, piece), "string")
            empty = False
            if text:
                value = self.let(self.runtime("concat", value.term, text_of(text)), "string")
        return value

    def lower_sequence(self, node):
        for item in node.items[:-1]:
            self.effect(item)
        return self.expression(node.items[-1])

    def lower_conditional(self, node):
        return self.select(self.test(node.test), lambda: self.settled(node.yes), lambda: self.settled(node.no))

    def settled(self, node):
        """The value of a branch, bound inside of it if it has an effect."""
        return self.expression(node)

    def lower_logical(self, node):
        if node.operator != "??":
            left = self.expression(node.left)
            if left.kind in ("condition", "boolean"):
                test = self.truth(left)
                keep = Value(Int(1 if node.operator == "||" else 0), "condition")
                both = (lambda: self.expression(node.right), lambda: keep)
                return self.select(test, *(both if node.operator == "&&" else both[::-1]))
            left = self.atom(left)
            both = (lambda: self.expression(node.right), lambda: left)
            return self.select(self.truth(left), *(both if node.operator == "&&" else both[::-1]))
        left = self.atom(self.expression(node.left))
        return self.select(self.is_nullish(left), lambda: self.expression(node.right), lambda: left)

    def is_nullish(self, value):
        return Switch(value.term, ((("special", 0, 0), Int(1)), (("special", 1, 0), Int(1))), Int(0))

    def lower_unary(self, node):
        operator = node.operator
        if operator == "!":
            return Value(negated(self.test(node.operand)), "condition")
        if operator == "typeof":
            if isinstance(node.operand, tree.GlobalName) and self.is_program_global(node.operand):
                return self.let(self.runtime("type_name", self.runtime("get_member", self.key(node.operand.name))),
                                "string")
            return self.let(self.runtime("type_name", self.term(node.operand)), "string")
        if operator == "void":
            self.effect(node.operand)
            return NOTHING
        if operator == "delete":
            return self.delete(node)
        if operator == "-" and isinstance(node.operand, Constant) and isinstance(node.operand.value, float):
            return number_of(-node.operand.value)
        value = self.expression(node.operand)
        if operator == "+":
            return value if value.kind in ("integer", "number") else self.let(
                self.runtime("to_number", self.plain(value).term), "number")
        name, kind = ("negate", "number") if operator == "-" else ("bit_not", "integer")
        return self.let(self.runtime(name, self.plain(value).term), None if self.may_be_bigint(value) else kind)

    def delete(self, node):
        target = node.operand
        if isinstance(target, tree.Chain) and isinstance(target.expression, tree.Property):
            return self.lower_chain(target, True)
        if not isinstance(target, tree.Property):
            raise unsupported(node.position, "delete", "'delete' of this expression")
        holder = self.atom(self.expression(target.object))
        return self.let(self.runtime("delete_property", holder.term, self.property_key(target.key)), "condition")

    def lower_binary(self, node):
        operator = node.operator
        if operator == "in":
            if isinstance(node.left, tree.PrivateName):
                holder = self.term(node.right)
                return self.let(self.runtime("has_private", holder, self.private(node.left)), "condition")
            key = self.atom(self.expression(node.left))
            return self.let(self.runtime("has_property", self.term(node.right), self.runtime(
                "to_key", key.term)), "condition")
        if operator == "instanceof" and isinstance(node.right, tree.GlobalName) and \
                not self.is_program_global(node.right):
            return self.builtin_instance(node)
        left = self.atom(self.expression(node.left))
        right = self.plain(self.expression(node.right))
        return self.operate(operator, left, right)

    def operate(self, operator, left, right):
        """A binary operation on values that are evaluated."""
        if operator in NEGATED:
            return Value(negated(self.operate(NEGATED[operator], left, right).term), "condition")
        if operator == "===":
            same = Value(primitive("same_word", left.term, right.term), "condition")
            if left.kind == right.kind == "string":
                return self.let(self.runtime("text_equal", left.term, right.term), "condition")
            if left.kind == right.kind == "integer":
                return same
            for one, other in ((left, right), (right, left)):
                # Such a constant has only one form, and so has every number but zero.
                if isinstance(one.term, Special) or one.kind == "boolean":
                    return same
                if isinstance(one.term, Int) and one.term.value:
                    return same
                if isinstance(one.term, Int):
                    zero = primitive("float_equal", other.term, Float(0.0))
                    zero = Switch(other.term, ((("tag", -3), zero),), Int(0))
                    return self.let(If(same.term, Int(1), zero), "condition")
        if operator == "+" and left.kind == right.kind == "string":
            return self.let(self.runtime("concat", left.term, right.term), "string")
        name, kind = OPERATORS[operator]
        if operator == "+" and "string" in (left.kind, right.kind):
            kind = "string"
        if self.may_be_bigint(left) and self.may_be_bigint(right) and kind in ("number", "integer") and operator != ">>>":
            kind = None
        if left.kind == right.kind == "integer" and operator in ("<", "<=", ">", ">="):
            return Value(primitive(name, left.term, right.term), "condition")
        return self.let(self.runtime(name, left.term, right.term), kind)

    def may_be_bigint(self, value):
        return self.program.bigints and value.kind is None and not isinstance(value.term, (Int, Float, Special))

    # Assignments.

    def place(self, target):
        """What an assignment needs to know of its target before the value is evaluated."""
        if isinstance(target, tree.Property):
            path = self.builtin_path(target)
            if path is not None and not self.library:
                raise unsupported(target.position, "builtin", f"an assignment to '{path}'")
            holder = self.atom(self.expression(target.object)).term
            if isinstance(target.key, tree.Expression):
                return holder, self.atom(self.expression(target.key)).term
            return holder, None
        if isinstance(target, tree.GlobalName):
            if not self.is_program_global(target):
                raise unsupported(target.position, "global", f"an assignment to the global '{target.name}'")
            self.program.need("global_object")
        return None

    def read_place(self, target, place):
        if isinstance(target, Name):
            return self.atom(self.read(target))
        if isinstance(target, tree.GlobalName):
            return self.atom(self.expression(target))
        return self.let(self.get_term(target, *place))

    def write_place(self, target, place, value, source=None):
        if isinstance(target, Name):
            self.write(target, value)
        elif isinstance(target, tree.Property):
            holder, key = place
            if key is not None:
                self.do(self.runtime("set_index", holder, key, value.term))
            elif isinstance(target.key, tree.PrivateName):
                self.do(self.runtime("set_private", holder, self.private(target.key), value.term))
            else:
                self.do(self.runtime("set", holder, self.key(target.key), value.term))
        elif isinstance(target, tree.GlobalName):
            if target.member:
                self.do(self.runtime("set", Global("global_object"), self.key(target.name), value.term))
            else:
                self.do(self.runtime("set_global", self.key(target.name), value.term))
        else:
            self.destructure(target, value, self.assign_target, source)

    def assign_target(self, target, value):
        self.write_place(target, self.place(target), value)

    def lower_assignment(self, node):
        operator, target = node.operator[:-1], node.target
        if operator == "":
            place = self.place(target)
            value = self.atom(self.expression(node.value))
            self.write_place(target, place, value, node.value)
            return value
        place = self.place(target)
        old = self.read_place(target, place)
        if operator not in ("&&", "||", "??"):
            value = self.atom(self.operate(operator, old, self.plain(self.expression(node.value))))
            self.write_place(target, place, value)
            return value

        def assign():
            value = self.atom(self.expression(node.value))
            self.write_place(target, place, value)
            return value

        test = self.is_nullish(old) if operator == "??" else self.truth(old)
        return self.select(test, *((lambda: old, assign) if operator == "||" else (assign, lambda: old)))

    def lower_update(self, node):
        return self.update(node, True)

    def update(self, node, used):
        """`++` or `--`. The old value is computed only if it is used."""
        place = self.place(node.target)
        old = self.read_place(node.target, place)
        name = "increment" if node.operator == "++" else "decrement"
        bigint = self.may_be_bigint(old)
        if used and not node.prefix:
            old = self.let(self.runtime("to_numeric" if bigint else "to_number", old.term), None if bigint else "number")
        value = self.let(self.runtime(name, old.term), None if bigint else "number")
        self.write_place(node.target, place, value)
        return value if node.prefix else old

    def destructure(self, pattern, value, bind, source=None):
        """Take a value apart. `bind(target, value)` declares or assigns each part.

        `source` tells the message of an error where the value is from: an expression, a text, MISSING for an
        argument, or None for a part of a value that another pattern takes apart.
        """
        value = self.atom(value)
        if isinstance(pattern, tree.ObjectPattern):
            first = pattern.items[0][0] if pattern.items else None
            if source is None:
                source = UNDEFINED
            elif source is not MISSING:
                source = text_of(source if isinstance(source, str) else self.describe(source))
            self.do(self.runtime("check_object", value.term, self.key(first) if isinstance(first, str) else MISSING,
                                 source))
            taken = []
            for key, item in pattern.items:
                if isinstance(key, str):
                    key = self.key(key)
                else:
                    key = self.let(self.runtime("to_key", self.term(key))).term
                taken.append(key)
                self.bind_part(item, self.let(self.runtime("get", value.term, key)), bind)
            if pattern.rest is not None:
                bind(pattern.rest, self.let(self.runtime("object_rest", value.term, self.raw_array(taken))))
            return
        text = text_of(self.describe(source)) if isinstance(source, Name) else UNDEFINED
        if pattern.rest is None:
            source = self.let(self.runtime("first_items", value.term, text, Int(len(pattern.items)))).term
        else:
            source = self.let(self.runtime("to_array", value.term, text)).term
        for index, item in enumerate(pattern.items):
            if item is not None:
                self.bind_part(item, self.let(self.runtime("element", source, Int(index))), bind)
        if pattern.rest is not None:
            bind(pattern.rest, self.let(self.runtime("array_rest", source, Int(len(pattern.items)))))

    def bind_part(self, item, value, bind):
        if item.default is not None:
            value = self.with_default(value, item.default)
        bind(item.target, value)

    def with_default(self, value, default):
        value = self.atom(value)
        return self.select(primitive("same_word", value.term, UNDEFINED), lambda: self.expression(default),
                           lambda: value)

    # Literals.

    def raw_array(self, terms):
        """An array of the layer that holds the terms, which are atoms."""
        if len(terms) == 1:
            return primitive("new_array", Int(1), terms[0])
        array = self.let(primitive("new_array", Int(len(terms)), UNDEFINED), None, "elements").term
        for index, term in enumerate(terms):
            self.do(primitive("assign_field", array, Int(index), term))
        return array

    def lower_arrayliteral(self, node):
        plain = []
        for item in node.items:
            if isinstance(item, tree.Spread):
                break
            plain.append(HOLE if item is None else self.atom(self.expression(item)).term)
        array = self.let(self.runtime("array_of", self.raw_array(plain)))
        for item in node.items[len(plain):]:
            if isinstance(item, tree.Spread):
                name = text_of(self.describe(item.value))
                self.do(self.runtime("append_all" if node.position else "spread_all", array.term, self.term(item.value),
                                     name))
            else:
                self.do(self.runtime("append", array.term, HOLE if item is None else self.term(item)))
        return array

    def lower_objectliteral(self, node):
        keys = [member.key for member in node.members]
        simple = all(member.kind in ("field", "method") and isinstance(member.key, str)
                     and isinstance(self.key(member.key), Special) for member in node.members)
        if simple and len(set(keys)) == len(keys):
            slots = []
            for member in node.members:
                slots += [self.key(member.key), self.atom(self.expression(member.value)).term]
            count = Int(len(keys))
            return self.let(Make(OBJECT, (OBJECT_PROTOTYPE, self.raw_array(slots), count, Int(0), Int(0))))
        found = self.let(self.runtime("new_object", OBJECT_PROTOTYPE)).term
        for member in node.members:
            if member.kind == "spread":
                self.do(self.runtime("assign_all", found, self.term(member.value)))
                continue
            if member.kind == "prototype":
                self.do(self.runtime("literal_prototype", found, self.term(member.value)))
                continue
            key = self.member_key(member.key)
            if member.kind in ("getter", "setter"):
                self.accessor(found, member, key, Int(0))
            else:
                self.do(self.runtime("define", found, key, self.member_value(member, key)))
        return Value(found)

    def member_key(self, key):
        """The key of a member of a literal or class, as an atom."""
        if isinstance(key, tree.PrivateName):
            return self.private(key)
        if isinstance(key, str):
            return self.key(key)
        return self.let(self.runtime("to_key", self.term(key))).term

    def member_value(self, member, key):
        """The value of a method or field. A function without a name takes that of a computed key."""
        value = self.term(member.value)
        if isinstance(member.key, tree.Expression) and isinstance(member.value, (tree.Function, tree.Class)):
            if not member.value.name:
                self.do(self.runtime("name_function", value, key))
        return value

    def accessor(self, holder, member, key, flags):
        value = self.term(member.value)
        pair = (value, UNDEFINED) if member.kind == "getter" else (UNDEFINED, value)
        self.do(self.runtime("define_" + member.kind, holder, key, *pair, flags))

    # Properties.

    def property_key(self, key):
        """A key for `get` and `set`, evaluated here."""
        if isinstance(key, str):
            return self.key(key)
        return self.let(self.runtime("to_key", self.term(key))).term

    def get_term(self, node, holder, key):
        """The property of an evaluated object; `key` is the value of a computed key."""
        if key is not None:
            return self.runtime("get_index", holder, key)
        if isinstance(node.key, tree.PrivateName):
            return self.runtime("get_private", holder, self.private(node.key))
        if node.key == "length":
            return self.runtime("get_length", holder)
        if node.key == "__proto__":
            return self.runtime("get_proto", holder)
        return self.runtime("get", holder, self.key(node.key))

    def check_method(self, node):
        """A call of a standard method that is missing here is an error unless the program defines one."""
        if self.library:
            return
        if isinstance(node.key, str) and node.key in builtins.MISSING_MEMBERS and node.key not in self.program.defined:
            raise unsupported(node.position, "builtin-method", f"the method '{node.key}'")

    def lower_property(self, node):
        found = self.builtin_path(node)
        if found is not None:
            return self.builtin_value(node, found)
        holder, key = self.place(node)
        return self.let(self.get_term(node, holder, key))

    def lower_superproperty(self, node):
        parent, static = self.home
        name = "super_static" if static else "super_get"
        return self.let(self.runtime(name, parent.term, self.property_key(node.key), self.this.term))
