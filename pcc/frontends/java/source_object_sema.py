"""Typing and flow analysis of the native object lane (JLS 5, 6, 8, 11, 14-16).

Scalar expressions, statements, reachability and definite assignment come from
SourceAnalyzer. This owner adds what needs the closed class hierarchy: names
that denote fields, member selection, creation, conversions between primitive
and reference types, String concatenation, lambda expressions, constructors,
initializer order and checked exceptions.

An already typed expression keeps its flow outcomes and is never typed twice;
an implicit conversion rewrites its operand in place to a `convert` node.
"""
from copy import copy, deepcopy
from dataclasses import dataclass, field
from types import SimpleNamespace

from .diagnostics import JavaError
from .object_library import INTRINSICS
from .source_blank_final import BlankFinalFlow
from .source_floating_text import constant_text
from .source_object_project import ObjectProject, method_key
from .source_object_types import (
    CapturedType, Invocation, MemberTable, OBJECT, PendingType, STRING, WildcardType, capture, erased,
    is_array, is_class, is_reference, substitute,
)
from .source_patterns import match_variables, require_distinct
from .source_sema import Binding, SourceAnalyzer
from .source_string_model import MAX_STRING_UNITS
from .source_syntax import Node, SourceClass, SourceField, SourceMethod
from .source_types import (
    ClassType, DECLARED, GenericClassType, NUMERIC, ObjectArrayType, TypeVariable, conditional_type, promoted, widening,
)


THROWABLE = ClassType("java/lang/Throwable")
ITERABLE = "java/lang/Iterable"
CONSTANT_KINDS = frozenset(("integer", "floating", "bool", "char", "string", "name", "unary", "binary",
                            "conditional", "group", "cast"))


@dataclass(frozen=True)
class FieldVariable:
    """A blank final field tracked by JLS 16 inside its initializers."""
    name: str
    owner: str
    dtype: object
    is_final: bool = True
    is_blank_final: bool = True


@dataclass
class LambdaPlan:
    """A lambda body with its synthetic class; captured values become fields."""
    program: object
    method: object
    captures: list = field(default_factory=list)  # (enclosing Binding, body Binding)
    this_type: object = None


@dataclass
class InitializerPlan:
    """Ordered initializer steps of one class, for either staticness."""
    method: object  # holds the locals of the initializer blocks
    steps: tuple
    assigned: frozenset


class FinalFlow(BlankFinalFlow):
    """Definite unassignment over the object lane's expression kinds."""

    def __init__(self, variables, fields=()):
        super().__init__(SimpleNamespace(locals=variables), static_bindings=fields)

    def value(self, node, incoming):
        if node.kind == "conditional":
            return super().value(node, incoming)
        if node.kind == "lambda":
            return incoming
        for child in node.children:
            incoming = self.expression(child, incoming)
        return self.write(node, incoming) if node.kind == "mutation" else incoming

    def statement(self, node, incoming):
        if node.kind in {"throw", "constructor_call"}:
            for child in node.children:
                incoming = self.expression(child, incoming)
            return None if node.kind == "throw" else incoming
        if node.kind == "assert":
            # JLS 16.2.8: V is unassigned after the statement only if it is
            # unassigned both before it and after a true condition.
            condition, failure = node.children
            when_true, when_false = self.condition(condition, incoming)
            self.statement(failure, when_false)
            return self.point(incoming, when_true)
        return super().statement(node, incoming)

    def check(self, statements):
        incoming = self.point(generate=self.universe)
        for item in statements:
            incoming = (self.expression(item.initializer, incoming) if isinstance(item, SourceField)
                        else self.statement(item, incoming))
        before, _ = self.solve()
        for index, node, bit in self.writes:
            if not before[index] & bit:
                category = "field" if isinstance(node.symbol, FieldVariable) else "local"
                node.token.error("blank final " + category + " is not definitely unassigned before this assignment: "
                                 + node.symbol.name)


def ungroup(node):
    while node.kind == "group":
        node = node.children[0]
    return node


def constant_shape(node):
    return node.kind in CONSTANT_KINDS and all(constant_shape(child) for child in node.children)


def ordered_steps(fields, blocks):
    """Field initializers and initializer blocks of one staticness in textual order."""
    remaining, steps = list(blocks), []
    for item in fields:
        while remaining and remaining[0].value <= item.ordinal:
            steps.append(remaining.pop(0))
        if item.initializer is not None:
            steps.append(item)
    return tuple(steps + remaining)


