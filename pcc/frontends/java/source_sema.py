"""Java source typing, lexical bindings, reachability and definite assignment.

This pass creates typed source AST, not JVM instructions. The scalar
subset tracks scalar expression side effects and outcome-specific definite
assignment. Primitive blank-final DU is checked separately after binding;
native reference locals and calls are checked in their closed managed domain.
"""
from dataclasses import dataclass
import re

from .integer_semantics import evaluate_division, wrap_integer
from .floating_semantics import converted_constant, floating_binary, floating_literal
from .diagnostics import UnsupportedJava
from .source_local_inference import LocalInferenceAnalyzer
from .source_native_arrays import MAX_INITIALIZER_COMPONENTS, NativeArrayAnalyzer, checked_singleton_argument
from .source_native_statics import (
    StaticBinding, analyze_array_field, analyze_blank_array_store, analyze_static_blocks,
    analyze_nominal_field,
    before_runtime_field, known_nonnull_nominal, read_only_initializer,
)
from .source_native_references import reference, resolve_named
from .source_blank_final import check_blank_final_locals
from .source_patterns import introduced_by_if, match_variables, require_distinct
from .source_static_constructors import check_static_constructor_declarations, native_constructor_plan, check_constructor_array_arguments


from .source_string_model import MAX_STRING_UNITS, StringSourceConstant
from .source_types import (
    DECLARED, FLOATING, INTEGRAL, NUMERIC, ArrayType, ClassType, NamedType, conditional_type, promoted, select_method, widening,
)


@dataclass(frozen=True)
class Binding:
    name: str
    slot: int
    dtype: str = "int"
    is_final: bool = False
    is_blank_final: bool = False


def character_literal(node):
    text = node.value[1:-1]
    if text.startswith("\\"):
        escapes = {"b": 8, "t": 9, "n": 10, "f": 12, "r": 13, "s": 32,
                   '"': 34, "'": 39, "\\": 92}
        value = int(text[1:], 8) if text[1] in "01234567" else escapes[text[1]]
    else:
        value = ord(text)
    if value > 0xffff:
        node.token.error("character literal must represent one UTF-16 code unit")
    return value


def integer_literal(node, allow_min=False):
    text = node.value
    dtype = "long" if text[-1:] in ("l", "L") else "int"
    width = 64 if dtype == "long" else 32
    text = text[:-1] if dtype == "long" else text
    patterns = ((r"0[xX][0-9a-fA-F](?:[0-9a-fA-F_]*[0-9a-fA-F])?", 16, 2),
                (r"0[bB][01](?:[01_]*[01])?", 2, 2),
                (r"0(?:[0-7_]*[0-7])", 8, 0),
                (r"(?:0|[1-9](?:[0-9_]*[0-9])?)", 10, 0))
    for pattern, base, prefix in patterns:
        if re.fullmatch(pattern, text):
            digits = text[prefix:].replace("_", "").lstrip("0") or "0"
            # Spelling length is not magnitude: arbitrary separators and
            # leading zeroes are legal (JLS 3.10.1). Every admitted radix is
            # at least two, so more than width significant digits cannot fit.
            # Bound conversion before allocating a host arbitrary-width int.
            if len(digits) > width:
                node.token.error("integer literal exceeds " + dtype + " range")
            value = int(digits, base)
            maximum = (1 << (width - 1)) if base == 10 and allow_min else (1 << (width - 1 if base == 10 else width)) - 1
            if value > maximum:
                node.token.error("integer literal exceeds " + dtype + " range")
            return dtype, value if base == 10 else wrap_integer(value, width)
    node.token.error("invalid " + dtype + " literal")


