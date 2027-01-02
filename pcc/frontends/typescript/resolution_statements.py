"""Remove the types and bind every name: statements, blocks and the module."""
from ..source_tree import Node, SourceError
from . import tree
from .for_await import rewritten
from .modules import DEFAULT, Start, note_exports
from .names import ERASED, Scope, unsupported
from .namespaces import space_source
from .resolution_functions import FunctionResolver
from .tree import Function, Name

IMPORTED = {"import_specifier": None, "default_import": "default", "namespace_import": "*"}
TYPES_ONLY = ("interface", "type_alias", "empty", "debugger", "export_as_namespace")
FUNCTIONS = ("function_expression", "arrow_function", "function_declaration", "method", "getter", "setter",
             "constructor", "class_declaration", "class_expression")


def is_declared(node):
    return any(child.kind == "modifier" and child.value == "declare" for child in node.children)


def name_of(node):
    """The name of a function or class declaration. Only a default export can lack one."""
    return next((child for child in node.children if child.kind == "identifier"), None) or Node(
        "identifier", node.position, DEFAULT)


def shown(name):
    return "default" if name == DEFAULT else name


def has_body(node):
    return node.children[-1].kind == "block"


class Resolver(FunctionResolver):

    def __init__(self, file=None):
        super().__init__(file)
        self.mentioned = {}  # id of a syntax node -> the identifiers in it
        self.catches = False  # The program has a `try`.
        self.bigints = False  # It can have values of the type bigint.
        self.suspends = False  # It has a generator.
        self.promises = False  # It uses promises.

    def declare_module(self, node):
        """Declare the names at the top of a file, which other files can refer to before it is resolved."""
        self.hoist_variables(node.children)
        self.declare_block(node.children, False)
        if self.file is not None:
            self.file.names = self.scope.names
            note_exports(self.file, self.pattern_names, self.capture)

    def capture(self, specifier):
        """The variable that holds `module.exports` of a CommonJS file."""
        known = self.file.captures
        if specifier not in known:
            position = self.file.node.position
            known[specifier] = self.declare(f"*{specifier}*", "const", position)
        return known[specifier]

    def add_space(self, name, binding):
        """The statements of a function that makes an object with all exports of the file."""
        calls = {call: tree.GlobalName(self.file.node.position, "pcc:system." + call) for call in ("seal", "common")}
        source = space_source(self.file, name, calls)
        saved, self.file.shared = self.file.shared, True  # The object can exist before the file runs.
        self.scope.names[name] = binding
        kept = source[0].children[0].children[0]
        kept = self.declare(kept.value, "var", kept.position, ready=True)
        found = self.statements(source)
        self.file.shared = saved
        return found, [binding, kept]

    def module(self, node):
        """The statements of a file, as a Block."""
        captures = []
        for specifier, binding in self.file.captures.items() if self.file is not None else ():
            value = self.load_call(self.file.links[specifier], node.position)
            binding.ready = True
            captures.append(tree.Declare(node.position, Name(node.position, binding), value))
        statements = captures + self.statements(node.children)
        return tree.Block(node.position, statements, [
            binding for binding in self.scope.names.values() if binding.kind != "import"])

    # Declarations of a scope.

    def declare_block(self, nodes, is_function):
        """Declare what the statements of one block declare, before any of them is resolved."""
        for node in nodes:
            if node.kind == "variables" and node.value != "var" and not is_declared(node):
                if node.value in ("using", "await using"):
                    raise unsupported(node.position, "using", "a 'using' declaration")
                for child in node.children:
                    if child.kind == "variable":
                        self.declare_names(child.children[0], node.value)
            elif node.kind == "function_declaration" and has_body(node):
                name = name_of(node)
                self.declare(name.value, "function", name.position, redeclares=("function",) if is_function else ())
            elif node.kind in ("class_declaration", "enum") and not is_declared(node):
                name = name_of(node)
                self.declare(name.value, "enum" if node.kind == "enum" else "class", name.position)
            elif node.kind == "export_default":
                self.declare(DEFAULT, "const", node.position)
            elif node.kind == "import" and node.value != "type":
                self.declare_imports(node)
            elif node.kind == "import_equals" and node.value != "type":
                name, target = name_of(node), node.children[-1]
                source = target.children[0].value if target.kind == "external_module" else name.value
                self.declare(name.value, "import", node.position).origin = (source, "=")
                self.note_import(source)

    def note_import(self, source):
        file = self.file.links.get(source) if self.file is not None else None
        if file is not None and file.require is not None:
            self.capture(source)

    def declare_names(self, pattern, kind):
        for name in self.pattern_names(pattern):
            self.declare(name.value, kind, name.position)

    def declare_imports(self, node):
        """Imported names are errors only when a value of them is used: the others are types."""
        named = [child for child in node.children if child.kind not in ("string", "import_attributes")]
        source = next(child.value for child in node.children if child.kind == "string")
        if not named and (self.file is None or source not in self.file.links):
            raise unsupported(node.position, "import", f"an import of '{source}' for its effects")
        if named:
            self.note_import(source)
        for child in named:
            specifiers = child.children if child.kind == "named_imports" else [child]
            for specifier in specifiers:
                if specifier.value != "type" and specifier.kind in IMPORTED:
                    export = IMPORTED[specifier.kind] or specifier.children[0].value
                    binding = self.declare(specifier.children[-1].value, "import", specifier.position)
                    binding.origin = (source, export)

    def hoist_variables(self, nodes):
        """The `var` declarations of a function body or module, wherever they stand in it."""
        pending = list(reversed(nodes))
        while pending:
            node = pending.pop()
            if node.kind in FUNCTIONS:
                continue
            if node.kind == "variables" and node.value == "var" and not is_declared(node):
                for child in node.children:
                    if child.kind == "variable":
                        for name in self.pattern_names(child.children[0]):
                            binding = self.declare(name.value, "var", name.position, ready=True,
                                                   redeclares=("var", "parameter", "function"))
                            if self.function is not None and binding not in self.function.hoisted:
                                self.function.hoisted.append(binding)
            if node.kind not in ("expression_statement", "return", "throw"):
                pending.extend(reversed(node.children))

    def function_body(self, function, node, parameters):
        """The body in a scope of its own inside of the parameters."""
        outer = self.scope
        self.hoist_variables(node.children)
        shared = [name for name in outer.names.values() if name.kind == "parameter" and name in function.hoisted]
        if shared and any(child.children[-1].kind == "initializer" for child in parameters.children):
            raise unsupported(shared[0].position, "parameter-scope", "a 'var' with the name of a parameter")
        function.hoisted = [binding for binding in function.hoisted if binding.kind == "var"]
        self.scope = Scope(outer, function)
        self.declare_block(node.children, True)
        for name, binding in self.scope.names.items():
            other = outer.names.get(name)
            if other is not None and binding.kind == "function":
                raise unsupported(binding.position, "parameter-scope", "a function with the name of another variable")
            if other is not None:
                raise SourceError(binding.position, f"'{name}' is already declared in this function")
        block = tree.Block(node.position, self.statements(node.children), list(self.scope.names.values()))
        self.scope = outer
        return block

    def constructor_body(self, found, function, node, parameters, properties):
        """The body of a constructor. `super(...)` is one of its own statements."""
        if found.parent is not None:
            self.super_call = found
        body = self.function_body(function, node, parameters)
        if self.this_state == "missing":
            raise unsupported(node.position, "super-call", "a constructor without a call of 'super'")
        assignments = []
        for name in properties:
            binding = self.scope.names[name]
            target = tree.Property(binding.position, tree.This(binding.position), name)
            value = tree.Assignment(binding.position, "=", target, Name(binding.position, binding))
            assignments.append(tree.Evaluate(binding.position, value))
        at = 0
        if found.parent is not None:
            at = 1 + next(index for index, item in enumerate(body.statements)
                          if isinstance(item, tree.Evaluate) and isinstance(item.expression, tree.SuperCall))
        body.statements[at:at] = assignments
        return body

    # Statements.

    def mentions(self, node):
        """The identifiers in a syntax tree, whatever they stand for."""
        found = self.mentioned.get(id(node))
        if found is None:
            names, pending = set(), [node]
            while pending:
                item = pending.pop()
                if item.kind == "identifier":
                    names.add(item.value)
                pending.extend(item.children)
            found = self.mentioned[id(node)] = names
        return found

    def statements(self, nodes):
        """Statements of one scope, with each function declared just before its first possible use."""
        waiting = {}
        for node in nodes:
            if node.kind == "function_declaration" and has_body(node):
                waiting[name_of(node).value] = node
        result = []
        for node in nodes:
            if waiting and node.kind != "function_declaration":
                self.instantiate(waiting, self.mentions(node), result)
            allowed, self.super_call = self.super_call, None
            if allowed is not None and self.is_super_call(node):
                self.super_call, allowed = allowed, None
            found = self.statement(node)
            self.super_call = allowed
            if found is not None:
                result.append(found)
        self.instantiate(waiting, set(waiting), result)
        return result

    def is_super_call(self, node):
        if node.kind != "expression_statement":
            return False
        call = node.children[0]
        return call.kind == "call" and call.children[0].kind == "super"

    def instantiate(self, waiting, names, result):
        group = []
        pending = [name for name in waiting if name in names]
        while pending:
            name = pending.pop()
            if name not in waiting:
                continue
            node = waiting.pop(name)
            group.append(node)
            pending.extend(other for other in waiting if other in self.mentions(node))
        if not group:
            return
        group.sort(key=lambda node: (node.position.line, node.position.column))
        functions = []
        for node in group:
            name = name_of(node)
            binding = self.scope.names[name.value]
            binding.code = function = self.function_of(node, shown(name.value))
            functions.append((binding, function))
        for binding, _ in functions:
            binding.ready = True
        result.append(tree.Functions(group[0].position, functions))

    def statement(self, node):
        if node.kind in TYPES_ONLY or is_declared(node):
            return None
        return getattr(self, "do_" + node.kind)(node)

    def nested(self, node):
        """The body of a condition or loop."""
        if node.kind == "function_declaration":
            raise unsupported(node.position, "function-scope", "a function as the body of a statement")
        return self.statement(node)

    def do_expression_statement(self, node):
        if node.children[0].kind == "string" and node.children[0].value.startswith("use "):
            return None  # A directive.
        return tree.Evaluate(node.position, self.expression(node.children[0]))

    def do_function_declaration(self, node):
        return None  # Made by `instantiate`, or a signature of an overload.

    def do_class_declaration(self, node):
        name = name_of(node)
        binding = self.scope.names[name.value]
        return tree.ClassDeclaration(node.position, binding, self.class_of(node, shown(name.value), binding))

    def do_variables(self, node):
        declared = [self.variable(child, node.value) for child in node.children if child.kind == "variable"]
        declared = [item for item in declared if item is not None]
        return declared[0] if len(declared) == 1 else tree.Block(node.position, declared, [])

    def variable(self, node, kind):
        pattern = node.children[0]
        value = node.children[-1].children[0] if node.children[-1].kind == "initializer" else None
        if value is None and kind == "var":
            return None
        names = self.pattern_names(pattern)
        if value is not None and pattern.kind == "identifier":
            value = self.variable_value(pattern, value, kind)
        elif value is not None:
            value = self.expression(value)
        target = self.binding_target(pattern)
        for name in names:
            binding = self.scope.find(name.value)
            binding.ready = True
            binding.pattern = pattern.kind != "identifier"
        return tree.Declare(node.position, target, value)

    def variable_value(self, name, value, kind):
        """The value of a variable. A function in it can use the name without a check."""
        inner = value
        while inner.kind in ERASED:
            inner = inner.children[0]
        binding = self.scope.find(name.value)
        direct = kind != "var" and inner.kind in ("arrow_function", "function_expression")
        if direct:
            self.defining.append(binding)
        found = self.named(value, name.value)
        if direct:
            self.defining.pop()
            if isinstance(found, Function) and found.own is None:
                binding.code = found
        return found

    def do_enum(self, node):
        binding = self.scope.names[name_of(node).value]
        members, known = [], {}
        following = 0
        for child in node.children:
            if child.kind != "enum_member":
                continue
            key = self.member_key(child.children[0])
            if len(child.children) > 1:
                value = self.enum_value(child.children[1].children[0], known, binding.name)
            elif following is None:
                raise SourceError(child.position, "this enum member needs a value")
            else:
                value = following
            following = value + 1 if isinstance(value, float) or isinstance(value, int) else None
            known[key] = value
            members.append((key, value))
        binding.ready = True
        return tree.Enum(node.position, binding, members)

    def enum_value(self, node, known, name):
        """The value of a constant expression of an enum."""
        kind = node.kind
        if kind in ("number", "string"):
            return node.value
        if kind in ERASED:
            return self.enum_value(node.children[0], known, name)
        if kind == "template" and len(node.children) == 1:
            return node.children[0].value[0]
        if kind == "identifier" and node.value in known:
            return known[node.value]
        if kind in ("member", "index") and node.children[0].kind == "identifier":
            if node.children[0].value == name and node.children[1].value in known:
                return known[node.children[1].value]
        if kind == "unary" and node.value in ("-", "+", "~"):
            value = self.enum_value(node.children[0], known, name)
            if not isinstance(value, str):
                return {"-": -value, "+": value}[node.value] if node.value != "~" else float(~int(value))
        if kind == "binary":
            left, right = [self.enum_value(child, known, name) for child in node.children]
            found = self.enum_operation(node.value, left, right)
            if found is not None:
                return found
        raise unsupported(node.position, "enum-value", "this value of an enum member")

    def enum_operation(self, operator, left, right):
        if isinstance(left, str) or isinstance(right, str):
            return left + right if operator == "+" and isinstance(left, str) and isinstance(right, str) else None
        if operator in ("+", "-", "*"):
            return {"+": left + right, "-": left - right, "*": left * right}[operator]
        if operator not in ("|", "&", "^", "<<") or abs(left) >= 2 ** 31 or not 0 <= right < 2 ** 31:
            return None
        left, right = int(left), int(right)
        if operator == "<<" and right > 31:
            return None
        found = {"|": left | right, "&": left & right, "^": left ^ right, "<<": left << (right & 31)}[operator]
        return float((found + 2 ** 31) % 2 ** 32 - 2 ** 31)

    def do_namespace(self, node):
        pending = list(node.children[-1].children) if has_body(node) else []
        if any(child.kind not in TYPES_ONLY and not is_declared(child) for child in pending):
            raise unsupported(node.position, "namespace", "a namespace with values")
        return None

    def do_import(self, node):
        return None

    do_import_equals = do_import

    def do_export(self, node):
        if node.value == "type" or all(child.kind == "named_exports" for child in node.children):
            return None
        source = next(child.value for child in node.children if child.kind == "string")
        if self.file is not None and source in self.file.links:
            return None
        if node.children[0].kind == "named_exports" and all(
                child.value == "type" for child in node.children[0].children) and node.children[0].children:
            return None
        raise unsupported(node.position, "import", f"an export from '{source}'")

    def do_export_default(self, node):
        binding = self.scope.names[DEFAULT]
        value = self.named(node.children[0], "default")
        binding.ready = True
        return tree.Declare(node.position, Name(node.position, binding), value)

    def do_export_assignment(self, node):
        raise unsupported(node.position, "import", "'export ='")

    def do_block(self, node):
        self.scope = Scope(self.scope, self.function)
        self.declare_block(node.children, False)
        block = tree.Block(node.position, self.statements(node.children), list(self.scope.names.values()))
        self.scope = self.scope.parent
        return block

    def do_if(self, node):
        test, yes = self.expression(node.children[0]), self.nested(node.children[1])
        no = self.nested(node.children[2]) if len(node.children) > 2 else None
        return tree.If(node.position, test, yes, no)

    def on_yield(self, node):
        for target in self.targets:
            target.returns = True  # The method `return` of the generator ends it here.
        value = self.expression(node.children[0]) if node.children else None
        if not self.function.waits:
            return tree.Yield(node.position, value, node.value == "*")
        if node.value == "*":
            self.suspends = True
            return tree.Yield(node.position, value, True, True)
        return tree.Yield(node.position, tree.Await(node.position, value or tree.Constant(node.position, tree.UNDEFINED)),
                          waits=True)

    def on_await(self, node):
        if self.function is None:
            raise unsupported(node.position, "async", "'await' outside a function")
        return tree.Await(node.position, self.expression(node.children[0]))

    def on_async_source(self, node):
        return tree.AsyncSource(node.position, self.expression(node.children[0]))

    def on_identifier(self, node):
        found = super().on_identifier(node)
        self.promises = self.promises or isinstance(found, tree.GlobalName) and found.name == "Promise"
        self.bigints = self.bigints or isinstance(found, tree.GlobalName) and found.name.startswith("Big")
        return found

    def do_return(self, node):
        for target in self.targets:
            target.returns = True
        value = self.expression(node.children[0]) if node.children else None
        if self.function.constructor and value is not None and self.home.parent is not None:
            if not isinstance(value, tree.Constant) or value.value is not tree.UNDEFINED:
                raise unsupported(node.position, "constructor-result", "a constructor that returns a value")
        if value is not None and self.function.generator and self.function.waits:
            value = tree.Await(node.position, value)
        return tree.Return(node.position, value)

    def do_throw(self, node):
        return tree.Throw(node.position, self.expression(node.children[0]))

    def do_try(self, node):
        found = tree.Try(node.position)
        self.catches = True
        self.enter_target(found)
        found.body = self.statement(node.children[0])
        found.in_body = frozenset(found.assigned)
        for clause in node.children[1:]:
            if clause.kind == "finally":
                found.protected = frozenset(found.assigned)
                found.finalizer = self.statement(clause.children[0])
                continue
            self.scope = Scope(self.scope, self.function)
            if clause.children[0].kind == "variable":
                self.declare_names(clause.children[0].children[0], "let")
                found.parameter = self.binding_target(clause.children[0].children[0])
                found.bindings = list(self.scope.names.values())
                for binding in found.bindings:
                    binding.ready = True
            found.handler = self.statement(clause.children[-1])
            self.scope = self.scope.parent
        return self.leave_target(found)

    def do_with(self, node):
        raise SourceError(node.position, "'with' is not allowed in strict mode")

    # Loops and other targets of jumps.

    def enter_target(self, target):
        target.function = self.function
        self.targets.append(target)

    def leave_target(self, target):
        self.targets.pop()
        target.end = self.order
        return target

    def do_labeled(self, node):
        labels = []
        while node.kind == "labeled":
            labels.append(node.children[0].value)
            node = node.children[1]
        if any(label in target.labels for target in self.targets for label in labels) or len(set(labels)) < len(labels):
            raise SourceError(node.position, "a label with this name is already here")
        if node.kind in ("while", "do_while", "for", "for_of", "for_in"):
            return getattr(self, "do_" + node.kind)(node, tuple(labels))
        target = tree.Labeled(node.position, tuple(labels))
        self.enter_target(target)
        target.body = self.nested(node)
        return self.leave_target(target)

    def do_while(self, node, labels=()):
        loop = tree.Loop(node.position, labels)
        self.enter_target(loop)
        loop.test = self.expression(node.children[0])
        loop.body = self.nested(node.children[1])
        return self.leave_target(loop)

    def do_do_while(self, node, labels=()):
        loop = tree.Loop(node.position, labels, test_last=True)
        self.enter_target(loop)
        loop.body = self.nested(node.children[0])
        loop.test = self.expression(node.children[1])
        return self.leave_target(loop)

    def do_for(self, node, labels=()):
        first, test, update, body = node.children
        loop = tree.Loop(node.position, node.value or labels)
        self.scope = Scope(self.scope, self.function)
        if first.kind == "variables":
            self.declare_block([first], False)
            loop.fresh = tuple(self.scope.names.values()) if first.value == "let" else ()
            loop.first = self.statement(first)
        elif first.kind != "omitted":
            loop.first = tree.Evaluate(first.position, self.expression(first))
        self.enter_target(loop)
        loop.test = None if test.kind == "omitted" else self.expression(test)
        loop.update = None if update.kind == "omitted" else self.expression(update)
        loop.body = self.nested(body)
        self.scope = self.scope.parent
        return self.leave_target(loop)

    def do_for_of(self, node, labels=()):
        if node.value == "await":
            if self.function is None:
                raise unsupported(node.position, "async", "'for await' outside a function")
            self.suspends = True
            return self.statement(rewritten(node, labels))
        first, source, body = node.children
        loop = tree.ForOf(node.position, labels, keys=node.kind == "for_in")
        self.scope = Scope(self.scope, self.function)
        if first.kind == "variables":
            self.declare_block([first], False)
        loop.source = self.expression(source)
        self.enter_target(loop)
        if first.kind == "variables":
            loop.target = self.binding_target(first.children[0].children[0])
            loop.declares = tuple(self.scope.names.values())
            for binding in loop.declares:
                binding.ready = True
        else:
            loop.target = self.target(first)
        loop.body = self.nested(body)
        self.scope = self.scope.parent
        return self.leave_target(loop)

    do_for_in = do_for_of

    def do_switch(self, node):
        switch = tree.Switch(node.position)
        switch.subject = self.expression(node.children[0])
        self.scope = Scope(self.scope, self.function)
        self.enter_target(switch)
        clauses = []
        for clause in node.children[1:]:
            statements = clause.children[1:] if clause.kind == "case" else clause.children
            self.scope.clause = clause
            self.declare_block(statements, False)
            clauses.append((clause, statements))
        for clause, statements in clauses:
            self.scope.clause = clause
            test = self.expression(clause.children[0]) if clause.kind == "case" else None
            switch.cases.append((test, self.statements(statements)))
        switch.bindings = list(self.scope.names.values())
        self.scope = self.scope.parent
        return self.leave_target(switch)

    def do_break(self, node):
        label = node.children[0].value if node.children else None
        for target in reversed(self.targets):
            plain = isinstance(target, (tree.Loop, tree.ForOf, tree.Switch))
            if label in target.labels if label is not None else plain:
                target.broken = True
                return tree.Break(node.position, target)
            target.escapes = True
        raise SourceError(node.position, f"no label '{label}' is around this 'break'" if label is not None
                          else "a 'break' needs a loop or a 'switch' around it")

    def do_continue(self, node):
        label = node.children[0].value if node.children else None
        for target in reversed(self.targets):
            if isinstance(target, (tree.Loop, tree.ForOf)) and (label is None or label in target.labels):
                target.continued = True
                return tree.Continue(node.position, target)
            target.escapes = True
        raise SourceError(node.position, "a 'continue' needs a loop around it")