class ObjectAnalyzer(SourceAnalyzer):
    native_array_domain = False

    def __init__(self, program, project):
        super().__init__(program, project)
        self.trusted = project.is_library(program)
        self.static_context = False
        self.blank = {}
        self.initializer = None  # (static, ordinal) of the running initializer step
        self.before_super = False
        self.allowed_throws = ()
        self.string_locals = {}
        self.lambda_frames = []
        self.captured = []
        self.mutated = set()
        self.pending_generic_calls = []

    # Bodies --------------------------------------------------------------

    def begin(self, method, *, static, throws=()):
        self.method = method
        method.locals = []
        self.scopes, self.controls = [{}], []
        self.constant_locals, self.string_locals = {}, {}
        self.static_context, self.allowed_throws = static, tuple(throws)
        self.blank, self.initializer, self.before_super = {}, None, False
        self.lambda_frames, self.captured, self.mutated = [], [], set()
        self.current_native_initializer = None
        # Only deferred implicit calls are recorded; ordinary method bodies
        # pay no recursive whole-body scan for the new inference boundary.
        self.pending_generic_calls = []

    def flow_variables(self):
        variables = set(self.method.locals)
        for frame in self.lambda_frames:
            variables.update(frame["outer"])
        variables.update(self.blank.values())
        return variables

    def declare_parameters(self, method):
        return {self.declare(token, dtype, final) for token, dtype, final in zip(
            method.parameters, method.parameter_types, method.parameter_final or (False,) * len(method.parameters))}

    def finish(self, statements, fields=()):
        """Checks that need the whole body: captured and blank final variables."""
        for call in self.pending_generic_calls:
            if isinstance(call.dtype, PendingType) and call.dtype.kind == "generic_call":
                self.project.implicit_gap(call.token, "this result context has no admitted target or standalone owner")
        for binding, token in self.captured:
            if binding in self.mutated:
                token.error("local variables referenced from a lambda expression must be final or effectively final: "
                            + binding.name)
        variables = [binding for binding in self.method.locals if binding.is_blank_final]
        if variables or fields:
            for statement in statements:
                self.reject_try_with_blank_finals(statement)
            FinalFlow(variables, tuple(fields)).check(statements)

    def reject_try_with_blank_finals(self, node):
        """DU is a separate must analysis: do not reuse normal-only flow on try."""
        if isinstance(node, SourceField):
            return
        if node.kind == "try":
            node.token.error("exceptional definite unassignment of blank finals is not implemented",
                             code="java.unsupported.runtime-statements")
        if node.kind != "lambda":
            for child in node.children:
                self.reject_try_with_blank_finals(child)

    def analyze_method(self, method):
        if method.body is None:
            return
        self.begin(method, static="static" in method.modifiers, throws=method.throws)
        outgoing = self.statement(method.body, self.declare_parameters(method))
        if method.result != "void" and outgoing is not None:
            method.token.error("missing return in " + str(method.result) + " method")
        self.finish([method.body])

    def analyze_initializers(self, static):
        """JLS 12.4.2 step 9 or 12.5 step 4: initializer steps in textual order."""
        program = self.program
        selected = [item for item in program.fields if ("static" in item.modifiers) == static]
        steps = ordered_steps(selected, program.static_initializers if static else program.instance_initializers)
        method = SourceMethod(program.token, "void", (), Node("block", program.token), owner=program.name,
                              modifiers=frozenset(("static",) if static else ()))
        throws = ()
        if not static and program.constructors:
            first, *rest = program.constructors
            throws = [dtype for dtype in first.throws if all(
                any(self.project.subtype(dtype, item) for item in other.throws) for other in rest)]
        self.begin(method, static=static, throws=throws)
        self.blank = {item.token.text: FieldVariable(item.token.text, program.name, item.dtype)
                      for item in selected if "final" in item.modifiers and item.initializer is None}
        assigned = set()
        for step in steps:
            self.scopes, self.controls = [{}], []
            if isinstance(step, SourceField):
                self.initializer = (static, step.ordinal)
                self.expression(step.initializer, assigned)
                self.assignment_value(step.initializer, step.dtype)
                continue
            self.initializer = (static, step.value)
            self.current_native_initializer = step
            outgoing = self.statement(step, assigned)
            self.current_native_initializer = None
            if outgoing is None:
                step.token.error("an initializer must be able to complete normally")
            assigned = outgoing
        self.finish(steps, self.blank.values())
        assigned = frozenset(assigned) & frozenset(self.blank.values())
        if static:
            for variable in self.blank.values():
                if variable not in assigned:
                    program.token.error("blank static final field " + variable.name
                                        + " is not definitely assigned by a static initializer")
        return InitializerPlan(method, steps, assigned)

    def analyze_constructor(self, constructor, initializers):
        program = self.program
        self.begin(constructor, static=False, throws=constructor.throws)
        assigned = self.declare_parameters(constructor)
        children = constructor.body.children
        if program.superclass is not None and not (children and children[0].kind == "constructor_call"):
            children.insert(0, Node("constructor_call", constructor.token, "super"))
        call = children[0] if program.superclass is not None else None
        fields = {item.name: item for item in (
            FieldVariable(item.token.text, program.name, item.dtype) for item in program.fields
            if "static" not in item.modifiers and "final" in item.modifiers and item.initializer is None)}
        statements = [constructor.body]
        if call is not None:
            self.before_super = True
            self.static_context = True
            for argument in call.children:
                self.expression(argument, assigned)
            self.before_super = self.static_context = False
            target = self.project.own_type(program) if call.value == "this" else program.superclass
            self.select_constructor(call, target, call.children, superclass=call.value == "super")
            constructor.constructor_target = call.symbol.method
            children = children[1:]
        delegated = call is not None and call.value == "this"
        self.blank = fields
        if delegated:
            assigned |= set(fields.values())
        else:
            assigned |= initializers.assigned
            statements = [*initializers.steps, Node("block", constructor.body.token, children=children)]
        self.scopes.append({})
        assigned = self.statements(children, assigned)
        self.scopes.pop()
        constructor.body.completes = assigned is not None
        if assigned is not None:
            self.require_fields_assigned(constructor.token, assigned)
        self.finish(statements if not delegated else [constructor.body], () if delegated else fields.values())
        if delegated:
            for node in self.field_writes(constructor.body):
                node.token.error("blank final field may already have been assigned: " + node.symbol.name)

    def field_writes(self, node):
        if node.kind == "mutation" and isinstance(node.symbol, FieldVariable):
            yield node
        for child in node.children:
            yield from self.field_writes(child)

    def require_fields_assigned(self, token, assigned):
        for variable in self.blank.values():
            if variable not in assigned:
                token.error("blank final field might not have been initialized: " + variable.name)

    def check_constructor_cycles(self):
        for constructor in self.program.constructors:
            seen, current = [], constructor
            while current is not None and current.owner == self.program.name:
                if any(current is other for other in seen):
                    constructor.token.error("recursive constructor invocation")
                seen.append(current)
                current = current.constructor_target

    # Conversions ---------------------------------------------------------

    def rewrite(self, node, other):
        """Make `node` the expression `other` without changing its parent."""
        outcomes = node.flow_outcomes
        node.__dict__.update(copy(other).__dict__)
        if node.flow_outcomes is None:
            node.flow_outcomes = outcomes

    def convert(self, node, dtype, value, symbol):
        inner = copy(node)
        node.kind, node.value, node.children, node.dtype, node.symbol = "convert", value, [inner], dtype, symbol
        node.constant = node.string_constant = node.operation_type = None

    def member(self, dtype, name, parameters=()):
        """An owned member used by the language itself (boxing, iteration)."""
        for method, owner in self.project.member_methods(dtype, name):
            types, result = self.project.applied(method, owner)
            if types == tuple(parameters):
                mode = ("static" if "static" in method.modifiers else
                        "special" if "final" in self.project.program_of(method.owner).modifiers else "virtual")
                return Invocation(method, types, result, mode=mode)
        raise AssertionError("missing owned member " + str(dtype) + "." + name)

    def box(self, node, primitive):
        if primitive in ("float", "double"):
            node.token.error("boxing of float and double requires owned decimal conversion",
                             code="java.unsupported.implicit-type-metadata")
        if node.dtype != primitive:
            node.constant = node.constant & 0xffff if primitive == "char" else node.constant
            node.dtype = primitive
        boxed = self.project.box(primitive)
        self.convert(node, boxed, "box", self.member(boxed, "valueOf", (primitive,)))

    def unbox(self, node):
        primitive = self.project.unboxed(node.dtype)
        if primitive is not None:
            self.convert(node, primitive, "unbox", self.member(self.project.box(primitive), primitive + "Value"))

    def primitive_operand(self, node):
        self.standalone(node)
        if is_reference(node.dtype):
            self.unbox(node)

    def require_int(self, node):
        self.primitive_operand(node)
        super().require_int(node)

    def require_numeric(self, node):
        self.primitive_operand(node)
        super().require_numeric(node)

    def assignment_value(self, node, target):
        """JLS 5.2/5.3 conversion of a typed expression to `target`, in place."""
        if isinstance(node.dtype, PendingType):
            self.complete(node, target)
            return
        source = node.dtype
        if source == "void":
            node.token.error("a void method invocation has no value")
        if isinstance(target, str):
            if is_reference(source):
                primitive = self.project.unboxed(source)
                if primitive is None or not widening(primitive, target):
                    node.token.error("incompatible types: " + str(source) + " cannot be converted to " + target)
                self.unbox(node)
            super().assignment_value(node, target)
            return
        if isinstance(source, str) and source in DECLARED:
            narrow = self.project.unboxed(target)
            bounds = {"byte": (-128, 127), "short": (-32768, 32767), "char": (0, 65535)}
            if (narrow in bounds and source in {"byte", "short", "char", "int"} and node.constant is not None
                    and bounds[narrow][0] <= node.constant <= bounds[narrow][1]):
                self.box(node, narrow)
            elif self.project.subtype(self.project.box(source), target):
                self.box(node, source)
            else:
                node.token.error("incompatible types: " + source + " cannot be converted to " + str(target))
            return
        inner = ungroup(node)
        if inner.kind == "conditional":
            for arm in inner.children[1:]:
                self.assignment_value(arm, target)
            while node.kind == "group":
                node.dtype, node = target, node.children[0]
            node.dtype = target
            return
        if not self.project.subtype(source, target):
            node.token.error("incompatible types: " + str(source) + " cannot be converted to " + str(target))

    def complete(self, node, target):
        """Type a poly expression against its target type (JLS 15.9.3, 15.25, 15.27.3)."""
        kind = node.dtype.kind
        if node.kind == "group":
            self.complete(node.children[0], target)
            node.dtype = node.children[0].dtype
            return
        if kind == "conditional":
            if isinstance(target, str):
                node.token.error("incompatible conditional operand types for " + target)
            for arm in node.children[1:]:
                self.assignment_value(arm, target)
            node.dtype = target
        elif kind == "diamond":
            self.complete_diamond(node, target)
        elif kind == "generic_call":
            self.complete_implicit_call(node, target)
        else:
            self.complete_lambda(node, target)

    def standalone(self, node):
        """A poly expression outside an assignment or invocation context."""
        if not isinstance(node.dtype, PendingType):
            return
        if node.dtype.kind == "diamond":
            self.complete(node, OBJECT)
        elif node.dtype.kind == "generic_call":
            self.complete(node, None)
        elif node.dtype.kind == "conditional":
            node.token.error("a conditional expression of unrelated reference types requires a least upper bound",
                             code="java.unsupported.reference-conditional")
        else:
            node.token.error("a lambda expression requires a functional interface target type")

    def require_handled(self, dtype, token):
        """JLS 11.2.3: a checked exception must be declared by the body's throws clause."""
        if self.project.is_checked(dtype) and not any(
                self.project.subtype(dtype, item) for item in self.allowed_throws):
            token.error("unreported exception " + str(dtype) + " must be declared to be thrown")

    # Expressions ---------------------------------------------------------

    def expression(self, node, assigned):
        if node.flow_outcomes is not None:
            yes, no = node.flow_outcomes
            assigned.clear()
            assigned.update(yes & no)
            return
        super().expression(node, assigned)

    def condition(self, node, assigned):
        outcomes = self.flow_expression(node, assigned)
        self.primitive_operand(node)
        if node.dtype != "boolean":
            node.token.error("Java condition requires boolean, not integer truth conversion")
        return outcomes

    def expression_outcomes(self, node, assigned):
        if node.kind == "instanceof" and node.pattern is not None:
            return set(assigned) | {node.pattern.symbol}, set(assigned)
        return super().expression_outcomes(node, assigned)

    def reference_expression(self, node, assigned):
        self.expression(node, assigned)
        self.standalone(node)
        if node.dtype == "void":
            node.token.error("a void method invocation has no value")

    def type_expression(self, node, assigned):
        kind = node.kind
        if kind == "group":
            self.type_group(node, assigned)
        elif kind == "null":
            self.type_null(node, assigned)
        elif kind == "string":
            self.type_string(node, assigned)
        elif kind == "this":
            self.type_this(node, assigned)
        elif kind == "name":
            self.type_name(node, assigned)
        elif kind == "field_access":
            self.type_field_access(node, assigned)
        elif kind == "super_field":
            self.type_super_field(node, assigned)
        elif kind == "array_access":
            self.type_array_access(node, assigned)
        elif kind == "array_new":
            self.type_array_new(node, assigned)
        elif kind == "array_initializer":
            self.type_array_initializer(node, assigned)
        elif kind == "instanceof":
            self.type_instanceof(node, assigned)
        elif kind == "cast":
            self.type_cast(node, assigned)
        elif kind == "conditional":
            self.type_conditional(node, assigned)
        elif kind == "call":
            self.type_call(node, assigned)
        elif kind == "method_call":
            self.type_method_call(node, assigned)
        elif kind == "super_call":
            self.type_super_call(node, assigned)
        elif kind == "class_new":
            self.type_class_new(node, assigned)
        elif kind == "lambda":
            self.type_lambda(node, assigned)
        else:
            if kind == "unary" and node.value == "!":
                self.expression(node.children[0], assigned)
                self.primitive_operand(node.children[0])
            super().type_expression(node, assigned)

    def type_group(self, node, assigned):
        child = node.children[0]
        self.expression(child, assigned)
        node.dtype, node.constant, node.string_constant = child.dtype, child.constant, child.string_constant

    def type_null(self, node, assigned):
        node.dtype = "null"

    def type_string(self, node, assigned):
        node.dtype, node.string_constant = STRING, tuple(node.value)

    def type_this(self, node, assigned):
        if self.static_context:
            node.token.error("cannot reference this before the superclass constructor has been called"
                             if self.before_super else "this cannot be referenced from a static context")
        node.dtype = self.project.own_type(self.program)
        for frame in self.lambda_frames:
            frame["plan"].this_type = node.dtype

    def local(self, name):
        return next((scope[name] for scope in reversed(self.scopes) if name in scope), None)

    def capture_local(self, binding, token):
        """The body variable of a lambda that holds an enclosing local's value."""
        for depth, frame in enumerate(self.lambda_frames):
            if binding not in frame["outer"]:
                continue
            found = frame["inner"].get(binding)
            if found is None:
                if binding in self.unset_locals:
                    token.error("capturing a local declared without an initializer requires effectively-final analysis",
                                code="java.unsupported.object-expressions")
                method = frame["method"]
                found = Binding(binding.name, len(method.locals), binding.dtype, True)
                method.locals.append(found)
                frame["inner"][binding] = found
                frame["plan"].captures.append((binding, found))
                self.captured.append((binding, token))
                for inner in self.lambda_frames[depth + 1:]:
                    inner["outer"].add(found)
            binding = found
        return binding

    @property
    def unset_locals(self):
        return self.__dict__.setdefault("_unset_locals", set())

    def type_name(self, node, assigned):
        parts = node.value.split(".")
        base, used = self.name_prefix(parts, node.token, assigned)
        if base is None:
            target, used = self.project.type_prefix(self.program, parts, node.token)
            if target is None:
                node.token.error("cannot find symbol " + node.value if len(parts) == 1 else
                                 "unresolved name " + node.value + ": neither a variable nor an owned or supplied type",
                                 code=None if len(parts) == 1 else "java.unsupported.implicit-type-metadata")
            if used == len(parts):
                node.token.error("a type name is not an expression: " + node.value)
            base = Node("static", node.token, parts[used])
            self.static_member(base, ClassType(target.name))
            used += 1
        for name in parts[used:]:
            outer = Node("field_access", node.token, name, [base])
            self.expression(outer, assigned)
            base = outer
        self.rewrite(node, base)

    def name_prefix(self, parts, token, assigned):
        """A typed local or field for the first identifier (JLS 6.5.2), else None."""
        node = Node("variable", token, parts[0])
        binding = self.local(parts[0])
        if binding is not None:
            self.require_completed_local(binding, token)
            node.kind, node.dtype = "local", capture(binding.dtype)
            if binding in self.constant_locals:
                node.constant = self.constant_locals[binding]
            elif binding in self.string_locals:
                node.string_constant = self.string_locals[binding]
            if binding not in assigned:
                token.error("local variable is not definitely assigned: " + binding.name)
            node.symbol = (binding if node.constant is not None or node.string_constant is not None
                           else self.capture_local(binding, token))
        elif not self.simple_field(node, assigned):
            return None, 0
        node.flow_outcomes = (frozenset(assigned), frozenset(assigned))
        return node, 1

    def lookup_field(self, name, token):
        """(field, owner type, declaring lexical class) for a simple name, or None."""
        for owner in self.project.lexical_classes(self.program):
            found = self.project.find_field(self.project.own_type(owner), name)
            if found is not None:
                return (*found, owner)
        single, demand = self.project.static_imports.get(self.project.nest_root(self.program).name, ({}, ()))
        for targets in (single.get(name, ()), demand):
            found = {}
            for target in targets:
                item = self.project.find_field(ClassType(target.name), name)
                if item is not None and self.project.importable(self.program, item[0]):
                    found[item[0].owner] = item
            if len(found) > 1:
                token.error("ambiguous static imported field " + name)
            for item in found.values():
                return (*item, None)
        return None

    def simple_field(self, node, assigned, *, target=False):
        name = node.value
        found = self.lookup_field(name, node.token)
        if found is None:
            return False
        item, owner, declaring = found
        static = "static" in item.modifiers
        if (self.initializer is not None and not target and declaring is self.program
                and item.owner == self.program.name and static == self.initializer[0]
                and item.ordinal >= self.initializer[1]):
            node.token.error("illegal forward or self reference in a field initializer")
        if static:
            node.kind, node.symbol, node.dtype = "static_field", item, self.member_type(item, owner, target)
            node.children = []
        else:
            if declaring is not self.program or self.static_context:
                node.token.error("instance field " + name + " cannot be referenced from a static context")
            receiver = Node("this", node.token)
            self.expression(receiver, set(assigned))
            node.kind, node.symbol, node.dtype = "field", item, self.member_type(item, owner, target)
            node.children = [receiver]
        if not target:
            self.read_field(node, item, assigned, name=True)
        return True

    def member_type(self, item, owner, target=False):
        """JLS 6.5.6: capture applies to a value, not to an assigned variable."""
        dtype = substitute(item.dtype, self.project.arguments_of(owner))
        return dtype if target else capture(dtype)

    def read_field(self, node, item, assigned, *, name):
        """Blank-final reads and constant variables (JLS 4.12.4, 16)."""
        variable = self.blank.get(item.token.text) if item.owner == self.program.name else None
        if variable is not None and variable not in assigned and not self.lambda_frames:
            node.token.error("blank final field might not have been initialized: " + variable.name)
        if name:
            constant = self.project.constant_of(item)
            if constant is not None:
                if isinstance(constant, tuple):
                    node.string_constant = constant
                else:
                    node.constant = constant

    def static_member(self, node, dtype, receiver=None):
        """`Type.name`, or a static field selected through an instance expression."""
        found = self.project.find_field(dtype, node.value)
        if found is None:
            self.missing_member(node.token, dtype, node.value, "field")
        item, _ = found
        if not self.project.accessible(self.program, item):
            node.token.error("source field is not accessible: " + node.value)
        if "static" not in item.modifiers:
            node.token.error("instance field " + node.value + " cannot be referenced from a static context")
        node.kind, node.symbol, node.dtype = "static_field", item, capture(item.dtype)
        node.children = [] if receiver is None else [receiver]
        if receiver is None:
            node.flow_outcomes = None
            self.read_field(node, item, set(self.blank.values()), name=True)
            node.flow_outcomes = (frozenset(), frozenset())
        return node

    def missing_member(self, token, dtype, name, kind):
        """An unknown member of an owned type is a gap, not an invalid program."""
        for owner in self.project.supertypes(dtype):
            if is_class(owner) and owner != OBJECT and self.project.is_library(self.project.program_of(owner.class_name)):
                token.error("the owned definition of " + str(ClassType(owner.class_name)) + " has no " + kind + " "
                            + name + " for this use", code="java.unsupported.implicit-type-metadata")
        token.error("cannot find " + kind + " " + name + " in " + str(dtype))

    def type_field_access(self, node, assigned, *, target=False):
        receiver, = node.children
        self.reference_expression(receiver, assigned)
        self.select_field(node, receiver, receiver.dtype, assigned, target=target)

    def type_super_field(self, node, assigned, *, target=False):
        receiver, = node.children
        self.expression(receiver, assigned)
        self.select_field(node, receiver, self.program.superclass or OBJECT, assigned, target=target)

    def select_field(self, node, receiver, dtype, assigned, *, target=False):
        if is_array(dtype) and node.value == "length":
            if target:
                node.token.error("array length is final and cannot be assigned")
            node.kind, node.dtype = "array_length", "int"
            return
        if not is_reference(dtype) or dtype == "null":
            node.token.error(str(dtype) + " has no fields")
        while isinstance(dtype, CapturedType):
            dtype = dtype.upper
        found = self.project.find_field(dtype, node.value) if is_class(dtype) else None
        if found is None:
            self.missing_member(node.token, dtype, node.value, "field")
        item, owner = found
        if not self.project.accessible(self.program, item):
            node.token.error("source field is not accessible: " + node.value)
        node.symbol = item
        if "static" in item.modifiers:
            node.kind, node.dtype = "static_field", item.dtype if target else capture(item.dtype)
            return
        node.kind, node.dtype = "field", self.member_type(item, owner, target)
        if not target and ungroup(receiver).kind == "this":
            self.read_field(node, item, assigned, name=False)

    def type_array_access(self, node, assigned):
        array, index = node.children
        self.reference_expression(array, assigned)
        if not is_array(array.dtype):
            node.token.error("array required, but " + str(array.dtype) + " found")
        self.expression(index, assigned)
        self.array_dimension(index)
        node.dtype = capture(array.dtype.component)

    def array_dimension(self, node):
        self.require_int(node)
        if node.dtype == "long":
            node.token.error("an array index or dimension must promote to int, not long")

    def check_reifiable(self, dtype, token):
        while isinstance(dtype, ObjectArrayType):
            dtype = dtype.component
        if isinstance(dtype, (TypeVariable, CapturedType)) or isinstance(dtype, GenericClassType) and not all(
                isinstance(item, WildcardType) and item.kind is None for item in dtype.arguments):
            token.error("a generic type is not reifiable here: " + str(dtype))

    def resolve(self, dtype, *, raw=False):
        return self.project.resolve_type(self.program, dtype, raw=raw or self.trusted,
                                         static=self.static_context and not self.before_super, method=self.method)

    def type_array_new(self, node, assigned):
        node.dtype = self.resolve(node.value)
        self.check_reifiable(node.dtype, node.token)
        for dimension in node.children:
            self.expression(dimension, assigned)
            self.array_dimension(dimension)

    def type_array_initializer(self, node, assigned):
        node.dtype = self.resolve(node.value)
        if not self.trusted:
            self.check_reifiable(node.dtype, node.token)
        for child in node.children:
            self.expression(child, assigned)
            self.assignment_value(child, node.dtype.component)

    def type_instanceof(self, node, assigned):
        operand, = node.children
        self.reference_expression(operand, assigned)
        pattern = node.pattern
        # `instanceof List` tests an erased type; a pattern variable needs a declarable one.
        target = self.resolve(node.value, raw=pattern is None)
        if not is_reference(target):
            node.token.error("instanceof requires a reference type")
        self.check_reifiable(target, node.token)
        if not is_reference(operand.dtype) or not self.project.castable(operand.dtype, target):
            node.token.error("incompatible instanceof types " + str(operand.dtype) + " and " + str(target))
        node.value, node.dtype = target, "boolean"
        if pattern is not None:
            pattern.symbol = self.new_local(pattern.token, target, pattern.is_final)

    def type_cast(self, node, assigned):
        operand, = node.children
        self.expression(operand, assigned)
        target = node.value if node.value in DECLARED else self.resolve(node.value, raw=False)
        if isinstance(operand.dtype, PendingType):
            if operand.dtype.kind == "generic_call":
                # A cast is not an assignment/invocation inference target
                # for a method invocation (JLS 15.12/15.16).
                self.standalone(operand)
            else:
                self.complete(operand, target)
        if operand.dtype == "void":
            node.token.error("a void method invocation cannot be cast")
        if isinstance(target, str):
            if is_reference(operand.dtype):
                primitive = self.project.unboxed(operand.dtype)
                if primitive is None and is_class(operand.dtype) and self.project.subtype(
                        self.project.box(target), operand.dtype):
                    inner = copy(operand)
                    operand.kind, operand.value, operand.children = "cast_reference", self.project.box(target), [inner]
                    operand.dtype, operand.operation_type, primitive = operand.value, "checked", target
                if primitive is None or not widening(primitive, target):
                    node.token.error("incompatible types: " + str(operand.dtype) + " cannot be cast to " + target)
                self.unbox(operand)
            super().type_expression(node, assigned)
            return
        if isinstance(operand.dtype, str) and operand.dtype in DECLARED:
            if not self.project.subtype(self.project.box(operand.dtype), target):
                node.token.error("incompatible types: " + operand.dtype + " cannot be cast to " + str(target))
            self.box(operand, operand.dtype)
        if not self.project.castable(operand.dtype, target):
            node.token.error("incompatible types: " + str(operand.dtype) + " cannot be cast to " + str(target))
        if self.project.unchecked(operand.dtype, target) and not self.trusted:
            node.token.error("an unchecked cast to " + str(target) + " requires heap-pollution checks",
                             code="java.unsupported.generic-declarations")
        node.kind, node.dtype, node.string_constant = "cast_reference", target, operand.string_constant
        node.operation_type = None if self.project.subtype(erased(operand.dtype), erased(target)) else "checked"

    def type_conditional(self, node, assigned):
        condition, yes, no = node.children
        when_true, when_false = self.condition(condition, assigned)
        proved, refuted = match_variables(condition)
        self.within(proved, self.flow_expression, yes, when_true)
        self.within(refuted, self.flow_expression, no, when_false)
        # JLS 6.3.1.4: the operands may not introduce one name twice.
        for left in (proved, *match_variables(yes)):
            for right in match_variables(no):
                require_distinct(node.token, left, right)
        for left in match_variables(yes):
            require_distinct(node.token, refuted, left)
        if "void" in (yes.dtype, no.dtype):
            node.token.error("conditional operands cannot have void type")
        if any(isinstance(arm.dtype, PendingType) and arm.dtype.kind == "generic_call" for arm in (yes, no)):
            self.project.implicit_gap(node.token, "conditional poly-expression inference is not admitted")
        if isinstance(yes.dtype, PendingType) or isinstance(no.dtype, PendingType):
            node.dtype = PendingType("conditional", node)
            return
        kinds = [dtype if isinstance(dtype, str) and dtype != "null" else self.project.unboxed(dtype)
                 for dtype in (yes.dtype, no.dtype)]
        if yes.dtype != no.dtype and None not in kinds and (kinds[0] == kinds[1] or not {"boolean"} & set(kinds)):
            self.primitive_operand(yes)
            self.primitive_operand(no)
        if yes.dtype in DECLARED and no.dtype in DECLARED and (
                yes.dtype == no.dtype or "boolean" not in (yes.dtype, no.dtype)):
            node.dtype = conditional_type(yes, no, node.token)
            if all(child.constant is not None for child in node.children):
                chosen = yes if condition.constant else no
                self.fold_conditional(node, chosen)
            return
        for arm in (yes, no):
            if arm.dtype in DECLARED:
                self.box(arm, arm.dtype)
        left, right = yes.dtype, no.dtype
        if left == "null" or right != "null" and self.project.subtype(left, right):
            node.dtype = right
        elif right == "null" or self.project.subtype(right, left):
            node.dtype = left
        else:
            node.dtype = PendingType("conditional", node)
        if (condition.constant is not None and yes.string_constant is not None and no.string_constant is not None):
            node.string_constant = yes.string_constant if condition.constant else no.string_constant

    @staticmethod
    def fold_conditional(node, chosen):
        from .floating_semantics import converted_constant
        node.constant = converted_constant(chosen.constant, chosen.dtype, node.dtype)

    def typed_binary_extension(self, node):
        left, right = node.children
        for operand in (left, right):
            self.standalone(operand)
            if operand.dtype == "void":
                operand.token.error("a void method invocation has no value")
        if node.value == "+" and STRING in (left.dtype, right.dtype):
            node.dtype, node.operation_type = STRING, "string"
            texts = [self.string_operand(operand) for operand in (left, right)]
            if None not in texts:
                node.string_constant = texts[0] + texts[1]
                if len(node.string_constant) > MAX_STRING_UNITS:
                    node.token.error("String source constant exceeds the bounded UTF-16 value/folding budget",
                                     code="java.unsupported.string-literals")
            return True
        kinds = [dtype if isinstance(dtype, str) and dtype != "null" else self.project.unboxed(dtype)
                 for dtype in (left.dtype, right.dtype)]
        if node.value in {"==", "!="} and is_reference(left.dtype) and is_reference(right.dtype):
            if not self.project.castable(left.dtype, right.dtype):
                node.token.error("incomparable types: " + str(left.dtype) + " and " + str(right.dtype))
            node.operation_type, node.dtype = "reference", "boolean"
            return True
        if None not in kinds and (node.value in {"&&", "||"} or kinds == ["boolean", "boolean"]):
            self.primitive_operand(left)
            self.primitive_operand(right)
        return False

    def string_operand(self, node):
        """Units of a constant operand, None for a run-time string conversion."""
        if node.string_constant is not None:
            return node.string_constant
        if node.constant is not None:
            return constant_text(node)
        if node.dtype in ("float", "double"):
            node.token.error("String conversion of float and double requires owned decimal conversion",
                             code="java.unsupported.string-literals")
        return None

    # Assignment ----------------------------------------------------------

    def mutation(self, node, assigned):
        target = ungroup(node.children[0])
        variable = self.assignment_target(target, assigned)
        rhs = node.children[1:]
        operation = node.value
        dtype = target.dtype
        chain = node.children[0]
        while chain is not target:
            chain.dtype = dtype
            chain.flow_outcomes = (frozenset(assigned), frozenset(assigned))
            chain = chain.children[0]
        target.flow_outcomes = (frozenset(assigned), frozenset(assigned))
        node.symbol, node.dtype = variable, dtype
        if operation != "=" and variable is not None and variable not in assigned:
            node.token.error(("local variable is not definitely assigned: " if isinstance(variable, Binding) else
                              "blank final field might not have been initialized: ") + variable.name)
        for child in rhs:
            self.expression(child, assigned)
        if operation == "=":
            self.assignment_value(rhs[0], dtype)
        else:
            self.compound(node, dtype, rhs)
        if variable is not None:
            assigned.add(variable)

    def compound(self, node, dtype, rhs):
        operator = node.value[:-1]
        primitive = dtype if isinstance(dtype, str) else self.project.unboxed(dtype)
        if node.value == "+=" and (dtype == STRING or rhs[0].dtype == STRING):
            if not self.project.subtype(STRING, dtype):
                node.token.error("incompatible types: String cannot be converted to " + str(dtype))
            self.standalone(rhs[0])
            if rhs[0].dtype == "void":
                rhs[0].token.error("a void method invocation has no value")
            self.string_operand(rhs[0])
            node.operation_type = "string"
            return
        if primitive in ("float", "double") and dtype != primitive:
            node.token.error("boxed float and double arithmetic requires owned decimal conversion",
                             code="java.unsupported.implicit-type-metadata")
        if node.value in ("++", "--", "post++", "post--"):
            if primitive not in NUMERIC:
                node.token.error("increment/decrement requires an integer variable or floating variable")
            node.operation_type = promoted(primitive)
        elif operator in ("&", "|", "^") and primitive == "boolean":
            self.primitive_operand(rhs[0])
            if rhs[0].dtype != "boolean":
                node.token.error("boolean compound assignment requires a boolean operand")
            node.operation_type = "boolean"
        else:
            integral = operator in {"&", "|", "^", "<<", ">>", ">>>"}
            if primitive not in NUMERIC or integral and primitive in ("float", "double"):
                node.token.error("compound arithmetic requires an integer variable" if integral else
                                 "compound arithmetic requires an integer variable or floating variable")
            (self.require_int if integral else self.require_numeric)(rhs[0])
            node.operation_type = promoted(primitive, rhs[0].dtype, shift=operator in ("<<", ">>", ">>>"))
        if operator in ("/", "%"):
            self.arithmetic_domain(node, operator, node.operation_type, rhs[0])
        if dtype != primitive and node.operation_type != primitive:
            node.token.error("incompatible types in boxed compound assignment")

    def require_nonzero_constant_divisor(self, node):
        """The lowering checks a zero divisor and throws ArithmeticException."""

    def assignment_target(self, target, assigned):
        """Type a variable without reading it; its tracked identity, or None."""
        if target.kind == "array_access":
            self.type_array_access(target, assigned)
            return None
        if target.kind == "name":
            parts = target.value.split(".")
            binding = self.local(parts[0])
            if len(parts) == 1 and binding is not None:
                self.require_completed_local(binding, target.token)
                if any(binding in frame["outer"] for frame in self.lambda_frames):
                    target.token.error("local variables referenced from a lambda expression must be final or "
                                       "effectively final: " + binding.name)
                if binding.is_final and not binding.is_blank_final:
                    target.token.error("cannot assign an initialized final local or final parameter: " + binding.name)
                if binding not in self.unset_locals:
                    self.mutated.add(binding)
                target.kind, target.symbol, target.dtype = "local", binding, binding.dtype
                return binding
            if len(parts) == 1:
                if not self.simple_field(target, assigned, target=True):
                    target.token.error("cannot find symbol " + target.value)
                return self.writable_field(target, simple=True)
            receiver = Node("name", target.token, ".".join(parts[:-1]))
            if self.local(parts[0]) is None and self.lookup_field(parts[0], target.token) is None:
                owner, used = self.project.type_prefix(self.program, parts, target.token)
                if owner is not None and used == len(parts) - 1:
                    target.value = parts[-1]
                    self.static_member(target, ClassType(owner.name))
                    target.dtype = target.symbol.dtype
                    target.constant = target.string_constant = None
                    return self.writable_field(target, simple=False)
            target.kind, target.value, target.children = "field_access", parts[-1], [receiver]
        if target.kind in {"field_access", "super_field"}:
            simple = target.kind == "field_access" and ungroup(target.children[0]).kind == "this"
            handler = self.type_field_access if target.kind == "field_access" else self.type_super_field
            handler(target, assigned, target=True)
            return self.writable_field(target, simple=simple)
        target.token.error("assignment or increment requires a variable")

    def writable_field(self, node, *, simple):
        item = node.symbol
        if "final" not in item.modifiers:
            return None
        variable = self.blank.get(item.token.text) if item.owner == self.program.name else None
        if variable is None or not simple or self.lambda_frames:
            node.token.error("cannot assign a value to final field " + item.token.text)
        return variable

    # Invocation and creation ---------------------------------------------

    def arguments(self, nodes, assigned):
        for argument in nodes:
            self.expression(argument, assigned)
            if argument.dtype == "void":
                argument.token.error("void value cannot be a method argument")

    def bind_arguments(self, invocation, arguments, token):
        """Apply invocation conversions; pack a variable arity tail (JLS 15.12.4.2)."""
        parameters = invocation.parameters
        if invocation.variable_arity:
            fixed = len(parameters) - 1
            tail = Node("array_initializer", token, parameters[-1], list(arguments[fixed:]), dtype=parameters[-1])
            for argument in tail.children:
                self.assignment_value(argument, parameters[-1].component)
            tail.flow_outcomes = (frozenset(), frozenset())
            arguments = [*arguments[:fixed], tail]
            parameters = parameters[:-1]
        for argument, dtype in zip(arguments, parameters):
            self.assignment_value(argument, dtype)
        return list(arguments)

    def type_call(self, node, assigned):
        *qualifier, name = node.value.split(".")
        if not qualifier:
            self.simple_call(node, name, assigned)
            return
        receiver, used = self.name_prefix(qualifier, node.token, assigned)
        if node.explicit_type_arguments and receiver is not None:
            node.token.error("explicit method type arguments on a value qualifier require generic virtual invocation",
                             code="java.unsupported.generic-declarations")
        if receiver is None:
            target, used = self.project.type_prefix(self.program, qualifier, node.token)
            if target is None:
                node.token.error("unresolved qualifier " + ".".join(qualifier)
                                 + ": neither a variable nor an owned or supplied type",
                                 code="java.unsupported.implicit-type-metadata")
            if used == len(qualifier):
                self.arguments(node.children, assigned)
                self.invoke(node, ClassType(target.name), name, node.children, None, static_only=True)
                return
        if node.explicit_type_arguments:
            node.token.error("explicit method type arguments on a non-type qualifier require generic virtual invocation",
                             code="java.unsupported.generic-declarations")
        rest = Node("name", node.token, ".".join(qualifier))
        self.expression(rest, assigned)
        node.children = [rest, *node.children]
        node.value = name
        self.type_method_call(node, assigned)

    def simple_call(self, node, name, assigned):
        self.arguments(node.children, assigned)
        for owner in self.project.lexical_classes(self.program):
            view = self.project.own_type(owner)
            if self.project.member_methods(view, name):
                self.invoke(node, view, name, node.children, None, lexical=owner)
                return
        single, demand = self.project.static_imports.get(self.project.nest_root(self.program).name, ({}, ()))
        for targets in (single.get(name, ()), demand):
            candidates = []
            for target in targets:
                for method, owner in self.project.member_methods(ClassType(target.name), name):
                    if self.project.importable(self.program, method) and not any(
                            method is other for other, _ in candidates):
                        candidates.append((method, owner))
            if candidates:
                self.finish_invocation(node, candidates, name, node.children, None, ClassType(targets[0].name))
                return
        node.token.error("cannot find method " + name)

    def type_method_call(self, node, assigned):
        receiver, *arguments = node.children
        self.reference_expression(receiver, assigned)
        dtype = receiver.dtype
        if not is_reference(dtype) or dtype == "null":
            node.token.error(str(dtype) + " cannot be dereferenced")
        self.arguments(arguments, assigned)
        if is_array(dtype) and node.value == "clone":
            node.token.error("array clone requires an owned array copy", code="java.unsupported.array-model-shape")
        self.invoke(node, dtype if is_class(dtype) or isinstance(dtype, CapturedType) else OBJECT,
                    node.value, arguments, receiver)

    def type_super_call(self, node, assigned):
        receiver, *arguments = node.children
        self.expression(receiver, assigned)
        self.arguments(arguments, assigned)
        self.invoke(node, self.program.superclass or OBJECT, node.value, arguments, receiver, through_super=True)

    def invoke(self, node, dtype, name, arguments, receiver, *, static_only=False, lexical=None, through_super=False):
        while isinstance(dtype, CapturedType):
            dtype = capture(dtype.upper)
        candidates = self.project.member_methods(dtype, name)
        if not candidates:
            self.missing_member(node.token, dtype, name, "method")
        visible = [item for item in candidates if self.project.accessible(self.program, item[0])]
        if not visible:
            node.token.error("source method is not accessible: " + name)
        self.finish_invocation(node, visible, name, arguments, receiver, dtype, static_only=static_only,
                               lexical=lexical, through_super=through_super)

    def finish_invocation(self, node, candidates, name, arguments, receiver, dtype, *, static_only=False,
                          lexical=None, through_super=False):
        explicit = tuple(self.resolve(dtype) for dtype in node.explicit_type_arguments)
        if any(not is_reference(dtype) or dtype == "null" or isinstance(dtype, (WildcardType, CapturedType))
               for dtype in explicit):
            node.token.error("explicit method type arguments must be non-wildcard reference types")
        if not explicit and any(method.type_variables for method, _ in candidates):
            if receiver is not None or through_super:
                self.project.implicit_gap(node.token, "a type-qualified or unqualified static call is required")
            plan = self.project.implicit_method(candidates, arguments, node.token)
            if plan is None:
                self.no_applicable_method(node, candidates, name, arguments, dtype)
            self.check_native(plan.method, node.token)
            # Retain source argument nodes and their already computed flow
            # outcomes. Neither overload probing nor target inference may
            # evaluate or type an argument a second time.
            node.symbol, node.children = plan, list(arguments)
            node.dtype = PendingType("generic_call", node)
            self.pending_generic_calls.append(node)
            if not plan.poly:
                self.complete_implicit_call(node, None)
            return
        chosen = self.project.select(candidates, arguments, node.token, name, explicit_types=explicit)
        if chosen is None:
            self.no_applicable_method(node, candidates, name, arguments, dtype)
        method = chosen.method
        static = "static" in method.modifiers
        if static:
            if receiver is not None and self.project.program_of(method.owner).is_interface:
                node.token.error("a static interface method requires its interface name")
            chosen.mode = "static"
        else:
            if static_only or lexical is not None and (lexical is not self.program or self.static_context):
                node.token.error("instance method " + name + " cannot be referenced from a static context")
            if receiver is None:
                receiver = Node("this", node.token)
                self.expression(receiver, set())
            if through_super and "abstract" in method.modifiers:
                node.token.error("abstract method " + name + " cannot be accessed directly")
            if ("protected" in method.modifiers and not through_super and ungroup(receiver).kind != "this"
                    and self.project.program_of(method.owner).package != self.program.package
                    and not any(self.project.subtype(erased(receiver.dtype), ClassType(item.name))
                                for item in self.project.lexical_classes(self.program))):
                node.token.error("protected method " + name + " requires a receiver of the accessing class")
            chosen.mode = ("special" if through_super or "private" in method.modifiers else "virtual")
        arguments = self.bind_arguments(chosen, arguments, node.token)
        for thrown in method.throws:
            self.require_handled(thrown, node.token)
        self.check_native(method, node.token)
        node.kind, node.symbol, node.dtype = "invoke", chosen, chosen.result
        node.value = "static" if static else "instance"
        node.children = ([receiver] if receiver is not None else []) + arguments

    def no_applicable_method(self, node, candidates, name, arguments, dtype):
        if any(self.project.is_library(self.project.program_of(method.owner)) for method, _ in candidates):
            self.missing_member(node.token, dtype, name, "method")
        node.token.error("no applicable method " + name + "(" + ", ".join(
            str(argument.dtype) for argument in arguments) + ")")

    def complete_implicit_call(self, node, target):
        plan = node.symbol
        chosen = self.project.solve_implicit(plan, target, node.token)
        if chosen is None:
            node.token.error("incompatible implicit method type arguments for target " + str(target))
        # Only the actual selected target can perform invocation conversions.
        arguments = self.bind_arguments(chosen, node.children, node.token)
        node.kind, node.symbol, node.dtype = "invoke", chosen, chosen.result
        node.value, node.children = "static", arguments

    def check_native(self, method, token):
        if "native" in method.modifiers and method_key(method) not in INTRINSICS:
            token.error("the owned definition of " + str(ClassType(method.owner)) + "." + method.token.text
                        + " does not implement this overload", code="java.unsupported.implicit-type-metadata")

    def type_class_new(self, node, assigned):
        dtype = self.resolve(node.value, raw=node.value.diamond)
        if not is_class(dtype):
            node.token.error("cannot create an instance of a type variable")
        program = self.project.program_of(dtype.class_name)
        if "abstract" in program.modifiers:
            node.token.error(str(dtype) + " is abstract and cannot be instantiated")
        self.arguments(node.children, assigned)
        if node.value.diamond:
            if not program.type_parameters:
                node.token.error("cannot use the diamond with the non-generic class " + str(dtype))
            node.symbol, node.dtype = program, PendingType("diamond", node)
            return
        node.dtype = dtype
        self.select_constructor(node, dtype, node.children)

    def select_constructor(self, node, dtype, arguments, *, superclass=False):
        program = self.project.program_of(dtype.class_name)
        candidates = []
        for constructor in self.project.members(program).constructors:
            if "protected" in constructor.modifiers and not superclass and program.package != self.program.package:
                continue
            if self.project.accessible(self.program, constructor):
                candidates.append((constructor, dtype))
        chosen = self.project.select(candidates, arguments, node.token, "constructor " + str(dtype))
        if chosen is None:
            node.token.error("no applicable accessible constructor " + str(dtype) + "(" + ", ".join(
                str(argument.dtype) for argument in arguments) + ")",
                code="java.unsupported.implicit-type-metadata" if self.project.is_library(program) else None)
        self.check_native(chosen.method, node.token)
        chosen.mode = "special"
        node.children = self.bind_arguments(chosen, arguments, node.token)
        node.symbol = chosen
        for thrown in chosen.method.throws:
            self.require_handled(thrown, node.token)

    def unify(self, pattern, actual, variables, bindings):
        """Collect class type arguments for a diamond (JLS 15.9.3, by equality)."""
        if isinstance(pattern, TypeVariable) and pattern in variables:
            if isinstance(actual, str):
                actual = self.project.box(actual) if actual in DECLARED else None
            if isinstance(actual, WildcardType):
                actual = actual.bound
            if actual is not None and not isinstance(actual, PendingType) and pattern not in bindings:
                bindings[pattern] = actual
        elif isinstance(pattern, WildcardType) and pattern.bound is not None:
            self.unify(pattern.bound, actual, variables, bindings)
        elif isinstance(pattern, GenericClassType) and is_class(actual):
            view = self.project.as_super(actual, pattern.class_name)
            if isinstance(view, GenericClassType):
                for left, right in zip(pattern.arguments, view.arguments):
                    self.unify(left, right, variables, bindings)
        elif isinstance(pattern, ObjectArrayType) and isinstance(actual, ObjectArrayType):
            self.unify(pattern.component, actual.component, variables, bindings)

    def complete_diamond(self, node, target):
        program = node.symbol
        variables = self.project.variables(program)
        bindings = {}
        if is_class(target):
            view = self.project.as_super(self.project.own_type(program), target.class_name)
            if view is None:
                node.token.error("incompatible types: " + str(node.value) + " cannot be converted to " + str(target))
            if isinstance(view, GenericClassType) and isinstance(target, GenericClassType):
                for left, right in zip(view.arguments, target.arguments):
                    self.unify(left, right, variables, bindings)
        elif isinstance(target, str):
            node.token.error("incompatible types: " + str(node.value) + " cannot be converted to " + target)
        for constructor in self.project.members(program).constructors:
            if len(bindings) == len(variables):
                break
            if len(constructor.parameter_types) == len(node.children):
                for pattern, argument in zip(constructor.parameter_types, node.children):
                    self.unify(pattern, argument.dtype, variables, bindings)
        node.dtype = GenericClassType(program.name, tuple(bindings.get(item, OBJECT) for item in variables))
        self.select_constructor(node, node.dtype, node.children)
        if not self.project.subtype(node.dtype, target):
            node.token.error("incompatible types: " + str(node.dtype) + " cannot be converted to " + str(target))

    # Lambda expressions --------------------------------------------------

    def type_lambda(self, node, assigned):
        if self.method is not None and self.method.type_variables:
            node.token.error("lambdas inside generic methods require method type-variable capture",
                             code="java.unsupported.generic-declarations")
        node.dtype, node.managed_value = PendingType("lambda", node), frozenset(assigned)

    def function_type(self, target):
        """JLS 9.9: replace wildcard arguments by their bounds."""
        if isinstance(target, GenericClassType):
            return GenericClassType(target.class_name, tuple(
                (item.bound or OBJECT) if isinstance(item, WildcardType) else item for item in target.arguments))
        return target

    def complete_lambda(self, node, target):
        target = self.function_type(target)
        found = self.project.functional_method(target) if is_class(target) else None
        if found is None:
            node.token.error("a lambda expression requires a functional interface target, got " + str(target))
        declared, owner = found
        parameter_types, result = self.project.applied(declared, owner)
        if len(parameter_types) != len(node.value):
            node.token.error("incompatible lambda parameter count for " + str(target))
        for (token, written), expected in zip(node.value, parameter_types):
            if written is not None and self.resolve(written) != expected:
                token.error("incompatible lambda parameter type for " + str(target))
        root = self.project.nest_root(self.program)
        number = len(self.project.synthetic) + 1
        program = SourceClass(root.name + "$$Lambda$" + str(number), (), frozenset(("final",)), token=node.token,
                              enclosing_name=self.program.name, canonical_name=root.name + "/$Lambda" + str(number))
        method = SourceMethod(declared.token, result, tuple(token for token, _ in node.value), Node("block", node.token),
                              owner=program.name, modifiers=frozenset(("public",)), parameter_types=parameter_types,
                              parameter_final=(False,) * len(node.value))
        program.methods, program.superclass, program.interfaces = (method,), OBJECT, (target,)
        self.project.synthetic.add(program.name)
        self.project.classes[program.name] = program
        self.project.headers[program.name] = "done"
        self.project.member_types[program.name] = {}
        self.project.tables[program.name] = MemberTable(methods={declared.token.text: [method]})
        plan = LambdaPlan(program, method)
        saved = (self.method, self.controls, self.allowed_throws, self.scopes)
        frame = {"outer": set(self.method.locals), "inner": {}, "method": method, "plan": plan}
        self.method, self.controls, self.allowed_throws = method, [], declared.throws
        self.scopes = [*self.scopes, {}]
        self.lambda_frames.append(frame)
        try:
            assigned = set(node.managed_value) | self.declare_parameters(method)
            body, = node.children
            if body.kind != "block":
                statement = body.kind in {"call", "method_call", "super_call", "mutation", "class_new"}
                if result == "void" and not statement:
                    body.token.error("a void lambda requires a statement expression")
                kind = "expression" if result == "void" else "return"
                body = Node("block", body.token, children=[Node(kind, body.token, children=[body])])
            method.body = body
            outgoing = self.statement(body, assigned)
            if result != "void" and outgoing is not None:
                node.token.error("a lambda body must return a value on every path")
            variables = [binding for binding in method.locals if binding.is_blank_final]
            if variables:
                FinalFlow(variables).check([body])
        finally:
            self.lambda_frames.pop()
            self.method, self.controls, self.allowed_throws, self.scopes = saved
        node.symbol, node.dtype = plan, target

    # Statements ----------------------------------------------------------

    def admits_inferred_local_type(self, dtype):
        return dtype in DECLARED or is_reference(dtype)

    def require_switch_selector(self, node):
        self.standalone(node)
        if node.dtype == STRING:
            node.token.error("a String switch requires hashed label dispatch", code="java.unsupported.runtime-statements")
        self.primitive_operand(node)
        super().require_switch_selector(node)

    def try_statement(self, node, assigned):
        if self.initializer is not None or self.current_native_initializer is not None:
            node.token.error("try in an initializer requires exception-aware initialization state",
                             code="java.unsupported.runtime-statements")
        if self.lambda_frames:
            node.token.error("try in a lambda requires checked exception flow for lambda bodies",
                             code="java.unsupported.runtime-statements")
        # JLS 16.2.15: an ordinary catch starts with the state before the try,
        # plus its own definitely assigned exception parameter. A normal exit
        # has the intersection of completing try and catch arms.
        incoming = set(assigned)
        body, *catches = node.children
        arms = [self.statement(body, set(incoming))]
        earlier = []
        for clause in catches:
            parameter, handler = clause.children
            dtype = self.resolve(parameter.value)
            if not isinstance(dtype, ClassType) or not self.project.subtype(dtype, THROWABLE):
                parameter.token.error("catch parameter must have a class type assignable to Throwable")
            if self.project.is_checked(dtype):
                parameter.token.error("checked catch types require exceptional checked-exception flow",
                                      code="java.unsupported.runtime-statements")
            if any(self.project.subtype(dtype, prior) for prior in earlier):
                parameter.token.error("exception is already caught by an earlier catch clause")
            earlier.append(dtype)
            self.scopes.append({})
            try:
                parameter.dtype = dtype
                parameter.symbol = self.declare(parameter.token, dtype, parameter.is_final)
                arms.append(self.statement(handler, incoming | {parameter.symbol}))
            finally:
                self.scopes.pop()
        complete = [arm for arm in arms if arm is not None]
        node.completes = bool(complete)
        return set.intersection(*complete) if complete else None

    def statement(self, node, assigned):
        kind = node.kind
        if kind == "try":
            return self.try_statement(node, assigned)
        if kind == "var":
            if node.inference_token is None:
                node.value = self.resolve(node.value)
            outgoing = super().statement(node, assigned)
            if not node.children:
                self.unset_locals.add(node.symbol)
            elif node.is_final and node.children[0].string_constant is not None and node.symbol.dtype == STRING:
                self.string_locals[node.symbol] = node.children[0].string_constant
            return outgoing
        if kind == "expression":
            assigned = set(assigned)
            self.expression(node.children[0], assigned)
            self.standalone(node.children[0])
            node.completes = True
            return assigned
        if kind == "return" and self.blank and not self.lambda_frames and self.method.is_constructor:
            self.require_fields_assigned(node.token, set(assigned))
        if kind == "return" and self.lambda_frames:
            initializer, self.current_native_initializer = self.current_native_initializer, None
            try:
                return super().statement(node, assigned)
            finally:
                self.current_native_initializer = initializer
        if kind == "throw":
            assigned = set(assigned)
            value, = node.children
            self.reference_expression(value, assigned)
            if not is_reference(value.dtype) or not self.project.subtype(value.dtype, THROWABLE):
                node.token.error("throw requires a Throwable, got " + str(value.dtype))
            if value.dtype != "null":
                self.require_handled(value.dtype, node.token)
            node.completes = False
            return None
        if kind == "assert":
            # JLS 16.2.8: nothing is newly assigned after the statement,
            # because a disabled assertion evaluates neither expression.
            condition, failure = node.children
            _, when_false = self.condition(condition, set(assigned))
            self.statement(failure, when_false)
            node.completes = True
            return set(assigned)
        if kind == "enhanced_for":
            return self.enhanced_for(node, set(assigned))
        if kind == "constructor_call":
            node.token.error("a constructor invocation must be the first statement of a constructor")
        return super().statement(node, assigned)

    def enhanced_for(self, node, assigned):
        """JLS 14.14.2 over an array or java.lang.Iterable."""
        variable, expression, body = node.children
        self.reference_expression(expression, assigned)
        dtype = expression.dtype
        if is_array(dtype):
            component = capture(dtype.component)
        else:
            view = self.project.as_super(dtype, ITERABLE) if is_reference(dtype) and dtype != "null" else None
            if view is None:
                expression.token.error("enhanced for requires an array or java.lang.Iterable, got " + str(dtype))
            iterator = self.member(view, "iterator")
            node.symbol = (iterator, self.member(iterator.result, "hasNext"), self.member(iterator.result, "next"))
            component = node.symbol[2].result
        if variable.inference_token is None:
            variable.value = self.resolve(variable.value)
        else:
            variable.value = component
        element = Node("element", variable.token, dtype=component)
        element.flow_outcomes = (frozenset(assigned), frozenset(assigned))
        self.assignment_value(element, variable.value)
        node.value = element
        self.scopes.append({})
        loop = {"node": node, "break": [], "continue": []}
        self.controls.append(loop)
        try:
            variable.symbol = self.declare(variable.token, variable.value, variable.is_final)
            self.statement(body, assigned | {variable.symbol})
        finally:
            self.controls.pop()
            self.scopes.pop()
        node.completes = True
        return set.intersection(set(assigned), *loop["break"])


