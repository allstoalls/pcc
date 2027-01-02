"""Bind Scala declarations to the source model consumed by PCC's Java analyzers.

Templates and method bodies still have Scala semantics at this boundary. In
particular a block's final expression supplies its value, an omitted parameter
list denotes a parameterless member, and parameters and vals are immutable.
"""
from pcc.frontends.java.source_syntax import Node, SourceClass, SourceField, SourceMethod, Token
from pcc.frontends.java.source_object_types import array_of, is_array, is_reference
from pcc.frontends.java.source_types import ARRAY_COMPONENTS, NamedType

from .lexer import fail


_PRIMITIVES = {"Int": "int", "Long": "long", "Short": "short", "Byte": "byte", "Char": "char",
               "Boolean": "boolean", "Double": "double", "Float": "float"}


def _qualified(dtype, name):
    token = dtype.tokens[0]
    return NamedType(tuple(Token(word, token.filename, token.line, token.column) for word in name.split(".")))


def value_type(dtype, *, result=False):
    name = str(dtype)
    if name == "Unit" and result:
        return "void"
    if name in _PRIMITIVES:
        return _PRIMITIVES[name]
    if _array_type(dtype):
        if len(dtype.arguments) != 1:
            fail(dtype.tokens[0], "Array requires one component type")
        component = value_type(dtype.arguments[0])
        if isinstance(component, str) and component not in ARRAY_COMPONENTS:
            fail(dtype.tokens[0], "unsupported array component " + component, "array-component")
        return array_of(component)
    if dtype.arguments or name == "Unit":
        fail(dtype.tokens[0], f"unsupported Scala type {name}", "type")
    if name in {"Any", "AnyRef"}:
        return _qualified(dtype, "java.lang.Object")
    if name == "Serializable":
        return _qualified(dtype, "java.io.Serializable")
    return dtype


def _array_type(dtype):
    return isinstance(dtype, NamedType) and len(dtype.tokens) == 1 and dtype.tokens[0].text == "Array"


def startup_method(method):
    return (method.token.text == "main" and len(method.parameters) == 1
            and str(method.parameters[0].dtype) == "Array<String>" and str(method.result) == "Unit"
            and not ({"private", "protected"} & method.modifiers.keys()))


def _math_qualifier(node):
    if node.kind == "invoke" and node.children[0].kind == "name":
        return node.children[0].value in ("Math", "math")
    return False


def needs_managed_model(template):
    if template.kind != "object":
        return True
    for method in template.methods:
        if not startup_method(method) and any(_array_type(p.dtype) for p in method.parameters):
            return True
        if _array_type(method.result):
            return True
        pending = [method.body] if method.body else []
        while pending:
            node = pending.pop()
            if (_array_type(node.value) or _math_qualifier(node)
                    or node.kind == "invoke" and node.value in ("indexOf", "lastIndexOf", "contains",
                                                               "substring", "subSequence", "getChars", "toCharArray",
                                                               "replace", "concat", "repeat",
                                                               "startsWith", "endsWith", "compareTo")):
                return True
            pending.extend(node.children)
    return False


class TemplateScope:
    def __init__(self, template, declarations, managed):
        self.template = template
        self.members = {member.token.text for member in template.methods}
        self.members.update(v.token.text for v in template.values)
        self.properties = _properties(template, declarations)
        self.objects = {t.token.text for t in declarations.values() if t.kind == "object"}
        self.managed = managed
        self.static = template.kind == "object"
        self.captured = set()


