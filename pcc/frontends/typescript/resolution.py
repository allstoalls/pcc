"""Remove the types and bind every name: expressions and the targets of assignments."""
import os.path

from ..source_tree import SourceError
from . import tree
from .commonjs import required_name
from .function_texts import function_node, with_parts
from .module_paths import of_node
from .modules import DYNAMIC, File, Required, dynamic_name, is_global_object
from .namespaces import REQUIRED, SPACE, import_source
from .names import CONSTANTS, ERASED, UNSUPPORTED, NameResolver, Scope, number_text, unsupported
from .tree import UNDEFINED, Binding, Constant, Name, Parameter


class ExpressionResolver(NameResolver):

    # Expressions.

    def expression(self, node):
        if node.kind in UNSUPPORTED:
            raise unsupported(node.position, *UNSUPPORTED[node.kind])
        if node.kind in ERASED:
            if node.kind != "non_null":
                return self.expression(node.children[0])
        if node.kind == "type_assertion":
            return self.expression(node.children[1])
        if node.kind in ("member", "index", "call", "non_null"):
            links = []
            found = self.link(node, links)
            return tree.Chain(node.position, found) if links else found
        return getattr(self, "on_" + node.kind)(node)

    def on_identifier(self, node):
        return self.reference(node)

    def on_bigint(self, node):
        self.bigints = True
        return Constant(node.position, node.value)

    def on_number(self, node):
        return Constant(node.position, node.value)

    on_string = on_number

    def on_regular_expression(self, node):
        pattern, flags = node.value
        if "v" in flags:
            raise unsupported(node.position, "regular-expression", f"regular expression flags '{flags}'")
        # A literal always constructs a fresh intrinsic, even inside a scope
        # that declares a variable named RegExp.
        return tree.New(node.position, tree.GlobalName(node.position, "RegExp"),
                        [Constant(node.position, pattern), Constant(node.position, flags)])

    def on_null(self, node):
        return Constant(node.position, CONSTANTS[node.kind])

    on_true = on_false = on_null

    def on_this(self, node):
        if self.this_state == "missing":
            raise unsupported(node.position, "super-call", "'this' before the call of 'super'")
        function = self.function
        while function is not None and function.arrow:
            function = function.parent
        if function is not None:
            function.uses_this = True
        return tree.This(node.position)

    def on_template(self, node):
        texts = [child.value[0] for child in node.children if child.kind == "template_text"]
        return tree.Template(node.position, texts, [self.expression(child) for child in node.children[1::2]])

    def on_array(self, node):
        return tree.ArrayLiteral(node.position, self.items(node.children))

    def items(self, nodes):
        result = []
        for node in nodes:
            if node.kind == "hole":
                result.append(None)
            elif node.kind == "spread":
                result.append(tree.Spread(node.position, self.expression(node.children[0])))
            else:
                result.append(self.expression(node))
        return result

    def on_object(self, node):
        saved, self.home = self.home, None
        members = []
        for child in node.children:
            if child.kind == "spread":
                members.append(tree.Member("spread", None, self.expression(child.children[0])))
                continue
            # `async` stands in front of the name of a method.
            key = self.member_key(next(part for part in child.children if part.kind != "modifier"))
            self.note_defined(key)
            if child.kind == "property":
                if key == "__proto__" and child.children[0].kind != "computed_name":
                    members.append(tree.Member("prototype", key, self.expression(child.children[1])))
                    continue
                value = self.named(child.children[1], key)
                members.append(tree.Member("field", key, value))
            elif child.kind == "shorthand":
                members.append(tree.Member("field", key, self.on_identifier(child.children[0])))
            else:
                members.append(tree.Member(child.kind, key, self.function_of(child, key)))
        self.home = saved
        return tree.ObjectLiteral(node.position, members)

    def member_key(self, node):
        """A str for a name known here, an expression, or a PrivateName."""
        if node.kind == "computed_name":
            inner = node.children[0]
            while inner.kind in ERASED:
                inner = inner.children[0]
            if inner.kind not in ("string", "number"):
                return self.expression(inner)
            node = inner
        if node.kind == "private_name":
            for names in reversed(self.privates):
                if node.value in names:
                    return names[node.value]
            raise SourceError(node.position, f"the private name '{node.value}' is not declared")
        if node.kind == "bigint":
            return str(node.value)
        if node.kind == "name" and node.value.startswith(("getBig", "setBig")):
            self.bigints = True  # Of a DataView.
        return number_text(node.value) if node.kind == "number" else node.value

    def note_defined(self, key):
        if isinstance(key, str):
            self.defined.add(key)

    def on_unary(self, node):
        operand = node.children[0]
        if node.value == "delete":
            while operand.kind in ERASED:
                operand = operand.children[0]
            if operand.kind == "identifier":
                raise SourceError(node.position, "a variable cannot be deleted")
            if operand.kind == "member" and self.namespace_member(operand) is not None:
                target = tree.Property(node.position, self.expression(operand.children[0]), self.property_key(operand))
            else:
                target = self.expression(operand)
            last = target.expression if isinstance(target, tree.Chain) else target
            if isinstance(last, tree.Property) and isinstance(last.key, tree.PrivateName):
                raise SourceError(node.position, "a private name cannot be deleted")
            return tree.Unary(node.position, "delete", target)
        return tree.Unary(node.position, node.value, self.expression(operand))

    def on_prefix_update(self, node):
        return tree.Update(node.position, node.value, node.kind == "prefix_update", self.target(node.children[0]))

    on_postfix_update = on_prefix_update

    def on_binary(self, node):
        if node.children[0].kind == "private_name":
            key = self.member_key(node.children[0])
            return tree.Binary(node.position, "in", key, self.expression(node.children[1]))
        # A long sum is a deep tree on the left only.
        chain = []
        while node.kind == "binary" and node.children[0].kind != "private_name":
            chain.append(node)
            node = node.children[0]
        result = self.expression(node)
        for item in reversed(chain):
            make = tree.Logical if item.value in ("&&", "||", "??") else tree.Binary
            result = make(item.position, item.value, result, self.expression(item.children[1]))
        return result

    def on_conditional(self, node):
        return tree.Conditional(node.position, *[self.expression(child) for child in node.children])

    def on_sequence(self, node):
        return tree.Sequence(node.position, [self.expression(child) for child in node.children])

    def on_assignment(self, node):
        left, right = node.children
        if node.value != "=":
            # The target is read before the value is evaluated.
            target = self.target(left)
            return tree.Assignment(node.position, node.value, target, self.value_for(left, right))
        if left.kind in ("array", "object"):
            value = self.expression(right)
            return tree.Assignment(node.position, "=", self.target(left), value)
        target = self.target(left)
        value = self.value_for(left, right)
        if isinstance(target, Name):
            self.order += 1
        return tree.Assignment(node.position, "=", target, value)

    def value_for(self, target, value):
        return self.named(value, target.value) if target.kind == "identifier" else self.expression(value)

    def named(self, node, name):
        """An expression whose function or class, if it has no name, takes this one."""
        inner = node
        while inner.kind == "parenthesized":
            inner = inner.children[0]
        value = self.expression(node)
        if inner.kind in ("function_expression", "arrow_function", "class_expression") and isinstance(name, str):
            if not value.name:
                value.name = name
        return value

    def link(self, node, links):
        """A step of a chain of members and calls. A `?.` inside is noted in `links`."""
        optional = node.value == "?."
        if optional:
            links.append(node)
        if node.kind == "non_null":
            return self.link(node.children[0], links)
        if node.kind not in ("member", "index", "call"):
            return self.expression(node)
        first = node.children[0]
        if node.kind == "call":
            return self.call(node, first, optional, links)
        binding = self.namespace_member(node)
        if binding is UNDEFINED:
            return Constant(node.position, UNDEFINED)
        if isinstance(binding, Required):
            return self.required_value(binding, node.position)
        if isinstance(binding, File):
            return self.space_value(binding, node.position)
        if binding is not None:
            return self.use(binding, node.position)
        if node.kind == "member" and is_global_object(first) and self.scope.find("globalThis") is None:
            return tree.GlobalName(node.position, node.children[1].value, node.position)
        if first.kind == "super":
            if self.home is None or self.this_state == "missing":
                raise unsupported(node.position, "super", "'super' outside of a class member")
            return tree.SuperProperty(node.position, self.property_key(node))
        return tree.Property(node.position, self.link(first, links), self.property_key(node), optional)

    def property_key(self, node):
        key = node.children[1]
        if node.kind == "index":
            while key.kind in ERASED:
                key = key.children[0]
            if key.kind == "string":
                return key.value
            return self.expression(key)
        return self.member_key(key)

    def call(self, node, callee, optional, links):
        arguments = node.children[-1].children
        if callee.kind == "super":
            if self.super_call is None:
                raise unsupported(node.position, "super-call", "a call of 'super' inside of another statement")
            parent, self.super_call = self.super_call, None
            found = tree.SuperCall(node.position, self.items(arguments), parent)
            self.this_state = None
            return found
        inner = callee
        while inner.kind in ERASED:
            inner = inner.children[0]
        found = self.require(node) or self.function_from_text(node, inner)
        if found is not None:
            return found
        if inner.kind == "identifier":
            function = self.reference(inner, called=not optional)
        elif callee.kind in ("member", "index", "call", "non_null"):
            binding = self.namespace_member(callee) if callee.kind == "member" else None
            if isinstance(binding, Required):
                function = self.required_value(binding, callee.position)
            elif isinstance(binding, File):
                function = self.space_value(binding, callee.position)
            elif binding is not None and binding is not UNDEFINED:
                function = self.use(binding, callee.position, called=not optional)
                found = tree.Call(node.position, function, self.items(arguments), optional)
                self.space_calls.append((binding, callee, found))
                return found
            else:
                function = self.link(callee, links)
        else:
            function = self.expression(callee)
        if callee.kind == "member" and callee.children[1].value == "defineProperty" and len(arguments) > 1:
            if arguments[1].kind == "string":
                self.note_defined(arguments[1].value)
        return tree.Call(node.position, function, self.items(arguments), optional)

    def require(self, node):
        """What `require` of a text stands for in a CommonJS file, or None for another call."""
        name = required_name(node)
        if name is None or self.file is None or self.file.require is None:
            return None
        binding = self.scope.find("require")
        if binding is None or binding.position is not self.file.require.position:
            return None
        file = self.file.links.get(name)
        if file is None:
            if of_node(name):
                raise unsupported(node.position, "node-module", f"the module '{name}' of Node")
            return None
        if file.require is not None:
            return self.load_call(file, node.position)
        found = file.exported("module.exports")
        if isinstance(found, Binding):
            return self.use(found, node.position)
        name = REQUIRED if file.exported("default") is not None and file.exported("__esModule") is None else SPACE
        return tree.Call(node.position, self.use(file.space(name), node.position, called=True), [])

    def on_import_call(self, node):
        if node.value is not None:
            raise unsupported(node.position, "import", "'import.defer'")
        first, *options = node.children[0].children
        if options and options[0].kind != "object":
            raise unsupported(node.position, "import", "a dynamic import with computed options")
        name, found = dynamic_name(node), None
        if name is not None:
            source = self.file.links.get((DYNAMIC, name)) if self.file is not None else None
            if source is None and of_node(name):
                raise unsupported(node.position, "node-module", f"the module '{name}' of Node")
            found = source if source is None or source.require is None else Required(None, "*", self.file, source)
        self.promises = True
        filename = self.file.filename if self.file is not None else node.position.filename
        promise = tree.GlobalName(node.position, "Promise")
        return self.expression(import_source(filename, os.path.dirname(filename), promise, found, first))

    def on_bound(self, node):
        """What the compiler put into the syntax: see `namespaces.py`."""
        found = node.value
        if isinstance(found, File) or isinstance(found, Required) and found.name == "*":
            return self.space_value(found, node.position)
        if isinstance(found, Required):
            return self.required_value(found, node.position)
        return self.use(found, node.position) if isinstance(found, Binding) else found

    def on_new(self, node):
        arguments = node.children[-1].children if node.children[-1].kind == "arguments" else []
        found = self.function_from_text(node, node.children[0]) if arguments else None
        if found is not None:
            return found
        return tree.New(node.position, self.expression(node.children[0]), self.items(arguments))

    def function_from_text(self, node, callee):
        """The function of `Function(...)` if the compiler knows its text, see `function_texts.py`."""
        if callee.kind != "identifier" or callee.value != "Function" or self.scope.find("Function") is not None:
            return None
        made = function_node(node.children[-1].children, node.position.filename)
        if made is None:
            return None
        function, parts = made
        names = "scope", "function", "targets", "defining", "privates", "this_state", "home", "super_call"
        saved = [getattr(self, name) for name in names]
        for name, value in zip(names, (Scope(Scope(None, None), None), None, [], [], [], None, None, None)):
            setattr(self, name, value)
        value = self.expression(with_parts(function, len(parts)) if parts else function)
        for name, old in zip(names, saved):
            setattr(self, name, old)
        return tree.Call(node.position, value, [self.expression(part) for part in parts], False) if parts else value

    # Targets of assignments.

    def target(self, node):
        while node.kind in ERASED or node.kind == "type_assertion":
            node = node.children[-1 if node.kind == "type_assertion" else 0]
        if node.kind == "identifier":
            return self.reference(node, assigned=True)
        if node.kind == "array":
            items, rest = [], None
            for child in node.children:
                if child.kind == "spread":
                    rest = self.target(child.children[0])
                else:
                    items.append(None if child.kind == "hole" else self.target_with_default(child))
            return tree.ArrayPattern(node.position, items, rest)
        if node.kind == "object":
            return self.object_target(node)
        if node.kind == "member" and self.namespace_member(node) is not None:
            # The object refuses it when the program runs.
            return tree.Property(node.position, self.expression(node.children[0]), self.property_key(node))
        found = self.expression(node)
        if isinstance(found, tree.GlobalName):
            self.note_defined(found.name)
            return found
        if not isinstance(found, tree.Property):
            raise unsupported(node.position, "super", "an assignment to a property of 'super'")
        self.note_defined(found.key)
        return found

    def target_with_default(self, node):
        if node.kind != "assignment":
            return Parameter(self.target(node))
        target = self.target(node.children[0])
        return Parameter(target, self.value_for(node.children[0], node.children[1]))

    def object_target(self, node):
        items, rest = [], None
        for child in node.children:
            if child.kind == "spread":
                rest = self.target(child.children[0])
                continue
            key = self.member_key(child.children[0])
            if child.kind == "property":
                items.append((key, self.target_with_default(child.children[1])))
                continue
            default = None
            target = self.target(child.children[0])
            if len(child.children) > 1:
                default = self.named(child.children[1].children[0], key)
            items.append((key, Parameter(target, default)))
        return tree.ObjectPattern(node.position, items, rest)