def resolve(node):
    """The module of a syntax tree without imports."""
    resolver = Resolver()
    resolver.declare_module(node)
    return resolver.module(node)


def resolve_files(order):
    """(modules, Traits) of a whole program."""
    resolvers, blocks, made = {file: Resolver(file) for file in order if not isinstance(file, Start)}, {}, set()
    for file, resolver in resolvers.items():
        resolver.declare_module(file.node)
    modules, serial = [], 0
    for file in order:
        if isinstance(file, Start):
            position = file.file.node.position
            load = resolvers[file.file].load_call(file.file, position)
            modules.append(tree.Block(position, [tree.Evaluate(position, load)], []))
            continue
        resolver = resolvers[file]
        resolver.serial = serial
        blocks[file] = resolver.module(file.node)
        modules.append(blocks[file])
        serial = resolver.serial
    for resolver in resolvers.values():
        for binding, callee, call in resolver.space_calls:
            if binding.kind not in ("function", "class") or binding.code is not None and binding.code.uses_this:
                # The namespace is the value of `this`.
                call.callee = tree.Property(call.position, resolver.expression(callee.children[0]), callee.children[1].value)
    while missing := [(file, name) for file in resolvers for name in file.spaces if (file, name) not in made]:
        for file, name in missing:
            made.add((file, name))
            resolver = resolvers[file]
            resolver.serial = serial
            statements, bindings = resolver.add_space(name, file.spaces[name])
            serial = resolver.serial
            blocks[file].statements.extend(statements)
            blocks[file].bindings.extend(bindings)
    for file, resolver in resolvers.items():
        position = file.node.position
        # The names of a namespace are those that the CommonJS file has when the import runs it.
        blocks[file].statements[len(file.captures):len(file.captures)] = [
            tree.Evaluate(position, tree.Call(position, resolver.use(source.space(name), position, called=True), []))
            for source, name in file.stars_used]
    resolvers = list(resolvers.values())
    defined = set().union(*(resolver.defined for resolver in resolvers))
    closes = "return" in defined or any(resolver.suspends for resolver in resolvers)
    promises = any(resolver.promises for resolver in resolvers)
    catches = closes or promises or any(resolver.catches for resolver in resolvers)
    names = frozenset().union(*(file.globals for file in order if not isinstance(file, Start)))
    bigints = any(resolver.bigints for resolver in resolvers)
    return modules, tree.Traits(defined, catches, closes, promises, names, bigints)