class Body:
    def __init__(self, scope, parameters, startup=None):
        self.scope = scope
        self.locals = {parameter.token.text for parameter in parameters}
        self.startup = startup

    def expression(self, node):
        kind = node.kind
        if kind in {"block", "unit", "while"}:
            fail(node.token, "value required in this expression", "value-expression")
        if kind == "super" or kind == "this" and self.scope.static:
            fail(node.token, "expression needs a managed receiver", "receiver")
        if kind == "class_new":
            if str(node.value) in self.scope.objects:
                fail(node.token, "a singleton object cannot be instantiated")
            node.value = value_type(node.value)
            if is_array(node.value):
                if len(node.children) != 1:
                    fail(node.token, "new Array requires exactly one length")
                node.kind = "array_new"
            elif not isinstance(node.value, NamedType):
                fail(node.token, "primitive construction is unavailable", "primitive-constructor")
        if kind in {"name", "call"}:
            if self.startup and self.startup.text == node.value:
                fail(node.token, "Scala startup arguments are not yet available", "startup-arguments")
            if node.value in self.locals:
                if kind == "call":
                    if not self.scope.managed or len(node.children) != 1:
                        fail(node.token, "local callable values require apply", "apply")
                    array = Node("name", node.token, node.value)
                    node.kind, node.value = "array_access", None
                    node.children.insert(0, array)
            elif node.value in self.scope.properties:
                if kind == "call":
                    fail(node.token, "a parameterless method takes no argument list")
                node.kind = "call"
            elif kind == "name":
                self.scope.captured.add(node.value)
            elif node.value in {"println", "print"} and node.value not in self.scope.members:
                node.value = "System.out." + node.value
            elif kind == "call" and node.value == "main":
                fail(node.token, "calling the erased startup method", "startup-arguments")
        elif kind in {"invoke", "select"}:
            receiver = node.children[0]
            if receiver.kind == "super":
                if self.scope.static:
                    fail(receiver.token, "an object cannot call super here", "object-inheritance")
                node.kind = "super_call"
                node.children[0] = Node("this", receiver.token)
            elif receiver.kind == "name" and receiver.value not in self.locals and receiver.value in self.scope.objects:
                if node.value == "main":
                    fail(node.token, "calling the erased startup method", "startup-arguments")
                node.kind = "call"
                node.value = receiver.value + "." + node.value
                node.children = node.children[1:]
            elif (_math_qualifier(node) and receiver.value not in self.locals
                  and receiver.value not in self.scope.members):
                # The java.lang.Math static surface and the matching scala.math functions.
                node.kind = "call"
                node.value = "java.lang.Math." + node.value
                node.children = node.children[1:]
            else:
                if not self.scope.managed:
                    self.expression(receiver)
                    fail(node.token, "invocation on a value needs a managed receiver", "receiver")
                node.kind = "field_access" if kind == "select" and node.value == "length" else "method_call"
        elif kind == "if":
            node.kind = "conditional"
        node.children = [self.expression(child) for child in node.children]
        return node

    def statement(self, node, *, returns=False):
        kind = node.kind
        if kind == "block":
            prior = self.locals
            self.locals = prior.copy()
            last = len(node.children) - 1
            node.children = [self.statement(item, returns=returns and i == last)
                             for i, item in enumerate(node.children)]
            self.locals = prior
        elif kind == "var":
            node.children = [self.expression(node.children[0])]
            node.value = "var" if node.value is None else value_type(node.value)
            self.locals.add(node.token.text)
        elif kind == "assign":
            if self.startup and node.token.text == self.startup.text:
                fail(node.token, "cannot reassign an immutable parameter")
            if node.token.text not in self.locals:
                fail(node.token, "assignment requires a local variable", "assignment")
            node.children = [self.expression(node.children[0])]
            if self.scope.managed:
                target = Node("name", node.token, node.token.text)
                mutation = Node("mutation", node.token, node.value, [target, node.children[0]])
                return Node("expression", node.token, children=[mutation])
        elif kind == "update":
            target = self.expression(node.children[0])
            if target.kind != "array_access":
                fail(node.token, "update requires an array element", "update")
            mutation = Node("mutation", node.token, node.value, [target, self.expression(node.children[1])])
            return Node("expression", node.token, children=[mutation])
        elif kind == "return":
            node.children = [self.expression(node.children[0])]
        elif kind == "if":
            condition, yes, no = node.children
            node.value = no.kind != "unit"
            node.children = [self.expression(condition), self.statement(yes, returns=returns),
                             self.statement(no, returns=returns)]
        elif kind == "while":
            condition, body = node.children
            node.children = [self.expression(condition), self.statement(body)]
        elif kind == "unit":
            node.kind = "empty"
        else:
            return Node("return" if returns else "expression", node.token, children=[self.expression(node)])
        return node