class SourceAnalyzer(NativeArrayAnalyzer, LocalInferenceAnalyzer):
    def __init__(self, program, project=None):
        self.program = program
        self.project = project
        self.methods = {}
        self.fields = {}
        self.instance_fields = {}
        self.field_states = {}
        self.current_field = None
        self.method = None
        self.scopes = []
        self.controls = []
        self.constant_locals = {}
        self.blank_static_bindings = {}
        self.native_initializer_state = None
        self.native_initializer_assigned = set()
        self.current_native_initializer = None

    def check_constructor_declarations(self):
        check_static_constructor_declarations(self.program, bind=True)

    def declare_methods(self):
        if self.program.name == "java/lang/Object":
            raise UnsupportedJava("bootstrap Object requires the shared runtime definition", code="java.unsupported.bootstrap-object")
        self.check_constructor_declarations()
        for method in self.program.methods:
            key = (method.token.text, method.parameter_types)
            if not method.parameters and method.token.text in {
                    "hashCode", "getClass", "toString", "clone", "finalize", "notify", "notifyAll", "wait"}:
                method.token.error("static method conflicts with inherited java.lang.Object instance method")
            if method.token.text == "wait" and method.parameter_types in (("long",), ("long", "int")):
                method.token.error("static method conflicts with inherited java.lang.Object instance method")
            if key in self.methods:
                method.token.error("duplicate method signature (return type does not overload)")
            self.methods[key] = method

    def declare_fields(self):
        for field in self.program.fields:
            if field.token.text in self.fields or field.token.text in self.instance_fields:
                field.token.error("duplicate field name " + field.token.text)
            if self.native_array_domain and "static" not in field.modifiers:
                self.instance_fields[field.token.text] = field
                continue
            self.fields[field.token.text] = field
            if self.native_array_domain and field.initializer is None:
                field.native_storage = StaticBinding(field, "blank")
                self.blank_static_bindings[field.token.text] = field.native_storage

    def evaluate_field(self, field):
        if self.native_array_domain and self.native_initializer_state is None and (
                self.program.static_initializers or self.blank_static_bindings):
            # A reference from another class may request an initializer
            # before SourceProject's normal traversal reaches this owner.
            analyze_static_blocks(self)
            return field.constant
        if self.native_array_domain and field.initializer is None:
            return None
        if isinstance(field.dtype, NamedType):
            return self.evaluate_string_constant_field(field)
        state = self.field_states.get(field.token.text)
        if state == "complete":
            return field.constant
        if state == "evaluating":
            field.token.error("cyclic field initialization requires the shared Java initialization contract", code="java.unsupported.cyclic-initialization")
        self.field_states[field.token.text] = "evaluating"
        previous = self.current_field
        previous_scopes = self.scopes
        self.current_field = field
        self.scopes = []  # Field declarations never see a block's local variables.
        assigned = set(self.native_initializer_assigned)
        try:
            if self.native_array_domain and isinstance(field.dtype, ArrayType):
                analyze_array_field(self, field, MAX_INITIALIZER_COMPONENTS, assigned)
                self.field_states[field.token.text] = "complete"
                return None
            if self.native_array_domain and isinstance(field.dtype, ClassType):
                analyze_nominal_field(self, field, assigned)
                self.field_states[field.token.text] = "complete"
                return None
            self.expression(field.initializer, assigned)
            self.assignment_value(field.initializer, field.dtype)
            if field.initializer.constant is None:
                if self.native_array_domain and read_only_initializer(field.initializer):
                    field.native_storage = StaticBinding(field, "scalar")
                    self.field_states[field.token.text] = "complete"
                    return None
                field.token.error("nonconstant static initialization requires the shared Java initialization contract", code="java.unsupported.static-initialization")
            field.constant = converted_constant(field.initializer.constant, field.initializer.dtype, field.dtype)
            self.field_states[field.token.text] = "complete"
            return field.constant
        finally:
            self.current_field = previous
            self.scopes = previous_scopes

    def evaluate_string_constant_field(self, field):
        """JLS 4.12.4/15.29 String constant variables, folded to source units.

        Native lowering stores no String object for them and reads none: a
        value use needs managed materialization and stays an explicit gap.
        """
        token = field.dtype.tokens[0]
        if len(field.dtype.tokens) != 1 or token.text != "String":
            token.error("source method results require boolean, integral primitives or void",
                        code="java.unsupported.declared-result-type")
        state = self.field_states.get(field.token.text)
        if state == "complete":
            return None
        if self.project is not None and self.project.visible_simple_type(self.program, "String", token) is not None:
            # A supplied type named String shadows java.lang.String; its
            # values are ordinary references, not String constants.
            token.error("reference-typed constant fields require the managed-object domain",
                        code="java.unsupported.object-expressions")
        if state == "evaluating":
            field.token.error("cyclic String initialization requires the shared Java initialization contract",
                              code="java.unsupported.cyclic-initialization")
        self.field_states[field.token.text] = "evaluating"
        previous = self.current_field
        self.current_field = field
        try:
            field.string_constant = self.string_constant(field.initializer)
            self.field_states[field.token.text] = "complete"
            return None
        finally:
            self.current_field = previous

    SYSTEM_OUTPUT_TYPES = frozenset(("int", "long", "short", "byte", "boolean"))

    def system_output(self, node, assigned):
        """`System.out.println(x)` / `System.out.print(x)` on java.lang.System.

        Owned output for the command-line entry (docs/multilanguage-roadmap.md,
        Command-line entry, step 5): the implicit java.lang.System, never a
        source class, import, field or local named System. Arguments: none
        (println only), an int/long/short/byte/boolean value, or a String
        literal. PrintStream never throws on a failed write; nor does this.
        Other PrintStream members and argument types stay explicit errors.
        """
        if node.value not in ("System.out.println", "System.out.print") or self.project is None:
            return False
        if any("System" in scope for scope in self.scopes):
            return False
        if self.project.simple_field(self, "System", node.token) is not None:
            return False
        if self.project.visible_simple_type(self.program, "System", node.token) is not None:
            return False
        name = node.value.rsplit(".", 1)[1]
        if len(node.children) > 1 or name == "print" and not node.children:
            node.token.error("System.out." + name + " requires one argument" + (" or none" if name == "println" else ""))
        for argument in node.children:
            if argument.kind == "string":
                argument.dtype = "String literal"
                continue
            self.expression(argument, assigned)
            if argument.dtype not in self.SYSTEM_OUTPUT_TYPES:
                argument.token.error("System.out." + name + " of " + str(argument.dtype)
                                     + " requires complete implicit-type metadata for java.io.PrintStream; "
                                     "int, long, short, byte, boolean and String literals are owned",
                                     code="java.unsupported.implicit-type-metadata")
        node.kind, node.dtype, node.symbol = "system_output", "void", None
        return True

    def string_constant(self, node):
        if node.kind == "string":
            units = tuple(node.value)
        elif node.kind == "group":
            return self.string_constant(node.children[0])
        elif node.kind == "binary" and node.value == "+":
            left, right = (self.string_constant(child) for child in node.children)
            units = left.units + right.units
        elif node.kind == "conditional":
            condition = node.children[0]
            self.expression(condition, set())
            if condition.dtype != "boolean" or condition.constant is None:
                node.token.error("static String initialization outside the implemented constant-expression subset "
                                 "requires the shared Java initialization contract",
                                 code="java.unsupported.static-initialization")
            # JLS 15.29: both arms are constant expressions of type String.
            yes, no = (self.string_constant(child) for child in node.children[1:])
            return yes if condition.constant else no
        elif node.kind == "name":
            field = self.project.resolve_field(self, node) if self.project is not None else self.fields.get(node.value)
            if field is None or not isinstance(field.dtype, NamedType):
                node.token.error("String concatenation requires the next source-constant or owned runtime conversion domain",
                                 code="java.unsupported.string-literals")
            if (self.current_field is not None and "." not in node.value and field.owner == self.program.name
                    and field.ordinal >= self.current_field.ordinal):
                node.token.error("illegal forward or self reference in a static field initializer")
            owner = self.project.analyzers[field.owner] if self.project is not None else self
            owner.evaluate_field(field)
            return field.string_constant
        else:
            node.token.error("static String initialization outside the implemented constant-expression subset "
                             "requires the shared Java initialization contract",
                             code="java.unsupported.static-initialization")
        if len(units) > MAX_STRING_UNITS:
            node.token.error("String source constant exceeds the bounded UTF-16 value/folding budget",
                             code="java.unsupported.string-literals")
        return StringSourceConstant(units)

    def analyze(self):
        if not self.methods:
            self.declare_methods()
        for method in self.program.methods:
            self.method = method
            self.scopes, self.controls = [{}], []
            self.constant_locals = {}
            self.reset_native_arrays(method)
            assigned = set()
            for parameter, dtype, is_final in zip(method.parameters, method.parameter_types, method.parameter_final):
                assigned.add(self.declare(parameter, dtype, is_final))
            outgoing = self.statement(method.body, assigned)
            if method.result != "void" and outgoing is not None:
                method.token.error("missing return in " + str(method.result) + " method")
            check_blank_final_locals(method)
        return self.program

    def declare(self, token, dtype="int", is_final=False, *, is_blank_final=False):
        binding = self.new_local(token, dtype, is_final, is_blank_final=is_blank_final)
        self.scopes[-1][token.text] = binding
        return binding

    def new_local(self, token, dtype, is_final, *, is_blank_final=False):
        """A local variable that is not in scope yet."""
        if any(token.text in scope for scope in self.scopes):
            token.error("local or parameter name is already in scope")
        binding = Binding(token.text, len(self.method.locals), dtype, is_final, is_blank_final)
        self.method.locals.append(binding)
        if len(self.method.locals) > 4096:
            token.error("source method exceeds the local-variable budget", code="java.unsupported.local-variable-limit")
        return binding

    def lookup(self, token):
        for scope in reversed(self.scopes):
            if token.text in scope:
                return self.require_completed_local(scope[token.text], token)
        binding = self.blank_static_assignment(token.text)
        if binding is not None:
            return binding
        field = (self.project.simple_field(self, token.text, token) if self.project is not None
                 else self.fields.get(token.text))
        if field is not None:
            token.error("cannot assign a final constant field " + token.text)
        token.error("undefined local variable " + token.text)

    def blank_static_assignment(self, name):
        # Only a simple-name assignment from the declaring class's own static
        # block may bind a blank final. The normal local lookup wins first.
        if self.current_native_initializer is not None and self.current_field is None:
            return self.blank_static_bindings.get(name)
        return None

    def flow_variables(self):
        variables = set(self.method.locals if self.method else ())
        if self.native_initializer_state == "active":
            variables.update(self.blank_static_bindings.values())
        return variables

    def require_int(self, node):
        if node.dtype not in INTEGRAL:
            node.token.error("integer value required, got " + str(node.dtype))

    def require_numeric(self, node):
        if node.dtype not in NUMERIC:
            # Preserve the old diagnostic substring for nonnumeric operands.
            node.token.error("integer value required, or a floating numeric value; got " + str(node.dtype))

    def typed_binary_extension(self, node):
        """Model-only extension after operands are checked exactly once."""
        if self.native_array_domain and node.value in {"==", "!="} and any(reference(child.dtype) for child in node.children):
            left, right = (child.dtype for child in node.children)
            if left == right == "null":
                node.token.error("native null-only identity has no declared managed reference type",
                                 code="java.unsupported.object-expressions")
            if not (reference(left) and reference(right) and (left == right or "null" in (left, right))):
                node.token.error("incomparable source reference operands")
            node.operation_type = "reference"
            node.dtype = "boolean"
            return True
        return False

    def typed_assignment_extension(self, node):
        return False

    def require_switch_selector(self, node):
        if node.dtype not in {"byte", "short", "char", "int"}:
            node.token.error("switch selector requires byte, short, char or int")

    def arithmetic_domain(self, node, operator, dtype, divisor):
        if dtype in FLOATING:
            if operator == "%":
                node.token.error("floating remainder requires an owned IEEE truncating-remainder primitive",
                                 code="java.unsupported.floating-remainder")
        elif operator in {"/", "%"}:
            self.require_nonzero_constant_divisor(divisor)

    def require_nonzero_constant_divisor(self, node):
        if node.constant is None or node.constant == 0:
            node.token.error("nonconstant or zero integer divisor requires shared ArithmeticException support", code="java.unsupported.arithmetic-exception")

    def assignment_value(self, node, target):
        if self.native_array_domain and reference(target):
            if not widening(node.dtype, target):
                node.token.error("incompatible source reference assignment from " + str(node.dtype) + " to " + str(target))
            return
        if target == "boolean":
            if node.dtype != "boolean":
                node.token.error("boolean value required")
        else:
            self.require_numeric(node)
        bounds = {"byte": (-128, 127), "short": (-32768, 32767), "char": (0, 65535)}
        narrow_constant = (target in bounds and node.dtype in {"byte", "short", "char", "int"}
                           and node.constant is not None and bounds[target][0] <= node.constant <= bounds[target][1])
        if not widening(node.dtype, target) and not narrow_constant:
            node.token.error("incompatible assignment conversion from " + node.dtype + " to " + target)

    def flow_expression(self, node, assigned):
        # Class-model overrides own some leaf/equality expressions. Capture
        # their actual post-state too before a sibling path is analyzed.
        self.expression(node, assigned)
        outcomes = self.truth_states(node, assigned)
        node.flow_outcomes = tuple(frozenset(state) for state in outcomes)
        return outcomes

    def condition(self, node, assigned):
        outcomes = self.flow_expression(node, assigned)
        if node.dtype != "boolean":
            node.token.error("Java condition requires boolean, not integer truth conversion")
        return outcomes

    def truth_states(self, node, assigned):
        """JLS 16.1: analyzed expression outcomes, never runtime value guessing."""
        if node.flow_outcomes is not None:
            return tuple(set(state) for state in node.flow_outcomes)
        return self.expression_outcomes(node, assigned)

    def expression_outcomes(self, node, assigned):
        # Only actual constant expressions get vacuous outcomes. Assignment,
        # increment and method invocation are never constant expressions.
        if node.constant is True:
            return set(assigned), self.flow_variables()
        if node.constant is False:
            return self.flow_variables(), set(assigned)
        if node.kind == "group":
            return self.truth_states(node.children[0], assigned)
        if node.kind == "unary" and node.value == "!":
            yes, no = self.truth_states(node.children[0], assigned)
            return no, yes
        if node.kind == "binary" and node.value in {"&&", "||"}:
            left_true, left_false = self.truth_states(node.children[0], assigned)
            right_true, right_false = self.truth_states(node.children[1], assigned)
            return ((right_true, left_false & right_false) if node.value == "&&"
                    else (left_true & right_true, right_false))
        if node.kind == "conditional":
            yes_true, yes_false = self.truth_states(node.children[1], assigned)
            no_true, no_false = self.truth_states(node.children[2], assigned)
            return yes_true & no_true, yes_false & no_false
        # In particular boolean assignment does NOT preserve its RHS's
        # true/false correlation (JLS 16.1.7, 16.1.8).
        return set(assigned), set(assigned)

    def expression(self, node, assigned):
        self.check_inferred_reference(node)
        self.type_expression(node, assigned)
        yes, no = self.expression_outcomes(node, assigned)
        node.flow_outcomes = (frozenset(yes), frozenset(no))
        assigned.clear()
        assigned.update(yes & no)

    def mutation(self, node, assigned):
        target = node.children[0]
        target_nodes = [target]
        while target.kind == "group":
            target = target.children[0]
            target_nodes.append(target)
        if target.kind not in {"name", "receiver_field", "array_access", "array_length"}:
            target.token.error("assignment or increment requires a variable")
        if self.native_array_domain and target.kind == "array_access":
            self.native_array_store(node, assigned)
            return
        binding = (next((scope[target.value] for scope in reversed(self.scopes)
                         if target.value in scope), None) if target.kind == "name" else None)
        self.require_completed_local(binding, target.token)
        if binding is None and target.kind == "name":
            binding = self.blank_static_assignment(target.value)
        if binding is None:
            if target.kind == "name":
                # An unparenthesized qualified expression name is not initially
                # an array_length node. Resolve its local prefix before static
                # fields or unsupported instance-member dispatch (JLS 10.7).
                pieces = target.value.split(".")
                if (self.native_array_domain and len(pieces) == 2 and pieces[1] == "length"
                        and self.local_array_binding(pieces[0]) is not None):
                    target.token.error("array length is final and cannot be assigned")
                field = self.project.resolve_field(self, target)
                if "final" in field.modifiers:
                    target.token.error("cannot assign a final constant field " + target.value)
            elif target.kind == "array_length":
                target.token.error("array length is final and cannot be assigned")
            node.token.error("field and array expression writes require the next variable-access domain",
                             code="java.unsupported.assignment-expression-target")
        node.symbol = binding
        if self.native_array_domain and not isinstance(binding, StaticBinding):
            self.reject_array_reassignment(node)
        if binding.dtype not in NUMERIC | {"boolean"}:
            node.token.error("reference expression writes require the next variable-access domain",
                             code="java.unsupported.assignment-expression-target")
        node.symbol, node.dtype = binding, binding.dtype
        # Bind the variable access without reading its previous value. Keeping
        # the full target typed matters for grouped, initially unassigned LHSs.
        for access in target_nodes:
            access.symbol, access.dtype = binding, binding.dtype
        rhs = node.children[1:]  # target is a variable, not a value read for '='
        self.check_assignment(node, assigned, rhs)

    def check_assignment(self, node, assigned, rhs):
        if node.symbol.is_final and not (node.symbol.is_blank_final and node.value == "="):
            if isinstance(node.symbol, StaticBinding):
                node.token.error("cannot assign a final static field " + node.symbol.name)
            node.token.error("cannot assign an initialized final local or final parameter: " + node.symbol.name)
        if node.value != "=" and node.symbol not in assigned:
            node.token.error("local variable is not definitely assigned: " + node.symbol.name)
        for child in rhs:
            self.expression(child, assigned)
        dtype = node.symbol.dtype
        if self.typed_assignment_extension(node):
            return
        if node.value == "=":
            self.assignment_value(rhs[0], dtype)
        elif node.value in ("++", "--", "post++", "post--"):
            if dtype not in NUMERIC:
                node.token.error("increment/decrement requires an integer variable or floating variable")
            node.operation_type = promoted(dtype)
        elif node.value in ("&=", "|=", "^=") and dtype == rhs[0].dtype == "boolean":
            node.operation_type = "boolean"
        else:
            integral_only = node.value in {"&=", "|=", "^=", "<<=", ">>=", ">>>="}
            if dtype not in (INTEGRAL if integral_only else NUMERIC):
                node.token.error("compound arithmetic requires an integer variable" if integral_only
                                 else "compound arithmetic requires an integer variable or floating variable")
            (self.require_int if integral_only else self.require_numeric)(rhs[0])
            node.operation_type = promoted(dtype, rhs[0].dtype, shift=node.value in ("<<=", ">>=", ">>>="))
        if node.value in ("/=", "%="):
            self.arithmetic_domain(node, node.value[:-1], node.operation_type, rhs[0])
        assigned.add(node.symbol)

    def type_expression(self, node, assigned):
        if (self.native_array_domain and self.current_field is None
                and self.current_native_initializer is None and self.method is not None
                and node.kind == "name" and node.value.count(".") == 2
                and node.value.endswith(".length")):
            qualifier, member, _ = node.value.split(".")
            if not any(qualifier in scope for scope in self.scopes):
                field = self.instance_fields.get(member)
                root = self.fields.get(qualifier)
                if (field is not None and field.dtype == ArrayType("int") and root is not None
                        and root.dtype == ClassType(self.program.name)
                        and known_nonnull_nominal(root.native_storage)):
                    node.kind, node.dtype = "native_instance_array_length", "int"
                    node.symbol = (root.native_storage, field)
                    return
        if self.native_array_domain and self.native_array_expression(node, assigned):
            return
        kind, op = node.kind, node.value
        if kind == "class_new":
            # Only the already checked explicit empty constructor of the
            # current ordinary class is eligible. The shared envelope owns
            # the fresh identity; no default/inherited constructor is inferred.
            program = self.program
            if (self.native_array_domain and self.project is not None
                    and program.enclosing_name is None and program.superclass is None
                    and not program.interfaces
                    and isinstance(op, NamedType) and len(op.tokens) == 1
                    and not op.arguments and not op.diamond
                    and self.project.visible_simple_type(program, op.tokens[0].text, op.tokens[0]) is program
                    and len(program.constructors) == 1):
                check_static_constructor_declarations(program)
                constructor = program.constructors[0]
                plan = native_constructor_plan(program, constructor)
                if len(node.children) == len(constructor.parameters):
                    for argument, dtype in zip(node.children, constructor.parameter_types):
                        self.expression(argument, assigned)
                        self.assignment_value(argument, dtype)
                    check_constructor_array_arguments(plan, node)
                    node.symbol = constructor
                    node.dtype = ClassType(program.name)
                    return
            node.token.error("class instance creation requires the shared managed object model",
                             code="java.unsupported.object-expressions")
        if kind == "null":
            # Null has its own type; storage is selected by the declared binding,
            # not by an invented object or a numeric zero constant.
            node.dtype = "null"
            return
        if kind == "string":
            node.token.error("String literals require shared managed String allocation, interning and class initialization",
                             code="java.unsupported.string-literals")
        if kind == "mutation":
            self.mutation(node, assigned)
            return
        if kind == "integer":
            node.dtype, node.constant = integer_literal(node)
            return
        if kind == "floating":
            node.dtype, node.constant = floating_literal(node)
            return
        if kind == "bool":
            node.dtype, node.constant = "boolean", op
            return
        if kind == "char":
            node.dtype, node.constant = "char", character_literal(node)
            return
        if kind == "name":
            if "." not in op:
                for scope in reversed(self.scopes):
                    if op in scope:
                        node.symbol = scope[op]
                        if node.symbol not in assigned:
                            node.token.error("local variable is not definitely assigned: " + node.symbol.name)
                        node.dtype = node.symbol.dtype
                        node.constant = self.constant_locals.get(node.symbol)
                        return
            if (self.native_array_domain and self.current_field is None
                    and self.current_native_initializer is None and self.method is not None
                    and op.count(".") == 1):
                qualifier, member = op.split(".")
                if not any(qualifier in scope for scope in self.scopes):
                    field = self.instance_fields.get(member)
                    root = self.fields.get(qualifier)
                    if (field is not None and (field.dtype == "int" or isinstance(field.dtype, ClassType))
                            and root is not None and root.dtype == ClassType(self.program.name)
                            and root.native_storage is not None
                            and known_nonnull_nominal(root.native_storage)):
                        node.kind = "native_instance_int" if field.dtype == "int" else "native_instance_reference"
                        node.dtype = field.dtype
                        node.symbol = (root.native_storage, field)
                        return
            field = self.project.resolve_field(self, node)
            if isinstance(field.dtype, NamedType):
                node.token.error("String constant values require shared managed String materialization",
                                 code="java.unsupported.string-literals")
            if (self.current_field is not None and "." not in op and field.owner == self.program.name
                    and field.ordinal >= self.current_field.ordinal):
                node.token.error("illegal forward or self reference in a static field initializer")
            if self.native_initializer_state == "active" and field.owner == self.program.name:
                block = self.current_native_initializer
                if (self.current_field is None and block is not None and "." not in op
                        and field.ordinal >= block.value):
                    node.token.error("illegal forward reference in a static initializer")
                blank = self.blank_static_bindings.get(field.token.text)
                if blank is not None and blank not in assigned:
                    if "." in op:
                        node.token.error("qualified read before native static initialization needs default-field values",
                                         code="java.unsupported.static-initialization")
                    node.token.error("blank static final field " + blank.name + " is not definitely assigned before this read")
            node.symbol, node.dtype = field, field.dtype
            node.constant = self.project.analyzers[field.owner].evaluate_field(field)
            if self.native_array_domain and field.native_storage is not None:
                before_runtime_field(self, field, node)
                node.symbol = field.native_storage
            return
        if kind == "call" and self.system_output(node, assigned):
            return
        if kind == "call":
            singleton = False
            for index, argument in enumerate(node.children):
                if argument.kind == "native_singleton_array_argument":
                    if (not self.native_array_domain or self.method is None
                            or self.current_field is not None or self.current_native_initializer is not None
                            or index != len(node.children) - 1):
                        argument.token.error("native fresh array argument requires the final ordinary static-call argument",
                                             code="java.unsupported.array-storage")
                    checked_singleton_argument(argument, bind=True)
                    argument.flow_outcomes = (frozenset(assigned), frozenset(assigned))
                    singleton = True
                else:
                    self.expression(argument, assigned)
                if argument.dtype == "void":
                    argument.token.error("void value cannot be a method argument")
            method = (self.project.resolve_call(self, node) if self.project is not None
                      else select_method(self.methods, node))
            if method is None:
                node.token.error("unresolved same-class static method " + str(op))
            if singleton and (method.owner != self.program.name or node.value != method.token.text
                    or node.token.text != method.token.text or "static" not in method.modifiers
                    or len(method.parameter_types) != len(node.children)
                    or method.parameter_types[-1] != ArrayType("int")
                    or any(dtype not in DECLARED for dtype in method.parameter_types[:-1])
                    or any(argument.dtype not in DECLARED for argument in node.children[:-1])):
                node.token.error("native fresh array argument requires a same-class static call with a scalar prefix and final int[] formal",
                                 code="java.unsupported.array-storage")
            if self.current_native_initializer is not None and self.current_field is None:
                node.token.error("static initializer calls require managed exception and initialization propagation",
                                 code="java.unsupported.static-initialization")
            node.dtype, node.symbol = method.result, method
            return
        if kind == "conditional":
            condition, yes, no = node.children
            when_true, when_false = self.condition(condition, assigned)
            self.flow_expression(yes, when_true)
            self.flow_expression(no, when_false)
            node.dtype = conditional_type(yes, no, node.token)
            # Both arms must be constant expressions, even when the condition
            # happens to choose a constant arm. This is not value propagation.
            if all(child.constant is not None for child in node.children):
                chosen = yes if condition.constant else no
                node.constant = converted_constant(chosen.constant, chosen.dtype, node.dtype)
            return
        # Only an immediately negated decimal minimum may exceed the positive
        # literal limit. Parentheses do not inherit this lexical exception.
        if kind == "unary" and op == "-" and node.children[0].kind == "integer":
            child = node.children[0]
            spelling = child.value.replace("_", "")
            if spelling in ("2147483648", "9223372036854775808L", "9223372036854775808l"):
                child.dtype, child.constant = integer_literal(child, True)
                node.dtype, node.constant = child.dtype, -child.constant
                return
        if kind == "binary" and op in ("&&", "||"):
            left, right = node.children
            outcome = 0 if op == "&&" else 1
            states = self.flow_expression(left, assigned)
            self.within(match_variables(left)[outcome], self.flow_expression, right, states[outcome])
            require_distinct(node.token, match_variables(left)[1 - outcome], match_variables(right)[1 - outcome])
        else:
            for child in node.children:
                self.expression(child, assigned)
        first = node.children[0]
        if kind == "group":
            node.dtype, node.constant = first.dtype, first.constant
            return
        if kind == "cast":
            if op == "boolean":
                if first.dtype != "boolean":
                    node.token.error("boolean casts require boolean operands")
                node.dtype, node.constant = "boolean", first.constant
                return
            self.require_numeric(first)
            node.dtype = op
            if first.constant is not None:
                node.constant = converted_constant(first.constant, first.dtype, op)
            return
        if kind == "unary":
            if op == "!":
                if first.dtype != "boolean":
                    node.token.error("logical negation requires boolean")
                node.dtype = "boolean"
                if first.constant is not None:
                    node.constant = not first.constant
            else:
                (self.require_int if op == "~" else self.require_numeric)(first)
                node.dtype = promoted(first.dtype)
                if first.constant is not None:
                    value = {"+": lambda x: x, "-": lambda x: -x, "~": lambda x: ~x}[op](first.constant)
                    node.constant = (value if node.dtype in FLOATING else
                                     wrap_integer(value, 64 if node.dtype == "long" else 32))
            return
        if kind != "binary":
            raise AssertionError("untyped source expression " + kind)
        if self.typed_binary_extension(node):
            return
        second = node.children[1]
        if op in ("&&", "||"):
            if first.dtype != "boolean" or second.dtype != "boolean":
                node.token.error("conditional logical operators require boolean operands")
            node.dtype = "boolean"
        elif op in ("==", "!=") and first.dtype == second.dtype == "boolean":
            node.dtype = "boolean"
        elif op in ("&", "|", "^") and first.dtype == second.dtype == "boolean":
            node.dtype = "boolean"
        else:
            requirement = self.require_int if op in {"&", "|", "^", "<<", ">>", ">>>"} else self.require_numeric
            requirement(first)
            requirement(second)
            node.operation_type = promoted(first.dtype, second.dtype, shift=op in ("<<", ">>", ">>>"))
            node.dtype = "boolean" if op in ("==", "!=", "<", "<=", ">", ">=") else node.operation_type
        if op in ("/", "%"):
            self.arithmetic_domain(node, op, node.operation_type, second)
            # A class-model owner may retain integral zero division as a
            # runtime exception obligation. It is legal Java source, but not
            # a constant expression (JLS 15.29). Native Sema rejects it above.
            if node.operation_type in INTEGRAL and second.constant == 0:
                return
        if first.constant is not None and second.constant is not None:
            a, b = first.constant, second.constant
            if node.operation_type in FLOATING:
                a = converted_constant(a, first.dtype, node.operation_type)
                b = converted_constant(b, second.dtype, node.operation_type)
                node.constant = floating_binary(op, a, b, node.operation_type)
                return
            width = 64 if node.operation_type == "long" else 32
            wrap = lambda value: wrap_integer(value, width)
            operations = {"+": lambda: wrap(a + b), "-": lambda: wrap(a - b),
                          "/": lambda: evaluate_division("/", a, b, width),
                          "%": lambda: evaluate_division("%", a, b, width),
                          "*": lambda: wrap(a * b), "&": lambda: a & b, "|": lambda: a | b,
                          "^": lambda: a ^ b, "<<": lambda: wrap(a << (b & (width - 1))),
                          ">>": lambda: a >> (b & (width - 1)), ">>>": lambda: wrap((a & ((1 << width) - 1)) >> (b & (width - 1))),
                          "==": lambda: a == b, "!=": lambda: a != b, "<": lambda: a < b,
                          "<=": lambda: a <= b, ">": lambda: a > b, ">=": lambda: a >= b,
                          "&&": lambda: a and b, "||": lambda: a or b}
            node.constant = operations[op]()

    def within(self, variables, analyze, node, assigned):
        """Analyze one node with these pattern variables in scope."""
        self.scopes.append(dict(variables))
        try:
            return analyze(node, assigned)
        finally:
            self.scopes.pop()

    def statements(self, children, assigned):
        """A statement list; what one statement introduces is in scope for the rest."""
        for child in children:
            if assigned is None:
                child.token.error("unreachable statement")
            assigned = self.statement(child, assigned)
            self.scopes[-1].update(child.introduced or {})
        return assigned

    def statement(self, node, assigned):
        kind = node.kind
        assigned = set(assigned)
        if kind == "label":
            # Labels have their own namespace and a lexical statement extent.
            # Preserve the typed target node, not just its reusable spelling.
            if any(context.get("label") == node.value for context in self.controls):
                node.token.error("duplicate enclosing statement label: " + node.value)
            context = {"node": node, "label": node.value, "break": []}
            self.controls.append(context)
            try:
                outgoing = self.statement(node.children[0], assigned)
            finally:
                self.controls.pop()
            paths = context["break"] + ([outgoing] if outgoing is not None else [])
            assigned = set.intersection(*paths) if paths else None
            node.introduced = {} if context["break"] else node.children[0].introduced
        elif kind in ("block", "sequence"):
            if kind == "block":
                self.scopes.append({})
            assigned = self.statements(node.children, assigned)
            if kind == "block":
                self.scopes.pop()
        elif self.native_array_domain and kind == "var" and isinstance(node.value, NamedType):
            node.value = resolve_named(self.project, self.program, node.value)
            assigned = self.native_reference_local(node, assigned)
        elif self.native_array_domain and kind == "var" and isinstance(node.value, ArrayType):
            assigned = self.native_array_local(node, assigned)
        elif self.native_array_domain and kind == "enhanced_for":
            assigned = self.native_enhanced_for(node, assigned)
        elif kind == "var":
            if node.inference_token is not None:
                self.infer_local(node, assigned)
            else:
                node.symbol = self.declare(node.token, node.value, node.is_final,
                                           is_blank_final=node.is_final and not node.children)
            if node.children:
                if node.inference_token is None:
                    self.expression(node.children[0], assigned)
                self.assignment_value(node.children[0], node.symbol.dtype)
                assigned.add(node.symbol)
                if node.is_final and node.children[0].constant is not None:
                    child = node.children[0]
                    self.constant_locals[node.symbol] = converted_constant(child.constant, child.dtype, node.symbol.dtype)
        elif kind == "throw":
            # JLS 14.18: abrupt completion by an exception object needs shared
            # Java exception, unwinding and object support; none is lowered.
            node.token.error("throw statements require shared Java exception support",
                             code="java.unsupported.runtime-statements")
        elif kind == "assign":
            node.symbol = self.lookup(node.token)
            if isinstance(node.symbol, StaticBinding) and isinstance(node.symbol.dtype, ArrayType):
                analyze_blank_array_store(self, node, assigned, MAX_INITIALIZER_COMPONENTS)
            else:
                if self.native_array_domain and not isinstance(node.symbol, StaticBinding):
                    self.reject_array_reassignment(node)
                self.check_assignment(node, assigned, node.children)
        elif kind == "expression":
            self.expression(node.children[0], assigned)
        elif kind == "return":
            if self.current_native_initializer is not None:
                node.token.error("return is not permitted in a static initializer")
            if self.method.result == "void":
                if node.children:
                    node.token.error("void method cannot return a value")
            else:
                if not node.children:
                    node.token.error(str(self.method.result) + " method must return a value")
                self.expression(node.children[0], assigned)
                self.assignment_value(node.children[0], self.method.result)
            assigned = None
        elif kind == "if":
            condition, yes, no = node.children
            when_true, when_false = self.condition(condition, assigned)
            y = self.within(match_variables(condition)[0], self.statement, yes, when_true)
            n = self.within(match_variables(condition)[1], self.statement, no, when_false)
            node.introduced = introduced_by_if(condition, y is not None, n is not None)
            # Syntactic reachability intentionally does not fold if(constant):
            # JLS 14.22 allows conditional compilation inside either branch.
            if y is None and n is None:
                assigned = None
            elif y is None:
                assigned = n
            elif n is None:
                assigned = y
            else:
                assigned = y & n
        elif kind == "switch":
            selector, *groups = node.children
            self.expression(selector, assigned)
            self.require_switch_selector(selector)
            self.scopes.append({})
            context = {"node": node, "break": []}
            self.controls.append(context)
            values, has_default = set(), False
            outgoing, rule_exits = None, []
            for group in groups:
                for label in group.value:
                    if label.kind == "default":
                        if has_default:
                            label.token.error("duplicate default label")
                        has_default = True
                    else:
                        expression = label.children[0]
                        # Constant-label reads still require definite assignment
                        # at dispatch; a preceding group's initializer may be
                        # skipped even when the referenced variable is final.
                        self.expression(expression, assigned)
                        self.assignment_value(expression, selector.dtype)
                        if expression.constant is None:
                            expression.token.error("case label requires a constant expression")
                        label.constant = expression.constant
                        if label.constant in values:
                            label.token.error("duplicate case value")
                        values.add(label.constant)
                state = (assigned & outgoing if node.value == "colon" and outgoing is not None
                         else set(assigned))
                state = self.statements(group.children, state)
                for child in group.children:
                    # A declared local reaches the later groups, a pattern variable does not.
                    for name in child.introduced or ():
                        del self.scopes[-1][name]
                outgoing = state
                group.completes = state is not None
                if node.value == "arrow" and state is not None:
                    rule_exits.append(state)
            self.controls.pop()
            self.scopes.pop()
            paths = context["break"] + rule_exits
            if node.value == "colon" and outgoing is not None:
                paths.append(outgoing)
            if not has_default:
                paths.append(assigned)
            assigned = set.intersection(*paths) if paths else None
        elif kind == "do":
            condition, body = node.children
            loop = {"node": node, "break": [], "continue": []}
            self.controls.append(loop)
            outgoing = self.statement(body, assigned)
            self.controls.pop()
            test_paths = loop["continue"] + ([outgoing] if outgoing is not None else [])
            test_state = set.intersection(*test_paths) if test_paths else self.flow_variables()
            _, when_false = self.condition(condition, test_state)
            paths = loop["break"] + ([when_false] if test_paths and condition.constant is not True else [])
            assigned = set.intersection(*paths) if paths else None
            node.introduced = {} if loop["break"] else match_variables(condition)[1]
        elif kind in ("while", "for"):
            self.scopes.append({})
            if kind == "for":
                initial, condition, update, body = node.children
                assigned = self.statement(initial, assigned)
            else:
                condition, body = node.children
                update = None
            when_true, when_false = self.condition(condition, assigned)
            self.scopes[-1].update(match_variables(condition)[0])
            if condition.constant is False:
                body.token.error("unreachable loop body")
            loop = {"node": node, "break": [], "continue": []}
            self.controls.append(loop)
            outgoing = self.statement(body, when_true)
            if update is not None:
                paths = loop["continue"] + ([outgoing] if outgoing is not None else [])
                state = set.intersection(*paths) if paths else self.flow_variables()
                self.statement(update, state)
            self.controls.pop()
            paths = loop["break"] + ([] if condition.constant is True else [when_false])
            assigned = set.intersection(*paths) if paths else None
            node.introduced = {} if loop["break"] else match_variables(condition)[1]
            self.scopes.pop()
        elif kind in ("break", "continue"):
            if node.value is None:
                target = next((context for context in reversed(self.controls)
                               if "label" not in context and kind in context), None)
                if target is None:
                    node.token.error(kind + " requires an enclosing loop" + (" or switch" if kind == "break" else ""))
            else:
                target = next((context for context in reversed(self.controls)
                               if context.get("label") == node.value), None)
                if target is None:
                    node.token.error("undefined enclosing statement label: " + node.value)
                if kind == "continue":
                    loop = target["node"].children[0]
                    if loop.kind not in ("while", "do", "for", "enhanced_for"):
                        node.token.error("continue label must directly label a loop: " + node.value)
                    target = next(context for context in reversed(self.controls) if context["node"] is loop)
            node.control_target = target["node"]
            target[kind].append(assigned)
            assigned = None
        elif kind != "empty":
            raise AssertionError("unknown source statement " + kind)
        node.completes = assigned is not None
        return assigned
