"""Remove the types and bind every name: patterns, functions and classes."""
from . import tree
from .names import Scope, unsupported
from .resolution import ExpressionResolver
from .tree import Function, Name, Parameter


class FunctionResolver(ExpressionResolver):

    # Patterns of declarations.

    def pattern_names(self, node):
        """The identifiers that a binding pattern declares."""
        if node.kind == "identifier":
            return [node]
        found = []
        for binding in node.children:
            if binding.kind == "binding":
                parts = [child for child in binding.children if child.kind not in ("rest", "initializer")]
                found.extend(self.pattern_names(parts[-1]))
        return found

    def binding_target(self, node):
        """The names in a pattern are already declared. The caller makes the last ones ready."""
        if node.kind == "identifier":
            binding = self.scope.find(node.value)
            if binding.kind == "var":
                binding.assigned = True
                self.note_assignment(binding)
            self.order += 1
            return Name(node.position, binding)
        items, rest = [], None
        for child in node.children:
            if child.kind == "hole":
                items.append(None)
                continue
            parts = child.children
            if parts[0].kind == "rest":
                rest = self.binding_target(parts[1])
                continue
            initializer = parts[-1].children[0] if parts[-1].kind == "initializer" else None
            names = parts[:-1] if initializer is not None else parts
            key = self.member_key(names[0]) if node.kind == "object_pattern" else None
            default = None
            if initializer is not None:
                default = self.named(initializer, names[-1].value if names[-1].kind == "identifier" else None)
            item = Parameter(self.binding_target(names[-1]), default)
            for name in self.pattern_names(names[-1]):
                self.scope.find(name.value).ready = True  # The defaults behind it can use it.
            items.append((key, item) if node.kind == "object_pattern" else item)
        make = tree.ObjectPattern if node.kind == "object_pattern" else tree.ArrayPattern
        return make(node.position, items, rest)

    # Functions.

    def on_function_expression(self, node):
        own = next((child for child in node.children if child.kind == "identifier"), None)
        if own is None:
            return self.function_of(node, "")
        self.scope = Scope(self.scope, self.function)
        binding = self.declare(own.value, "function", own.position)
        function = self.function_of(node, own.value)
        function.own = binding
        binding.code = function
        self.scope = self.scope.parent
        return function

    def on_arrow_function(self, node):
        return self.function_of(node, "", arrow=True)

    def on_class_expression(self, node):
        name = next((child for child in node.children if child.kind == "identifier"), None)
        if name is None:
            return self.class_of(node, "", None)
        self.scope = Scope(self.scope, self.function)
        binding = self.declare(name.value, "class", name.position)
        found = self.class_of(node, name.value, binding)
        self.scope = self.scope.parent
        return found

    def function_of(self, node, name, *, arrow=False, constructor=False):
        """A function from any node with parameters and a body."""
        waits = any(child.kind == "modifier" and child.value == "async" for child in node.children)
        function = Function(node.position, name if isinstance(name, str) else "", arrow=arrow,
                            constructor=constructor, parent=self.function, generator=node.value == "generator",
                            waits=waits, constructs=node.value != "generator" and not waits and node.kind in (
                                "function_declaration", "function_expression"), text=self.text_of(node))
        self.suspends = self.suspends or function.generator
        self.promises = self.promises or waits
        parameters = next(child for child in node.children if child.kind == "parameters")
        with_this = arrow or constructor
        saved = self.enter_function(function, with_this)
        self.parameters(function, parameters)
        body = node.children[-1]
        if body.kind == "block":
            function.body = self.function_body(function, body, parameters)
        else:
            function.body = self.expression(body)
        self.leave_function(saved)
        return function

    def text_of(self, node):
        """Where the text of a function or class stands, unless it is one of the library."""
        return None if self.file is None or self.file.library else getattr(node, "text", None)

    def enter_function(self, function, keeps_this):
        saved = self.function, self.targets, self.scope, self.this_state, self.super_call, self.home
        self.function, self.targets, self.scope = function, [], Scope(self.scope, function)
        self.super_call = None
        if not keeps_this:
            self.this_state = None
        return saved

    def leave_function(self, saved):
        self.function, self.targets, self.scope, self.this_state, self.super_call, self.home = saved

    def parameters(self, function, node):
        nodes = [child for child in node.children if not any(part.kind == "this" for part in child.children)]
        for child in nodes:
            for name in self.pattern_names(self.parameter_target(child)):
                self.declare(name.value, "parameter", name.position)
        for child in nodes:
            names = self.pattern_names(self.parameter_target(child))
            default = child.children[-1] if child.children[-1].kind == "initializer" else None
            if default is not None:
                inferred = names[0].value if self.parameter_target(child).kind == "identifier" else None
                default = self.named(default.children[0], inferred)
            target = self.binding_target(self.parameter_target(child))
            for name in names:
                self.scope.names[name.value].ready = True
            if any(part.kind == "rest" for part in child.children):
                function.rest = target
            else:
                function.parameters.append(Parameter(target, default))

    def parameter_target(self, node):
        return next(child for child in node.children
                    if child.kind in ("identifier", "object_pattern", "array_pattern"))

    # Classes.

    def class_of(self, node, name, binding):
        if any(child.kind == "decorator" for child in node.children):
            raise unsupported(node.position, "decorator", "decorators")
        found = tree.Class(node.position, name, binding, text=self.text_of(node))
        heritage = next((child for child in node.children if child.kind == "extends"), None)
        if heritage is not None:
            found.parent = self.expression(heritage.children[0].children[0])
        body = node.children[-1].children
        self.privates.append(self.private_names(body))
        saved = self.home, self.this_state, self.super_call
        self.home, self.super_call = found, None
        fields = []
        for child in body:
            self.class_member(found, child, fields, binding)
        self.class_constructor(found, body, fields, binding)
        self.this_state = None
        if binding is not None:
            binding.ready = True
        for kind, key, child in found.statics:
            if kind == "block":
                value = self.function_of_block(child)
            else:
                value = self.named(child.children[-1].children[0], key) if self.initializer(child) else None
            found.members.append(tree.Member("static_" + kind, key, value, True, child.position))
        found.statics = []
        self.home, self.this_state, self.super_call = saved
        self.privates.pop()
        return found

    def function_of_block(self, node):
        function = Function(node.position, parent=self.function)
        saved = self.enter_function(function, False)
        function.body = self.function_body(function, node.children[0], None)
        self.leave_function(saved)
        return function

    def initializer(self, node):
        return node.children[-1].kind == "initializer"

    def private_names(self, body):
        names = {}
        for child in body:
            for part in child.children:
                if part.kind == "private_name" and part.value not in names:
                    self.serial += 1
                    names[part.value] = tree.PrivateName(part.value, self.serial)
        return names

    def class_member(self, found, node, fields, binding):
        """A method or accessor in its place. Fields and static parts are resolved later."""
        modifiers = [child.value for child in node.children if child.kind == "modifier"]
        if any(child.kind == "decorator" for child in node.children):
            raise unsupported(node.position, "decorator", "decorators")
        if "accessor" in modifiers:
            raise unsupported(node.position, "accessor", "an 'accessor' field")
        static = "static" in modifiers
        if node.kind == "static_block":
            found.statics.append(("block", None, node))
        if node.kind in ("static_block", "empty", "index_signature", "constructor"):
            return
        if "abstract" in modifiers or "declare" in modifiers:
            return
        if node.kind != "property" and node.children[-1].kind != "block":
            return  # A signature of an overloaded method.
        name = next(child for child in node.children if child.kind in (
            "identifier", "string", "number", "bigint", "private_name", "computed_name"))
        key = self.member_key(name)
        self.note_defined(key)
        if node.kind == "property":
            if static:
                found.statics.append(("field", key, node))
            else:
                fields.append((key, node))
            return
        self.defining.append(binding)
        value = self.function_of(node, key)
        self.defining.pop()
        found.members.append(tree.Member(node.kind, key, value, static, node.position))

    def class_constructor(self, found, body, fields, binding):
        """The constructor, with the initializers of the fields resolved as part of it."""
        node = next((child for child in body if child.kind == "constructor" and child.children[-1].kind == "block"),
                    None)
        if node is None and not fields and found.parent is None:
            return
        function = Function(node.position if node else found.position, found.name, constructor=True,
                            parent=self.function)
        self.defining.append(binding)
        saved = self.enter_function(function, False)
        self.this_state = None
        properties = self.parameter_properties(node) if node else []
        for name in properties:
            found.members.append(tree.Member("field", name, None))
        for key, child in fields:
            value = self.named(child.children[-1].children[0], key) if self.initializer(child) else None
            found.members.append(tree.Member("field", key, value))
        if found.parent is not None:
            self.this_state = "missing"
        if node is not None:
            parameters = next(child for child in node.children if child.kind == "parameters")
            self.parameters(function, parameters)
            function.body = self.constructor_body(found, function, node.children[-1], parameters, properties)
        self.leave_function(saved)
        self.defining.pop()
        found.constructor = function

    def parameter_properties(self, node):
        parameters = next(child for child in node.children if child.kind == "parameters")
        return [self.parameter_target(child).value for child in parameters.children
                if any(part.kind == "modifier" for part in child.children)]