def method_model(scope, method):
    template = scope.template
    modifiers = set(method.modifiers) - {"override"}
    if "protected" in modifiers:
        fail(method.token, "Scala protected access needs a subclass qualifier", "protected")
    if "private" not in modifiers:
        modifiers.add("public")
    if template.kind == "object":
        if "override" in method.modifiers:
            fail(method.token, "object methods cannot override here", "object-inheritance")
        modifiers.add("static")
    args = method.parameters
    startup = None
    if method.token.text == "main" and template.kind == "object":
        if not startup_method(method):
            fail(method.token, "expected a public def main(args: Array[String]): Unit")
        # The same startup ABI as the shared Java entry. Never silently replace
        # actual argument access by an empty array or a null reference.
        startup, args = args[0].token, ()
    result = value_type(method.result, result=True)
    if method.body is None:
        if template.kind != "trait" and "abstract" not in template.modifiers:
            fail(method.token, "a concrete template method needs a body")
        if "private" in modifiers or "final" in modifiers:
            fail(method.token, "abstract methods cannot be private or final")
        modifiers.add("abstract")
        body = None
    else:
        binder = Body(scope, method.parameters, startup)
        body = binder.statement(method.body, returns=result != "void")
        if body.kind != "block":
            body = Node("block", method.token, children=[body])
    return SourceMethod(method.token, result, tuple(p.token for p in args), body,
                        owner=template.name.replace(".", "/"), modifiers=frozenset(modifiers),
                        parameter_types=tuple(value_type(p.dtype) for p in args),
                        parameter_final=(True,) * len(args), startup_arguments=startup,
                        override=method.modifiers.get("override"))


def _constructor(program, scope):
    """Initialize immutable storage in the primary constructor, then expose val accessors."""
    statements, fields, getters = [], [], []
    template = scope.template
    parameters = template.parameters
    if template.super_arguments is not None:
        binder = Body(scope, parameters)
        args = [binder.expression(node) for node in template.super_arguments]
        statements.append(Node("constructor_call", template.parents[0].tokens[0], "super", args))
    types = tuple(value_type(p.dtype) for p in parameters)
    for param, dtype in zip(parameters, types):
        name = param.token
        if not param.accessor and name.text not in scope.captured:
            continue
        fields.append(SourceField(name, dtype, None, frozenset({"private", "final"}), program.name, len(fields)))
        field = Node("field_access", name, name.text, [Node("this", name)])
        store = Node("mutation", name, "=", [field, Node("name", name, name.text)])
        statements.append(Node("expression", name, children=[store]))
        if param.accessor:
            read = Node("field_access", name, name.text, [Node("this", name)])
            body = Node("block", name, children=[Node("return", name, children=[read])])
            getters.append(SourceMethod(name, dtype, (), body, owner=program.name, modifiers=frozenset({"public"}),
                                        override=param.override))
    constructor = SourceMethod(
        program.token, "void", tuple(p.token for p in parameters), Node("block", program.token, children=statements),
        owner=program.name, modifiers=frozenset({"public"}), parameter_types=types,
        parameter_final=(True,) * len(fields), is_constructor=True)
    program.constructors = (constructor,)
    program.fields = tuple(fields)
    program.methods += tuple(getters)


def _properties(template, declarations):
    """Visible nullary methods along the unique non-marker parent path."""
    seen, properties = set(), set()
    while template is not None and template.name not in seen:
        seen.add(template.name)
        properties.update(m.token.text for m in template.methods if not m.has_parentheses)
        properties.update(p.token.text for p in template.parameters if p.accessor)
        properties.update(v.token.text for v in template.values)
        parent = next((str(t) for t in template.parents if str(t) != "Serializable"), None)
        if parent is None:
            break
        if "." not in parent:
            local = template.package + "." + parent if template.package else parent
            parent = next((".".join(t.text for t in path) for path in template.imports if path[-1].text == parent),
                          local)
        template = declarations.get(parent)
    return properties