def probe_constant(project, item):
    """The value of a constant variable (JLS 4.12.4), or None.

    A copy is typed outside any flow context; the retained initializer is
    still checked once, in its own textual position.
    """
    program = project.program_of(item.owner)
    analyzer = ObjectAnalyzer(program, project)
    holder = SourceMethod(item.token, "void", (), Node("block", item.token), owner=program.name)
    analyzer.begin(holder, static="static" in item.modifiers)
    probe = deepcopy(item.initializer)
    try:
        analyzer.expression(probe, set())
        if item.dtype == STRING:
            return probe.string_constant if probe.dtype == STRING else None
        if probe.constant is None:
            return None
        analyzer.assignment_value(probe, item.dtype)
    except JavaError:
        return None
    from .floating_semantics import converted_constant
    return converted_constant(probe.constant, probe.dtype, item.dtype)


class ProjectAnalysis:
    """Checks each body once: supplied classes eagerly, owned ones on demand."""

    def __init__(self, project):
        self.project = project
        self.checked = set()
        self.plans = {}

    def plan(self, program, static):
        key = (program.name, static)
        if key not in self.plans:
            self.project.members(program)
            self.plans[key] = ObjectAnalyzer(program, self.project).analyze_initializers(static)
        return self.plans[key]

    def static_plan(self, program):
        return self.plan(program, True)

    def instance_plan(self, program):
        return self.plan(program, False)

    def check_method(self, method):
        key = method_key(method)
        if key in self.checked or method.owner in self.project.synthetic:
            return
        self.checked.add(key)
        program = self.project.program_of(method.owner)
        analyzer = ObjectAnalyzer(program, self.project)
        if method.is_constructor:
            analyzer.analyze_constructor(method, self.instance_plan(program))
        else:
            analyzer.analyze_method(method)

    def check_program(self, program):
        self.static_plan(program)
        for method in (*program.methods, *program.constructors):
            self.check_method(method)
        ObjectAnalyzer(program, self.project).check_constructor_cycles()


def analyze_object_project(programs, annotation_registry=None):
    """Resolve and check a closed project of supplied classes."""
    project = ObjectProject(programs, annotation_registry)
    project.analysis = ProjectAnalysis(project)
    for program in project.user_programs:
        project.analysis.check_program(program)
    return project