def _object_values(program, template):
    """An immutable, effect-free scalar initializer needs no lazy singleton storage."""
    fields, getters = [], []
    for value in template.values:
        if template.kind != "object" or {"override", "protected"} & value.modifiers.keys():
            fail(value.token, "an instance val needs initialization order and access checks", "instance-val")
        expr = value.initializer
        literal = expr.children[0] if expr.kind == "unary" and expr.value in {"+", "-"} else expr
        if literal.kind == "integer":
            dtype = "long" if literal.value[-1] in "lL" else "int"
        elif expr.kind == "bool":
            dtype = "boolean"
        else:
            fail(expr.token, "object val requires an effect-free scalar literal", "object-initializer")
        if value.dtype is not None:
            dtype = value_type(value.dtype)
            if dtype not in _PRIMITIVES.values():
                fail(value.token, "a reference val requires singleton initialization", "object-initializer")
        fields.append(SourceField(value.token, dtype, expr, frozenset({"private", "static", "final"}),
                                  program.name, len(fields)))
        access = "private" if "private" in value.modifiers else "public"
        read = Node("name", value.token, value.token.text)
        body = Node("block", value.token, children=[Node("return", value.token, children=[read])])
        getters.append(SourceMethod(value.token, dtype, (), body, owner=program.name,
                                    modifiers=frozenset({access, "static"})))
    program.fields = tuple(fields)
    program.methods += tuple(getters)


def template_model(template, declarations, managed):
    """Use one abstract base for a trait on a linear path.

    The unique successor of each super call is its immediate base in this
    domain. Multiple stateful parents would require Scala's full linearization.
    """
    modifiers = (set(template.modifiers) - {"private"}) | {"public"}
    if template.kind == "object":
        if template.parents:
            fail(template.token, "singleton inheritance requires a receiver", "object-inheritance")
        modifiers.add("final")
    elif template.kind == "trait":
        modifiers.add("abstract")
    if {"abstract", "final"} <= modifiers:
        fail(template.token, "a template cannot be both final and abstract")
    parent, interfaces = None, []
    for i, dtype in enumerate(template.parents):
        if str(dtype) in {"Serializable", "java.io.Serializable"}:
            if i == 0 and template.super_arguments is not None:
                fail(dtype.tokens[0], "a marker trait does not take constructor arguments")
            interfaces.append(value_type(dtype))
        elif parent is not None:
            fail(dtype.tokens[0], "multiple parents require Scala trait linearization", "linearization")
        else:
            parent = value_type(dtype)
            if not isinstance(parent, NamedType):
                fail(dtype.tokens[0], "cannot inherit from a primitive type")
            if i != 0:
                fail(dtype.tokens[0], "multiple parents require Scala trait linearization", "linearization")
    scope = TemplateScope(template, declarations, managed)
    methods = tuple(method_model(scope, m) for m in template.methods)
    program = SourceClass(template.name.replace(".", "/"), methods, frozenset(modifiers), template.imports,
                          token=template.token, superclass=parent, interfaces=tuple(interfaces))
    if template.parameters or template.super_arguments is not None:
        _constructor(program, scope)
    if template.values:
        _object_values(program, template)
    return program


def check_managed_project(project):
    """Reject Java-only interpretations after shared overload and type resolution."""
    for program in project.user_programs:
        view = project.own_type(program)
        for method in program.methods:
            if program.superclass and method.override is None and "static" not in method.modifiers:
                for inherited, _ in project.member_methods(program.superclass, method.token.text):
                    if ("abstract" not in inherited.modifiers and project.inheritable(inherited, program)
                            and project.same_signature(method, inherited, view)):
                        fail(method.token, "override modifier required for concrete member " + method.token.text)
            pending = [method.body] if method.body else []
            while pending:
                node = pending.pop()
                if node.kind == "binary" and node.value in {"==", "!="}:
                    types = [child.dtype for child in node.children]
                    if "null" not in types and any(is_reference(t) for t in types):
                        fail(node.token, "Scala reference equality requires null-safe equals", "universal-equality")
                pending.extend(node.children)
