"""Handwritten C++ parser with semantic lookup and reversible lookahead.

This increment accepts arithmetic/builtin-pointer free functions, deduced
arithmetic function templates and scalar control-flow statements. It builds the existing C AST only *after*
resolving names and checking supported semantics. It does not rewrite source
text, invoke the C parser, or discard missing lifetime/exception/template
semantics. Unimplemented features remain explicit errors.
"""

from pcc.frontends.cpp.class_result_guards import pending_node, reject_pending

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import c_ptrdiff_type_name, c_size_type_name
from pcc.frontends.c.parse.c_lex import CLexer
from pcc.frontends.c.parse.plyparser import Coord
from pcc.support.instantiation import InstanceRegistry
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.declarators import (
    Declarator, DeclaratorParser, check_reference_chunks, groups_function, parse_cv_qualifiers, parse_qualified_name,
)
from pcc.frontends.cpp.sema import (
    HIDES_TAGS, Scope, Symbol, argument_dependent_lookup, resolve_overload,
)
from pcc.frontends.cpp.classes import (
    ClassType, c_class_type, default_initialize,
    being_completed, is_class_type, member_access, parse_class,
    check_class_key, outer_object, parse_elaborated_alias_type, parse_elaborated_type,
    project_class_declarations, require_complete,
)
from pcc.frontends.cpp.initializers import (
    lower_aggregate_initializer, parse_initializer_list,
)
from pcc.frontends.cpp import deduced_results, floating_constants
from pcc.frontends.cpp.constants import (
    KNOWN, UNMODELED, binary_fact, converted_fact, floating, glvalue_fact, integer_node, known, not_constant,
    operands_fact, pointer, pointer_equality_fact, unary_fact, unmodeled,
)
from pcc.frontends.cpp.conditional_expressions import expression_sequence
from pcc.frontends.cpp.enums import declared_alone, parse_enum, parse_enum_specifier
from pcc.frontends.cpp.attributes import without_hints
from pcc.frontends.cpp.arrays import (
    const_array_elements, deduce_list_bound, lower_array_initializer, make_array_type,
    require_complete_array,
)
from pcc.frontends.cpp import constinit, vector_types
from pcc.frontends.cpp.objects import parse_namespace_object
from pcc.frontends.cpp.deduction_guides import (
    conversion_ahead, converted_type as deduced_conversion, declare_guide, declared_type as deduced_class_type, guide_ahead,
    template_ahead as class_template_ahead,
)
from pcc.frontends.cpp.placeholder_types import ahead as placeholder_ahead, deduced_type
from pcc.frontends.cpp.types import (
    FLOAT_RANKS, ArithmeticTypes, ArrayType, ConstType, FlexibleBound, FunctionType, MemberPointerType, PointerType, ReferenceType, TYPE_WORDS, array_type, canonical_type, c_type_names, const_qualified, contains_array,
    composite_qualified_pointer, contains_function, function_type, is_enum_type, member_pointer_type,
    pointer_type, qualify_const, qualify_volatile, restrict_qualified, unqualified, VectorType, vector_type,
    VolatileType, volatile_qualified,
)
from pcc.frontends.cpp.inline_methods import define_outside
from pcc.frontends.cpp.parameter_packs import balanced_end, require_implemented
from pcc.frontends.cpp.gnu_alignment import aligned_first
from pcc.frontends.cpp.specifier_order import ordered
from pcc.frontends.cpp.string_literals import encoding_prefix
from pcc.frontends.cpp.elaborated_types import CLASS_KEYS, class_ahead, specialization_name
from pcc.frontends.cpp.user_literals import joined
from pcc.frontends.cpp.retained_types import here as retained_type_ahead, take as take_retained_type
from pcc.frontends.cpp.template_id_members import names_parameter_member, parameter_member_type
from pcc.frontends.cpp.templates import (
    Pattern, TemplateArgument, TemplateParameter, TypeParameter, ValueParameter, argument_dependent,
    convert_integral_argument, dependent, same_type, substitute, value_dependent,
)


_KEYWORDS = frozenset(
    "alignas alignof and and_eq asm auto bitand bitor bool break case catch char "
    "char16_t char32_t class compl const constexpr const_cast continue decltype "
    "default delete do double dynamic_cast else enum explicit export extern false "
    "float for friend goto if inline int long mutable namespace new noexcept not "
    "not_eq nullptr operator or or_eq private protected public register "
    "reinterpret_cast return short signed sizeof static static_assert static_cast "
    "struct switch template this thread_local throw true try typedef typeid "
    "typename union unsigned using virtual void volatile wchar_t while xor xor_eq".split()
)
_FEATURES = {
    "#": "preprocessor",
    "template": "templates", "typename": "templates",
    "class": "classes", "struct": "classes", "union": "classes",
    "namespace": "namespaces", "try": "exceptions", "catch": "exceptions",
    "throw": "exceptions", "noexcept": "exceptions", "new": "allocation",
    "delete": "allocation", "this": "members", "virtual": "members",
    "operator": "overload", "&": "references", "&&": "references",
    "*": "pointers", "[": "arrays-or-lambdas",
}
_BINARY_PRECEDENCE = {
    "||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6,
    "<": 7, "<=": 7, ">": 7, ">=": 7, "<=>": 8, "<<": 9, ">>": 9,
    "+": 10, "-": 10, "*": 11, "/": 11, "%": 11,
}
# The words that are identifiers in C++17 and keywords in C++20.
_CPP20_KEYWORDS = frozenset(("char8_t", "concept", "consteval", "constinit", "co_await", "co_return", "co_yield",
                             "requires"))
_COMPARISONS = frozenset(("==", "!=", "<", "<=", ">", ">="))
# GCC, "Alternate Keywords": the spellings that stay keywords with -ansi.
_ALTERNATE_KEYWORDS = {"__const": "const", "__const__": "const", "__inline": "inline", "__inline__": "inline",
                       "__signed": "signed", "__signed__": "signed", "__volatile": "volatile",
                       "__volatile__": "volatile"}
_ALTERNATIVE_TOKENS = {"and": "&&", "or": "||", "not": "!", "bitand": "&",
                       "bitor": "|", "xor": "^", "compl": "~", "not_eq": "!=",
                       "and_eq": "&=", "or_eq": "|=", "xor_eq": "^="}


class CppToken:
    # In a signature for a symbol name: the pack expansions that start here (pack_expansion.py).
    pack = None
    hides_pack = False  # Whether this is the name of something else in the scope of a pack.
    gnu = False  # Whether this `alignas` stands for the GNU attribute `aligned`.
    pack_limit = 0  # Of `#pragma pack`, where this is a class-key.

    def __init__(self, kind, value, coord):
        self.kind = kind
        self.value = value
        self.coord = coord


class TokenCursor:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        # Nonzero while a speculative parse may not publish declarations.
        self.tentative_depth = 0
        # The position of a `>>` whose first half has been taken.
        self.halved = None

    def peek(self):
        token = self.tokens[self.position]
        return CppToken(token.kind, ">", token.coord) if self.halved == self.position else token

    def take(self):
        token = self.peek()
        self.halved = None
        if token.kind != "EOF":
            self.position += 1
        return token

    def take_half(self):
        """[temp.names]/3: this `>>` ends two template-argument-lists."""
        self.halved = self.position

    def tentative(self):
        return TentativeParse(self)


class TentativeParse:
    """Read-only syntax speculation: token position is restored on every exit.

    Semantic declarations are deliberately not performed by the speculative
    routines. The real parse commits names only after declaration recognition.
    """

    def __init__(self, cursor):
        self.cursor = cursor
        self.position, self.halved = cursor.position, cursor.halved

    def __enter__(self):
        self.cursor.tentative_depth += 1
        return self

    def __exit__(self, exc_type, exc, tb):
        self.cursor.tentative_depth -= 1
        self.cursor.position, self.cursor.halved = self.position, self.halved
        return False

    def keep(self):
        """Stay at the token that the routine has reached, because the caller uses its result.

        To read it again instead takes exponential time in the nesting of template arguments.
        """
        self.position, self.halved = self.cursor.position, self.cursor.halved


class Expression:
    def __init__(self, node, dtype="int", lvalue=False, symbol=None, null_pointer=False,
                 assignment_result=False, constant_fact=None, discarded_known=False,
                 discarded_node=None, discarded_fact=None, static_address=None,
                 qualified_member=None, decltype_entity=None):
        self.node = node
        self.dtype = dtype
        self.lvalue = lvalue
        self.symbol = symbol
        self.null_pointer = null_pointer
        self.assignment_result = assignment_result
        # The left operand and the converted value of that simple assignment.
        self.assigned = None
        self.bit_field = 0  # The width of the bit-field that this names.
        self.constant_fact = constant_fact
        # Typed evaluation plan for discarding a class/nullptr_t glvalue,
        # without fetching its stored value. None is a proven effect-free
        # plan only when discarded_known is true; unknown plans fail closed.
        self.discarded_known = discarded_known
        self.discarded_node = discarded_node
        self.discarded_fact = discarded_fact
        self.static_address = static_address
        # An unparenthesized qualified-id retains its declaration identity for
        # [expr.unary.op]/3-4. In particular &S::x is not an ordinary T* even
        # in an unevaluated operand. Parentheses remove this syntactic role,
        # but do not remove the implicit object's cv-qualified member type.
        self.qualified_member = qualified_member
        # Declaration type only for an unparenthesized id/member expression.
        # Parentheses clear this role without changing the value category.
        self.decltype_entity = decltype_entity
        # The typed clauses of an aggregate prvalue `T{...}`. They initialize
        # the object that the prvalue denotes, so a static object can use them.
        self.list_value = None
        # Names the temporary object of a prvalue argument, to which an rvalue
        # reference parameter binds ([dcl.init.ref]/5.2).
        self.materialized = False
        # For a reference that extends the life of a temporary object ([class.temporary]/6): the operand that makes
        # it, the reference that the operand binds, and what names this expression for the extended object.
        self.temporary_object = None
        self.parameter_object = False  # What a class parameter names (class_parameters.py).
        # Whether this lvalue, or the lvalue that this is the address of, stands
        # for the object of an rvalue ([over.match.funcs]/5).
        self.rvalue_object = False
        # The class of the object whose base subobject a qualified name like
        # `Base::operator=` uses, for [class.protected]. Kept like rvalue_object.
        self.object_class = None
        self.exact_object = False  # A subobject that is named by its class: a call for it is no virtual call.
        # Whether this class prvalue is of the const type, which its object then has.
        self.constant_object = False
        # The array or function lvalue that this pointer decayed from (array_references.py).
        self.array_object = None
        # The object that an xvalue denotes, as an lvalue. The expression
        # itself is the value of that object, so it is no lvalue.
        self.xvalue_object = None
        # Whether this lvalue is an inline constant that no object holds.
        self.by_value = False
        # The diagnostic code for a use of the object of this constant, which belongs to an enclosing function.
        self.only_value = None
        # Whether this is a throw-expression, for [expr.cond]/2.
        self.throws = False


def _class_glvalue(expression):
    """[expr.prop]/12: discarding a class glvalue does not read the object."""
    return ((expression.lvalue or expression.xvalue_object is not None)
            and expression.discarded_known and is_class_type(expression.dtype))


class CppParser:
    def __init__(self, target_triple=None):
        self.types = ArithmeticTypes(target_triple)
        self.unevaluated_depth = 0
        self.selected_calls = None  # The place and the function of each call, while expression_abi.py asks for them.
        self.instantiating_template = False
        self.signature_parameters = None
        self.alias_template_ids = None  # Of the template declaration that is read (alias_templates.py).
        self.cpp20 = False

    def parse(self, text, filename=""):
        from pcc.support.recursion import nested_frames
        with nested_frames(8):  # For a question about a complete class that asks its bases in turn.
            return self._parse_unit(text, filename)

    def _parse_unit(self, text, filename):
        from pcc.backend.self_backend_target_match import is_aarch64_linux_triple, is_x86_64_windows_triple
        from pcc.frontends.cpp.driver import CPP20_MARK, CPP23_MARK
        self.scope = Scope()
        for name, dtype in (("__int128_t", "__int128"), ("__uint128_t", "unsigned __int128")):
            if name in text:  # The names that GCC and Clang declare in each unit.
                self.scope.names[name] = Symbol(name, "type", None, dtype=dtype)
        marker = CPP23_MARK if text.startswith(CPP23_MARK) else CPP20_MARK
        self.cpp20 = self.scope.cpp20 = text.startswith(marker)
        if self.cpp20:
            text = text[len(marker):]
        self.scope.empty_byte = (is_aarch64_linux_triple(self.types.target_triple)
                                 or is_x86_64_windows_triple(self.types.target_triple))
        self.has_class_result_plans = False
        # The class temporaries of the statement being read, and the statements
        # that construct a temporary no full-expression owns yet.
        self.full_expression = None
        self.class_result_projection = None
        self.open_temporaries = {}
        self.return_type = None
        self.template_function = None
        self.member_function = None
        self.current_function = None
        self.this_symbol = None
        self.parsing_template = False
        # The function template with a pack that _template parses (parameter_packs.py).
        self.pack_variant = None
        # The partial specialization with packs that _template parses (partial_packs.py).
        self.partial_variant = None
        # The parameters and the scope of the partial specialization whose arguments are being parsed.
        self.partial_template_patterns = None
        self.partial_template_ids = False  # Whether each argument of a class template-id among them is read on its own.
        # The specialization whose member is being defined after its class, and what
        # keeps the body of that definition for a request (outside_members.py).
        self.outside_member = self.kept_definition = None
        self.leading_attributes = []  # The GNU attributes in front of the function declaration ahead that have an effect.
        self.instantiating_template = False
        self.unevaluated_depth = 0
        self.selected_calls = None  # The place and the function of each call, while expression_abi.py asks for them.
        from pcc.frontends.cpp.constant_calls import ConstantCalls
        self.constant_calls = ConstantCalls()
        # Open operands that a constant evaluation is known not to reach, and
        # open expressions that supply nothing but a constant.
        self.constant_skipped = 0
        self.constant_manifest = 0
        self.instance_registry = InstanceRegistry()
        self.templates_bind_tokens = False  # Whether retained_templates.bind_tokens moved a template.
        from pcc.frontends.cpp.lowered_unit import LoweredUnit
        self.lowered = LoweredUnit(self)
        self.completing_classes = 0  # The class template specializations that are being laid out now.
        self.class_template_declarations = []
        # The classes with virtual bases by the names of their arrays of virtual tables, the
        # tables that the unit has, and the functions that adjust the object (virtual_tables.py).
        self.virtual_table_arrays, self.virtual_table_groups, self.virtual_thunks = {}, {}, {}
        # Whether a specialization can contain a class that is defined elsewhere.
        self.retained_class_records = False
        # Forward records of classes first named by an elaborated type.
        self.introduced_classes = []
        # The lambda-expressions that were read (closures.py), and the definitions of their functions.
        self.closures, self.closure_definitions = {}, []
        # unevaluated_depth in the initializer of a placeholder type, which is
        # an evaluated expression that is read for its type first.
        self.placeholder_depth = 0
        # Specializations of static variable templates that no declaration
        # of the unit precedes yet.
        self.variable_definitions = []
        self.loop_depth = 0
        self.switch_contexts = []
        # Whether a type of this unit is a pointer to a member function.
        self.uses_member_pointers = False
        self.undefined_in_substitution = 0  # Counts partial specializations that a class without a definition ruled out.
        # Storage that the open block declares for class temporaries.
        self.temporary_storage = None
        self.default_initializer_requests = None
        # The lifetime frames of the object that owns the lists of its members, and of the static object being declared.
        self.list_owner = self.static_frame = None
        from pcc.frontends.cpp.lifetimes import AutomaticLifetimes
        self.lifetimes = AutomaticLifetimes()
        self.assignment_index = 0
        self.local_projection_index = 0
        self.function_projection_names = set()
        self.namespace_objects = []
        self.constant_member_uses = []
        self.inline_constant_objects = []
        # The stores of the constructor function of this unit.
        self.dynamic_initializers = []
        self.unordered_initializers = []  # Of static members of class templates; they run before the others.
        # The same for each thread, and the objects that it is for (thread_objects.py).
        self.thread_initializers, self.thread_functions = [], []
        self.constinit = None  # The specifier of the declaration that is being parsed, until its variable claims it.
        # The C name of the static object whose declarator is next (local_static_objects.py).
        self.storage_name = None
        # The declarations of these objects, which follow the records of their types.
        self.static_storage = []
        self.unnamed_enums = 0  # Unnamed enumerations and classes of namespaces so far.
        self.defined_types = 0  # Enumerations and classes defined in the type of a declaration so far.
        self.destroying_functions = []
        self.function_names = {}
        self.function_name_objects = []
        # The C names of external inline functions defined at namespace scope.
        # The parameter scope while a retained template body is being bound.
        self.retained_parameters = None
        # Whether `typename T::name` may stay dependent in this declaration.
        self.dependent_member_types = self.function_template_type_patterns = False
        # While the parameters of a template that keeps its tokens are parsed.
        self.retained_signature = False
        self.object_alignments = {}  # What `alignas` requests for inline variables, by C name.
        # The template parameters, and the scope of the template, in a
        # signature whose types can keep their tokens (retained_types.py).
        self.signature_parameters = None
        # Whether expression_abi.py reads a signature again for its symbol name.
        self.encoding_signature = False
        # The C names of the functions that are declared not to throw, and the
        # calls whose exceptions terminate the program (exceptions.py).
        self.nonthrowing_functions, self.terminating_calls = set(), set()
        # The callees of unevaluated virtual calls that are declared not to throw.
        self.nonthrowing_entries = []
        self.exception_types = None
        self.explicit_instantiations = set()
        self.awaiting_instantiations = []  # Those of templates that no definition precedes.
        self.explicit_class_instantiations = set()
        # The goto statements and labels of the body that is being bound.
        self.function_jumps = None
        self.constexpr_if_depth = 0
        self.default_argument_binding = None
        self.call_position = None  # source_positions.Position of the call whose defaults are bound.
        self.position_used = False
        self.condition_end = None  # The token that ends the declaration of a condition.
        self.language_linkage = None
        tokens = without_hints(self._tokenize(text, filename))
        self.projection_names = {token.value for token in tokens if token.kind == "ID"}
        from pcc.frontends.cpp.template_template_parameters import declared_names
        self.possible_templates = declared_names(tokens)
        if "__pcc_cpp_assert_fail" in self.projection_names:
            # The assertion projection calls the target C runtime, not a
            # same-spelled user local. Reserve the C projection names before
            # binding any preceding parameters or local declarations.
            self.function_projection_names.update(("write", "abort"))
        from pcc.frontends.cpp.builtins import MEMORY
        for builtin, callee in MEMORY.items():
            if builtin in self.projection_names:
                self.function_projection_names.add(callee)
        self.cursor = TokenCursor(tokens)
        declarations = self._declarations()
        from pcc.frontends.cpp.explicit_instantiations import finish as finish_instantiations
        finish_instantiations(self)
        from pcc.frontends.cpp.retained_class_templates import order_records
        instances = self.instance_registry.drain(self._bind_entry)
        instances = [item for item in instances if item is not None] + self.closure_definitions
        declarations += self.variable_definitions
        self.dynamic_initializers = self.unordered_initializers + self.dynamic_initializers
        if self.dynamic_initializers or self.destroying_functions or self.thread_functions:
            from pcc.frontends.cpp.dynamic_initialization import functions as initializer_functions
            declarations += initializer_functions(self)
        declarations = self.class_template_declarations + declarations
        if self.retained_class_records or self.static_storage:
            declarations = order_records(declarations, self.static_storage)
        if self.uses_member_pointers:
            from pcc.frontends.cpp.member_pointers import c_declaration
            declarations.insert(0, c_declaration(tokens[0].coord))
        if self.types.uses_result_register:
            from pcc.frontends.cpp.class_result_abi import c_declaration as result_register_record
            declarations.insert(0, result_register_record(tokens[0].coord))
        from pcc.frontends.cpp.inline_functions import drop_unused
        declarations, instances = drop_unused(self, declarations, instances)
        if self.function_name_objects:
            from pcc.frontends.cpp.function_names import used_objects
            declarations = used_objects(self, declarations + instances) + declarations
        from pcc.frontends.cpp.static_data_members import define_addressed_constants
        declarations = define_addressed_constants(self, c_ast.FileAST(declarations + instances)) + declarations
        declarations += self.inline_constant_objects
        if instances or self.inline_constant_objects or self.destroying_functions or self.thread_functions:
            # Instances may call declarations appearing anywhere earlier in
            # the source definition context. Publish ordinary C prototypes,
            # not a second C++ ABI/code generator, before emitting any bodies.
            prototypes = []
            names = set()
            for item in declarations + instances:
                decl = item.decl if isinstance(item, c_ast.FuncDef) else item
                if isinstance(decl.type, c_ast.FuncDecl) and decl.name not in names:
                    prototypes.append(decl)
                    names.add(decl.name)
            declarations = prototypes + declarations + instances
        from pcc.frontends.cpp.class_result_guards import seal_projection
        from pcc.frontends.cpp.exceptions import finish as finish_exceptions
        unit = seal_projection(c_ast.FileAST(declarations), self.has_class_result_plans, self.open_temporaries)
        from pcc.frontends.cpp.objects import require_internal_definitions
        require_internal_definitions(self, unit)
        return finish_exceptions(self, unit)

    def _bind_entry(self, entry):
        """The definition that a request of the instance registry stands for."""
        from pcc.frontends.cpp.class_templates import ClassTemplatePattern, emit_instance
        from pcc.frontends.cpp.default_constructors import DefaultedConstructorDefinition, emit_definition
        from pcc.frontends.cpp.default_destructors import (
            DefaultedDestructorDefinition,
            emit_definition as emit_defaulted_destructor,
        )
        from pcc.frontends.cpp.explicit_specializations import ExplicitSpecialization, emit as emit_specialization
        from pcc.frontends.cpp.retained_class_templates import DeferredMember
        from pcc.frontends.cpp.variable_templates import VariableTemplateInstance, finish_instance
        context = entry.context
        if isinstance(context, ClassTemplatePattern):
            return emit_instance(self, entry)
        if isinstance(context, VariableTemplateInstance):
            return finish_instance(context)
        if isinstance(context, DefaultedConstructorDefinition):
            return emit_definition(self, context)
        if isinstance(context, DefaultedDestructorDefinition):
            return emit_defaulted_destructor(self, context)
        if isinstance(context, DeferredMember):
            return context.bind(self)
        if isinstance(context, ExplicitSpecialization):
            return emit_specialization(self, entry)
        return self._instantiate_body(entry.value, context)

    def bind_instance(self, entry, coord):
        """The definition of a requested function, bound now for the expression being parsed."""
        from pcc.frontends.cpp.retained_class_templates import enter, leave
        from pcc.support.instantiation import InstanceState
        if entry.state is InstanceState.QUEUED:
            saved = enter(self, (CppToken("EOF", "", coord),), self.scope.global_scope(), None, None)
            try:
                self.instance_registry.run(entry, self._bind_entry)
            finally:
                leave(self, saved)
        return entry.result

    @property
    def pending_instances(self):
        # Compatibility inspection only: the shared registry is the sole
        # registration/state/worklist owner. This is not a second queue.
        return self.instance_registry.pending

    def _declarations(self, namespace_body=False, single=False):
        from pcc.frontends.cpp.classes import declared_alone as class_declared_alone
        from pcc.frontends.cpp.explicit_instantiations import (
            ahead as explicit_instantiation_ahead,
            declaration_ahead as instantiation_declaration_ahead,
        )
        from pcc.frontends.cpp.outside_members import (
            define_function as define_specialization_function, function_ahead as specialization_function_ahead,
        )
        from pcc.frontends.cpp.specialization_members import (
            ahead as specialization_member_ahead, define as define_specialization_member,
        )
        declarations = []
        while self._peek().kind != "EOF" and not (namespace_body and self._peek().value == "}"):
            if self._accept(";"):
                continue
            attributed, leading = self._peek().coord, self._inert_attributes(("weak",))
            constinit.take(self)
            value = self._peek().value
            first = len(declarations)
            guided = guide_ahead(self)
            if guided is not None:
                declare_guide(self, guided)
            elif (value == "extern" and
                    self.cursor.tokens[self.cursor.position + 1].kind == "STRING_LITERAL"):
                declarations.extend(self._linkage_specification())
            elif value == "namespace" or (value == "inline" and self.cursor.tokens[self.cursor.position + 1].value == "namespace"):
                declarations.extend(self._namespace())
            elif class_ahead(self.cursor.tokens, self.cursor.position) and class_declared_alone(self):
                declaration = parse_class(self)
                declarations.extend(project_class_declarations(declaration, self.last_class_definition))
            elif value == "enum" and declared_alone(self):
                parse_enum(self)
            elif value == "static_assert":
                from pcc.frontends.cpp.static_asserts import parse as parse_static_assert
                parse_static_assert(self)
            elif value in ("using", "typedef"):
                self._alias(declarations)
            elif value == "template" and explicit_instantiation_ahead(self):
                from pcc.frontends.cpp.explicit_instantiations import parse as parse_instantiation
                parse_instantiation(self)
            elif value == "extern" and instantiation_declaration_ahead(self):
                from pcc.frontends.cpp.explicit_instantiations import parse_declaration
                parse_declaration(self)
            elif value == "template":
                specialization = self._template()
                if specialization is not None:
                    declarations.append(specialization)
            elif specialization_member_ahead(self):
                definition = define_specialization_member(self)
                if definition is not None:
                    declarations.append(definition)
            elif specialization_function_ahead(self):
                declarations.append(define_specialization_function(self))
            else:
                from pcc.frontends.cpp.inline_methods import parse_special_definition
                special, declaration = parse_special_definition(self)
                if not special:
                    self.leading_attributes, leading = leading, []
                if not special and value == "alignas":
                    from pcc.frontends.cpp.block_alignment import namespace_declaration
                    declaration = namespace_declaration(self, lambda: self._function(implicit_extern=single))
                elif not special:
                    declaration = self._function(implicit_extern=single)
                if isinstance(declaration, list):
                    declarations.extend(declaration)
                elif declaration is not None:
                    declarations.append(declaration)
            if self.introduced_classes:
                declarations[first:first] = self.introduced_classes
                self.introduced_classes = []
            if self.variable_definitions:
                from pcc.frontends.cpp.retained_variable_templates import place_definitions
                place_definitions(self, declarations, first)
            constinit.reject_unclaimed(self)
            if leading or self.leading_attributes:
                raise CppDiagnostic("cpp.unsupported.attributes", "the GNU attribute 'weak' is not implemented here",
                                    attributed)
            if single:
                break
        return declarations

    def _inert_attribute(self, honored=()):
        """A GNU attribute before a declaration that changes no C++ semantics.

        The C frontend owns the list. Every other attribute stays a gap, except
        the `honored` ones, whose names are returned for the caller to apply.
        """
        found = []
        from pcc.frontends.c.codegen.c_gnu_attributes import INERT
        from pcc.frontends.cpp.inline_constructors import _balanced
        coord = self._expect("__attribute__").coord
        self._expect("(")
        self._expect("(")
        while not self._accept(")"):
            if self._accept(","):
                continue
            spelling = self.cursor.take().value
            name = spelling[2:-2] if spelling.startswith("__") and spelling.endswith("__") else spelling
            if name in honored:
                found.append(name)
                continue
            if name not in INERT:
                raise CppDiagnostic("cpp.unsupported.attributes",
                                    "the GNU attribute '" + spelling + "' is not implemented here", coord)
            if self._peek().value == "(":
                _balanced(self, "(")
        self._expect(")")
        return found

    def _inert_attributes(self, honored=()):
        found = []
        while self._peek().value == "__attribute__":
            found += self._inert_attribute(honored)
        return found

    def _leading_member_attributes(self):
        """The inert attributes before a member declaration."""
        self._inert_attributes()
        token = self._peek()
        if token.value in ("}", "public", "protected", "private"):
            raise CppDiagnostic("cpp.expected-declaration", "an attribute requires a member declaration", token.coord)

    def _linkage_specification(self):
        keyword = self._expect("extern")
        if self.scope.kind != "namespace":
            raise CppDiagnostic("cpp.linkage-scope",
                                "a language linkage specification requires namespace scope", keyword.coord)
        language = self.cursor.take()
        if language.value not in ('"C"', '"C++"'):
            raise CppDiagnostic("cpp.unsupported.language-linkage",
                                "only C and C++ language linkage strings are implemented", language.coord)
        previous = self.language_linkage
        self.language_linkage = language.value[1:-1]
        try:
            if self._accept("{"):
                declarations = self._declarations(namespace_body=True)
                self._expect("}")
                return declarations
            if self._peek().value in (";", "}") or self._peek().kind == "EOF":
                raise CppDiagnostic("cpp.linkage-declaration",
                                    "language linkage requires a declaration", self._peek().coord)
            if (self._peek().value == "static" or
                    self._peek().value == "extern" and
                    self.cursor.tokens[self.cursor.position + 1].kind != "STRING_LITERAL"):
                raise CppDiagnostic("cpp.linkage-storage",
                                    "a declaration directly in a linkage specification cannot specify storage", self._peek().coord)
            return self._declarations(single=True)
        finally:
            self.language_linkage = previous

    def _namespace(self):
        inline = self._accept("inline") is not None
        keyword = self._expect("namespace")
        parent = self.scope
        name = None if self._peek().value == "{" else parse_qualified_name(self.cursor, self._identifier)
        if self._accept("="):
            if inline or name is None or name.global_scope or len(name.parts) != 1:
                raise CppDiagnostic("cpp.invalid-namespace-alias", "invalid namespace alias declaration", keyword.coord)
            target_name = parse_qualified_name(self.cursor, self._identifier)
            target = self.scope.resolve_name(target_name, namespace_only=True)
            if target is None:
                raise CppDiagnostic("cpp.not-a-namespace", "namespace alias target not found", target_name.coord)
            self._expect(";")
            symbol = Symbol(name.parts[0], "namespace-alias", name.coord)
            symbol.namespace_scope = target.namespace_scope
            previous = self.scope.names.get(symbol.name)
            if previous is not None and previous.kind == "namespace-alias" and previous.namespace_scope is symbol.namespace_scope:
                return []
            self.scope.declare(symbol)
            return []
        if parent.kind != "namespace":
            raise CppDiagnostic("cpp.namespace-scope", "namespace definition requires namespace scope", keyword.coord)
        if name is not None and (name.global_scope or inline and len(name.parts) != 1):
            raise CppDiagnostic("cpp.invalid-namespace-definition", "invalid C++17 namespace definition", name.coord)
        self._expect("{")
        try:
            if name is None:
                self.scope = self.scope.open_namespace(None, keyword.coord, inline)
            else:
                for token in name.tokens:
                    self.scope = self.scope.open_namespace(token.value, token.coord, inline)
            declarations = self._declarations(namespace_body=True)
            self._expect("}")
            return declarations
        finally:
            self.scope = parent

    def _name(self):
        from pcc.frontends.cpp.operators import qualified_identifier
        first = self.cursor.position
        name = parse_qualified_name(self.cursor, lambda: qualified_identifier(self, first), reject_template_ids=False,
                                    current_instantiation=self._current_instantiation_arguments,
                                    allow_template_keyword=True)
        if name.template_keyword is not None:
            from pcc.frontends.cpp.template_id_members import require_template_name
            require_template_name(self, name)
        return name

    def _current_instantiation_arguments(self, name):
        """Consume `<P1, ..., Pn>` after the template's own name in its member body.

        N4659 [temp.dep.type]/1: the class template's name followed by its
        primary template argument list, each argument naming the corresponding
        template parameter, names the current instantiation. Only a following
        `::` is consumed this way; other template-ids keep their owners.
        """
        method = getattr(self, 'class_template_method', None)
        owner = getattr(method, 'owner', None)
        if owner is None or name.value != owner.name or not owner.parameters:
            return False
        tokens, index = self.cursor.tokens, self.cursor.position + 1
        for position, parameter in enumerate(owner.parameters):
            if position and (index >= len(tokens) or tokens[index].value != ','):
                return False
            index += 1 if position else 0
            if index >= len(tokens) or tokens[index].kind != 'ID' or tokens[index].value != parameter.name:
                return False
            index += 1
        if index >= len(tokens) or tokens[index].value != '>':
            return False
        from pcc.frontends.cpp.declarators import _scope_separator
        saved = self.cursor.position
        self.cursor.position = index + 1
        with self.cursor.tentative():
            followed_by_scope = _scope_separator(self.cursor) is not None
        if not followed_by_scope:
            self.cursor.position = saved
        return followed_by_scope

    def _template_named(self, symbol):
        """[temp.local]/1: an injected-class-name before `<` names the template."""
        if symbol is not None and symbol.kind == "alias-template":
            from pcc.frontends.cpp.alias_templates import named_type
            return named_type(self, symbol, self._peek().coord)
        template = getattr(symbol, "injected_template", None)
        return template if template is not None and self._peek().value == "<" else symbol

    def _type_symbol(self):
        with self.cursor.tentative():
            return self.scope.resolve_name(self._name())

    def _tokenize(self, text, filename):
        def error(message, line, column):
            raise CppDiagnostic("cpp.lexical", message, Coord(lexer.filename, line, column))

        # Brace effects and typedef classification belong to the parser/Sema,
        # not to the lexer; buffered tokens must survive later scope changes.
        lexer = CLexer(error, lambda: None, lambda: None, lambda name: False)
        lexer.filename = filename
        # [lex.phases]/1: accept LF, CRLF and CR physical line endings, as
        # the owned preprocessor does. CLexer consumes LF only. Map before
        # lexing (including comments/literals), never by dropping CR tokens:
        # a physical newline inside an ordinary quoted literal stays invalid.
        # This private view leaves the caller's source/receipt bytes intact;
        # one LF per physical line also preserves line/column diagnostics.
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        lexer.input(text)
        tokens, end = [], 0
        while True:
            token = lexer.token()
            if token is None:
                break
            kind = "CPP_OPERATOR" if token.value in _ALTERNATIVE_TOKENS else token.type
            # C99's unadorned spelling is an ordinary C++ identifier.
            if token.value == "restrict":
                kind = "ID"
            coord = Coord(lexer.filename, token.lineno, lexer.find_tok_column(token))
            adjacent, end = end == token.lexpos, token.lexpos + len(token.value)
            if token.type in ("STRING_LITERAL", "CHAR_CONST"):
                token.value = encoding_prefix(self, tokens, text[token.lexpos - 1:token.lexpos], token.value, adjacent, coord)
            elif adjacent and tokens:
                literal = joined(tokens[-1], token.value)
                if literal is not None:
                    tokens[-1] = CppToken("USER_LITERAL", literal, tokens[-1].coord)
                    continue
            if self.cpp20:
                previous = tokens[-1] if tokens else None
                if (token.value == ">" and previous is not None and previous.value == "<=" and adjacent):
                    previous.value = "<=>"  # C++20 [lex.operators]; the lexer is the one of C.
                    continue
                if token.value in _CPP20_KEYWORDS:
                    kind = "CPP20_KEYWORD"
            keyword = _ALTERNATE_KEYWORDS.get(token.value)
            if keyword is not None:
                kind, token.value = keyword.upper(), keyword
            elif token.value in ("__restrict", "__restrict__") and tokens and tokens[-1].value in ("&", "&&"):
                continue  # GCC, "Restricted Pointers": a restricted reference has the type of the reference.
            elif token.value == "__thread":
                kind, token.value = constinit.GNU_THREAD, "thread_local"
            tokens.append(CppToken(kind, _ALTERNATIVE_TOKENS.get(token.value, token.value), coord))
            if lexer.pack.limit and token.value in ("class", "struct", "union"):
                tokens[-1].value, tokens[-1].pack_limit = str(token.value), lexer.pack.limit
        tokens.append(CppToken("EOF", "<eof>", Coord(lexer.filename, lexer.lineno)))
        return aligned_first(ordered(tokens, _KEYWORDS), _KEYWORDS, lambda like, kind, value: CppToken(kind, value, like.coord))

    def _peek(self):
        return self.cursor.peek()

    def _accept(self, value):
        if self._peek().value == value:
            return self.cursor.take()
        return None

    def _expect(self, value):
        token = self._accept(value)
        if token is None:
            self._unsupported(self._peek(), f"expected '{value}'")
        return token

    def _unsupported(self, token, detail=""):
        feature = _FEATURES.get(token.value, "syntax")
        # The parser reads a part of C++ and cannot tell which of the two it is.
        message = f"unexpected '{token.value}': a syntax error, or C++ that pcc does not implement"
        if detail:
            message += f" ({detail})"
        raise CppDiagnostic(f"cpp.unsupported.{feature}", message, token.coord)

    def _identifier(self):
        token = self._peek()
        if token.kind != "ID" or token.value in _KEYWORDS:
            self._unsupported(token, "expected an identifier")
        if not token.value.isascii():
            self._unsupported(token, "non-ASCII identifier")
        return self.cursor.take()

    def _is_type(self, token):
        if token.value in TYPE_WORDS or token.value in ("const", "volatile", "decltype", "typename", "__underlying_type"):
            return True
        if token.kind == "ID" and token.value not in _KEYWORDS or token.value in (":", "::"):
            if token.kind != "ID" and self.cursor.tokens[
                    self.cursor.position + 1 + (token.value == ":")].value == "operator":
                return False
            symbol = self._type_symbol()
            return symbol is not None and symbol.kind in ("type", "template-type", "class-template", "alias-template")
        if token.value in CLASS_KEYS or token.value == "enum":  # [dcl.type.elab]
            following = self.cursor.tokens[self.cursor.position + 1]
            return following.kind == "ID" or following.value in (":", "::")
        return False

    def _check_value_type(self, dtype, token):
        plain = unqualified(dtype)
        nominal = unqualified(plain.pointee) if isinstance(plain, PointerType) else plain
        member_signature = getattr(self, "function_template_type_patterns", False)
        if (self.parsing_template and isinstance(dtype, ReferenceType) and not member_signature
                and not (getattr(self, "free_scalar_reference_parameters", False)
                         and isinstance(dtype.referent, TypeParameter))):
            raise CppDiagnostic("cpp.unsupported.references", "reference template deduction/replay is not implemented", token.coord)
        if self.parsing_template and contains_array(dtype) and not (member_signature and (
                isinstance(dtype, ReferenceType) and array_type(dtype.referent)
                or isinstance(plain, PointerType) and array_type(plain.pointee))):
            raise CppDiagnostic("cpp.unsupported.array-templates", "array template typing/deduction is not implemented", token.coord)
        if self.parsing_template and is_enum_type(nominal) and not (self.dependent_member_types or member_signature):
            raise CppDiagnostic("cpp.unsupported.enum-templates",
                                "enum-related template semantics are not implemented", token.coord)
        if (self.parsing_template and getattr(self, 'class_template_method', None) is None
                and not member_signature and not self.partial_template_patterns and not getattr(self.template_function, 'ordinary_member_template', False)
                and (pointer_type(dtype) or isinstance(dtype, (ConstType, VolatileType)))):
            raise CppDiagnostic("cpp.unsupported.pointer-templates",
                                "pointer/cv template types are not implemented", token.coord)
        return self._check_extended_value_type(dtype, token)

    def _check_extended_value_type(self, dtype, token):
        # Expression/call checks must not replay declaration-context template
        # restrictions (for example top-level const on an ordinary call result).
        if dependent(dtype):
            return dtype
        if not self.types.value_lowering_supported(dtype) and not self.unevaluated_depth:
            raise CppDiagnostic("cpp.unsupported.extended-float",
                                "target " + unqualified(dtype) + " value/ABI lowering is not implemented",
                                token.coord)
        return dtype

    def _type(self, check_lowering=True, storage_specifiers=None, inline_specifiers=None,
              alias_declarations=None, typedef=False):
        if storage_specifiers is not None:
            self._inert_attributes()
        token = self._peek()
        if token.value == "const":
            from pcc.frontends.cpp.placeholder_types import ahead, unsupported
            if ahead(self):
                unsupported(token.coord, "a placeholder type is not implemented in this declaration")
        type_position = self.cursor.position if self._is_type(token) else None
        if type_position is None and token.value not in CLASS_KEYS and token.value != "enum":
            if token.value == "auto":
                from pcc.frontends.cpp.placeholder_types import unsupported
                unsupported(token.coord, "a placeholder type is not implemented in this declaration")
            if self.scope.lookup(token.value) is not None:
                raise CppDiagnostic("cpp.not-a-type", f"'{token.value}' does not name a type",
                                    token.coord)
            self._unsupported(token, "expected an implemented arithmetic type")
        words = []
        qualifiers = []
        dtype = None
        typename = self._accept("typename")
        requires_typename, class_key = typename is not None, None
        while True:
            value = self._peek().value
            if inline_specifiers is not None and value == "inline":
                from pcc.frontends.cpp.inline_methods import take_explicit_inline
                take_explicit_inline(self, inline_specifiers)
            elif storage_specifiers is not None and value in ("extern", "static"):
                if storage_specifiers:
                    raise CppDiagnostic("cpp.invalid-storage-specifier",
                                        "multiple storage class specifiers", self._peek().coord)
                storage_specifiers.append(self.cursor.take())
            elif storage_specifiers is not None and value == "__attribute__":
                self._inert_attribute()
            elif value in ("const", "volatile"):
                qualifier = self.cursor.take()
                if value in qualifiers:
                    raise CppDiagnostic("cpp.duplicate-cv-qualifier", "duplicate " + value + " qualifier", qualifier.coord)
                qualifiers.append(value)
            elif value in TYPE_WORDS and dtype is None:
                words.append(self.cursor.take().value)
            elif value == "typename" and not words and dtype is None and not requires_typename:
                typename = self.cursor.take()
                requires_typename = True
            elif not words and dtype is None and value == "decltype" and not retained_type_ahead(self):
                from pcc.frontends.cpp.type_queries import parse_decltype
                from pcc.frontends.cpp.template_id_members import member_follows, nested_type
                dtype = parse_decltype(self)
                if member_follows(self):
                    dtype, requires_typename = nested_type(self, dtype), False
            elif not words and dtype is None and value == "__underlying_type":
                from pcc.frontends.cpp.type_traits_queries import underlying_type
                dtype = underlying_type(self)
            elif (not words and dtype is None and value in CLASS_KEYS and not requires_typename and class_key is None
                  and specialization_name(self.cursor.tokens, self.cursor.position) is not None):
                class_name, requires_typename = specialization_name(self.cursor.tokens, self.cursor.position)
                class_key = self.cursor.take()
            elif (alias_declarations is not None and not words and dtype is None
                  and value in CLASS_KEYS and not requires_typename):
                dtype = parse_elaborated_alias_type(self, alias_declarations, typedef=typedef)
            elif not words and dtype is None and value in CLASS_KEYS and not requires_typename:
                dtype = parse_elaborated_type(self)
            elif not words and dtype is None and value == "enum" and not requires_typename:
                dtype = parse_enum_specifier(self, typedef=typedef)
            elif not words and dtype is None and retained_type_ahead(self):
                dtype, requires_typename = take_retained_type(self, typename), False
            elif (requires_typename and self.dependent_member_types and not words and dtype is None
                  and names_parameter_member(self)):
                dtype, requires_typename = parameter_member_type(self), False
            elif not words and dtype is None and (
                    self.cursor.position == type_position or self._is_type(self._peek())):
                name = self._name()
                symbol = self._template_named(self.scope.resolve_name(name))
                if symbol.kind == "class-template":
                    from pcc.frontends.cpp.class_templates import specialize
                    dtype = specialize(self, symbol, name.coord)
                    from pcc.frontends.cpp.template_id_members import member_type_if_present
                    member = member_type_if_present(self, dtype, name.coord, requires_typename=requires_typename)
                    if member is not None:
                        dtype = member
                    if member is not None or len(name.parts) > 1:  # `typename C::template X<...>` names it itself.
                        requires_typename = False
                else:
                    dtype = symbol.dtype
                    from pcc.frontends.cpp.template_id_members import member_follows, member_type_if_present, nested_type
                    if member_follows(self):  # After an alias template-id. A plain name takes its whole path.
                        dtype = (member_type_if_present(self, dtype, name.coord, requires_typename=requires_typename)
                                 if dependent(dtype) else nested_type(self, dtype))
                        requires_typename = False
                    if len(name.parts) > 1:
                        if not requires_typename and self.retained_parameters is not None:
                            from pcc.frontends.cpp.retained_templates import require_typename
                            require_typename(self, name)
                        requires_typename = False  # [temp.res]/5: it may also name a known type.
            else:
                break
        if requires_typename:
            from pcc.frontends.cpp.template_id_members import require_named_member
            require_named_member(self)
            self._unsupported(token, "typename requires an implemented qualified class template member type")
        if dtype is None:
            try:
                dtype = canonical_type(words)
            except ValueError as error:
                raise CppDiagnostic("cpp.invalid-type", str(error), token.coord)
        if class_key is not None and not dependent(dtype):
            check_class_key(dtype, class_key, class_name)
        if "volatile" in qualifiers:
            dtype = qualify_volatile(dtype)
        if "const" in qualifiers:
            dtype = qualify_const(dtype)
        return self._check_value_type(dtype, token) if check_lowering else dtype

    def _alias(self, declarations=None):
        previous = getattr(self, "class_array_alias", False)
        self.class_array_alias = True
        try:
            return self._alias_declaration(declarations)
        finally:
            self.class_array_alias = previous

    def _alias_declaration(self, declarations):
        from pcc.frontends.cpp.retained_class_templates import names_argument
        named = names_argument(self, self.cursor.position + 1, (";", "{"))
        keyword = self.cursor.take()
        if keyword.value == "using":
            if self._accept("namespace"):
                name = parse_qualified_name(self.cursor, self._identifier)
                target = self.scope.resolve_name(name, namespace_only=True)
                if target is None:
                    raise CppDiagnostic("cpp.not-a-namespace", "using-directive target not found", name.coord)
                self._expect(";")
                self.scope.add_using_directive(target.namespace_scope)
                return
            from pcc.frontends.cpp.operators import declaration_name
            name_path = parse_qualified_name(self.cursor, lambda: declaration_name(self))
            if self._accept("="):
                if name_path.global_scope or len(name_path.parts) != 1:
                    raise CppDiagnostic("cpp.invalid-alias", "alias name must be unqualified", name_path.coord)
                name = name_path.identifier
                dtype = self._type(check_lowering=False, alias_declarations=declarations)
                declaration = self._type_declarator().parse_abstract()
                dtype = vector_types.typedef_attributes(self, self._alias_declarator_type(declaration, dtype))
            else:
                while True:
                    if not name_path.global_scope and len(name_path.parts) == 1:
                        raise CppDiagnostic("cpp.invalid-using-declaration", "using-declaration requires a qualified name", name_path.coord)
                    symbol = self.scope.resolve_name(name_path)
                    if symbol is None:
                        raise CppDiagnostic("cpp.undeclared", "using-declaration target not found", name_path.coord)
                    tag = (None if symbol.kind not in HIDES_TAGS else
                           self.scope.resolve_name(name_path, elaborated_type=True))
                    self.scope.add_using_declaration(symbol, name_path.coord)
                    if tag is not None and tag.kind == "type":
                        self.scope.hidden_tags.setdefault(symbol.name, tag)
                    if not self._accept(","):
                        break
                    name_path = parse_qualified_name(self.cursor, lambda: declaration_name(self))
                self._expect(";")
                return
        else:
            dtype = self._type(check_lowering=False, alias_declarations=declarations, typedef=True)
            declaration = self._type_declarator().parse()
            if declaration.name.global_scope or len(declaration.name.parts) != 1:
                raise CppDiagnostic("cpp.invalid-alias", "typedef name must be unqualified", declaration.coord)
            name = declaration.name.identifier
            dtype = vector_types.typedef_attributes(self, self._alias_declarator_type(declaration, dtype, True))
        self._expect(";")
        self.scope.declare(Symbol(name.value, "type", name.coord, dtype=dtype)).names_argument = named

    def _type_declarator(self, parse_name=None, on_name=None):
        """A reader of declarators that may name functions and class members."""
        from pcc.frontends.cpp.member_pointers import OwnerReader
        return DeclaratorParser(self.cursor, parse_name or self._identifier,
                                parse_parameters=self._sizeof_parameter_syntax,
                                parse_array_bound=self._array_bound, member_owner=OwnerReader(self),
                                parse_noexcept=self._declaration_noexcept, on_name=on_name)

    def _alias_declarator_type(self, declaration, dtype, typedef=False):
        check_reference_chunks(declaration.chunks)
        chunks = tuple(reversed(declaration.chunks))
        for index, chunk in enumerate(chunks):
            if chunk.kind == "function":
                member = index + 1 < len(chunks) and chunks[index + 1].kind == "member-pointer"
                qualified = chunk.ref_qualifier or chunk.qualifiers
                if qualified and index + 1 < len(chunks) and not member:
                    raise CppDiagnostic("cpp.invalid-function-type", "only a member function has cv-qualifiers or a "
                                        "ref-qualifier", chunk.coord)
                if member and "volatile" in chunk.qualifiers or (
                        qualified and not member and declaration.name is not None and not typedef):
                    raise CppDiagnostic("cpp.unsupported.function-declarators", "cv/ref-qualified function declarators "
                                        "are not implemented here", chunk.coord)
                if function_type(dtype) or array_type(dtype):
                    raise CppDiagnostic("cpp.invalid-function-return", "function cannot return a function or array", chunk.coord)
                from pcc.frontends.cpp.function_pointers import require_class_operands
                require_class_operands(self, (dtype,) + tuple(t for _, t in chunk.parameters), chunk.coord, used=False)
                dtype = FunctionType(dtype, [t for _, t in chunk.parameters], self.language_linkage or "C++", (
                    chunk.exception_specification is True, () if member else tuple(sorted(chunk.qualifiers)),
                    chunk.ref_qualifier or ""))
            elif chunk.kind == "pointer":
                dtype = self._pointer(dtype, chunk.token, chunk.qualifiers)
            elif chunk.kind == "member-pointer":
                from pcc.frontends.cpp.member_pointers import apply
                dtype = apply(self, chunk, dtype, bool(index and chunks[index - 1].qualifiers))
            elif chunk.kind == "array":
                dtype = self._array_of(dtype, chunk, True)
            elif chunk.kind in ("lvalue-reference", "rvalue-reference"):
                dtype = self._reference(dtype, chunk.token)
            else:
                raise CppDiagnostic("cpp.unsupported.references", "reference alias semantics are not implemented", chunk.coord)
        return dtype

    def _pointer(self, dtype, token, qualifiers=(), *, allow_template_type_id=False):
        if isinstance(dtype, ReferenceType):
            raise CppDiagnostic("cpp.invalid-reference-type", "a pointer cannot point to a reference", token.coord)
        if (self.parsing_template and not getattr(self, 'class_template_signature', False)
                and getattr(self, 'class_template_method', None) is None
                and not getattr(self, 'class_template_member_declaration', False)
                and not getattr(self, 'function_template_type_patterns', False)
                and not getattr(self.template_function, 'ordinary_member_template', False)
                and not self.partial_template_patterns and not allow_template_type_id):
            raise CppDiagnostic("cpp.unsupported.pointer-templates", "pointer template types are not implemented", token.coord)
        if isinstance(dtype, FunctionType) and dtype.member_only:
            raise CppDiagnostic("cpp.invalid-function-type", "a pointer cannot point to a function type with "
                                "cv-qualifiers or a ref-qualifier", token.coord)
        result = PointerType(dtype, restricted="__restrict" in qualifiers, coord=token.coord)
        if "volatile" in qualifiers:
            result = qualify_volatile(result)
        return qualify_const(result) if "const" in qualifiers else result

    def _reference(self, dtype, token):
        if isinstance(dtype, ReferenceType):  # check_reference_chunks() leaves only a name that denotes it.
            from pcc.frontends.cpp.references import collapsed
            return collapsed(dtype, token.value == '&&')
        if token.value == '&&' and (
                getattr(self, 'bodyless_declaration', False) or self.signature_parameters is not None
                or getattr(self, 'function_template_type_patterns', False) or self.partial_template_patterns
                or not self.parsing_template and self.template_function is None):
            from pcc.frontends.cpp.references import rvalue_reference
            return rvalue_reference(dtype, token.coord)
        if (token.value != '&'
                or (self.parsing_template and not getattr(self, 'class_template_signature', False)
                    and not getattr(self, 'function_template_type_patterns', False)
                    and not self.partial_template_patterns
                    and not (getattr(self, 'free_scalar_reference_parameters', False)
                             and isinstance(dtype, TypeParameter)))
                or self.template_function is not None):
            raise CppDiagnostic("cpp.unsupported.references", "rvalue/dependent references require additional semantics", token.coord)
        from pcc.frontends.cpp.references import lvalue_reference
        return lvalue_reference(dtype, token.coord)

    def _abstract_pointer_type(self, dtype, *, partial_pattern=False, class_argument=False):
        while self._peek().value in ("*", "&", "&&"):
            token = self.cursor.take()
            if token.value == '*':
                dtype = self._pointer(dtype, token, parse_cv_qualifiers(self.cursor, pointer=True),
                                      allow_template_type_id=partial_pattern)
                continue
            if self._peek().value in ("*", "&", "&&"):
                raise CppDiagnostic("cpp.invalid-reference-type",
                                    "a type-id cannot form a pointer or reference to a reference", self._peek().coord)
            if class_argument:
                from pcc.frontends.cpp.references import collapsed, lvalue_reference, rvalue_reference
                make_reference = rvalue_reference if token.value == "&&" else lvalue_reference
                # No declarator precedes this one, so a name denotes such a reference.
                dtype = (collapsed(dtype, token.value == "&&") if isinstance(dtype, ReferenceType)
                         else make_reference(dtype, token.coord))
            else:
                dtype = self._reference(dtype, token)
        return dtype

    def _apply_declarator(self, declaration, dtype, function=False, member=False, allow_class_element=False,
                          namespace_member=False):
        name = declaration.name
        if name is not None and not member and not namespace_member and (name.global_scope or len(name.parts) != 1):
            raise CppDiagnostic("cpp.unsupported.qualified-names",
                                "out-of-namespace member declarations are not implemented", name.coord)
        chunks = list(declaration.chunks)
        check_reference_chunks(chunks)
        if function:
            if not chunks or chunks[0].kind != "function":
                feature = "references" if chunks and "reference" in chunks[0].kind else "function-pointers"
                raise CppDiagnostic("cpp.unsupported." + feature, "only free function declarations are implemented", declaration.coord)
            clause = chunks.pop(0)
            if member:
                if "volatile" in clause.qualifiers:
                    raise CppDiagnostic("cpp.unsupported.member-qualifiers", "volatile member functions require additional object rules", clause.coord)
            elif clause.qualifiers or clause.ref_qualifier:
                raise CppDiagnostic("cpp.unsupported.function-declarators", "function cv/ref qualifiers are not implemented", clause.coord)
        for chunk in reversed(chunks):
            if chunk.kind == "array":
                if self.parsing_template and not self.retained_signature and not getattr(
                        self, "value_parameter_declarator", False):
                    raise CppDiagnostic("cpp.unsupported.array-templates", "dependent array bounds/types are not implemented", chunk.coord)
                # The result of a function only refers or points to an array.
                dtype = self._array_of(dtype, chunk, function or allow_class_element
                                       or getattr(self, "class_array_alias", False))
                continue
            if chunk.kind in ("lvalue-reference", "rvalue-reference"):
                dtype = self._reference(dtype, chunk.token)
                continue
            if chunk.kind == "member-pointer":
                from pcc.frontends.cpp.member_pointers import apply
                dtype = apply(self, chunk, dtype, False)
                continue
            if chunk.kind != "pointer":
                feature = "references" if "reference" in chunk.kind else (
                    "arrays-or-lambdas" if chunk.kind == "array" else "function-pointers")
                raise CppDiagnostic("cpp.unsupported." + feature, "declarator semantics are not implemented", chunk.coord)
            dtype = self._pointer(dtype, chunk.token, chunk.qualifiers)
        return None if name is None else name.identifier, dtype

    def _array_of(self, dtype, chunk, allow_class_element):
        if getattr(chunk.bound, "cpp_retained_argument", False):
            from pcc.frontends.cpp.arrays import check_array_element
            check_array_element(dtype, chunk.coord, allow_class_element)
            return ArrayType(dtype, chunk.bound)
        if (self.retained_signature or self.partial_template_patterns
                or getattr(self, "value_parameter_declarator", False)) and chunk.bound is not None and (
                value_dependent(chunk.bound)):
            from pcc.frontends.cpp.arrays import bound_parameter, check_array_element
            check_array_element(dtype, chunk.coord, allow_class_element)
            return ArrayType(dtype, bound_parameter(chunk.bound, self.types))
        return make_array_type(dtype, chunk.bound, self.types, chunk.coord, allow_class_element=allow_class_element)

    def _array_bound(self):
        if not self.parsing_template:
            from pcc.frontends.cpp.lowered_unit import constant_argument
            from pcc.frontends.cpp.static_asserts import constant_expression
            coord = self._peek().coord
            return constant_argument(self, lambda: constant_expression(self), coord)
        coord = self._peek().coord
        if self.signature_parameters is not None or self.partial_template_patterns:
            from pcc.frontends.cpp.retained_types import bound_here
            kept = bound_here(self)
            if kept is not None:
                return kept
        bound = self._expression() if (self.retained_signature or self.partial_template_patterns
                                       or getattr(self, "value_parameter_declarator", False)) else None
        from pcc.frontends.cpp.arrays import bound_parameter
        if bound is None or value_dependent(bound) and bound_parameter(bound, self.types) is None:
            raise CppDiagnostic("cpp.unsupported.array-templates", "dependent array bound analysis is not implemented", coord)
        return bound

    def _function_pointer_declarator_ahead(self):
        """`* ... (* ...)(`, where the last parenthesis opens a parameter list.

        [dcl.ambig.res]/1: a clause that can be a parameter list is one. In
        `int (*p)(&x)` it is the initializer of an ordinary pointer.
        """
        tokens, index = self.cursor.tokens, self.cursor.position
        while tokens[index].value in ("*", "const", "&", "&&"):
            index += 1
        from pcc.frontends.cpp.member_pointers import ahead as member_pointer_ahead
        if tokens[index].value != "(" or tokens[index + 1].value not in ("*", "&", "&&") and (
                not member_pointer_ahead(self, index + 1)):
            return False
        depth, opening = 0, index
        while tokens[index].kind != "EOF":
            depth += {"(": 1, ")": -1}.get(tokens[index].value, 0)
            index += 1
            if depth == 0:
                break
        if tokens[index].value != "(":
            return False
        first = tokens[index + 1]
        if first.value in (")", "...") or first.value in CLASS_KEYS:
            return True
        parent, owner = self.scope, self._named_class(opening, index)
        with self.cursor.tentative():
            self.cursor.position = index + 1
            self.scope = parent if owner is None else owner.definition.scope
            try:
                return self._is_type(first)
            finally:
                self.scope = parent

    def _named_class(self, index, end):
        """The class of the member that `(*C::m)` between `index` and `end` names, or None."""
        from pcc.frontends.cpp.declarators import QualifiedName
        from pcc.frontends.cpp.member_pointers import separator_at
        tokens, path = self.cursor.tokens, []
        while index < end and tokens[index].kind != "ID" or tokens[index].value in ("const", "volatile"):
            index += 1
        while index < end and tokens[index].kind == "ID" and separator_at(tokens, index + 1):
            path.append(tokens[index])
            index += 1 + separator_at(tokens, index + 1)
        if not path or tokens[index].kind != "ID":
            return None
        target = self.scope.declarator_qualifier(QualifiedName(path, False, path[0].coord))[0]
        if target is None or target.kind != "type" or not is_class_type(target.dtype):
            return None
        owner = unqualified(target.dtype)
        return owner if owner.definition is not None else None

    def _declarator(self, dtype, parse_arrays=True, allow_class_element=False, parse_name=None, on_name=None):
        """The name and the type of an object. `on_name` sees each name, which can then be a qualified one."""
        if parse_arrays and self._function_pointer_declarator_ahead():
            declaration = self._type_declarator(parse_name, on_name).parse()
            if declaration.chunks[0].kind == "function":
                raise CppDiagnostic("cpp.unsupported.function-pointers",
                                    "a function returning a function pointer requires a type alias", declaration.coord)
            if any(chunk.kind == "function" for chunk in declaration.chunks):
                name = declaration.name
                if on_name is None and (name.global_scope or len(name.parts) != 1):
                    raise CppDiagnostic("cpp.unsupported.qualified-names",
                                        "out-of-namespace member declarations are not implemented", name.coord)
                if self.parsing_template:
                    raise CppDiagnostic("cpp.unsupported.function-pointers",
                                        "function pointers in template definitions are not implemented", name.coord)
                self._inert_attributes()
                return name.identifier, self._alias_declarator_type(declaration, dtype)
            self._inert_attributes()
            return self._apply_declarator(declaration, dtype, allow_class_element=allow_class_element)
        from pcc.frontends.cpp.member_pointers import OwnerReader
        declaration = DeclaratorParser(self.cursor, parse_name or self._identifier,
                                       parse_array_bound=self._array_bound, parse_functions=False,
                                       member_owner=OwnerReader(self)).parse(parse_suffixes=parse_arrays)
        self._inert_attributes()
        return self._apply_declarator(declaration, dtype, allow_class_element=allow_class_element)

    def _is_declaration(self, allow_range=False):
        first = self._peek()
        if first.value in ("static", "thread_local", "alignas", "constinit"):
            return True
        if first.value in (*CLASS_KEYS, "enum") or first.value == "const" and (
                self.cursor.tokens[self.cursor.position + 1].value in (*CLASS_KEYS, "enum")):
            return True  # no expression begins with one of these
        # A single builtin followed by a plain declarator name and its
        # delimiter needs no tentative AST. The committed parse still
        # validates the type, enters the name and checks the initializer.
        if first.value in TYPE_WORDS:
            pos = self.cursor.position
            tokens = self.cursor.tokens
            name = tokens[pos + 1]
            if (name.kind == "ID" and name.value not in _KEYWORDS
                    and name.value.isascii() and "$" not in name.value
                    and tokens[pos + 2].value in (";", "=", "(", ",", "[", "{")):
                return True
        if first.value in (":", "::"):
            from pcc.frontends.cpp.allocation import global_delete_ahead, global_new_ahead
            # A leading global allocation expression has no qualified type
            # name. Leave its keyword/operand parsing to the unary owner.
            if global_delete_ahead(self) or global_new_ahead(self):
                return False
        if not self._is_type(first) or conversion_ahead(self) is not None and class_template_ahead(self) is None:
            return False
        with self.cursor.tentative():
            try:
                dtype = self._type(check_lowering=False)
            except CppDiagnostic as error:
                # A completed qualified template member may name a value,
                # not a type. Reparse through ordinary expression semantics.
                # Other type errors must retain the existing diagnostic path.
                return error.code != "cpp.template-member-not-type"
            pointer_prefix = self._peek().value in ("*", "&", "&&")
            from pcc.frontends.cpp.member_pointers import ahead as member_pointer_ahead
            if self._peek().value == "(" and member_pointer_ahead(self, self.cursor.position + 1):
                return True
            start = self.cursor.position
            try:
                self._declarator(dtype, parse_arrays=False)
            except CppDiagnostic:
                # A type followed by a failed declarator is not permission to
                # reinterpret unsupported pointer/reference syntax as a value.
                self.cursor.position = start
                return pointer_prefix or self._compound_declarator_ahead()
            return self._peek().value in (";", "=", "(", ",", "[", "{") or (allow_range and self._peek().value == ":")

    def _compound_declarator_ahead(self):
        """Whether `(*(*p)(A))(B)`, `(*f(A))(B)`, `(*t[2])(A)` or `(*const t[2])[3]` follows.

        No expression has the form of the first two after a type. [stmt.ambig]/1:
        the others are declarations where a statement can declare them.
        """
        try:
            chunks = self._type_declarator().parse().chunks
        except CppDiagnostic:
            return False
        return (sum(chunk.kind == "function" for chunk in chunks) > 1
                or any(chunk.kind in ("function", "array") for chunk in chunks)
                and self._peek().value in (";", "=", ",", "{"))

    @staticmethod
    def _denoted_type(name, dtype, coord):
        """The C type of what a pointer or a reference denotes. It can be a volatile class, whose members are accessed."""
        return (c_class_type if is_class_type(dtype) else CppParser._scalar_type)(name, dtype, coord)

    @staticmethod
    def _scalar_type(name, dtype, coord):
        if isinstance(dtype, ReferenceType):
            return c_ast.PtrDecl([], CppParser._denoted_type(name, dtype.referent, coord), coord)
        if deduced_results.pending(dtype):
            dtype = "void"  # Until the body has given the type.
        plain = unqualified(dtype)
        while array_type(plain):
            plain = plain.element
        if volatile_qualified(dtype) and is_class_type(plain):
            # C gives the access to a whole structure no volatile meaning.
            raise CppDiagnostic("cpp.unsupported.volatile", "volatile class objects are not implemented", coord)
        if array_type(dtype):
            unbounded = dtype.bound is None or isinstance(dtype.bound, FlexibleBound)
            dimension = None if unbounded else c_ast.Constant("int", str(dtype.bound), coord)
            return c_ast.ArrayDecl(CppParser._scalar_type(name, dtype.element, coord), dimension, [], coord)
        if is_class_type(dtype):
            return c_class_type(name, dtype, coord)
        qualifiers = ["const"] if isinstance(dtype, ConstType) else []
        if volatile_qualified(dtype) and plain != "void":  # Nothing accesses an object of type void.
            qualifiers.append("volatile")
        if restrict_qualified(dtype):
            qualifiers.append("restrict")
        dtype = unqualified(dtype)
        if isinstance(dtype, FunctionType):
            from pcc.frontends.cpp.class_result_abi import function_type as result_in_memory, in_memory
            from pcc.frontends.cpp.empty_values import empty_value, takes_byte
            from pcc.frontends.cpp.function_pointers import awaits_class
            if awaits_class(dtype):
                dtype = FunctionType("void", ())  # Only its address is used before the class is complete.
            parameters = [c_ast.Decl(None, [], [], [], CppParser._scalar_type(
                None, PointerType(unqualified(p)) if in_memory(p, coord) else "char" if empty_value(p) else p,
                coord), None, None, coord) for p in dtype.parameters if not empty_value(p) or takes_byte(p)]
            if in_memory(dtype.result, coord):
                return result_in_memory(parameters, CppParser._scalar_type(name, dtype.result, coord), dtype.result, coord)
            if not parameters:
                parameters = [c_ast.Typename(None, [], CppParser._scalar_type(None, "void", coord), coord)]
            return c_ast.FuncDecl(c_ast.ParamList(parameters, coord),
                                  CppParser._scalar_type(name, dtype.result, coord), coord)
        if isinstance(dtype, MemberPointerType):
            from pcc.frontends.cpp.member_pointers import c_type
            return c_type(name, dtype, qualifiers, coord)
        if dtype == "nullptr":
            # nullptr_t is nominally distinct from every pointer in Sema. Its
            # ABI storage/argument representation is that of void*, not int.
            return c_ast.PtrDecl(qualifiers, CppParser._scalar_type(name, "void", coord), coord)
        if isinstance(dtype, PointerType):
            return c_ast.PtrDecl(qualifiers, CppParser._denoted_type(name, dtype.pointee, coord), coord)
        if isinstance(dtype, VectorType):
            return vector_types.c_type(name, dtype, qualifiers, coord)
        return c_ast.TypeDecl(name, qualifiers, c_ast.IdentifierType(c_type_names(dtype), coord), coord)

    def _decl(self, name, dtype, coord, init=None):
        aligned = ()
        if name in self.object_alignments:
            from pcc.frontends.cpp.block_alignment import specifier
            aligned = specifier(self.object_alignments[name], coord)
        return c_ast.Decl(name, [], [], [], self._scalar_type(name, dtype, coord), init, None, coord, align=aligned)

    def _local_projection_name(self, name):
        # A qualified C++ reference can select a namespace entity even when a
        # local of the same spelling is visible. C AST has no qualified IDs:
        # do not let C lexical lookup rebind that already-resolved reference.
        # Preserve other local spellings, and allocate a private name only on
        # a collision with an emitted namespace object/function name.
        if (name not in self.function_projection_names
                and all(symbol.c_name != name for symbol in self.namespace_objects)):
            return name
        return self._fresh_projection_name("__pcc_cpp_local_")

    def _object_projection_name(self, name):
        """The projected name of the block object that a declaration introduces."""
        if self.storage_name is not None and self.storage_name[0] == name:
            projected, self.storage_name = self.storage_name[1], None
            return projected
        return self._local_projection_name(name)

    def _fresh_projection_name(self, prefix):
        while True:
            projected = prefix + str(self.local_projection_index)
            self.local_projection_index += 1
            if projected not in self.projection_names:
                self.projection_names.add(projected)
                return projected

    def _decay_array(self, expression):
        if function_type(expression.dtype):
            from pcc.frontends.cpp.function_pointers import decay
            return decay(self, expression)
        if not array_type(expression.dtype):
            return expression
        if self.template_function is not None:
            if getattr(self, 'class_template_method', None) is None:
                raise CppDiagnostic("cpp.unsupported.array-templates", "array decay in function templates is not implemented", expression.node.coord)
            return Expression(Pattern('array-decay', expression.node.coord, children=[expression]),
                              PointerType(expression.dtype.element))
        dtype = PointerType(expression.dtype.element)
        coord = expression.node.coord
        target = c_ast.Typename(None, [], self._scalar_type(None, dtype, coord), coord)
        # [conv.array] forms the first-element address, not an array read.
        # For *pointer-to-array, preserve the pointer evaluation directly, as
        # with the existing &* cancellation. C's generic pointer-to-array
        # function projection does not retain enough type to safely emit an
        # intervening dereference. This applies to every array element type,
        # not only the implementation's va_list record.
        address = expression.node
        if isinstance(address, c_ast.UnaryOp) and address.op == "*":
            address = address.expr
        named = expression.symbol if isinstance(address, c_ast.ID) else None
        result = Expression(c_ast.Cast(target, address, coord), dtype,
                            static_address=named if getattr(named, "namespace_object", False) else None,
                            constant_fact=unmodeled(dtype, "array address constant proof is not implemented", coord))
        result.array_object = expression if expression.lvalue or expression.xvalue_object is not None else None
        return result

    def _nullptr_rvalue(self, expression):
        # N4659 [conv.lval]/3.1: reading a nullptr_t glvalue produces nullptr,
        # without accessing the stored object. In particular an uninitialized
        # nullptr_t object does not supply indeterminate pointer bits. Preserve
        # evaluation of its base/index/address, but never fetch its storage.
        # This is a value conversion, not a void* alias or blanket AST rewrite.
        if (unqualified(expression.dtype) != "nullptr" or self.template_function is not None
                or self.unevaluated_depth):
            # Unevaluated operands retain type/access/conversion checking but
            # never emit the operand AST, including a legal no-object member ID.
            return expression
        coord = expression.node.coord
        if expression.lvalue:
            if not expression.discarded_known:
                raise CppDiagnostic("cpp.unsupported.nullptr-glvalue-evaluation",
                                    "nullptr_t glvalue lacks an owned no-fetch evaluation plan", coord)
            evaluation = expression.discarded_node
        else:
            evaluation = (expression.discarded_node if expression.discarded_known
                          else expression.node)
        target = c_ast.Typename(None, [], self._scalar_type(None, "nullptr", coord), coord)
        null = c_ast.Cast(target, c_ast.Constant("int", "0", coord), coord)
        node = null if evaluation is None else c_ast.ExprList([evaluation, null], coord)
        return Expression(node, "nullptr", null_pointer=True,
                          discarded_known=evaluation is None,
                          constant_fact=expression.constant_fact)

    def _discarded_value_node(self, expression):
        reject_pending('generic discard (not standalone statement)', None, expression)
        if expression.lvalue and expression.discarded_known:
            return (expression.discarded_node if expression.discarded_node is not None
                    else c_ast.Constant('int', '0', expression.node.coord))
        return self._nullptr_rvalue(expression).node

    def _convert(self, expression, dtype, coord, force=False, contextual=False):
        if is_class_type(expression.dtype) and not isinstance(dtype, ReferenceType):
            from pcc.frontends.cpp.conversion_functions import converted
            scalar = converted(self, expression, unqualified(dtype), coord, direct=force or contextual)
            if scalar is not expression:
                return self._convert(scalar, dtype, coord, force=force, contextual=contextual)
        reject_pending('conversion', coord, expression)
        if isinstance(dtype, ReferenceType):
            from pcc.frontends.cpp.references import bind
            return bind(self, expression, dtype, coord)
        dtype = unqualified(dtype)
        self._check_extended_value_type(dtype, expression.node)
        if array_type(dtype):
            raise CppDiagnostic("cpp.invalid-array-conversion", "an array is not a scalar conversion destination", coord)
        if contains_function(dtype):
            from pcc.frontends.cpp.function_pointers import select
            expression = select(self, expression, dtype, coord)
        expression = self._nullptr_rvalue(self._decay_array(expression))
        if is_class_type(dtype) or is_class_type(expression.dtype):
            from pcc.frontends.cpp.class_values import converted_value, same_class_value
            value = same_class_value(self, expression, dtype) if is_class_type(dtype) else None
            if value is None:
                value = converted_value(self, expression, dtype, coord)
            if value is None:
                raise CppDiagnostic("cpp.unsupported.class-conversions",
                                    "class value conversion/copy/lifetime semantics are not implemented", coord)
            return value
        # Only an explicit conversion may discard an arithmetic result. Return
        # statements perform their own void check and preserve their expression.
        if dtype == "void" and force:
            self._require_value(expression, allow_void=True)
            if self.template_function is not None:
                return Pattern("cast", coord, (dtype, force, contextual), [expression])
            typename = c_ast.Typename(None, [], self._scalar_type(None, dtype, coord), coord)
            return c_ast.Cast(typename, self._discarded_value_node(expression), coord)
        if (isinstance(dtype, MemberPointerType) or member_pointer_type(expression.dtype)) and not (
                dependent(expression.dtype) or dependent(dtype)):
            from pcc.frontends.cpp.member_pointers import convert as convert_member_pointer
            return convert_member_pointer(self, expression, dtype, coord)
        self._require_value(expression)
        nullptr_bool = unqualified(expression.dtype) == "nullptr" and dtype == "bool" and (force or contextual)
        enum_explicit = (force and is_enum_type(expression.dtype)
                         and self.types.arithmetic_operand(dtype) and not is_enum_type(dtype))
        if (force and is_enum_type(dtype)
                and unqualified(expression.dtype) is not dtype):
            if self.template_function is not None:
                raise CppDiagnostic("cpp.unsupported.enum-casts",
                                    "casts to a distinct enum are not implemented in this template", coord)
            from pcc.frontends.cpp.enums import convert as convert_enum
            return convert_enum(self, dtype, expression, coord).node
        if self.template_function is not None:
            if not dependent(expression.dtype) and not dependent(dtype):
                if (self.types.conversion_rank(expression.dtype, dtype, expression.null_pointer) is None
                        and not nullptr_bool and not enum_explicit):
                    raise CppDiagnostic("cpp.invalid-conversion", "unsupported conversion", coord)
            if same_type(expression.dtype, dtype) and not force:
                return expression.node
            return Pattern("cast", coord, (dtype, force, contextual), [expression])
        if (self.types.conversion_rank(expression.dtype, dtype, expression.null_pointer) is None
                and not nullptr_bool and not enum_explicit):
            raise CppDiagnostic("cpp.invalid-conversion", "unsupported conversion", coord)
        from pcc.frontends.cpp.inheritance import derived_to_base_pointer, related_pointer, require_accessible_base
        if derived_to_base_pointer(expression.dtype, dtype):
            # [conv.ptr]/3: the base must be accessible here.
            require_accessible_base(self.scope, unqualified(unqualified(expression.dtype).pointee),
                                    unqualified(dtype.pointee), coord)
            return related_pointer(self, expression, unqualified(dtype), coord)
        if expression.dtype == dtype and not force:
            return expression.node
        typename = c_ast.Typename(None, [], self._scalar_type(None, dtype, coord), coord)
        return c_ast.Cast(typename, expression.node, coord)

    def _type_parameter_ahead(self):
        """[temp.param]/2: `typename` before a qualified name gives the type of a non-type parameter."""
        tokens, index = self.cursor.tokens, self.cursor.position
        if tokens[index].value != "typename" or tokens[index + 1].kind != "ID":
            return tokens[index].value in ("class", "typename")
        return tokens[index + 2].value in (",", ">", "=")

    def _template_parameter_name(self, coord):
        """[temp.param]/1: the name is optional. An unnamed parameter declares nothing."""
        if self._peek().value in (",", ">", "="):
            return CppToken("ID", "", coord)
        name = self._identifier()
        if getattr(self.scope.lookup_lexical(name.value), "stands_for_parameter", False):
            # The parameter of an enclosing template, whose specialization is being bound ([temp.local]/6).
            raise CppDiagnostic("cpp.template-parameter-shadowing",
                                "declaration shadows template parameter '" + name.value + "'", name.coord)
        return name

    def _value_parameter_type(self, parameters, scope):
        """The type of a non-type template parameter, which can depend on those before it."""
        self.signature_parameters = parameters, scope
        self.dependent_member_types = self.function_template_type_patterns = True
        from pcc.frontends.cpp import placeholder_parameters
        try:
            dtype = (placeholder_parameters.take(self) if placeholder_parameters.ahead(self)
                     else self._type(check_lowering=False))
            while self._peek().value == "*" and not self._function_declarator_ahead():
                token = self.cursor.take()
                dtype = self._pointer(dtype, token, parse_cv_qualifiers(self.cursor, pointer=True))
            return dtype
        finally:
            self.signature_parameters = None
            self.dependent_member_types = self.function_template_type_patterns = False

    def _check_header_access(self, scope):
        """The access to the names in the template-head of the declaration that `scope` belongs to."""
        for accessed, coord, naming in self.scope.header_access:
            scope.check_named_member_access(accessed, coord, naming)

    def _function_declarator_ahead(self):
        from pcc.frontends.cpp.function_arguments import declarator_ahead
        return declarator_ahead(self)

    def _value_parameter_default(self, parameter, parameters, coord):
        from pcc.frontends.cpp.function_arguments import parse_default, pointer_parameter
        from pcc.frontends.cpp.template_defaults import retain_value
        pointer = pointer_parameter(parameter)
        if not (pointer and self._peek().value == "nullptr" and not dependent(parameter.dtype)) and retain_value(self, parameter, parameters):
            return
        if pointer:
            parameter.default_value = parse_default(self, parameter, coord)
            return
        from pcc.frontends.cpp.lowered_unit import constant_argument
        expression = constant_argument(self, lambda: self._expression(template_argument=True), coord)
        self._require_value(expression)
        parameter.default_value = convert_integral_argument(expression, parameter.dtype, self.types, coord)

    def _template(self, member_definition=None):
        self.template_header_start = self.cursor.position
        keyword = self._expect("template")
        if self.language_linkage == "C":
            raise CppDiagnostic("cpp.template-c-linkage",
                                "templates cannot have C language linkage", keyword.coord)
        from pcc.frontends.cpp.parameter_packs import ahead as pack_ahead, parse as parse_pack
        from pcc.frontends.cpp.template_defaults import has_default, retain_type
        from pcc.frontends.cpp import variable_template_partials
        variable = None if member_definition is not None else variable_template_partials.ahead(self)
        if variable is not None:
            return variable_template_partials.parse(self, variable)
        if member_definition is None and self.outside_member is None:
            from pcc.frontends.cpp.outside_members import parse_pack as parse_outside_pack
            if parse_outside_pack(self):
                return
        if pack_ahead(self):
            return parse_pack(self, member_definition)
        from pcc.frontends.cpp import partial_packs
        if partial_packs.ahead(self):
            return partial_packs.parse(self, member_definition)
        self._expect("<")
        parent = self.scope
        self.scope = Scope(parent)
        self.parsing_template = True
        parameters, header_access = [], []
        self.scope.header_access = header_access
        outer_aliases, self.alias_template_ids = self.alias_template_ids, []
        try:
            if self._accept(">"):
                if member_definition is not None:
                    self._unsupported(keyword, "explicit specializations in a class are not implemented")
                if not class_ahead(self.cursor.tokens, self.cursor.position):
                    from pcc.frontends.cpp.explicit_specializations import parse as parse_specialization
                    self.scope, self.parsing_template = parent, False
                    return parse_specialization(self)
                from pcc.frontends.cpp.class_templates import parse_declaration
                parse_declaration(self, (), parent, explicit=True)
                return
            while True:
                if self._peek().value == "template":
                    from pcc.frontends.cpp.template_template_parameters import parse_parameter
                    parameter = parse_parameter(self, len(parameters), allow_pack=True)
                    if self._peek().value == "...":
                        from pcc.frontends.cpp.variadic_templates import parse_declaration as parse_variadic
                        parse_variadic(self, tuple(parameters), parent, member_definition, parameter)
                        return
                elif self._type_parameter_ahead():
                    self.cursor.take()
                    if self._peek().value == "...":
                        from pcc.frontends.cpp.variadic_templates import parse_declaration as parse_variadic
                        parse_variadic(self, tuple(parameters), parent, member_definition)
                        return
                    name = self._template_parameter_name(self._peek().coord)
                    parameter = TypeParameter(len(parameters), name.value, name.coord)
                    if name.value:
                        self.scope.declare(Symbol(name.value, "template-type", name.coord, dtype=parameter))
                else:
                    token = self._peek()
                    # A member defined outside its class can name private members here ([class.access]/6).
                    self.scope = Scope(self.scope)
                    self.scope.deferred_member_access = header_access
                    aliases = len(self.alias_template_ids)
                    try:
                        dtype = self._value_parameter_type(parameters, parent)
                    finally:
                        self.scope = self.scope.parent
                    if self._peek().value == "...":
                        from pcc.frontends.cpp.variadic_templates import parse_declaration as parse_variadic
                        parse_variadic(self, tuple(parameters), parent, member_definition, unqualified(dtype))
                        return
                    from pcc.frontends.cpp.function_arguments import declarator_ahead, parse_declarator
                    if contains_function(dtype) or declarator_ahead(self) or self._peek().value == "(":
                        name, dtype = parse_declarator(self, dtype, token.coord)
                    else:
                        if self._peek().value in ("&", "&&"):
                            from pcc.frontends.cpp.references import lvalue_reference, rvalue_reference
                            reference = lvalue_reference if self.cursor.take().value == "&" else rvalue_reference
                            dtype = reference(dtype, token.coord)
                        name = self._template_parameter_name(token.coord)
                        if self._peek().value == "[":
                            raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                                                "array non-type template parameters are not implemented", token.coord)
                    dtype = unqualified(dtype)
                    parameter = ValueParameter(len(parameters), name.value, dtype, name.coord)
                    parameter.names_alias = len(self.alias_template_ids) > aliases
                    from pcc.frontends.cpp.function_arguments import lane_parameter
                    if (not isinstance(dtype, TypeParameter) and not self.types.integral(dtype)
                            and not lane_parameter(parameter)):
                        raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                                            "only integral non-type template parameters are implemented", token.coord)
                    if name.value:
                        symbol = Symbol(name.value, "template-value", name.coord, dtype=dtype)
                        symbol.template_parameter = parameter
                        self.scope.declare(symbol)
                parameters.append(parameter)
                if self._peek().value == "=":
                    default_at = self.cursor.take()
                    if isinstance(parameter, TemplateParameter):
                        from pcc.frontends.cpp.template_template_parameters import parse_default
                        parameter.default_type = parse_default(self, parameter)
                    elif not isinstance(parameter, TypeParameter):
                        self._value_parameter_default(parameter, parameters[:-1], default_at.coord)
                    elif not retain_type(self, parameter, parameters[:-1]):
                        from pcc.frontends.cpp.class_templates import validate_type_default
                        previous = getattr(self, "class_template_default_pattern", False)
                        self.class_template_default_pattern = self.dependent_member_types = True
                        try:
                            default = self._abstract_pointer_type(self._type(check_lowering=False))
                        finally:
                            self.class_template_default_pattern, self.dependent_member_types = previous, False
                        validate_type_default(default, parameter.index, default_at.coord)
                        parameter.default_type = default
                if self._accept(">"):
                    break
                self._expect(",")
            from pcc.frontends.cpp.retained_templates import declaration_ahead, definition_ahead
            from pcc.frontends.cpp.retained_class_templates import redeclare_constant
            from pcc.frontends.cpp.function_arguments import dependent_parameter, lane_parameter, pointer_parameter
            if any(isinstance(parameter, ValueParameter) and lane_parameter(parameter)
                   and not is_enum_type(parameter.dtype) and not (
                    class_ahead(self.cursor.tokens, self.cursor.position)
                    and (dependent_parameter(parameter) or pointer_parameter(parameter)))
                   for parameter in parameters) and (self._peek().value == "friend"
                                                     or class_ahead(self.cursor.tokens, self.cursor.position)):
                raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                                    "this pointer or dependent value parameter is not implemented for a friend declaration", keyword.coord)
            if member_definition is None and redeclare_constant(self, tuple(parameters), parent):
                return
            if member_definition is None and self.outside_member is None:
                from pcc.frontends.cpp.outside_members import parse as parse_outside_member
                if parse_outside_member(self, tuple(parameters), parent):
                    return
            from pcc.frontends.cpp import constructor_templates
            if member_definition is not None and constructor_templates.ahead(self, member_definition):
                constructor_templates.parse(self, member_definition, tuple(parameters))
                return
            if member_definition is None and constructor_templates.outside_ahead(self):
                constructor_templates.define(self, tuple(parameters))
                return
            from pcc.frontends.cpp import conversion_templates
            if member_definition is not None and conversion_templates.ahead(self):
                conversion_templates.parse(self, member_definition, tuple(parameters))
                return
            if self._peek().value == "using" or class_ahead(self.cursor.tokens, self.cursor.position):
                self._check_header_access(self.scope)
            if self._peek().value == "using":
                from pcc.frontends.cpp.alias_templates import parse_declaration as parse_alias_template
                parse_alias_template(self, parameters, parent, member_definition)
            elif class_ahead(self.cursor.tokens, self.cursor.position):
                from pcc.frontends.cpp.class_templates import parse_declaration
                parse_declaration(self, tuple(parameters), parent, member_definition=member_definition)
            else:
                from pcc.frontends.cpp import retained_variable_templates
                if retained_variable_templates.definition_ahead(self, member_definition, parent, parameters):
                    self._check_header_access(self.scope)
                    retained_variable_templates.parse_definition(self, tuple(parameters), parent)
                    return
                from pcc.frontends.cpp.retained_templates import require_parameter_lane
                if self.pack_variant is None:
                    require_parameter_lane(self, parameters, member_definition, keyword.coord)
                if self.pack_variant is None and any(map(has_default, parameters)) and (
                        member_definition is None and not definition_ahead(self, parameters)
                        and not declaration_ahead(self, parameters)):
                    raise CppDiagnostic("cpp.unsupported.template-default-arguments",
                                        "template defaults here require a free function template definition", keyword.coord)
                define = lambda: self._function(template_parameters=tuple(parameters), declaration_scope=parent,
                                                member_definition=member_definition)
                if member_definition is None and retained_variable_templates.constant_ahead(self, parent):
                    retained_variable_templates.check_definition(self, tuple(parameters), parent, define)
                else:
                    define()
        finally:
            self.scope = parent
            self.parsing_template = False
            self.alias_template_ids = outer_aliases

    def _parameter_declarator(self, dtype):
        ends = (",", ")", "...", "=", ">")
        # Probe only the pointer prefix. A callback's parameter names belong
        # to its own prototype scope and must be bound exactly once.
        with self.cursor.tentative():
            self._abstract_pointer_type(dtype)
            unnamed = self._peek().value in ends
            abstract_group = member = False
            from pcc.frontends.cpp.member_pointers import OwnerReader, ahead as member_pointer_ahead
            if member_pointer_ahead(self):  # `int C::*` without a name
                while member_pointer_ahead(self):
                    OwnerReader(self).take()
                abstract_group = member = self._peek().value in ends
            elif self._accept("(") and self._peek().value in ("*", "&", "&&"):
                if self._peek().value == "*":
                    self._abstract_pointer_type(dtype)
                else:
                    self.cursor.take()
                abstract_group = self._peek().value == ")"
            elif member_pointer_ahead(self):
                OwnerReader(self).take()
                abstract_group = self._peek().value == ")"
        if unnamed:
            return None, self._abstract_pointer_type(dtype)
        reader = self._type_declarator()
        declaration = reader.parse_abstract() if abstract_group else reader.parse()
        if any(chunk.kind == "function" for chunk in declaration.chunks):
            name = declaration.name
            if name is not None and (name.global_scope or len(name.parts) != 1):
                raise CppDiagnostic("cpp.invalid-parameter", "qualified callback parameter", name.coord)
            return (name.identifier if name is not None else None,
                    self._alias_declarator_type(declaration, dtype))
        # [dcl.fct]/5: an array parameter is a pointer, so its elements have no lifetime here.
        from pcc.frontends.cpp.arrays import PARAMETER
        return self._apply_declarator(declaration, dtype, allow_class_element=PARAMETER)

    def _parameter_clause(self, params=None, parameter_symbols=None, variadic=None, check_lowering=True, defaults=None):
        # Share the existing fixed-parameter grammar with sizeof type-id
        # parsing. A supplied list keeps the ordinary function's declaration
        # identities and parameter-scope point-of-declaration behavior.
        nested = params is None  # The clause of a function type, whose expansions belong to the type.
        if params is None:
            params = []
        if parameter_symbols is None:
            parameter_symbols = []
        if self._peek().value != ")":
            while True:
                if self._peek().value == "...":
                    token = self.cursor.take()
                    if variadic is None:
                        raise CppDiagnostic("cpp.unsupported.variadic-functions",
                                            "this variadic declaration context is not implemented", token.coord)
                    variadic.append(True)
                    if self._peek().value != ")":
                        raise CppDiagnostic("cpp.invalid-parameter", "ellipsis must end the parameter list", token.coord)
                    break
                dtype_token = self._peek()
                dtype = self._type(check_lowering=check_lowering)
                # Exactly one unnamed void parameter denotes an empty
                # parameter list, including a typedef naming void. A named
                # or additional void parameter is never silently removed.
                if dtype == "void" and self._peek().value == ")" and not params:
                    break
                param, dtype = self._parameter_declarator(dtype)
                self._inert_attributes()
                if function_type(dtype):
                    dtype = PointerType(dtype)
                if array_type(dtype):
                    leaf = dtype.element
                    while array_type(leaf):
                        leaf = leaf.element
                    if pointer_type(leaf) and (self.parsing_template and not self.retained_signature or self.template_function is not None
                                               or contains_function(leaf)):
                        raise CppDiagnostic("cpp.unsupported.multilevel-pointers", "array-of-pointer parameter qualification is not implemented", dtype_token.coord)
                    dtype = PointerType(dtype.element)
                if unqualified(dtype) == "void":
                    raise CppDiagnostic("cpp.invalid-parameter",
                                        "void must be the sole unnamed parameter",
                                        dtype_token.coord)
                if param is not None:
                    # A preceding parameter can hide an outer type in a
                    # later parameter declaration, including prototypes.
                    parameter_symbols.append(self.scope.declare(
                        Symbol(param.value, "value", param.coord, dtype=dtype)))
                else:
                    parameter_symbols.append(None)
                if nested and dtype_token.pack is not None:
                    from pcc.frontends.cpp.parameter_packs import PackExpansion
                    dtype = PackExpansion(dtype)
                params.append((param, dtype))
                record = None
                if self._peek().value == "=":
                    if defaults is None:
                        raise CppDiagnostic("cpp.unsupported.default-argument-context",
                                            "default arguments in this declarator context are not implemented", self._peek().coord)
                    from pcc.frontends.cpp.default_arguments import collect
                    record = collect(self, dtype)
                if defaults is not None:
                    defaults.append(record)
                if self._peek().value == ")":
                    break
                if self._peek().value != "...":
                    self._expect(",")
        return tuple(params)

    def _declaration_noexcept(self, template=False, member=None):
        from pcc.frontends.cpp.exception_specifications import parse_noexcept
        return parse_noexcept(self, template, member)

    def _trailing_result_ahead(self):
        """Whether `auto name(...) ... ->` follows. Parentheses can stand around the name."""
        from pcc.frontends.cpp.operators import name_end
        from pcc.frontends.cpp.retained_templates import attribute_end
        tokens, index = self.cursor.tokens, self.cursor.position
        if tokens[index].value != "auto":
            return False
        index = opened = index + 1
        while tokens[index].value == "(":
            index += 1
        opened = index - opened
        while tokens[index].value != "operator" and (tokens[index].kind == "ID" or tokens[index].value in (":", "::")):
            index += 1
        if tokens[index].value == "operator":
            index = name_end(tokens, index)
        for _ in range(opened):
            if tokens[index].value != ")":
                return False
            index += 1
        if tokens[index].value != "(":
            return False
        index = attribute_end(tokens, index - 1)
        while tokens[index].value in ("const", "volatile", "&", "&&", "noexcept", "__attribute__"):
            index = attribute_end(tokens, index) if tokens[index + 1].value == "(" else index + 1
        return tokens[index].value == "->"

    def _placeholder_variable_ahead(self):
        """Whether `auto name = ...` follows, not a function with a deduced return type."""
        tokens, index = self.cursor.tokens, self.cursor.position
        if not placeholder_ahead(self):
            return False
        while tokens[index].value in ("const", "volatile", "auto", "*", "&", "&&"):
            index += 1
        return tokens[index].kind == "ID" and tokens[index + 1].value != "("

    def _namespace_objects(self, name, dtype, storage, implicit_extern, inline, constant, thread_specifier):
        """The C declarations of the variable `name`. Its initializer and the end of the declaration, or a comma, are ahead."""
        from pcc.frontends.cpp.inline_variables import define_variable, owns
        reference = isinstance(dtype, ReferenceType)
        kept = not reference and owns(self, dtype, storage, inline, constant)
        if thread_specifier is not None and (reference or kept or constant):
            raise CppDiagnostic("cpp.unsupported.thread-local-objects",
                                "a thread_local reference, inline variable or constexpr object is not implemented",
                                thread_specifier.coord)
        if kept:
            define_variable(self, name, dtype, storage, implicit_extern, inline=inline, constexpr=constant)
            return []
        if reference:
            from pcc.frontends.cpp.static_references import parse as parse_reference
            declarations = parse_reference(self, name, dtype, storage, implicit_extern, inline=inline, constexpr=constant)
            if self._peek().value != ",":
                self._expect(";")
            return declarations
        if constant:
            # [dcl.constexpr]/1,9: implicitly const, with a constant value.
            if self._peek().value not in ("=", "{", "("):
                raise CppDiagnostic("cpp.invalid-constexpr-object",
                                    "a constexpr object requires an initializer", name.coord)
            dtype = qualify_const(dtype)
            if (not self.types.integral(unqualified(dtype)) and not is_enum_type(dtype)
                    and floating_constants.width(dtype, self.types) is None):
                raise CppDiagnostic("cpp.unsupported.constexpr-objects",
                                    "constexpr objects are implemented for arithmetic and enumeration types only",
                                    name.coord)
        declaration = parse_namespace_object(self, name, dtype, storage, implicit_extern, constexpr=constant,
                                             thread=thread_specifier is not None)
        return [] if declaration is None else [declaration]

    def _function(self, template_parameters=(), declaration_scope=None, implicit_extern=False,
                  member_definition=None):
        start, noreturn = self.cursor.position, False
        if self._peek().value == "[":
            attribute = self.cursor.take()
            self._expect("[")
            if self._peek().value != "noreturn":
                raise CppDiagnostic("cpp.unsupported.attributes", "only a declaration's noreturn attribute is implemented", attribute.coord)
            self.cursor.take()
            self._expect("]")
            self._expect("]")
            noreturn = True
        storage = None
        # A friend declaration of a class (friend_functions.py).
        befriending = self.scope.kind == "friend" or declaration_scope is not None and declaration_scope.kind == "friend"
        external_scope = (member_definition is None and self.scope.kind in ("namespace", "friend")
                          and not self.scope.internal_linkage and not template_parameters)
        # Collect declaration specifiers before deciding linkage. The order
        # of static, inline and the type specifiers does not change its kind.
        namespace_declaration = (member_definition is None and self.scope.kind in ("namespace", "friend"))
        inline_specifiers = [] if (member_definition is not None or namespace_declaration
                                   or template_parameters or self.outside_member is not None) else None
        virtual_specifier = member_constexpr = thread_specifier = None
        attributes, self.leading_attributes = self.leading_attributes, []
        from pcc.frontends.cpp.retained_templates import declaration_ahead, definition_ahead
        from pcc.frontends.cpp.retained_member_templates import ahead as retained_member_ahead, outside_ahead
        variant, self.pack_variant = self.pack_variant, None
        retained = variant is not None or bool(template_parameters) and (
            noreturn or retained_member_ahead(self, member_definition, template_parameters)
            if member_definition is not None else noreturn or self.outside_member is not None
            or declaration_scope is not None and declaration_scope.kind in ("namespace", "friend")
            and (declaration_scope.kind == "friend" or definition_ahead(self, template_parameters)
                 or declaration_ahead(self, template_parameters) or outside_ahead(self, template_parameters)))
        while (self._peek().value in ("extern", "static", "__attribute__")
               or self._peek().value == "constexpr" and (
                   retained or member_definition is not None or not template_parameters and (
                       namespace_declaration or self.outside_member is not None))
               or inline_specifiers is not None and self._peek().value == "inline"
               or member_definition is not None and self._peek().value == "virtual"
               or not template_parameters and self._peek().value == "thread_local"):
            if self._peek().value == "__attribute__":
                attributes += self._inert_attribute(
                    () if template_parameters else ("internal_linkage",) if member_definition is not None
                    else ("weak",) if self.scope.kind == "namespace" else ())
                continue
            if self._peek().value == "virtual":
                from pcc.frontends.cpp.virtual_functions import take_virtual
                virtual_specifier = take_virtual(self, virtual_specifier)
                continue
            if self._peek().value == "inline":
                from pcc.frontends.cpp.inline_methods import take_explicit_inline
                take_explicit_inline(self, inline_specifiers)
                continue
            if self._peek().value == "constexpr":
                if member_constexpr is not None:
                    raise CppDiagnostic("cpp.duplicate-constexpr-specifier",
                                        "constexpr may occur only once in a declaration", self._peek().coord)
                member_constexpr = self.cursor.take()
                continue
            if self._peek().value == "thread_local":
                if thread_specifier is not None:
                    raise CppDiagnostic("cpp.duplicate-specifier", "duplicate thread_local", self._peek().coord)
                thread_specifier = self.cursor.take()
                continue
            if storage is not None:
                raise CppDiagnostic("cpp.invalid-storage-specifier",
                                    "multiple storage class specifiers", self._peek().coord)
            storage = self.cursor.take()
            if self._peek().kind == "STRING_LITERAL":
                raise CppDiagnostic("cpp.unsupported.language-linkage",
                                    "language linkage specifications are not implemented", storage.coord)
        storage_specifiers = [] if storage is None else [storage]
        constexpr = None
        if template_parameters and member_definition is None and not retained:
            constexpr = self._accept("constexpr")
        # [class.access]/6: a member's access context includes its return
        # type, before the qualified declarator identifies the class. Resolve
        # names normally now, but check those exact declaration identities only
        # after the declarator has established its owning class. The temporary
        # lookup scope owns this obligation list; no parser-global relaxation.
        return_parent = self.scope
        return_lookup = Scope(return_parent)
        return_lookup.deferred_member_access = []
        self.scope, defined_types = return_lookup, self.defined_types
        try:
            # A template of this lane can return a class template-id.
            self.dependent_member_types = self.function_template_type_patterns = retained
            self.signature_parameters = (template_parameters, declaration_scope) if retained else None
            trailing_result = (retained or not template_parameters) and self._trailing_result_ahead()
            if trailing_result:
                self.cursor.take()
                result_type = None  # The declarator gives it.
            elif deduced_results.ahead(self):
                result_type = deduced_results.take(self)
            elif namespace_declaration and not template_parameters and self._placeholder_variable_ahead():
                result_type = deduced_type(self)
            else:
                result_type = self._type(check_lowering=False, storage_specifiers=storage_specifiers,
                                         inline_specifiers=inline_specifiers)
        finally:
            self.scope = return_parent
            self.dependent_member_types = self.function_template_type_patterns = False
            self.signature_parameters = None
        base_type, first_declarator = result_type, self.cursor.position
        storage = storage_specifiers[0] if storage_specifiers else None
        if implicit_extern and storage is not None:
            raise CppDiagnostic("cpp.linkage-storage",
                                "a directly contained linkage declaration cannot specify storage", storage.coord)
        params = []
        parameter_symbols = []
        parent = self.scope
        header_access = getattr(parent, "header_access", [])
        parameter_scope = Scope(parent)
        self.scope = parameter_scope
        member_owner = member_definition
        namespace_owner = None

        def declarator_name(name):
            nonlocal member_owner, namespace_owner
            if member_definition is not None:
                if name.global_scope or len(name.parts) != 1:
                    raise CppDiagnostic("cpp.invalid-member-declaration", "in-class member names must be unqualified", name.coord)
                return
            if len(name.parts) < 2 and not name.global_scope:
                return
            from pcc.frontends.cpp.declarators import QualifiedName
            if len(name.parts) == 1:
                nominated = parent.global_scope()
                target = None
            else:
                target, accessed = parent.declarator_qualifier(
                    QualifiedName(name.tokens[:-1], name.global_scope, name.coord))
                declarator_access.extend(accessed)
                nominated = (target.namespace_scope if target is not None
                             and target.kind in ("namespace", "namespace-alias") else None)
            if nominated is not None:
                from pcc.frontends.cpp.namespace_functions import (
                    declaration_scope as namespace_declaration_scope, object_scope,
                )
                if not template_parameters and not self.parsing_template:
                    namespace_owner = object_scope(nominated, parent, name.parts[-1], name.coord)
                    if namespace_owner is not None:
                        parameter_scope.parent = namespace_owner
                        return
                # Grouped qualified declarators of functions retain the
                # existing explicit boundary in _apply_declarator.
                if self._peek().value != "(":
                    return
                if template_parameters or self.parsing_template:
                    raise CppDiagnostic("cpp.unsupported.namespace-templates",
                                        "qualified function templates require separate template declaration matching", name.coord)
                namespace_owner = namespace_declaration_scope(nominated, parent, name.parts[-1], name.coord)
                parameter_scope.parent = namespace_owner
                return
            if target is None or target.kind != "type" or not is_class_type(target.dtype):
                return
            owner = unqualified(target.dtype)
            require_complete(owner, name.coord)
            from pcc.frontends.cpp.classes import require_enclosing_scope
            require_enclosing_scope(self, owner, declaration_scope if template_parameters else parent, name.coord)
            member_owner = owner.definition
            if template_parameters:
                from pcc.frontends.cpp.member_templates import member_parameter_scope
                member_parameter_scope(parameter_scope, parent, member_owner)
            else:
                parameter_scope.parent = member_owner.scope
            member = member_owner.scope.names.get(name.parts[-1])
            return None if template_parameters else not getattr(member, "static_data_member", False)

        variadic = []
        default_arguments = []
        parameter_access, declarator_access = [], []

        def parameter_clause():
            if member_owner is not None or befriending:
                return parameter_declarations()
            parameter_scope.deferred_member_access = parameter_access
            try:
                return parameter_declarations()
            finally:
                parameter_scope.deferred_member_access = None

        def parameter_declarations():
            if template_parameters and (member_owner is not None or constexpr is not None or retained):
                from pcc.frontends.cpp.member_template_calls import signature_operation
                self.dependent_member_types = self.retained_signature = retained
                self.signature_parameters = (template_parameters, declaration_scope) if retained else None
                try:
                    return signature_operation(self, self._parameter_clause, params, parameter_symbols,
                                               variadic, check_lowering=False, defaults=default_arguments)
                finally:
                    self.dependent_member_types = self.retained_signature = False
                    self.signature_parameters = None
            previous_reference_mode = getattr(self, "free_scalar_reference_parameters", False)
            self.free_scalar_reference_parameters = bool(template_parameters and member_owner is None)
            self.bodyless_declaration = bodyless_declaration
            try:
                return self._parameter_clause(params, parameter_symbols, variadic,
                                              check_lowering=False, defaults=default_arguments)
            finally:
                self.free_scalar_reference_parameters = previous_reference_mode
                self.bodyless_declaration = False

        def trailing_type():
            """[dcl.fct]/2, [dcl.decl]: the type-id after `->`, in the scope of the parameters."""
            nonlocal result_type
            self._expect("->")
            self.dependent_member_types = self.function_template_type_patterns = self.retained_signature = retained
            self.signature_parameters = ((template_parameters, declaration_scope, *parameter_symbols)
                                         if retained else None)
            try:
                result_type = self._type(check_lowering=False)
                if self._peek().value == "(":
                    result_type = self._alias_declarator_type(self._type_declarator().parse_abstract(), result_type)
                else:
                    result_type = self._abstract_pointer_type(result_type)
            finally:
                self.dependent_member_types = self.function_template_type_patterns = self.retained_signature = False
                self.signature_parameters = None

        from pcc.frontends.cpp.allocation import declaration_name, validate_declaration
        from pcc.frontends.cpp.operators import ALLOCATION_FUNCTIONS
        from pcc.frontends.cpp.member_pointers import OwnerReader
        from pcc.frontends.cpp.deleted_functions import declaration_ahead as bodyless_ahead
        bodyless_declaration = not template_parameters and bodyless_ahead(self)
        from pcc.frontends.cpp.objects import parenthesized_ahead
        grouped = groups_function(self.cursor.tokens, self.cursor.position)
        function_pointer_object = constexpr is None and not retained and not template_parameters and (
            not trailing_result and not grouped and (self._function_pointer_declarator_ahead() or (
                member_definition is None and parenthesized_ahead(self))))
        named_at = None

        def on_name(name):
            nonlocal named_at
            named_at = self.cursor.position
            return declarator_name(name)

        def pointer_name(name):
            on_name(name)  # Its answer, that a `(` starts an initializer, holds after the parameters only.

        def clause():
            # The one after the name belongs to the function, and the others to the type of its result.
            opening = self.cursor.position - 1
            if all(token.value == ")" for token in self.cursor.tokens[named_at:opening]):
                return parameter_clause()
            from pcc.frontends.cpp.member_template_calls import signature_operation
            read = self._sizeof_parameter_syntax
            return signature_operation(self, read) if template_parameters else read()

        def result_bound():
            """The bound of an array that the result refers or points to."""
            self.retained_signature = retained
            self.signature_parameters = (template_parameters, declaration_scope) if retained else None
            try:
                return self._array_bound()
            finally:
                self.retained_signature, self.signature_parameters = False, None

        def noexcept_clause():
            clause_end = self.cursor.position
            while self.cursor.tokens[clause_end - 1].value in ("const", "volatile", "&", "&&"):
                clause_end -= 1
            if clause_end != balanced_end(self.cursor.tokens, named_at):
                return self._declaration_noexcept()  # Of the function that the result points to.
            return self._declaration_noexcept(retained, None if self.parsing_template
                                              else parent.definition if befriending else member_definition)
        try:
            declarator = None if function_pointer_object else DeclaratorParser(self.cursor, lambda: declaration_name(self), clause, result_bound,
                                          on_name=on_name, parse_noexcept=noexcept_clause, member_owner=OwnerReader(self),
                                          parse_trailing_type=trailing_type if trailing_result else None).parse()
            is_function = declarator is not None and any(chunk.kind == "function" for chunk in declarator.chunks)
            if is_function and grouped and any(chunk.kind == "function" for chunk in declarator.chunks[1:]):
                from pcc.frontends.cpp.member_template_calls import signature_operation
                outer = Declarator(None, declarator.chunks[1:], declarator.coord), result_type
                result_type = (signature_operation(self, self._alias_declarator_type, *outer) if template_parameters
                               else self._alias_declarator_type(*outer))
                declarator = Declarator(declarator.name, declarator.chunks[:1], declarator.coord)
            self._inert_attributes()
            # A class-qualified object declarator names a static data member.
            if declarator is None:
                name, result_type = self._declarator(result_type, on_name=pointer_name)
            elif is_function and template_parameters and member_owner is not None and not retained:
                from pcc.frontends.cpp.member_template_calls import signature_operation
                name, result_type = signature_operation(self, self._apply_declarator, declarator,
                                                        result_type, function=True, member=True)
            elif constexpr is not None or retained:
                from pcc.frontends.cpp.member_template_calls import signature_operation
                self.retained_signature = retained
                try:
                    name, result_type = signature_operation(
                        self, self._apply_declarator, declarator, result_type, function=is_function,
                        member=member_owner is not None,
                        allow_class_element=not is_function and member_owner is not None and not template_parameters,
                        namespace_member=namespace_owner is not None,
                    )
                finally:
                    self.retained_signature = False
            else:
                # The definition of the static object checks what the elements need.
                namespace_record_array = (not is_function and not template_parameters
                                          and (member_owner is not None or parent.kind == "namespace"))
                name, result_type = self._apply_declarator(declarator, result_type, function=is_function,
                                                           member=member_owner is not None,
                                                           allow_class_element=namespace_record_array,
                                                           namespace_member=namespace_owner is not None)
        finally:
            self.scope = parent
        if not template_parameters and not befriending and (
                self._peek().value == "," if is_function else member_owner is not None or namespace_owner is not None):
            from pcc.frontends.cpp.local_statics import separate_declarators
            separate_declarators(self, start, first_declarator)
        virt_specifiers, pure = (), False
        if member_definition is not None and is_function:
            from pcc.frontends.cpp.virtual_functions import parse_member_specifiers
            virt_specifiers, pure = parse_member_specifiers(self)
        elif virtual_specifier is not None:
            raise CppDiagnostic("cpp.invalid-virtual", "virtual requires a member function declaration",
                                virtual_specifier.coord)
        function_scope = namespace_owner if namespace_owner is not None else parent
        access_scope = member_owner.scope if member_owner is not None else parent
        # A function that is no member has the access of a friend, which its
        # declaration shows below.
        pending_access = [] if member_owner is not None or not is_function else (
            header_access + return_lookup.deferred_member_access + declarator_access + parameter_access)
        for accessed, access_coord, naming in [] if pending_access else (
                header_access + return_lookup.deferred_member_access + declarator_access):
            access_scope.check_named_member_access(accessed, access_coord, naming)
        if (name.kind == "OPERATOR_FUNCTION_ID" and any(default_arguments)
                and name.value not in ("operator()", *ALLOCATION_FUNCTIONS)):
            code = {"operator[]": "cpp.invalid-subscript-operator",
                    "operator=": "cpp.invalid-assignment-operator"}.get(name.value, "cpp.invalid-operator-function")
            raise CppDiagnostic(code, name.value + " parameters cannot have defaults", name.coord)
        if any(default_arguments) and (not is_function or template_parameters and not retained or variadic):
            raise CppDiagnostic("cpp.unsupported.default-argument-context",
                                "defaults require an ordinary non-variadic function", name.coord)
        if isinstance(result_type, ReferenceType) and is_function:
            from pcc.frontends.cpp.references import check_result, ordinary_class_result_context
            check_result(result_type, name.coord,
                         allow_class=retained or not template_parameters and ordinary_class_result_context(self))
        if thread_specifier is not None and is_function:
            raise CppDiagnostic("cpp.invalid-storage-specifier", "thread_local does not apply to a function",
                                thread_specifier.coord)
        if not is_function:
            if (constexpr is not None and template_parameters and inline_specifiers
                    and member_owner is None and namespace_owner is None and storage is None
                    and self.language_linkage is None and not implicit_extern and not noreturn):
                from pcc.frontends.cpp.variable_templates import parse_definition
                return parse_definition(self, declaration_scope, template_parameters, name, result_type)
            if constexpr is not None:
                raise CppDiagnostic("cpp.unsupported.constexpr-templates",
                                    "constexpr variable template semantics are not implemented", constexpr.coord)
            namespace_variable = (member_owner is None and namespace_owner is None and not template_parameters
                                  and self.scope.kind == "namespace")
            if inline_specifiers and not namespace_variable and (
                    member_owner is None or member_definition is not None and (
                        storage is None or storage.value != "static")):
                code = "cpp.unsupported.inline-declarations" if member_owner is None else "cpp.invalid-inline-specifier"
                raise CppDiagnostic(code, "this inline member specifier requires a function definition", name.coord)
            if name.kind == "OPERATOR_FUNCTION_ID":
                raise CppDiagnostic("cpp.invalid-allocation-function", "operator name must declare a function", name.coord)
            self._check_value_type(result_type, name)
            if noreturn:
                raise CppDiagnostic("cpp.invalid-noreturn", "noreturn applies to a function declaration", name.coord)
            if attributes and (attributes[0] == "internal_linkage" or member_owner is not None or template_parameters):
                raise CppDiagnostic("cpp.unsupported.attributes",
                                    "the GNU attribute '" + attributes[0] + "' is implemented for "
                                    + ("member functions" if attributes[0] == "internal_linkage"
                                       else "functions and for objects of a namespace") + " only", name.coord)
            if member_owner is not None:
                from pcc.frontends.cpp.static_data_members import parse_static_data_member
                if member_constexpr is not None and storage is None and member_definition is not None:
                    raise CppDiagnostic("cpp.invalid-member-storage",
                                        "a constexpr data member must be static", name.coord)
                return parse_static_data_member(self, name, result_type, storage, member_definition, member_owner,
                                                constexpr=member_constexpr, inline=bool(inline_specifiers),
                                                thread=thread_specifier)
            if template_parameters:
                raise CppDiagnostic("cpp.unsupported.variable-templates",
                                    "variable templates require instantiation and ODR semantics", name.coord)
            objects, enclosing = [], self.scope
            while True:
                if namespace_owner is not None:
                    self.scope = namespace_owner
                declare = lambda: self._namespace_objects(name, result_type, storage, implicit_extern,
                                                          bool(inline_specifiers), member_constexpr is not None,
                                                          thread_specifier)
                try:
                    if attributes:
                        from pcc.frontends.cpp.weak_objects import define as define_weak_object
                        objects.extend(define_weak_object(self, name, result_type, declare))
                    else:
                        objects.extend(declare())
                finally:
                    self.scope, namespace_owner = enclosing, None
                if not self._accept(","):
                    break
                name, result_type = self._declarator(base_type, allow_class_element=True)
                if not isinstance(result_type, ReferenceType):
                    self._check_value_type(result_type, name)
            return objects
        if array_type(result_type) or function_type(result_type):
            raise CppDiagnostic("cpp.invalid-function-return", "a function cannot return an array or function", name.coord)
        if self.defined_types != defined_types:
            raise CppDiagnostic("cpp.type-definition", "the result type of a function cannot define a type",
                                name.coord)
        explicit_static = (member_owner is None and storage is not None and storage.value == "static")
        if member_owner is None and storage is not None and template_parameters and not (retained and explicit_static):
            raise CppDiagnostic("cpp.unsupported.function-storage",
                                "function template storage requires instantiation linkage semantics", storage.coord)
        if (member_owner is None and name.value == "main" and not function_scope.namespace_path()
                and (explicit_static or inline_specifiers)):
            raise CppDiagnostic("cpp.invalid-main-linkage",
                                "main cannot be declared static or inline", name.coord)
        if self.scope.lookup_lexical(name.value) is not None and self.scope.lookup_lexical(name.value).kind in ("template-type", "template-value"):
            raise CppDiagnostic("cpp.template-parameter-shadowing",
                                "function name shadows a template parameter", name.coord)
        if self._peek().value == "try":
            from pcc.frontends.cpp.exceptions import open_function_try_block
            open_function_try_block(self)
        if not template_parameters and self._peek().value != "{":
            self._complete_value_types((result_type, *(dtype for param, dtype in params)), member_definition)
        from pcc.frontends.cpp.class_result_declarations import admitted_signature
        class_result_projection = (is_class_type(result_type) and admitted_signature(
            self, result_type, member_definition, template_parameters, name.coord))
        # A function that no other unit can name can have types that none can name.
        unit_local = (explicit_static or function_scope.internal_linkage
                      or befriending and parent.kind == "friend" and parent.definition.dtype.internal_linkage
                      or member_owner is not None and member_owner.dtype.internal_linkage)
        internal_signature = own_value_parameter = awaiting = False
        from pcc.frontends.cpp.pending_signatures import (
            AwaitedClass, await_class, awaited_argument, later_member, require_template_operand)
        # A template has no C declaration. A call and the body of a specialization need the class.
        later_specialized = bool(template_parameters) and (
            self._peek().value == ";" or self.outside_member is not None or member_definition is not None)
        for signature_index, signature_type in enumerate((result_type,) + tuple(dtype for param, dtype in params)):
            plain = unqualified(signature_type)
            if is_class_type(plain) and not (signature_index == 0 and class_result_projection):
                from pcc.frontends.cpp.class_values import available
                if self._peek().value == "{" and not later_specialized:
                    await_class(self, plain, name.coord)
                    if befriending and not plain.complete and being_completed(plain):
                        raise AwaitedClass(plain, name.coord)
                if (not plain.complete and self._peek().value == "{" and not later_specialized
                        and (getattr(plain, "complete_layout", None) or retained and not dependent(plain))
                        and (member_definition is None or plain is not member_definition.dtype)):
                    if not ((being_completed(plain) or awaited_argument(plain) is not None)
                            and later_member(self, plain, member_definition)):
                        require_complete(plain, name.coord)  # [dcl.fct.def.general]/2
                if member_definition is not None and plain is member_definition.dtype and not plain.complete:
                    # The class is complete where a member function is defined
                    # or called; materialize_completed_class checks it then.
                    own_value_parameter = True
                elif (not plain.complete and not template_parameters and not self.parsing_template
                      and (self._peek().value == ";" or later_member(self, plain, member_definition))):
                    awaiting = True  # [dcl.fct]/9, [class.mem]/6
                elif not plain.complete and later_specialized:
                    if self._peek().value == "{":
                        require_template_operand(plain, name.coord)
                elif not available(self, plain) and not self._class_value_parameter(
                        plain, name, signature_index, member_owner, variadic, retained, template_parameters):
                    raise CppDiagnostic("cpp.unsupported.class-value-abi",
                                        "class by-value function ABI/lifetime is not implemented", name.coord)
            pointee = plain
            while pointer_type(pointee) or array_type(pointee) or isinstance(pointee, ReferenceType):
                pointee = unqualified(pointee.referent if isinstance(pointee, ReferenceType)
                                      else pointee.pointee if pointer_type(pointee) else pointee.element)
            internal_signature = internal_signature or befriending and getattr(pointee, "internal_linkage", False)
            if ((isinstance(pointee, ClassType) or is_enum_type(pointee)) and pointee.internal_linkage
                    and not unit_local):
                internal_signature = True
        if (member_owner is None and name.value == "main" and self.language_linkage is not None
                and (not function_scope.namespace_path() or self.language_linkage == "C")):
            raise CppDiagnostic("cpp.main-language-linkage",
                                "main cannot have a language linkage specification", name.coord)
        # A deleted function template of a namespace or a class participates in
        # overload resolution; it has no executable body or linker definition.
        # Other forms of '= ...' retain their original context-specific owner.
        deleted_template = bool(template_parameters
                                and (retained and member_definition is not None if member_owner is not None
                                     else namespace_owner is None and declaration_scope is not None
                                     and declaration_scope.kind == "namespace") and self._peek().value == "="
                                and self.cursor.tokens[self.cursor.position + 1].value == "delete")
        defaulted_copy = False
        if member_owner is not None and member_definition is None and name.value == "operator=" and not template_parameters:
            from pcc.frontends.cpp.defaulted_copies import assignment_ahead
            defaulted_copy = assignment_ahead(self, member_owner.dtype, result_type, [dtype for _, dtype in params],
                                              name.coord)
        definition = self._peek().value == "{" or deleted_template
        from pcc.frontends.cpp.deleted_functions import ahead as deleted_ahead, finish as finish_deleted
        deleted = not template_parameters and deleted_ahead(self)
        if inline_specifiers and template_parameters and member_owner is None and not retained:
            raise CppDiagnostic('cpp.unsupported.inline-declarations',
                                'inline free function templates require separate ODR tracking', name.coord)
        if member_constexpr is not None and member_owner is None and not template_parameters and not inline_specifiers:
            inline_specifiers.append(member_constexpr)  # [dcl.constexpr]/1
        if befriending and definition and not inline_specifiers:
            inline_specifiers.append(name)  # [class.friend]/7
        defaulted = (self._peek().value == "="
                     and self.cursor.tokens[self.cursor.position + 1].value == "default")
        scalar_reference_template = bool(template_parameters and member_owner is None and not retained
                                         and any(isinstance(t, ReferenceType) for _, t in params))
        if scalar_reference_template and (
                not definition or deleted_template or variadic or isinstance(result_type, ReferenceType)
                or not all(isinstance(t, TypeParameter) for t in template_parameters)
                or any(isinstance(t, ReferenceType) and not isinstance(t.referent, TypeParameter)
                       for _, t in params)):
            raise CppDiagnostic("cpp.unsupported.references", "reference template parameter deduction is not implemented", name.coord)
        if any(isinstance(t, ReferenceType) and is_class_type(t.referent) for _, t in params) and definition:
            from pcc.frontends.cpp.references import ordinary_class_result_context
            if (not ordinary_class_result_context(self) and not retained
                    and not (template_parameters and member_owner is not None)):
                raise CppDiagnostic("cpp.unsupported.class-reference-values", "class-reference template bodies require separate semantics", name.coord)
        if definition or member_owner is not None or template_parameters:
            for dtype in (result_type,) + tuple(t for _, t in params):
                if template_parameters and (member_owner is not None or constexpr is not None or retained):
                    from pcc.frontends.cpp.member_template_calls import signature_operation
                    self.dependent_member_types = retained
                    signature_operation(self, self._check_value_type, dtype, name)
                    self.dependent_member_types = False
                else:
                    previous_reference_mode = getattr(self, "free_scalar_reference_parameters", False)
                    self.free_scalar_reference_parameters = scalar_reference_template
                    try:
                        self._check_value_type(dtype, name)
                    finally:
                        self.free_scalar_reference_parameters = previous_reference_mode
        exception_specification = declarator.chunks[0].exception_specification
        if exception_specification is None and name.value in ("operator delete", "operator delete[]"):
            exception_specification = True  # [except.spec]/9
        if member_definition is not None and name.value == "operator=" and not template_parameters:
            from pcc.frontends.cpp.defaulted_copies import ahead as defaulted_ahead, assignment
            if defaulted_ahead(self):
                plain = (storage is None and virtual_specifier is None and not virt_specifiers and not variadic
                         and not declarator.chunks[0].qualifiers and exception_specification is not False)
                assignment(self, member_definition, result_type, [dtype for _, dtype in params], name.coord,
                           plain=plain, nonthrowing=exception_specification is True)
                return None
        if constexpr is not None:
            # [dcl.constexpr]/1: the declaration carries a constexpr (and
            # therefore inline) contract, not an available definition or a
            # constant-expression evaluator. Admit only the declaration
            # shape needed by [new.syn], retaining its noexcept type.
            template_type = template_parameters[0]
            if (self._peek().value != ";" or member_owner is not None
                    or namespace_owner is not None or storage is not None
                    or noreturn or variadic or exception_specification is not True
                    or len(template_parameters) != 1 or not isinstance(template_type, TypeParameter)
                    or result_type != PointerType(template_type)
                    or len(params) != 1 or params[0][1] != result_type):
                raise CppDiagnostic("cpp.unsupported.constexpr-templates",
                                    "only a declaration of noexcept T*(T*) is implemented", constexpr.coord)
        validate_declaration(self, name, result_type, tuple(t for _, t in params),
                             exception_specification, definition, member_owner, storage, template_parameters, bool(variadic))
        if template_parameters and variant is None and len(params) < 2 and name.value in ALLOCATION_FUNCTIONS:
            raise CppDiagnostic("cpp.invalid-allocation-function",  # [basic.stc.dynamic.allocation]/1
                                "an allocation or deallocation function template needs two parameters", name.coord)
        if noreturn and (template_parameters and not retained or virtual_specifier is not None):
            raise CppDiagnostic("cpp.unsupported.exceptions",
                                "a noreturn virtual function or function template of this form is not implemented", name.coord)
        if exception_specification is not None and template_parameters and not retained and constexpr is None:
            raise CppDiagnostic("cpp.unsupported.exceptions", "an exception specification of this template is not implemented", name.coord)
        if (definition or member_owner is not None or template_parameters) and any(
                contains_function(t) for t in (result_type,) + tuple(t for _, t in params)):
            from pcc.frontends.cpp.function_pointers import require_object
            from pcc.frontends.cpp.retained_templates import concrete_callbacks
            signature = (result_type,) + tuple(t for _, t in params)
            if template_parameters and not (retained and concrete_callbacks(signature)):
                raise CppDiagnostic("cpp.unsupported.function-pointers",
                                    "function pointers in template signatures are not implemented", name.coord)
            if not template_parameters:
                for dtype in signature:
                    require_object(self, dtype, name.coord)
        if variadic:
            from pcc.frontends.cpp.references import ordinary_class_result_context
            if (template_parameters and not retained if member_owner is None
                    else not template_parameters and not ordinary_class_result_context(self)):
                raise CppDiagnostic("cpp.unsupported.variadic-functions",
                                    "variadic template members/functions require separate ABI/lifetime semantics", name.coord)
        if variadic and definition:
            from pcc.frontends.cpp.varargs import require_varargs_target
            require_varargs_target(self, name.coord)
        if member_owner is not None:
            if self.parsing_template and not template_parameters:
                raise CppDiagnostic("cpp.unsupported.member-templates", "nested member templates require separate deduction/ODR semantics", name.coord)
            if storage is not None and (member_definition is None or storage.value != "static"):
                raise CppDiagnostic("cpp.invalid-member-storage",
                                    "only an in-class declaration may specify static for a member function", storage.coord)
            if member_definition is None and not definition:
                raise CppDiagnostic("cpp.member-definition-required", "an out-of-class member declaration must be a definition", name.coord)
        if member_owner is None and name.value == "main" and not function_scope.namespace_path():
            # [basic.start.main]/2 requires the zero-argument and standard
            # argc/argv forms. Also admit the implementation-defined const-char
            # argv leaf used by the original TinyXML2 runner and its reference.
            # These use the existing C entry ABI; keep the actual declared
            # nested qualification and ordinary parameter lowering intact.
            signature = tuple(unqualified(dtype) for _, dtype in params)
            character_arguments = (
                PointerType(PointerType("char")),
                PointerType(PointerType(ConstType("char"))),
            )
            if (variadic or any(default_arguments) or
                    (signature and (len(signature) != 2 or signature[0] != "int"
                                    or signature[1] not in character_arguments))):
                self._unsupported(name, "main requires () or the supported int, char** entry signature")
        if member_owner is None and name.value == "main" and not function_scope.namespace_path() and result_type != "int":
            raise CppDiagnostic("cpp.main-return-type", "main must return int", name.coord)
        if member_owner is None and name.value == "main" and not function_scope.namespace_path() and template_parameters:
            raise CppDiagnostic("cpp.main-template", "main cannot be a template", name.coord)
        new_symbol = Symbol(name.value, "function", name.coord, arity=len(params), dtype=result_type,
                            parameters=tuple(unqualified(dtype) for param, dtype in params))
        if deduced_results.pending(result_type):
            if virtual_specifier is not None:
                raise CppDiagnostic("cpp.invalid-placeholder", "a virtual function has no deduced result type", name.coord)
            new_symbol.deduced_result = result_type
        new_symbol.explicit_inline = bool(inline_specifiers) or member_owner is not None and member_constexpr is not None
        # No other unit can name a function whose signature names a class of this one.
        new_symbol.internal_linkage = explicit_static or internal_signature
        new_symbol.constexpr = constexpr is not None
        new_symbol.constexpr_function = member_constexpr is not None
        new_symbol.deleted_template = deleted_template
        new_symbol.variadic = bool(variadic)
        from pcc.frontends.cpp.exception_specifications import record
        record(self, new_symbol, exception_specification)
        new_symbol.noreturn = noreturn
        new_symbol.weak = "weak" in attributes
        if new_symbol.weak and (new_symbol.internal_linkage or function_scope.internal_linkage):
            raise CppDiagnostic("cpp.invalid-attribute", "a weak function must have external linkage", name.coord)
        new_symbol.template_parameters = template_parameters
        new_symbol.alias_template_ids = tuple(self.alias_template_ids or ())
        new_symbol.scalar_reference_template = scalar_reference_template
        new_symbol.requested_language_linkage = self.language_linkage
        if variant is not None:
            variant.mark(new_symbol)
        if member_owner is None and self.language_linkage == "C" and (
                function_scope.internal_linkage or explicit_static):
            # [dcl.link]/4: language linkage applies to names with external
            # linkage. This function is identified like any internal one.
            new_symbol.requested_language_linkage = None
        elif member_owner is None and self.language_linkage == "C":
            # Pointers retain their complete semantic pointee type here. The
            # declarator/type owners have already rejected unsupported function
            # pointers, references and object types. C linkage changes the
            # function's name/identity, not pointee cv/nominal identity or layout.
            # Incomplete object pointees and void are valid: this admission
            # neither completes them nor promises cross-language layout.
            if any(not self.types.integral(dtype) and unqualified(dtype) not in ("void", *FLOAT_RANKS)
                   and not pointer_type(dtype) and not isinstance(dtype, ReferenceType) and not is_class_type(dtype)
                   and not is_enum_type(dtype)
                   for dtype in (result_type,) + new_symbol.parameters):
                raise CppDiagnostic("cpp.unsupported.c-linkage-signature",
                                    "C-linkage signatures require declarable fundamental scalars or pointers", name.coord)
        registry = function_scope if declaration_scope is None else declaration_scope
        if member_owner is not None:
            from pcc.frontends.cpp.members import declare_member_function
            const = "const" in declarator.chunks[0].qualifiers
            new_symbol.method_ref_qualifier = declarator.chunks[0].ref_qualifier
            symbol = declare_member_function(member_owner, new_symbol, const,
                                             outside=member_definition is None,
                                             static=storage is not None and storage.value == "static"
                                             or name.value in ALLOCATION_FUNCTIONS)  # [class.free]/1
            if "internal_linkage" in attributes:
                symbol.internal_linkage = symbol.static_definition = True
            if template_parameters and (virtual_specifier is not None or virt_specifiers or pure):
                raise CppDiagnostic("cpp.virtual-member-template", "a member function template cannot be virtual", name.coord)
            if member_definition is not None and not template_parameters:
                from pcc.frontends.cpp.virtual_functions import declare_virtual
                declare_virtual(member_owner, symbol, virtual_specifier, virt_specifiers, pure, name.coord)
        elif namespace_owner is not None:
            from pcc.frontends.cpp.namespace_functions import (
                declare_function as declare_namespace_function,
            )
            symbol = declare_namespace_function(namespace_owner, new_symbol, definition)
        else:
            symbol = registry.declare_function(new_symbol, definition)
        parameter_scope.function_symbol = symbol
        for accessed, access_coord, naming in pending_access:
            parameter_scope.check_named_member_access(accessed, access_coord, naming)
        from pcc.frontends.cpp.template_defaults import has_default
        placeholder = variant is not None and variant.expansion.placeholder
        if (befriending and (any(default_arguments) or template_parameters and not placeholder
                             and any(map(has_default, template_parameters)))
                and not (definition and symbol is new_symbol)):
            raise CppDiagnostic("cpp.invalid-friend", "a friend declaration with a default argument is the only "
                                "declaration of the function, and defines it", name.coord)
        symbol.only_declaration = symbol.only_declaration or befriending and any(default_arguments)
        if definition and symbol.explicit_inline and member_owner is None and not template_parameters and not inline_specifiers:
            inline_specifiers.append(name)  # An earlier declaration says it ([dcl.inline]/6).
        if (inline_specifiers and symbol.defined and not (definition or symbol.explicit_inline or symbol.constexpr_function
                                                          or template_parameters) and member_owner is None):
            raise CppDiagnostic("cpp.invalid-inline-specifier", "an inline declaration follows the definition of '"
                                + symbol.name + "'", name.coord)
        if inline_specifiers and member_owner is None and not deleted:
            # The selected canonical declaration owns linkage, including a
            # plain or extern definition of a previously static declaration.
            # Internal inline function definitions never need external ODR
            # emission; preserve the existing external-inline boundary.
            if symbol.internal_linkage or retained or not definition:
                symbol.explicit_inline = True
            elif name.value == "main" and not function_scope.namespace_path():
                raise CppDiagnostic("cpp.invalid-main-linkage", "main cannot be inline", name.coord)
            elif not (external_scope and (storage is None or storage.value == "extern")):
                raise CppDiagnostic("cpp.unsupported.inline-declarations",
                                    "an external inline function requires a definition in a namespace",
                                    name.coord)
        if variant is not None:
            variant.symbol = symbol
        from pcc.frontends.cpp.exceptions import declare_nonthrowing
        if not befriending or symbol.nonthrowing_condition is None:  # A use needs the condition of a friend.
            declare_nonthrowing(self, symbol)
        if template_parameters:
            # Sema may inspect viable signatures without registering work.
            # Only the selected call requests an entry in this shared owner.
            symbol.instances = self.instance_registry.value_view(symbol)
        self.function_projection_names.add(symbol.c_name)
        for parameter in parameter_symbols:
            if parameter is not None:
                parameter.c_name = self._local_projection_name(parameter.name)
        from pcc.frontends.cpp.default_arguments import merge
        merge(self, symbol, default_arguments, member_owner.scope if member_owner is not None
              else registry.home if befriending else registry)
        if deleted:  # No declaration to project: nothing can use the function.
            if getattr(symbol, "method_virtual", False):
                raise CppDiagnostic("cpp.unsupported.virtual-functions",
                                    "a deleted virtual function is not implemented", name.coord)
            if member_owner is None and name.value == "main" and not function_scope.namespace_path():
                raise CppDiagnostic("cpp.invalid-main-linkage", "main cannot be deleted", name.coord)
            finish_deleted(self, symbol, name.coord, redeclaration=symbol is not new_symbol)
            return None
        if template_parameters:
            if deleted_template and member_owner is not None:
                from pcc.frontends.cpp.retained_member_templates import retain_deleted
                retain_deleted(self, member_owner, symbol, parameter_symbols)
                return None
            if deleted_template:
                self._expect("=")
                self._expect("delete")
                self._expect(";")
                from pcc.frontends.cpp.retained_templates import declare
                declare(self, symbol)  # There is no body that a Pattern could hold.
                return None
            if not definition:
                self._expect(";")
                if retained and (symbol is new_symbol or not befriending):
                    from pcc.frontends.cpp.retained_templates import declare
                    declare(self, symbol)
                return None
            if retained:
                symbol.definition_parameters = template_parameters
            if retained and member_owner is not None:
                from pcc.frontends.cpp.retained_member_templates import retain as retain_member
                retain_member(self, member_owner, symbol, parameter_symbols, outside=member_definition is None)
                return None
            if retained:
                from pcc.frontends.cpp.retained_templates import retain
                retain(self, symbol, parameter_symbols, declaration_scope)
                return None
            if member_owner is None:
                for param, dtype in params:
                    if param is None:
                        self._unsupported(name, "unnamed definition parameters")
            if member_owner is not None:
                from pcc.frontends.cpp.member_templates import bind_outside_body, defer_member_template_body
                if member_definition is not None:
                    defer_member_template_body(self, member_owner, symbol, result_type,
                                               parameter_scope, parameter_symbols)
                else:
                    bind_outside_body(self, member_owner, symbol, result_type, parameter_scope, parameter_symbols,
                                      template_parameters)
                return None
            previous_template, previous_return = self.template_function, self.return_type
            self.template_function, self.return_type = symbol, result_type
            self.scope = parameter_scope
            from pcc.frontends.cpp.retained_templates import bind_pattern
            try:
                bind_pattern(self, symbol, parameter_symbols, declaration_scope)
            finally:
                self.template_function, self.return_type = previous_template, previous_return
                self.scope = parent
            return None
        if awaiting:
            from pcc.frontends.cpp.pending_signatures import DeferredDefinition, defer
            if definition:
                DeferredDefinition(self, member_definition, symbol, parameter_scope, parameter_symbols,
                                   [dtype for _, dtype in params])
                return None
            defer(symbol)
            self._expect(";")
            return None
        # An unnamed definition parameter still occupies its ABI position,
        # but introduces no C++ binding. Only the C projection needs a private
        # name for its argument slot; never install it in the semantic scope.
        param_decls = [self._decl(parameter_symbols[index].c_name if p else
                                 ("__pcc_cpp_unnamed_" + str(index) if definition else None),
                                 dtype, p.coord if p else name.coord)
                       for index, (p, dtype) in enumerate(params)]
        from pcc.frontends.cpp.empty_values import split_parameters
        parameters = list(zip(param_decls, parameter_symbols, [dtype for _, dtype in params]))
        param_decls, objects = split_parameters(self, param_decls, parameter_symbols, [dtype for _, dtype in params])
        if own_value_parameter:
            member_definition.own_value_parameters.append((name.coord, symbol, param_decls, [
                row for row in parameters if unqualified(row[2]) is member_definition.dtype]))
        if definition:
            symbol.parameter_objects = objects
        if variadic:
            param_decls.append(c_ast.EllipsisParam(name.coord))
        this_symbol = None
        if member_owner is not None and not getattr(symbol, "method_static", False):
            from pcc.frontends.cpp.members import object_pointer_type
            this_symbol = Symbol("this", "value", name.coord,
                                 c_name=self._local_projection_name("this"),
                                 dtype=object_pointer_type(symbol))
            param_decls.insert(0, self._decl(this_symbol.c_name, this_symbol.dtype, name.coord))
        if class_result_projection:
            from pcc.frontends.cpp.class_result_declarations import DeferredClassResultDeclaration
            pending_result = DeferredClassResultDeclaration(symbol, param_decls, name.coord)
            if member_definition is not None and getattr(symbol, "method_virtual", False):
                symbol.virtual_prototype = pending_result
            if member_definition is not None:
                if not definition:
                    self._expect(';')
                    return pending_result
                from pcc.frontends.cpp.inline_methods import DeferredMethod, add_definition, own_definition
                from pcc.frontends.cpp.inline_constructors import collect_body
                own_definition(symbol)
                add_definition(self, member_definition, DeferredMethod(
                    symbol, result_type, parameter_scope, parameter_symbols, pending_result,
                    this_symbol, collect_body(self), name.coord))
                return pending_result
            declaration = pending_result.materialize(self)
            if not definition:
                self._expect(';')
                return declaration
            if member_owner is None and external_scope and inline_specifiers and not symbol.internal_linkage:
                from pcc.backend.definition_linkage import supports_external_odr_function_definitions
                if not supports_external_odr_function_definitions(self.types.target_triple):
                    raise CppDiagnostic('cpp.unsupported.inline-declarations',
                                        'external inline functions require external-ODR definition linkage', name.coord)
                symbol.explicit_inline = True
                symbol.definition_linkage = declaration.definition_linkage = 'external_odr'
            elif member_owner is not None and self.kept_definition is not None:
                from pcc.frontends.cpp.outside_members import keep_function
                return keep_function(self, symbol, result_type, parameter_scope, parameter_symbols, declaration,
                                     this_symbol, name.coord)
            elif member_owner is not None:
                define_outside(self, symbol, declaration, bool(inline_specifiers), name.coord)
            if befriending:
                from pcc.frontends.cpp.friend_functions import defer
                return defer(self, parent, symbol, result_type, parameter_scope, parameter_symbols, declaration, name.coord)
            return self._bind_function_body(symbol, result_type, parameter_scope, parameter_symbols,
                                            declaration, this_symbol, member_owner, name.coord)
        if deduced_results.pending(result_type) and not definition:
            self._expect(";")
            return None  # Nothing can call the function before its definition, which gives the C type.
        declaration = self._decl(symbol.c_name, result_type, name.coord)
        if symbol.noreturn:
            declaration.funcspec = ["_Noreturn"]
        declaration.type = c_ast.FuncDecl(c_ast.ParamList(param_decls, name.coord),
                                          declaration.type, name.coord)
        if symbol.internal_linkage:
            declaration.storage = ["static"]
        if getattr(symbol, "method_virtual", False) and member_definition is not None:
            symbol.virtual_prototype = declaration
        if not definition:
            self._expect(";")
            return declaration
        if member_definition is not None:
            from pcc.frontends.cpp.inline_methods import DeferredMethod, add_definition, own_definition
            from pcc.frontends.cpp.inline_constructors import collect_body
            own_definition(symbol)
            add_definition(self, member_definition, DeferredMethod(
                symbol, result_type, parameter_scope, parameter_symbols, declaration,
                this_symbol, collect_body(self), name.coord,
            ))
            return declaration
        if member_owner is None and external_scope and inline_specifiers and not symbol.internal_linkage:
            from pcc.backend.definition_linkage import supports_external_odr_function_definitions
            if not supports_external_odr_function_definitions(self.types.target_triple):
                raise CppDiagnostic("cpp.unsupported.inline-declarations",
                                    "external inline functions require external-ODR definition linkage", name.coord)
            # The block-static owner consults the canonical symbol while binding
            # the body: do not turn one inline static local into one per TU.
            symbol.explicit_inline = True
            symbol.definition_linkage = declaration.definition_linkage = "external_odr"
        elif member_owner is not None and self.kept_definition is not None:
            from pcc.frontends.cpp.outside_members import keep_function
            return keep_function(self, symbol, result_type, parameter_scope, parameter_symbols, declaration,
                                 this_symbol, name.coord)
        elif member_owner is not None:
            define_outside(self, symbol, declaration, bool(inline_specifiers), name.coord)
        if befriending:
            from pcc.frontends.cpp.friend_functions import defer
            return defer(self, parent, symbol, result_type, parameter_scope, parameter_symbols, declaration, name.coord)
        if defaulted_copy:
            from pcc.frontends.cpp.implicit_members import define_defaulted
            return define_defaulted(self, member_owner, symbol, declaration, this_symbol, params[0][1])
        from pcc.frontends.cpp.constant_calls import bind_body
        return bind_body(self, symbol, parameter_scope.parent, parameter_symbols,
                         lambda: self._bind_function_body(symbol, result_type, parameter_scope, parameter_symbols,
                                                          declaration, this_symbol, member_owner, name.coord))

    @staticmethod
    def _complete_value_types(signature, member_definition):
        """Instantiate the class template specializations that a declaration passes or returns by value.

        [dcl.fct]/9 lets such a type stay incomplete until a call or the definition,
        but the C declaration that is emitted here depends on its layout.
        """
        from pcc.frontends.cpp.pending_signatures import awaited_argument
        for dtype in map(unqualified, signature):
            complete_layout = getattr(dtype, "complete_layout", None)
            if (is_class_type(dtype) and not dtype.complete and complete_layout is not None
                    and dtype.selected_pattern().members is not None and not being_completed(dtype)
                    and (member_definition is None or dtype is not member_definition.dtype)
                    and awaited_argument(dtype, declared=True) is None):
                complete_layout(None)

    def _class_value_parameter(self, dtype, name, signature_index, member_owner, variadic, retained,
                               template_parameters):
        """A by-value class that class_values does not own."""
        from pcc.frontends.cpp.class_values import trivially_copied
        from pcc.frontends.cpp.empty_values import left_out, returned
        if retained and template_parameters or not signature_index and (
                retained or returned(self, dtype, retained) and not template_parameters):
            return True  # Each specialization of a retained template has its own plan.
        if variadic or template_parameters and not retained:
            return False
        from pcc.frontends.cpp.class_parameters import indirect
        return (retained and trivially_copied(dtype)
                or bool(signature_index) and (left_out(self, dtype, name.coord) or indirect(self, dtype, name.coord)))

    def _bind_function_body(self, symbol, result_type, parameter_scope, parameter_symbols,
                            declaration, this_symbol, member_owner, coord):
        """One body-binding path for ordinary and delayed in-class definitions."""
        if symbol.weak and declaration.definition_linkage == "external":
            declaration.attributes = (*(declaration.attributes or ()), c_ast.GnuAttribute("weak", (), coord))
        parent = self.scope
        self.scope = parameter_scope
        parameter_scope.function_symbol = symbol
        previous_return_type = self.return_type
        previous_member, previous_this = self.member_function, self.this_symbol
        self.member_function, self.this_symbol = (symbol if member_owner is not None else None), this_symbol
        self.return_type = result_type
        previous_function = self.current_function
        self.current_function = symbol
        previous_class_result = getattr(self, 'class_result_projection', None)
        previous_constructed_returns = getattr(self, 'class_result_constructed_returns', None)
        previous_result_object = getattr(self, 'class_result_object', None)
        deducing = deduced_results.pending(result_type)
        self.class_result_constructed_returns = []
        result_plan = getattr(symbol, 'class_result_abi', None)
        from pcc.frontends.cpp.exceptions import declare_nonthrowing
        declare_nonthrowing(self, symbol)
        self.class_result_projection = ((result_plan, symbol.class_result_hidden_name)
                                        if result_plan is not None else None)
        from pcc.frontends.cpp.class_result_objects import ResultObject, place
        result_object = self.class_result_object = (
            ResultObject(self, None if deducing else result_type) if result_plan is not None or deducing else None)
        symbol.parameter_symbols = parameter_symbols
        from pcc.frontends.cpp.jumps import FunctionJumps
        previous_jumps, self.function_jumps = self.function_jumps, FunctionJumps()
        previous_constexpr_if, self.constexpr_if_depth = self.constexpr_if_depth, 0
        try:
            body = self._block(new_scope=False)
            if symbol.parameter_objects:
                body.block_items[:0] = symbol.parameter_objects
            from pcc.frontends.cpp.class_parameters import place as place_parameters
            place_parameters(parameter_symbols, body)
            from pcc.frontends.cpp.noreturn import end_body
            end_body(symbol, body, coord)
            self.function_jumps.finish(self)
            if deducing:
                deduced_results.finish(self, symbol, declaration, coord)
                result_plan = getattr(symbol, 'class_result_abi', None)
            if result_plan is not None:
                from pcc.frontends.cpp.class_result_body import finish_body
                finish_body(body, self.class_result_constructed_returns, coord)
                if result_object.symbol is not None:
                    place(body, result_object.symbol, symbol.class_result_hidden_name)
                body.block_items[:0] = result_plan.received(self, symbol.class_result_hidden_name, coord)
        finally:
            self.scope = parent
            self.return_type = previous_return_type
            self.current_function = previous_function
            self.class_result_projection = previous_class_result
            self.class_result_constructed_returns = previous_constructed_returns
            self.class_result_object = previous_result_object
            self.function_jumps, self.constexpr_if_depth = previous_jumps, previous_constexpr_if
            self.member_function, self.this_symbol = previous_member, previous_this
        if (member_owner is None and symbol.name == "main"
                and symbol.owner is self.scope.global_scope()):
            # Reaching the end of main is a C++ return of zero, not C's general
            # fallthrough behavior. Appending after a return is harmless AST.
            body.block_items.append(c_ast.Return(c_ast.Constant("int", "0", coord), coord))
        return self.lowered.define(symbol, c_ast.FuncDef(declaration, None, body, coord))

    def _block(self, new_scope=True):
        start = self._expect("{")
        parent = self.scope
        if new_scope:
            self.scope = Scope(parent)
        items = []
        self.lifetimes.enter()
        enclosing_storage, self.temporary_storage = self.temporary_storage, []
        try:
            while not self._accept("}"):
                if self._peek().kind == "EOF":
                    self._expect("}")
                item = self._statement()
                if isinstance(item, list):
                    items.extend(item)
                elif item is not None:
                    items.append(item)
            items.extend(self.lifetimes.current_cleanup(start.coord))
            items[:0] = self.temporary_storage
        finally:
            self.temporary_storage = enclosing_storage
            self.lifetimes.leave()
            self.scope = parent
        if self.template_function is not None:
            return Pattern("block", start.coord, children=items)
        return c_ast.Compound(items, start.coord)

    def _statement(self, for_init=False):
        from pcc.frontends.cpp.class_temporaries import FullExpression
        enclosing, self.full_expression = self.full_expression, FullExpression()
        try:
            return self._marked(self._one_statement(for_init))
        finally:
            self.full_expression = enclosing

    def _marked(self, statement):
        """`statement` with the marks of the objects that it declared (lifetimes.py)."""
        marks = self.lifetimes.take_marks()
        if not marks:
            return statement
        return [*(statement if isinstance(statement, list) else [statement]), *marks]

    def _one_statement(self, for_init):
        if self._peek().value == "__attribute__":
            names = []
            while self._peek().value == "__attribute__":
                names += self._inert_attribute(("fallthrough",))
            if bool(names) != (self._peek().value == ";"):
                raise CppDiagnostic("cpp.invalid-attribute",
                                    "a statement of its own is formed by the attribute 'fallthrough' only",
                                    self._peek().coord)
        token = self._peek()
        if self.constinit is None and constinit.take(self):
            declaration = self._one_statement(for_init)
            constinit.reject_unclaimed(self)
            return declaration
        if token.value == "const" and self.cursor.tokens[self.cursor.position + 1].value in ("static", "thread_local"):
            from pcc.frontends.cpp.local_statics import storage_first
            token = storage_first(self)
        if token.value in ("static", "const", "constexpr"):
            from pcc.frontends.cpp import block_constexpr
            if block_constexpr.ahead(self):
                return block_constexpr.parse(self, for_init)
        if token.value == "alignas":
            from pcc.frontends.cpp.block_alignment import declaration as aligned_declaration
            return aligned_declaration(self, for_init)
        if token.value in ("static", "thread_local"):
            from pcc.frontends.cpp.local_statics import declare
            return declare(self, self.cursor.take(), for_init=for_init)
        if (token.value == "extern" and
                self.cursor.tokens[self.cursor.position + 1].kind == "STRING_LITERAL"):
            raise CppDiagnostic("cpp.linkage-scope",
                                "language linkage specifications are not block declarations", token.coord)
        if token.value == "enum" and declared_alone(self):
            parse_enum(self)
            return c_ast.EmptyStatement(token.coord)
        if token.value == "namespace" or token.value == "inline":
            self._namespace()
            return None
        if token.value == "{":
            return self._block()
        if self._accept(";"):
            if self.template_function is not None:
                return Pattern("empty", token.coord)
            return c_ast.EmptyStatement(token.coord)
        if token.value in ("using", "typedef"):
            self._alias()
            return None
        if token.value == "static_assert":
            from pcc.frontends.cpp.static_asserts import parse as parse_static_assert
            parse_static_assert(self)
            return None
        if token.value == "switch":
            from pcc.frontends.cpp.switches import parse_switch
            return parse_switch(self)
        if token.value in ("case", "default"):
            from pcc.frontends.cpp.switches import parse_case
            return parse_case(self)
        if token.value in ("asm", "__asm__", "__asm"):
            if self.template_function is not None:
                raise CppDiagnostic("cpp.unsupported.asm", "asm statements in this template are not implemented", token.coord)
            from pcc.frontends.cpp.asm_statements import parse_statement
            return parse_statement(self)
        if token.value == "goto":
            from pcc.frontends.cpp.jumps import parse_goto
            return parse_goto(self)
        if token.kind == "ID":
            from pcc.frontends.cpp.jumps import label_ahead, parse_label
            if label_ahead(self):
                return parse_label(self)
        if token.value == "if" and self.cursor.tokens[self.cursor.position + 1].value == "constexpr":
            self.constexpr_if_depth += 1
            try:
                return self._if_statement()
            finally:
                self.constexpr_if_depth -= 1
        if token.value == "if":
            return self._if_statement()
        if token.value == "for":
            return self._for_statement()
        if token.value == "try":
            from pcc.frontends.cpp.exceptions import try_statement
            return try_statement(self)
        if token.value == "do":
            return self._do_while_statement()
        if token.value == "while":
            self.cursor.take()
            from pcc.frontends.cpp import condition_declarations
            opening = self._expect("(")
            if condition_declarations.declared(self):
                return condition_declarations.while_statement(self, token.coord)
            condition = self._condition(opening)
            self.loop_depth += 1
            self.lifetimes.push_control("loop")
            try:
                body = self._substatement()
            finally:
                self.lifetimes.pop_control()
                self.loop_depth -= 1
            if self.template_function is not None:
                return Pattern("while", token.coord, children=[condition, body])
            return c_ast.While(condition.node, body, token.coord)
        if token.value in ("break", "continue"):
            self.cursor.take()
            if not self.loop_depth and not (token.value == "break" and self.switch_contexts):
                raise CppDiagnostic("cpp.jump-outside-loop",
                                    token.value + " is not inside an implemented loop", token.coord)
            self._expect(";")
            if self.template_function is not None:
                return Pattern(token.value, token.coord)
            jump = c_ast.Break(token.coord) if token.value == "break" else c_ast.Continue(token.coord)
            return self.lifetimes.jump(token.value, jump, token.coord)
        if self._accept("return"):
            if self._peek().value == "{":
                if self.current_function is not None and self.current_function.deduced_result is not None:
                    raise CppDiagnostic("cpp.invalid-placeholder", "a braced list has no type to deduce as a result",
                                        token.coord)
                from pcc.frontends.cpp.returned_lists import parse as parse_returned_list
                expression = parse_returned_list(self, token.coord)
            else:
                expression = None if self._peek().value == ";" else expression_sequence(self)
            self._expect(";")
            from pcc.frontends.cpp.noreturn import return_statement
            return return_statement(self, self._return_statement(expression, token.coord), token.coord)
        from pcc.frontends.cpp import block_functions
        if not for_init and block_functions.ahead(self):
            return block_functions.declare(self)
        if placeholder_ahead(self):
            from pcc.frontends.cpp import structured_bindings
            if structured_bindings.ahead(self):
                return structured_bindings.parse(self)
            return self._init_declarator_list(deduced_type(self), for_init)
        deduced = class_template_ahead(self)
        if deduced is not None:
            return self._init_declarator_list(deduced_class_type(self, deduced), for_init)
        if self._is_declaration(allow_range=for_init):
            dtype = self._type()
            if not self.introduced_classes:
                return self._init_declarator_list(dtype, for_init)
            # A local class has a unique tag. Its record comes before the
            # functions, because the closures of this one can refer to it.
            self.class_template_declarations.extend(self.introduced_classes)
            self.introduced_classes, self.retained_class_records = [], True
            if not for_init and self._accept(";"):
                if unqualified(dtype).name == "<unnamed>":
                    raise CppDiagnostic("cpp.unsupported.classes",
                                        "an unnamed local class requires an object declarator", token.coord)
                return c_ast.EmptyStatement(token.coord)
            return self._init_declarator_list(dtype, for_init)
        expression = expression_sequence(self)
        node = self._full_discarded_node(expression)
        self._expect(";")
        from pcc.frontends.cpp.class_temporaries import end_statement
        return end_statement(self, node, token.coord)

    def _full_discarded_node(self, expression):
        """The statement of a discarded full-expression, which can be a class prvalue."""
        if pending_node(expression.node):
            from pcc.frontends.cpp.class_temporaries import materialize
            return materialize(self, expression, expression.node.coord)[1]
        from pcc.frontends.cpp.class_values import available
        from pcc.frontends.cpp.empty_values import returned
        class_value = not expression.lvalue and (expression.assignment_result or available(self, expression.dtype)
                                                 or returned(self, expression.dtype))
        self._require_value(expression, allow_void=True, allow_class=class_value or _class_glvalue(expression),
                            object_address=class_value or _class_glvalue(expression))
        return expression.node if class_value else self._discarded_value_node(expression)

    def _if_statement(self):
        from pcc.frontends.cpp import condition_declarations
        token = self._expect("if")
        constant = self._accept("constexpr") is not None
        opening = self._expect("(")
        if not condition_declarations.has_init_statement(self) and (constant or not condition_declarations.declared(self)):
            return self._selected_statement(
                token, constant, self._constant_condition() if constant else self._condition(opening))
        with condition_declarations.Block(self) as block:
            condition_declarations.init_statement(self, block)
            if constant:
                condition = self._constant_condition()
            elif condition_declarations.declared(self):
                condition = condition_declarations.tested(
                    self, condition_declarations.declare(self, block), token.coord)
                self._expect(")")
            else:
                condition = self._condition(opening)
            return block.statement(self._selected_statement(token, constant, condition, self.scope), token.coord)

    def _selected_statement(self, token, constant, condition, names=None):
        """The rest of an `if` after its condition. The substatements cannot redeclare those of `names`."""
        if constant and self.retained_parameters is not None:
            # [stmt.if]/2: instantiation leaves the discarded one out.
            from pcc.frontends.cpp.retained_templates import skip_statement
            taken = self._substatement(names) if condition.constant_fact.value else skip_statement(self)
            if self._accept("else"):
                if condition.constant_fact.value:
                    skip_statement(self)
                else:
                    taken = self._substatement(names)
            return taken if taken is not None else c_ast.EmptyStatement(token.coord)
        consequent = self._substatement(names)
        alternative = self._substatement(names) if self._accept("else") else None
        if constant and self.template_function is None:
            # Both substatements were checked. Outside a template the
            # discarded one is well-formed code that is not executed.
            taken = consequent if condition.constant_fact.value else alternative
            return taken if taken is not None else c_ast.EmptyStatement(token.coord)
        if self.template_function is not None:
            children = [condition, consequent]
            if alternative is not None:
                children.append(alternative)
            return Pattern("if-constexpr" if constant else "if", token.coord, children=children)
        from pcc.frontends.cpp.inline_functions import if_statement
        return if_statement(self._constant_fact(condition), condition.node, consequent, alternative, token.coord)

    def _init_declarator_list(self, base, for_init):
        """Each init-declarator after a `,` is its own declaration ([dcl.decl]/3)."""
        items = []
        while True:
            item = self._marked(self._init_declarator(base, for_init))
            items.extend(item if isinstance(item, list) else [item])
            if self.cursor.tokens[self.cursor.position - 1].value == ";":
                break
            self._expect(",")
        if len(items) == 1:
            return items[0]
        if self.template_function is not None:
            return Pattern("declaration-list", items[0].coord, children=items)
        return items

    def _end_init_declarator(self):
        """Consume the closing `;`, or leave a `,` for the next declarator."""
        if self._peek().value != "," and self._peek() is not self.condition_end:
            self._expect(";")

    def _init_declarator(self, dtype, for_init):
        name, dtype = self._declarator(dtype, allow_class_element=True)
        if isinstance(dtype, ReferenceType):
            from pcc.frontends.cpp.references import declare_local
            return declare_local(self, name, dtype)
        # An unknown outer bound is completed by an explicit braced list.
        # Keep the declared symbol incomplete while its clauses are parsed;
        # sizeof/self lookup must not acquire the eventual bound early.
        deducing_array = (array_type(dtype) and dtype.bound is None
                          and (self._peek().value == "{" or self._peek().value == "="
                               and self.cursor.tokens[self.cursor.position + 1].value == "{"))
        from pcc.frontends.cpp.arrays import string_initializer_ahead
        string_initialized = array_type(dtype) and string_initializer_ahead(self)
        self._check_object_type(dtype.element if deducing_array or string_initialized and dtype.bound is None
                                else dtype, name.coord, initialized=self._peek().value in ("=", "{"))
        # The point of declaration precedes the initializer.
        symbol = self.scope.declare(Symbol(
            name.value, "value", name.coord, dtype=dtype,
            c_name=self._object_projection_name(name.value),
        ))
        from pcc.frontends.cpp.class_result_objects import declared as declare_result_object
        declare_result_object(self, symbol)
        init = None
        initializer = None
        direct_initializer = False
        from pcc.frontends.cpp.class_arrays import constructed as constructed_array, initialize_local as initialize_array
        if constructed_array(dtype) and self.template_function is None:
            statements = initialize_array(self, symbol, deducing_array)
            self.lifetimes.register(self, symbol)
            return statements
        if array_type(dtype):
            leaf = dtype
            while array_type(leaf):
                leaf = leaf.element
            if is_class_type(leaf) and self._peek().value in ("=", "{", "("):
                from pcc.frontends.cpp.classes import trivial_special_members
                braced = self._peek().value == "{" or (
                    self._peek().value == "=" and self.cursor.tokens[self.cursor.position + 1].value == "{")
                if not braced or not trivial_special_members(leaf):
                    raise CppDiagnostic("cpp.unsupported.class-array-initialization",
                                        "record arrays require a braced list and trivial special members", name.coord)
            equals = None if string_initialized else self._accept("=")
            if string_initialized:
                from pcc.frontends.cpp.arrays import parse_string_initializer
                init, dtype = parse_string_initializer(self, dtype, name.coord)
                symbol.dtype = dtype
            elif self._peek().value == "{":
                initializer_list = parse_initializer_list(self)
                if deducing_array:
                    dtype = deduce_list_bound(dtype, initializer_list, self.types)
                    self._check_object_type(dtype, name.coord, initialized=True)
                    symbol.dtype = dtype
                from pcc.frontends.cpp.empty_values import element_conversion
                init = lower_array_initializer(dtype, initializer_list, self.types, element_conversion(self), self.scope)
            elif equals is not None or self._peek().value == "(":
                if self._peek().kind == "STRING_LITERAL":
                    raise CppDiagnostic("cpp.unsupported.string-array-initialization", "string encoding and terminator rules are not implemented", self._peek().coord)
                raise CppDiagnostic("cpp.invalid-array-initializer", "C++17 arrays require braced or string initialization", self._peek().coord)
            elif const_array_elements(dtype):
                raise CppDiagnostic("cpp.const-initializer", "const array elements require initialization", name.coord)
            self._end_init_declarator()
            symbol.initialization_complete = True
            symbol.jump_entry = "uninitialized" if init is None else "initialized"
            return self._decl(symbol.c_name, dtype, name.coord, init)
        if is_class_type(dtype):
            if self.template_function is not None:
                raise CppDiagnostic("cpp.unsupported.class-templates", "class objects in templates are not implemented", name.coord)
            return self._class_object(symbol)
        from pcc.frontends.cpp.function_pointers import select
        equals = self._accept("=")
        if is_enum_type(dtype) and self._peek().value == "{":
            from pcc.frontends.cpp.braced_lists import scalar_value
            initializer = scalar_value(self, dtype, copied=equals is not None)
            init = self._convert(initializer, dtype, name.coord)
        elif self._peek().value == "{" and self.template_function is None:
            from pcc.frontends.cpp.braced_lists import initialized
            initializer = initialized(self, parse_initializer_list(self), dtype, name.coord)
            init = self._convert(initializer, dtype, name.coord)
        elif equals is not None:
            expression = select(self, self._expression(), dtype, name.coord)
            from pcc.frontends.cpp.conversion_functions import converted
            expression = converted(self, expression, dtype, name.coord)
            self._require_value(expression)
            init = self._convert(expression, dtype, name.coord)
            initializer = expression
        elif self._accept("("):
            if self._peek().value == ")" or self._is_type(self._peek()):
                self._unsupported(self._peek(), "block function declarations")
            expression = select(self, self._expression(), dtype, name.coord)
            from pcc.frontends.cpp.conversion_functions import converted
            expression = converted(self, expression, unqualified(dtype), name.coord, direct=True)
            self._require_value(expression)
            init = self._convert(expression, dtype, name.coord, contextual=True)
            initializer = expression
            direct_initializer = True
            self._expect(")")
        # A dependent const local can become a class object. Its lifetime
        # gap or scalar initialization error belongs to typed substitution.
        if (isinstance(dtype, ConstType) and initializer is None
                and not (getattr(self, 'class_template_method', None) is not None
                         and dependent(dtype))):
            raise CppDiagnostic("cpp.const-initializer", "const objects require an initializer", name.coord)
        self._end_init_declarator()
        if init is not None and self.template_function is None:
            from pcc.frontends.cpp.class_temporaries import end_value
            init = end_value(self, init, dtype, name.coord)
        symbol.jump_entry = "uninitialized" if initializer is None else "initialized"
        if self.template_function is not None:
            return Pattern("decl", name.coord, (symbol, direct_initializer),
                           [] if initializer is None else [initializer])
        if (isinstance(dtype, ConstType) and (self.types.integral(dtype) or is_enum_type(dtype))
                and initializer is not None):
            symbol.constant_fact = converted_fact(
                self._constant_fact(initializer), dtype, self.types, name.coord,
            )
        symbol.initialization_complete = True
        return self._decl(symbol.c_name, dtype, name.coord, init)

    def _class_object(self, symbol):
        """The declaration of the class object `symbol` and the statements that initialize it."""
        dtype = symbol.dtype
        definition = unqualified(dtype).definition
        following = self.cursor.tokens[self.cursor.position + 1].value
        if definition.dtype.closure is not None and (
                self._peek().value in (";", ",") or self._peek().value == "{" and following == "}"):
            raise CppDiagnostic("cpp.deleted-function",
                                "the class of a lambda-expression has no default constructor", symbol.coord)
        from pcc.frontends.cpp import list_objects
        if list_objects.ahead(self, dtype):
            return list_objects.declare_local(self, symbol)
        aggregate_list = definition.aggregate and (
            self._peek().value == "{"
            or self._peek().value == "="
            and self.cursor.tokens[self.cursor.position + 1].value == "{"
        )
        if aggregate_list and definition.constructors.overloads:
            from pcc.frontends.cpp.implicit_members import value_initializes
            opening = self.cursor.position + (self._peek().value == "=")
            if self.cursor.tokens[opening + 1].value == "}" and value_initializes(definition):
                aggregate_list = False
        from pcc.frontends.cpp.aggregate_construction import constructed, initialize_local as initialize_aggregate
        clauses = None
        if aggregate_list and self.template_function is None:
            from pcc.frontends.cpp.initializers import same_object
            equals, start = self._accept("="), self._peek()
            clauses = parse_initializer_list(self)
            copied = same_object(clauses, dtype)
            if copied is not None:
                from pcc.frontends.cpp.class_values import copy_initialize
                return self._copied_object(symbol, copy_initialize(self, symbol, copied, start, equals))
            if constructed(dtype):
                statements = initialize_aggregate(self, symbol, clauses)
                self.lifetimes.register(self, symbol)
                return statements
        if definition.constructors.overloads and not aggregate_list:
            from pcc.frontends.cpp.constructors import construct_local
            statements = construct_local(self, symbol)
            self.lifetimes.register(self, symbol)
            return statements
        from pcc.frontends.cpp.default_member_initializers import has_initializers, initialize_local, unsupported
        copied = self._peek().value in ("=", "(") and self.cursor.tokens[self.cursor.position + 1].value != "{"
        # A copy of another object does not use the initializers.
        if not definition.constructors.overloads and has_initializers(definition) and not copied:
            if clauses is not None or self._peek().value != ";":
                unsupported(self._peek().coord)
            statements = initialize_local(self, symbol)
            self.lifetimes.register(self, symbol)
            return statements
        equals = None if clauses is not None else self._accept("=")
        aggregate_initialization = False
        if clauses is not None or self._peek().value == "{":
            initializer_list = parse_initializer_list(self) if clauses is None else clauses
            from pcc.frontends.cpp.aggregate_construction import constructs
            from pcc.frontends.cpp.empty_values import element_conversion
            if aggregate_list and self.template_function is None and constructs(dtype, initializer_list):
                statements = initialize_aggregate(self, symbol, initializer_list)
                self.lifetimes.register(self, symbol)
                return statements
            init = lower_aggregate_initializer(
                dtype, initializer_list, self.types, element_conversion(self), scope=self.scope,
            )
            aggregate_initialization = unqualified(dtype).definition.aggregate
        elif equals is not None or self._peek().value == "(":
            from pcc.frontends.cpp.class_values import copy_initialize_local
            return self._copied_object(symbol, copy_initialize_local(self, symbol, equals))
        else:
            from pcc.frontends.cpp import implicit_construction
            if implicit_construction.needed(dtype):
                statements = implicit_construction.initialize_local(self, symbol)
                self.lifetimes.register(self, symbol)
                return statements
            init = default_initialize(dtype, symbol.coord)
        self._end_init_declarator()
        symbol.jump_entry = "class-default" if init is None else "initialized"
        declaration = self._decl(symbol.c_name, dtype, symbol.coord, init)
        self.lifetimes.register(self, symbol, init, aggregate_initialization=aggregate_initialization)
        return declaration

    def _copied_object(self, symbol, init):
        """The declaration of `symbol` with the initializer or the statements of class_values.copy_initialize()."""
        if not isinstance(init, list):
            self._end_init_declarator()
            symbol.jump_entry = "initialized"
            init = self._decl(symbol.c_name, symbol.dtype, symbol.coord, init)
            self.lifetimes.register(self, symbol, init.init)
            return init
        self.lifetimes.register(self, symbol)
        return init

    def _discarded_expression_sequence(self):
        from pcc.frontends.cpp.class_temporaries import end_discarded
        expressions, nodes = [], []
        while not expressions or self._accept(","):
            expression = self._expression()
            node = self._full_discarded_node(expression)
            nodes.append(node if self.template_function is not None
                         else end_discarded(self, node, expression.node.coord))
            expressions.append(expression)
        coord = expressions[0].node.coord
        if self.template_function is not None:
            return Pattern("discarded-sequence", coord, children=expressions)
        return c_ast.ExprList(nodes, coord)

    def _for_statement(self):
        start = self._expect("for")
        self._expect("(")
        from pcc.frontends.cpp.range_loops import ahead as range_ahead, parse as parse_range_loop
        colon = range_ahead(self.cursor.tokens, self.cursor.position)
        if colon is not None:
            return parse_range_loop(self, colon, start.coord)
        parent = self.scope
        self.scope = Scope(parent)
        self.lifetimes.enter()
        try:
            init = None
            if self._accept(";"):
                pass
            elif placeholder_ahead(self) or self._is_declaration(allow_range=True):
                init = self._statement(for_init=True)
            elif self._peek().value == "typedef":
                self._alias()
            else:
                init = self._discarded_expression_sequence()
                self._expect(";")
            condition = None
            from pcc.frontends.cpp import condition_declarations
            if self._peek().value != ";" and condition_declarations.declared(self):
                loop = condition_declarations.for_loop(self, start.coord)
                return c_ast.Compound([*(init if isinstance(init, list) else [] if init is None else [init]), loop,
                                       *self.lifetimes.current_cleanup(start.coord)], start.coord)
            if not self._accept(";"):
                condition = expression_sequence(self)
                coord = condition.node.coord
                condition = Expression(self._converted_condition(condition, coord), "bool")
                self._expect(";")
            step = None
            if not self._accept(")"):
                step = self._discarded_expression_sequence()
                self._expect(")")
            self.loop_depth += 1
            self.lifetimes.push_control("loop")
            try:
                body = self._substatement(for_scope=self.scope)
            finally:
                self.lifetimes.pop_control()
                self.loop_depth -= 1
            cleanup = self.lifetimes.current_cleanup(start.coord)
        finally:
            self.lifetimes.leave()
            self.scope = parent
        if self.template_function is not None:
            return Pattern("for", start.coord, children=[init, condition, step, body])
        # A declaration in C's init clause ends with the loop. The compound
        # keeps it in scope for the destructor calls that follow.
        before = init if isinstance(init, list) else [init] if cleanup else []
        loop_init = None if before or isinstance(init, list) else init
        return c_ast.Compound(before + [c_ast.For(loop_init, None if condition is None else condition.node,
                                                  step, body, start.coord)] + cleanup, start.coord)

    def _do_while_statement(self):
        start = self._expect("do")
        self.loop_depth += 1
        self.lifetimes.push_control("loop")
        try:
            body = self._substatement()
        finally:
            self.lifetimes.pop_control()
            self.loop_depth -= 1
        self._expect("while")
        # Unlike while/for, this grammar requires an expression, not a
        # condition-declaration. The body's scope has already ended here.
        condition = self._condition()
        self._expect(";")
        if self.template_function is not None:
            return Pattern("do-while", start.coord, children=[condition, body])
        return c_ast.DoWhile(condition.node, body, start.coord)

    def _condition(self, opening=None):
        """The converted expression in parentheses. `opening` is the `(` if it was taken."""
        if opening is None:
            self._expect("(")
            if self._is_declaration():
                raise CppDiagnostic("cpp.invalid-do-condition",
                                    "do-while requires an expression, not a declaration", self._peek().coord)
        expression = expression_sequence(self)
        self._expect(")")
        coord = expression.node.coord
        from pcc.frontends.cpp.conversion_functions import converted
        expression = converted(self, expression, "bool", coord, direct=True)
        return Expression(self._converted_condition(expression, coord), "bool",
                          constant_fact=converted_fact(self._constant_fact(expression),
                                                       "bool", self.types, coord))

    def _converted_condition(self, expression, coord):
        from pcc.frontends.cpp.class_temporaries import end_value
        return end_value(self, self._convert(expression, "bool", coord, contextual=True), "bool", coord)

    def _constant_condition(self):
        """The contextually converted constant of `if constexpr` ([stmt.if]/2)."""
        if self._is_declaration():
            raise CppDiagnostic("cpp.unsupported.condition-declaration",
                                "a constant condition that declares an object is not implemented", self._peek().coord)
        expression = self._expression()
        self._expect(")")
        if self.template_function is not None and value_dependent(expression):
            return expression
        return self._constant_condition_value(expression)

    def _constant_condition_value(self, expression):
        coord = expression.node.coord
        from pcc.frontends.cpp.conversion_functions import converted
        expression = converted(self, expression, "bool", coord, direct=True)
        self._require_value(expression)
        from pcc.frontends.cpp.lowered_unit import required_fact
        fact = required_fact(self, expression)
        if fact.status != KNOWN or not self.types.integral_operand(expression.dtype):
            raise CppDiagnostic("cpp.unsupported.if-constexpr",
                                "this condition has no modeled constant value: " + fact.reason, coord)
        if fact.value not in (0, 1):
            raise CppDiagnostic("cpp.narrowing-conversion",
                                "if constexpr requires a non-narrowing constant conversion to bool", coord)
        return Expression(expression.node, "bool", constant_fact=known("bool", fact.value, coord))

    def _constant_fact(self, expression):
        fact, address = expression.constant_fact, expression.static_address
        if address is not None and (fact is None or fact.status == UNMODELED) and pointer_type(expression.dtype):
            return pointer(expression.dtype, address if address.kind != "null" else None, expression.node.coord)
        if fact is not None:
            return fact
        return unmodeled(unqualified(expression.dtype),
                         "constant semantics for this expression are not implemented",
                         expression.node.coord)

    def _symbol_constant_fact(self, symbol, coord):
        # Snapshot the already-resolved declaration now. In particular, a read
        # during its own initializer must not acquire a proof retroactively.
        if self.template_function is not None:
            return unmodeled(unqualified(symbol.dtype), "dependent object", coord)
        if symbol.evaluated_value is not None:
            return symbol.evaluated_value  # [expr.const]/2.7.4
        if not (self.types.integral(symbol.dtype) or is_enum_type(symbol.dtype)):
            # [expr.const]/2.7: only an object defined with constexpr can be read.
            if getattr(symbol, "constexpr_object", False) and symbol.constant_fact is not None:
                return symbol.constant_fact
            if (symbol.kind == "value" and not getattr(symbol, "constexpr_object", False)
                    and (pointer_type(symbol.dtype) or self.types.arithmetic_operand(symbol.dtype))):
                return not_constant(unqualified(symbol.dtype), "read of an object that is not constexpr", coord)
            return unmodeled(unqualified(symbol.dtype), "dependent or non-integral object", coord)
        if not isinstance(symbol.dtype, ConstType):
            return not_constant(unqualified(symbol.dtype), "read of a non-const integral object", coord)
        if not symbol.initialization_complete:
            return not_constant(unqualified(symbol.dtype), "const object has no preceding completed initialization", coord)
        if symbol.constant_fact is None:
            return unmodeled(unqualified(symbol.dtype), "const initialization proof is unavailable", coord)
        return symbol.constant_fact

    def _substatement(self, for_scope=None):
        # C++ selection/iteration substatements have block scope even without
        # braces. In particular an unbraced declaration must not leak its name.
        parent = self.scope
        self.scope = Scope(parent)
        if for_scope is not None:
            self.scope.forbidden_redeclarations = frozenset(for_scope.names)
        coord = self._peek().coord
        self.lifetimes.enter()
        try:
            statement = (self._block(new_scope=False)
                         if for_scope is not None and self._peek().value == "{"
                         else self._statement())
            cleanup = self.lifetimes.current_cleanup(coord)
        finally:
            self.lifetimes.leave()
            self.scope = parent
        if statement is None:
            return Pattern("empty", coord) if self.template_function is not None else c_ast.EmptyStatement(coord)
        if isinstance(statement, list):
            return c_ast.Compound(statement + cleanup, coord)
        if cleanup:
            return c_ast.Compound([statement] + cleanup, coord)
        return statement

    def _check_object_type(self, dtype, coord, initialized=False):
        from pcc.frontends.cpp.function_pointers import require_object
        from pcc.frontends.cpp.virtual_functions import require_concrete
        require_object(self, dtype, coord)
        element = dtype
        while array_type(element):
            element = element.element
        if array_type(dtype) and is_class_type(element):
            from pcc.frontends.cpp.arrays import require_trivial_record_array
            require_complete(element, coord)
            require_concrete(element, coord)
            require_trivial_record_array(dtype, coord, initialized, allow_constructed=self.template_function is None)
        require_complete_array(dtype, coord)
        require_complete(dtype, coord)
        require_concrete(element, coord)
        if is_enum_type(dtype) and not unqualified(dtype).complete:
            raise CppDiagnostic("cpp.incomplete-enum", "an object requires a complete enum type", coord)
        if unqualified(dtype) == "void":
            raise CppDiagnostic("cpp.invalid-object-type", "an object cannot have type void", coord)

    def _return_statement(self, expression, coord):
        if self.current_function is not None and self.current_function.deduced_result is not None:
            deduced_results.settle(self, expression, coord)
        if getattr(self, 'class_result_projection', None) is not None:
            from pcc.frontends.cpp.class_result_frontend import finish_return
            return finish_return(self, expression, coord)
        if getattr(self.member_function, "destructor", False) and expression is not None:
            raise CppDiagnostic("cpp.destructor-return-value", "destructors cannot return an expression", coord)
        if getattr(self.member_function, "constructor", False) and expression is not None:
            raise CppDiagnostic("cpp.constructor-return-value", "constructors cannot return an expression", coord)
        result_type = unqualified(self.return_type)
        class_reference_result = (isinstance(result_type, ReferenceType)
                                  and is_class_type(result_type.referent))
        if class_reference_result:
            from pcc.frontends.cpp.references import check_result, ordinary_class_result_context
            check_result(result_type, coord, allow_class=ordinary_class_result_context(self))
        if expression is None:
            if not dependent(result_type) and result_type != "void":
                raise CppDiagnostic("cpp.return-value-required",
                                    "non-void function requires a return expression", coord)
        else:
            from pcc.frontends.cpp.class_values import available
            if contains_function(result_type):
                from pcc.frontends.cpp.function_pointers import select
                expression = select(self, expression, result_type, coord)
            if self.template_function is None and not isinstance(result_type, ReferenceType):
                from pcc.frontends.cpp.conversion_functions import converted
                expression = converted(self, expression, result_type, coord)
                if is_class_type(result_type):
                    from pcc.frontends.cpp.class_result_objects import as_rvalue
                    expression = as_rvalue(self, expression, result_type, coord)
            from pcc.frontends.cpp.empty_values import returned
            class_result = class_reference_result or available(self, result_type) or returned(self, result_type)
            self._require_value(expression, allow_void=True, allow_class=class_result,
                                object_address=class_result)
            if not dependent(result_type) and not dependent(expression.dtype):
                if result_type == "void" and unqualified(expression.dtype) != "void":
                    raise CppDiagnostic("cpp.return-value-in-void",
                                        "void function cannot return a non-void expression", coord)
                if result_type != "void" and unqualified(expression.dtype) == "void":
                    raise CppDiagnostic("cpp.return-void-expression",
                                        "non-void function cannot return a void expression", coord)
        if self.template_function is not None:
            if expression is not None and expression.dtype != "void" and self.return_type != "void":
                if (not isinstance(self.return_type, ReferenceType)
                        or not dependent(self.return_type) and not dependent(expression.dtype)):
                    self._convert(expression, self.return_type, coord)
            return Pattern("return", coord, children=[] if expression is None else [expression])
        if expression is None:
            return self.lifetimes.return_statement(self, None, coord)
        if class_reference_result:
            from pcc.frontends.cpp.references import bind
            address = bind(self, expression, result_type, coord, allow_class=True)
            return self.lifetimes.return_statement(self, address, coord)
        if class_result:
            from pcc.frontends.cpp.empty_values import initializer
            copied = initializer(self, expression, result_type)
            if copied is not None:
                return self.lifetimes.return_statement(self, copied, coord)
        if result_type == "void":
            # Existing C lowering evaluates node.expr before ret void. Keep the
            # checked void expression intact so calls and other effects survive.
            return self.lifetimes.return_statement(self, expression.node, coord)
        return self.lifetimes.return_statement(self, self._convert(expression, self.return_type, coord), coord)

    def _require_value(self, expression, allow_void=False, allow_class=False, object_address=False):
        if not allow_class:
            reject_pending('scalar value', None, expression)
        if not object_address:
            self._check_extended_value_type(expression.dtype, expression.node)
        if contains_function(expression.dtype):
            from pcc.frontends.cpp.function_pointers import require_value
            require_value(self, expression.dtype, expression.node.coord)
        if is_class_type(expression.dtype) and not allow_class:
            raise CppDiagnostic("cpp.unsupported.class-values",
                                "class value/materialization semantics are not implemented", expression.node.coord)
        if unqualified(expression.dtype) == "void" and not allow_void:
            raise CppDiagnostic("cpp.void-value", "void expression has no value", expression.node.coord)
        if expression.symbol is not None and expression.symbol.kind == "function":
            self._unsupported(self._peek(), "function-to-pointer conversion")

    def _expression(self, template_argument=False, assignment=True):
        if self._peek().value == "throw":
            from pcc.frontends.cpp.exceptions import throw_expression
            return throw_expression(self)
        lhs = self._binary(1, template_argument=template_argument)
        question = self._accept('?')
        if question:
            from pcc.frontends.cpp.conditional_expressions import conditional_expression
            from pcc.frontends.cpp.constant_calls import reached
            skipped = self.constant_skipped
            try:
                self.constant_skipped = skipped + (not reached(lhs, True))
                consequent = expression_sequence(self, template_argument=template_argument)
                self._expect(':')
                self.constant_skipped = skipped + (not reached(lhs, False))
                alternative = self._expression(template_argument=template_argument)
            finally:
                self.constant_skipped = skipped
            return conditional_expression(self, lhs, consequent, alternative, question.coord)
        if not assignment:
            return lhs
        if self._peek().value in ("+=", "-=", "*=", "/=", "%=", "<<=", ">>=",
                                  "&=", "^=", "|="):
            assignment = self.cursor.take()
            if self._peek().value == "{" and is_class_type(lhs.dtype):
                from pcc.frontends.cpp.braced_lists import parse_argument
                rhs = parse_argument(self)  # [expr.ass]/9: the argument of the operator function
            else:
                rhs = self._expression(template_argument=template_argument)
            return self._compound_assignment_expression(assignment.value[:-1], lhs, rhs, assignment.coord)
        assignment = self._accept("=")
        if assignment:
            if self._peek().value == "{":
                from pcc.frontends.cpp.class_values import assign_list
                return assign_list(self, lhs, assignment.coord)
            rhs = self._expression(template_argument=template_argument)
            return self._assignment_expression(lhs, rhs, assignment.coord)
        return lhs

    def _compound_assignment_expression(self, operator, lhs, rhs, coord):
        if array_type(lhs.dtype):
            raise CppDiagnostic("cpp.array-not-assignable", "builtin array assignment is not permitted", coord)
        if is_class_type(lhs.dtype) or is_class_type(rhs.dtype):
            from pcc.frontends.cpp.operators import call
            called = call(self, operator + "=", (lhs, rhs), coord)
            if called is not None:
                return called
            if not is_class_type(lhs.dtype):
                from pcc.frontends.cpp.conversion_functions import operand
                rhs = operand(self, rhs, coord)
            if is_class_type(lhs.dtype) or is_class_type(rhs.dtype):
                raise CppDiagnostic("cpp.unsupported.class-assignment", "class compound assignment requires operator lookup", coord)
        elif is_enum_type(lhs.dtype) or is_enum_type(rhs.dtype):
            from pcc.frontends.cpp.operators import enumeration_call
            called = enumeration_call(self, operator + "=", (lhs, rhs), coord)
            if called is not None:
                return called
        from pcc.frontends.cpp.assignment_results import lvalue
        lhs = lvalue(self, lhs, coord)
        if not lhs.lvalue:
            raise CppDiagnostic("cpp.not-lvalue", "compound assignment requires an lvalue", coord)
        if isinstance(lhs.dtype, ConstType):
            raise CppDiagnostic("cpp.const-assignment", "compound assignment requires a modifiable lvalue", coord)
        self._require_value(rhs)
        rhs = self._decay_array(rhs)
        dtype = unqualified(lhs.dtype)
        pointer = pointer_type(dtype)
        if pointer:
            if operator not in ("+", "-") or not self.types.integral_operand(rhs.dtype):
                raise CppDiagnostic("cpp.invalid-operands", "pointer compound assignment requires += or -= and an integral offset", coord)
            if unqualified(dtype.pointee) == "void":
                raise CppDiagnostic("cpp.invalid-operands", "pointer arithmetic requires a complete object type", coord)
            require_complete(dtype.pointee, coord)
            require_complete_array(dtype.pointee, coord)
            if is_enum_type(dtype.pointee) and not unqualified(dtype.pointee).complete:
                raise CppDiagnostic("cpp.incomplete-enum", "pointer arithmetic requires a complete enum", coord)
        if self.template_function is not None:
            # Type checking at definition when possible, then instance-local
            # replay. Do not lower dependent operations into mixed C/Pattern IR.
            result = self._binary_expression(operator, lhs, rhs, coord)
            self._convert(result, dtype, coord)
            return Expression(Pattern("compound-assignment", coord, operator, [lhs, rhs]), dtype, True)
        # [expr.ass] sequences RHS before LHS and evaluates LHS only once.
        # Retain that order independently of C's assignment operand policy.
        # The final address (not a copied value) preserves C++'s lvalue result.
        rhs_name = self._fresh_projection_name("__pcc_cpp_compound_rhs_")
        ptr_name = self._fresh_projection_name("__pcc_cpp_compound_ptr_")
        rhs_type = self.types.promote(rhs.dtype) if pointer else unqualified(rhs.dtype)
        rhs_decl = self._decl(rhs_name, rhs_type, coord, self._convert(rhs, rhs_type, coord))
        if lhs.bit_field:
            self._convert(self._binary_expression(operator, lhs, rhs, coord), dtype, coord)
            from pcc.frontends.cpp.bit_fields import update as update_bit_field
            return update_bit_field(self, lhs, lambda node: c_ast.StmtExpr(c_ast.Compound([rhs_decl, c_ast.Assignment(
                operator + "=", node, c_ast.ID(rhs_name, coord), coord)], coord), coord), coord)
        address = (lhs.node.expr if isinstance(lhs.node, c_ast.UnaryOp) and lhs.node.op == "*"
                   else c_ast.UnaryOp("&", lhs.node, coord))
        ptr_decl = self._decl(ptr_name, PointerType(dtype), coord, address)
        pointer_node = c_ast.ID(ptr_name, coord)
        object_node = c_ast.UnaryOp("*", pointer_node, coord)
        left_value = Expression(object_node, dtype, True)
        # A constant operand of a vector need not fit in the elements by its type.
        right_value = Expression(c_ast.ID(rhs_name, coord), rhs_type,
                                 constant_fact=self._constant_fact(rhs) if vector_type(dtype) else None)
        if pointer:
            result = Expression(c_ast.BinaryOp(operator, object_node, right_value.node, coord), dtype)
        else:
            result = self._binary_expression(operator, left_value, right_value, coord)
        update = c_ast.Assignment("=", object_node, self._convert(result, dtype, coord), coord)
        body = c_ast.StmtExpr(c_ast.Compound([rhs_decl, ptr_decl, update, pointer_node], coord), coord)
        return Expression(c_ast.UnaryOp("*", body, coord), dtype, True,
                          constant_fact=not_constant(dtype, "modification of a runtime object", coord))

    def _assignment_expression(self, lhs, rhs, coord):
        if array_type(lhs.dtype):
            raise CppDiagnostic("cpp.array-not-assignable", "builtin array assignment is not permitted", coord)
        if not is_class_type(lhs.dtype):
            from pcc.frontends.cpp.conversion_functions import converted as convert_class
            rhs = convert_class(self, rhs, unqualified(lhs.dtype), coord)
        if is_class_type(lhs.dtype) or is_class_type(rhs.dtype):
            if is_class_type(lhs.dtype) and unqualified(lhs.dtype).closure is not None:
                raise CppDiagnostic('cpp.deleted-function', 'C++17 closure copy assignment is deleted', coord)
            from pcc.frontends.cpp.class_values import assign
            assigned = assign(self, lhs, rhs, coord)
            if assigned is None:
                raise CppDiagnostic("cpp.unsupported.class-assignment", "class copy/move assignment is not implemented", coord)
            return assigned
        reject_pending('assignment', coord, rhs)
        from pcc.frontends.cpp.assignment_results import lvalue, record
        lhs = lvalue(self, lhs, coord)
        if not lhs.lvalue:
            raise CppDiagnostic("cpp.not-lvalue", "assignment requires an lvalue", coord)
        if isinstance(lhs.dtype, ConstType):
            raise CppDiagnostic("cpp.const-assignment", "assignment requires a modifiable lvalue", coord)
        converted = self._convert(rhs, lhs.dtype, coord)
        # Assignment is an lvalue in C++; uses requiring that C difference
        # remain explicitly rejected, including within template patterns.
        if self.template_function is not None:
            return Expression(Pattern("assignment", coord, children=[lhs, rhs]), lhs.dtype,
                              assignment_result=True)
        if not isinstance(lhs.node, c_ast.ID):
            # C++17 sequences RHS before LHS; the shared C Assignment emitter
            # is allowed to evaluate its LHS first. Materialize the converted
            # RHS once in an owned statement-expression scope, then evaluate
            # the lvalue exactly once. This does not alter C's policy or inject
            # a runtime helper. Only builtin scalar/pointer values enter here.
            name = "__pcc_cpp_assignment_" + str(self.assignment_index)
            self.assignment_index += 1
            temporary = self._decl(name, unqualified(lhs.dtype), coord, converted)
            assignment = c_ast.Assignment("=", lhs.node, c_ast.ID(name, coord), coord)
            node = c_ast.StmtExpr(c_ast.Compound([temporary, assignment], coord), coord)
        else:
            node = c_ast.Assignment("=", lhs.node, converted, coord)
        result = Expression(node, lhs.dtype, assignment_result=True,
                            constant_fact=not_constant(unqualified(lhs.dtype),
                                                       "modification of a runtime object", coord))
        result.bit_field = getattr(lhs, "bit_field", False)
        return record(result, lhs, converted)

    def _binary(self, minimum, template_argument=False):
        lhs = self._unary()
        from pcc.frontends.cpp.member_pointers import bind, operator_ahead
        while operator_ahead(self):
            lhs = bind(self, lhs, self._peek().coord)
        while _BINARY_PRECEDENCE.get(self._peek().value, 0) >= minimum:
            # [temp.names]: an unparenthesized > closes a template argument;
            # parentheses/call arguments enter their own expression grammar.
            if template_argument and self._peek().value in (">", ">>"):
                break
            token = self.cursor.take()
            skipped = self.constant_skipped
            if token.value in ("&&", "||"):
                from pcc.frontends.cpp.constant_calls import reached
                self.constant_skipped += not reached(lhs, token.value == "&&")
            try:
                rhs = self._binary(_BINARY_PRECEDENCE[token.value] + 1, template_argument)
            finally:
                self.constant_skipped = skipped
            lhs = self._binary_expression(token.value, lhs, rhs, token.coord)
        return lhs

    def _pointer_additive_expression(self, operator, lhs, rhs, coord):
        """[expr.add] runtime pointer offsets with preserved typed row stride."""
        left, right = unqualified(lhs.dtype), unqualified(rhs.dtype)
        if self.template_function is not None and (dependent(left) or dependent(right)):
            # The substituted operand can change offset into pointer difference
            # or an invalid operation. Do not guess its result type yet.
            return Expression(Pattern("binary", coord, operator, [lhs, rhs]), None)
        left_pointer, right_pointer = pointer_type(left), pointer_type(right)
        if left_pointer and right_pointer:
            if operator == "-":
                return self._pointer_difference_expression(lhs, rhs, coord)
            raise CppDiagnostic("cpp.invalid-operands", "two pointers cannot be added", coord)
        if left_pointer:
            dtype, offset = left, rhs
        elif right_pointer and operator == "+":
            dtype, offset = right, lhs
        else:
            raise CppDiagnostic("cpp.invalid-operands",
                                "pointer offset requires a pointer and an integral operand", coord)
        pointee = unqualified(dtype.pointee)
        if pointee == "void" or function_type(pointee):
            raise CppDiagnostic("cpp.invalid-operands",
                                "pointer offset requires a complete object pointee", coord)
        require_complete(pointee, coord)
        require_complete_array(pointee, coord)
        if is_enum_type(pointee) and not pointee.complete:
            raise CppDiagnostic("cpp.incomplete-enum", "pointer offset requires a complete enum", coord)
        if not dependent(offset.dtype) and not self.types.integral_operand(offset.dtype):
            raise CppDiagnostic("cpp.invalid-operands",
                                "pointer offset requires an integral or unscoped enum operand", coord)
        if self.template_function is not None:
            # Retain original operands for instance-local type checking and
            # replay. Never mix typed C locals into a template Pattern tree.
            return Expression(Pattern("binary", coord, operator, [lhs, rhs]), dtype)
        if dependent(offset.dtype):
            raise CppDiagnostic("cpp.unsupported.pointer-templates",
                                "dependent pointer offset requires template instantiation", coord)
        offset_type = self.types.promote(offset.dtype)
        left_type, right_type = (dtype, offset_type) if left_pointer else (offset_type, dtype)
        left_name = self._fresh_projection_name("__pcc_cpp_offset_l_")
        right_name = self._fresh_projection_name("__pcc_cpp_offset_r_")
        declarations = [self._decl(left_name, left_type, coord, self._convert(lhs, left_type, coord)),
                        self._decl(right_name, right_type, coord, self._convert(rhs, right_type, coord))]
        # Additive operands have no required relative ordering; this chooses
        # one permitted evaluation order, once each. Typed locals also restore
        # array pointees erased by a generic C formal/result projection.
        value = c_ast.BinaryOp(operator, c_ast.ID(left_name, coord), c_ast.ID(right_name, coord), coord)
        node = c_ast.StmtExpr(c_ast.Compound(declarations + [value], coord), coord)
        return Expression(node, dtype, constant_fact=operands_fact(
            dtype, (lhs.constant_fact, rhs.constant_fact),
            "pointer offset constant-expression proof is not implemented", coord))

    def _pointer_difference_expression(self, lhs, rhs, coord):
        """[expr.add] signed element distance, with target ptrdiff_t identity."""
        left, right = unqualified(lhs.dtype), unqualified(rhs.dtype)
        pointee = unqualified(left.pointee)
        if (pointee != unqualified(right.pointee)
                or pointee == "void" or function_type(pointee)):
            raise CppDiagnostic("cpp.invalid-operands",
                                "pointer difference requires the same complete object pointee", coord)
        require_complete_array(pointee, coord)
        leaf = pointee
        while array_type(leaf):
            leaf = unqualified(leaf.element)
        require_complete(leaf, coord)
        if is_enum_type(leaf) and not leaf.complete:
            raise CppDiagnostic("cpp.incomplete-enum", "pointer difference requires a complete enum", coord)
        dtype = c_ptrdiff_type_name(self.types.target_triple)
        if self.template_function is not None:
            return Expression(Pattern("binary", coord, "-", [lhs, rhs]), dtype)
        left_name = self._fresh_projection_name("__pcc_cpp_difference_l_")
        right_name = self._fresh_projection_name("__pcc_cpp_difference_r_")
        declarations = [
            self._decl(left_name, left, coord, self._convert(lhs, left, coord)),
            self._decl(right_name, right, coord, self._convert(rhs, right, coord)),
        ]
        # Preserve both typed pointees through formal/result array erasure.
        # C lowering already owns signed byte subtraction and element stride.
        # Additive operands may be evaluated in either order, exactly once.
        value = c_ast.BinaryOp("-", c_ast.ID(left_name, coord),
                              c_ast.ID(right_name, coord), coord)
        node = c_ast.StmtExpr(c_ast.Compound(declarations + [value], coord), coord)
        return Expression(node, dtype, constant_fact=operands_fact(
            dtype, (lhs.constant_fact, rhs.constant_fact),
            "pointer difference constant-expression proof is not implemented", coord))

    def _binary_expression(self, operator, lhs, rhs, coord):
        lhs, rhs = self._decay_array(lhs), self._decay_array(rhs)
        if is_class_type(lhs.dtype) or is_class_type(rhs.dtype):
            from pcc.frontends.cpp.operators import call
            called = call(self, operator, (lhs, rhs), coord)
            if called is not None:
                return called
            from pcc.frontends.cpp.conversion_functions import converted, operand
            if operator not in ("&&", "||"):
                operands = lhs, rhs
                lhs, rhs = operand(self, lhs, coord), operand(self, rhs, coord)
                if is_class_type(lhs.dtype) or is_class_type(rhs.dtype):
                    from pcc.frontends.cpp.operators import reject_without_candidate
                    reject_without_candidate(self, operator, operands, coord)
                    raise CppDiagnostic("cpp.unsupported.class-operators", "class operator lookup/conversion is not implemented", coord)
            else:
                # Keep both conversions inside the short-circuit expression.
                # A skipped right operand must not execute its conversion.
                lhs = converted(self, lhs, "bool", coord, direct=True)
                rhs = converted(self, rhs, "bool", coord, direct=True)
        elif is_enum_type(lhs.dtype) or is_enum_type(rhs.dtype):
            from pcc.frontends.cpp.operators import enumeration_call
            called = enumeration_call(self, operator, (lhs, rhs), coord)
            if called is not None:
                return called
        reject_pending('binary operator', coord, lhs, rhs)
        if lhs.bit_field or rhs.bit_field:
            from pcc.frontends.cpp.bit_fields import promoted
            lhs, rhs = promoted(self, lhs, coord), promoted(self, rhs, coord)
        if operator == "<=>":
            from pcc.frontends.cpp.three_way_comparisons import compare
            return compare(self, lhs, rhs, coord)
        self._require_value(lhs)
        self._require_value(rhs)
        left, right = unqualified(lhs.dtype), unqualified(rhs.dtype)
        if (vector_type(left) or vector_type(right)) and self.template_function is None:
            return vector_types.binary(self, operator, lhs, rhs, coord)
        if member_pointer_type(left) or member_pointer_type(right):
            from pcc.frontends.cpp import member_pointers
            if operator not in ("&&", "||"):
                return member_pointers.binary(self, operator, lhs, rhs, coord)
            lhs, rhs = (member_pointers.tested(self, side, coord) if member_pointer_type(side.dtype) else side
                        for side in (lhs, rhs))
            left, right = unqualified(lhs.dtype), unqualified(rhs.dtype)
        if any(is_enum_type(t) and t.scoped for t in (left, right)):
            if self.template_function is not None:
                raise CppDiagnostic("cpp.unsupported.enum-templates",
                                    "scoped enum operations need typed template Pattern support", coord)
            if left is not right or operator not in _COMPARISONS:
                raise CppDiagnostic("cpp.invalid-operands",
                                    "scoped enums require same-type comparison operands", coord)
            node = c_ast.BinaryOp(operator, lhs.node, rhs.node, coord)
            node = self._convert(Expression(node, "int"), "bool", coord)
            a = converted_fact(self._constant_fact(lhs), left.underlying, self.types,
                               coord, allow_scoped=True)
            b = converted_fact(self._constant_fact(rhs), left.underlying, self.types,
                               coord, allow_scoped=True)
            return Expression(node, "bool", constant_fact=binary_fact(
                operator, a, b, left.underlying, left.underlying, "bool", self.types, coord,
            ))
        operand_type = None
        dtype = None
        logical = operator in ("&&", "||")
        comparison = operator in _COMPARISONS
        shift = operator in ("<<", ">>")
        pointer_operands = any(pointer_type(e.dtype) or unqualified(e.dtype) == "nullptr" for e in (lhs, rhs))
        if pointer_operands and not logical:
            if operator in ("+", "-"):
                return self._pointer_additive_expression(operator, lhs, rhs, coord)
            if operator not in _COMPARISONS:
                raise CppDiagnostic("cpp.unsupported.pointer-operators",
                                    "this pointer operator is not implemented", coord)
            if operator not in ("==", "!="):
                # [expr.rel] permits pointer/qualification conversions only
                # when both operands are pointers. Equality's null pointer
                # constant conversions do not apply to relational operators.
                if any(not dependent(e.dtype) and not pointer_type(e.dtype)
                       for e in (lhs, rhs)):
                    raise CppDiagnostic("cpp.invalid-operands",
                                        "pointer ordering requires two pointer operands", coord)
            if self.template_function is not None:
                if not dependent(lhs.dtype) and not dependent(rhs.dtype):
                    self._composite_pointer_type(lhs, rhs, coord)
                return Expression(Pattern("binary", coord, operator, [lhs, rhs]), "bool")
            operand_type = self._composite_pointer_type(lhs, rhs, coord)
            node = c_ast.BinaryOp(operator, self._convert(lhs, operand_type, coord),
                                  self._convert(rhs, operand_type, coord), coord)
            facts = self._constant_fact(lhs), self._constant_fact(rhs)
            return Expression(
                self._convert(Expression(node, "int"), "bool", coord), "bool",
                constant_fact=(pointer_equality_fact(operator, *facts, operand_type, coord) if operator in ("==", "!=")
                               else operands_fact("bool", facts, "the order of pointers is not modeled", coord)))
        if not dependent(lhs.dtype) and not dependent(rhs.dtype):
            if operator in ("%", "&", "|", "^", "<<", ">>") and not (
                    self.types.integral_operand(lhs.dtype) and self.types.integral_operand(rhs.dtype)):
                raise CppDiagnostic("cpp.invalid-operands", "operator requires integral operands", coord)
            if logical:
                operand_type = "bool"
            elif shift:
                operand_type = self.types.promote(lhs.dtype)
            else:
                operand_type = self.types.common(lhs.dtype, rhs.dtype)
            dtype = "bool" if logical or comparison else operand_type
        rhs_type = self.types.promote(rhs.dtype) if shift and not dependent(rhs.dtype) else operand_type
        if self.template_function is not None:
            fact = (None if dependent(dtype) else binary_fact(
                operator, self._constant_fact(lhs), self._constant_fact(rhs),
                operand_type, rhs_type, dtype, self.types, coord))
            return Expression(Pattern("binary", coord, operator, [lhs, rhs]), dtype, constant_fact=fact)
        node = c_ast.BinaryOp(operator, self._convert(lhs, operand_type, coord, contextual=logical),
                              self._convert(rhs, rhs_type, coord, contextual=logical), coord)
        if logical or comparison:
            # C comparisons/logical operators yield int; C++ yields bool. Keep
            # the bool projection explicit for overloads and following C ops.
            node = self._convert(Expression(node, "int"), "bool", coord)
        return Expression(node, dtype, constant_fact=binary_fact(
            operator, self._constant_fact(lhs), self._constant_fact(rhs),
            operand_type, rhs_type, dtype, self.types, coord,
        ))

    def _composite_pointer_type(self, lhs, rhs, coord):
        first, second = unqualified(lhs.dtype), unqualified(rhs.dtype)
        first_null = first == "nullptr" or lhs.null_pointer
        second_null = second == "nullptr" or rhs.null_pointer
        if isinstance(first, PointerType) and second_null:
            return first
        if isinstance(second, PointerType) and first_null:
            return second
        if first_null and second_null:
            return PointerType("void")
        if isinstance(first, PointerType) and isinstance(second, PointerType):
            composite = composite_qualified_pointer(first, second)
            if composite is not None:
                return composite
            a, b = unqualified(first.pointee), unqualified(second.pointee)
            # [expr.type] The composite pointer to related class types
            # points to their base, with the qualifiers of both operands.
            # _convert checks accessibility on the actual conversion.
            from pcc.frontends.cpp.inheritance import derived_to_base
            if derived_to_base(a, b):
                a = b
            elif derived_to_base(b, a):
                b = a
            if a == b or "void" in (a, b):
                pointee = "void" if "void" in (a, b) else a
                if const_qualified(first.pointee) or const_qualified(second.pointee):
                    pointee = qualify_const(pointee)
                return PointerType(pointee)
        raise CppDiagnostic("cpp.invalid-operands", "incompatible operands for pointer comparison", coord)

    def _c_style_cast_ahead(self):
        if self._peek().value != "(":
            return False
        with self.cursor.tentative():
            self.cursor.take()
            if not self._is_type(self._peek()):
                return False
            from pcc.frontends.cpp.cstyle_casts import pointer_type_id
            try:
                pointer_type_id(self, self._type())
            except CppDiagnostic:
                return False
            # A type-id must finish here: (int(42)) is instead a parenthesized
            # functional conversion. A shadowing value is never re-found as a
            # typedef by this tentative ordinary-name lookup.
            return self._peek().value == ")"

    def _void_zero(self, coord):
        """`(void)0`, which gives an expression no value."""
        return c_ast.Cast(c_ast.Typename(None, [], self._scalar_type(None, "void", coord), coord),
                          c_ast.Constant("int", "0", coord), coord)

    def _explicit_arithmetic_cast(self, dtype, expression, coord, style):
        if is_class_type(unqualified(dtype)) and self.template_function is None:
            from pcc.frontends.cpp.class_values import explicit_conversion
            return explicit_conversion(self, dtype, expression, coord)
        if unqualified(dtype) == "void" and pending_node(expression.node) and self.template_function is None:
            # [expr.static.cast]/6: the temporary object lives until the end of the full-expression.
            from pcc.frontends.cpp.class_temporaries import through_object
            return through_object(self, expression, coord, lambda held: Expression(self._void_zero(coord), "void"))
        reject_pending('explicit cast', coord, expression)
        target, source = unqualified(dtype), unqualified(expression.dtype)
        feature = "static-cast" if style == "static_cast" else "c-style-cast"
        if dependent(target) or dependent(source):
            raise CppDiagnostic("cpp.unsupported." + feature,
                                "dependent explicit casts require additional template conversion semantics", coord)
        if is_class_type(source) and target != "void":
            from pcc.frontends.cpp.conversion_functions import explicit
            converted = explicit(self, expression, target, coord)
            if converted is not None:
                return converted
        if is_class_type(source) and target == "void" and self.template_function is None:
            # [expr.static.cast]/6: a discarded-value expression, which copies no object.
            node = c_ast.ExprList([self._full_discarded_node(expression), self._void_zero(coord)], coord)
            return Expression(node, "void")
        if is_class_type(target) or is_class_type(source):
            raise CppDiagnostic("cpp.unsupported.class-conversions",
                                "explicit class conversions require constructor/conversion lookup", coord)
        if source == "void" and target != "void":
            self._require_value(expression)
        if (member_pointer_type(target) or member_pointer_type(source) and target != "void") and (
                self.template_function is None):
            from pcc.frontends.cpp.member_pointers import cast as cast_member_pointer
            return cast_member_pointer(self, target, expression, coord, style)
        if style == "static_cast" and pointer_type(target):
            from pcc.frontends.cpp.static_casts import convert_pointer
            return convert_pointer(self, target, expression, coord)
        if (style == "C-style" and not self.parsing_template and self.template_function is None
                and not self.instantiating_template):
            from pcc.frontends.cpp.cstyle_casts import convert as convert_pointer
            converted = convert_pointer(self, target, expression, coord)
            if converted is not None:
                return converted
        if (vector_type(target) or vector_type(source)) and target != "void" and self.template_function is None:
            return vector_types.cast(self, target, expression, coord)
        same_enum = is_enum_type(target) and source is target
        if is_enum_type(target) and not same_enum:
            from pcc.frontends.cpp.enums import convert as convert_enum
            return convert_enum(self, target, expression, coord)
        if target != "void" and not (same_enum or
                self.types.arithmetic_operand(target)
                and (self.types.arithmetic_operand(source) or is_enum_type(source))):
            raise CppDiagnostic("cpp.unsupported." + feature,
                                "explicit pointer/reference/representation casts are not implemented", coord)
        node = self._convert(expression, target, coord, force=True)
        return Expression(node, target, constant_fact=converted_fact(
            self._constant_fact(expression), target, self.types, coord, allow_scoped=True,
        ))

    def _sizeof_type_id_ahead(self):
        if self._peek().value != "(":
            return False
        with self.cursor.tentative():
            self.cursor.take()
            if not self._is_type(self._peek()) or conversion_ahead(self) is not None:
                return False
            requires_type = self._peek().value == "typename"
            try:
                self._type(check_lowering=False)
            except CppDiagnostic as error:
                # In sizeof(C<T>::member), lookup may find a value. Let
                # the unevaluated expression path perform access checks.
                if error.code == "cpp.template-member-not-type" and not requires_type:
                    return False
                raise
            from pcc.frontends.cpp.member_pointers import ahead as member_pointer_ahead
            if self._peek().value != "(":
                return self._peek().value in (")", "*", "&", "&&", "[") or member_pointer_ahead(self)
            # Distinguish sizeof(int(42)) and sizeof(S().m), whose operands are expressions, from
            # sizeof(int()) / sizeof(int(*)(int)) (actual function type-ids).
            opening = self.cursor.position
            while self._peek().value == "(":
                self.cursor.take()
            if self._peek().value in ("*", "&", "&&"):
                while self._peek().value in ("*", "&", "&&", "const", "volatile"):
                    self.cursor.take()
                return self._peek().value in (")", "[", "(") or member_pointer_ahead(self)
            if self._peek().value == "[" or member_pointer_ahead(self):
                return True
            while self._peek().value == ")" or self._is_type(self._peek()):
                self.cursor.position = opening = balanced_end(self.cursor.tokens, opening)
                if self._peek().value != "(":
                    return self._peek().value in (")", "[", "const", "volatile", "&", "&&", "noexcept")
                self.cursor.take()
            return False

    def _sizeof_parameter_syntax(self):
        # Function types will be rejected by sizeof Sema, but parse their
        # parameter declarations in an isolated scope instead of discarding
        # syntax or installing names in the surrounding source scope.
        parent = self.scope
        self.scope = Scope(parent, kind="function")
        try:
            return self._parameter_clause()
        finally:
            self.scope = parent

    def _sizeof_type_id(self):
        dtype = self._type(check_lowering=False)
        declaration = self._type_declarator().parse_abstract()
        chunks = declaration.chunks
        if any(chunk.kind in ("function", "member-pointer") for chunk in chunks):
            if chunks[0].kind == "function":
                raise CppDiagnostic("cpp.invalid-sizeof", "sizeof cannot apply to a function type", declaration.coord)
            return self._alias_declarator_type(declaration, dtype)
        check_reference_chunks(chunks)
        for chunk in reversed(chunks):
            if chunk.kind == "array":
                dtype = make_array_type(dtype, chunk.bound, self.types, chunk.coord, allow_class_element=True)
            elif chunk.kind == "pointer":
                dtype = self._pointer(dtype, chunk.token, chunk.qualifiers, allow_template_type_id=True)
            else:
                if chunk.kind == 'lvalue-reference' and self.parsing_template:
                    from pcc.frontends.cpp.references import lvalue_reference
                    dtype = lvalue_reference(dtype, chunk.coord)
                else:
                    dtype = self._reference(dtype, chunk.token)
        return dtype

    def _sizeof_expression(self, token):
        from pcc.frontends.cpp.size_queries import sizeof_type
        if self._peek().value == "...":
            raise CppDiagnostic("cpp.unsupported.sizeof-packs", "sizeof... requires parameter pack semantics", token.coord)
        self.unevaluated_depth += 1
        try:
            expression = None
            if self._sizeof_type_id_ahead():
                self._expect("(")
                dtype = self._sizeof_type_id()
                self._expect(")")
            else:
                expression = self._unary()
                if getattr(expression, "bit_field", False):
                    raise CppDiagnostic("cpp.invalid-sizeof", "sizeof cannot apply to a bit-field", token.coord)
                if expression.symbol is not None and expression.symbol.kind == "function":
                    raise CppDiagnostic("cpp.invalid-sizeof", "sizeof cannot apply to a function or overload set", token.coord)
                dtype = expression.dtype
            if self.template_function is not None and dependent(dtype):
                result_type = c_size_type_name(self.types.target_triple)
                return Expression(Pattern('sizeof', token.coord, dtype,
                                          [] if expression is None else [expression]), result_type,
                                  constant_fact=unmodeled(result_type, 'dependent sizeof', token.coord))
            size = sizeof_type(dtype, self.types, token.coord)
        finally:
            self.unevaluated_depth -= 1
        # Only a typed target-sized constant reaches C lowering. No operand
        # AST, object address, call, load, temporary or side effect is emitted.
        return self._sizeof_result(size, token.coord)

    def _sizeof_result(self, size, coord):
        result_type = c_size_type_name(self.types.target_triple)
        literal = self._literal('int', str(size) + 'ULL', 'unsigned long long', coord, size)
        return Expression(self._convert(literal, result_type, coord, force=True), result_type,
                          constant_fact=known(result_type, size, coord))

    def _unary(self, address_operand=False):
        token = self._peek()
        from pcc.frontends.cpp.allocation import (
            global_delete_ahead, global_new_ahead, parse_delete, parse_new,
        )
        if token.value == "new" or global_new_ahead(self):
            return parse_new(self)
        if token.value == "delete" or global_delete_ahead(self):
            return parse_delete(self)
        if token.value == "sizeof":
            self.cursor.take()
            if self._peek().value == "...":
                raise CppDiagnostic("cpp.invalid-pack", "sizeof... requires a parameter pack", self._peek().coord)
            return self._sizeof_expression(token)
        if token.value == "noexcept":
            from pcc.frontends.cpp.exceptions import parse_operator
            return parse_operator(self)
        if token.value == "alignof":
            from pcc.frontends.cpp.size_queries import alignment
            self.cursor.take()
            return alignment(self, token)
        if self._c_style_cast_ahead():
            from pcc.frontends.cpp.cstyle_casts import pointer_type_id
            self.cursor.take()
            dtype = pointer_type_id(self, self._type())
            self._expect(")")
            if isinstance(dtype, ReferenceType) and self.template_function is None and not self.parsing_template:
                from pcc.frontends.cpp.cstyle_casts import convert_reference
                return convert_reference(self, dtype, self._unary(), token.coord)
            if self._peek().value == "{":
                # GCC, "Compound Literals": in C++ the literal is a prvalue, like `T{...}`.
                return self._functional_conversion(dtype, token.coord)
            return self._explicit_arithmetic_cast(dtype, self._unary(), token.coord, "C-style")
        if token.value in ("++", "--"):
            self.cursor.take()
            return self._increment_expression(token.value, self._unary(), token.coord)
        if token.value in ("+", "-", "~", "!", "&", "*"):
            self.cursor.take()
            if token.value == "&":
                from pcc.frontends.cpp.member_pointers import parse_address
                member = parse_address(self, token.coord)
                if member is not None:
                    return member
            expression = self._unary(address_operand=token.value == "&")
            return self._unary_expression(token.value, expression, token.coord)
        expression = self._primary(address_operand=address_operand)
        from pcc.frontends.cpp.function_pointers import callable_value
        from pcc.frontends.cpp.member_pointers import callable_member, operator_ahead
        while (self._peek().value in (".", "->", "++", "--", "[") and not operator_ahead(self)
               or self._peek().value == "(" and (callable_value(expression.dtype)
                                                 or is_class_type(expression.dtype)
                                                 or callable_member(expression))):
            operator = self.cursor.take()
            if operator.value == "(":
                if callable_member(expression):
                    from pcc.frontends.cpp.member_pointers import call as call_member_pointer
                    expression = call_member_pointer(self, expression, operator.coord)
                    continue
                if is_class_type(expression.dtype):
                    from pcc.frontends.cpp.operators import call as call_operator, surrogate_call
                    function = surrogate_call(self, expression, operator.coord)
                    if function is None:
                        expression = call_operator(self, "()", (expression, *self._call_arguments()), operator.coord)
                        if expression is None:
                            raise CppDiagnostic("cpp.unsupported.class-operators",
                                                "this class has no operator() that can be called here", operator.coord)
                        continue
                    expression = function
                from pcc.frontends.cpp.function_pointers import call
                expression = call(self, expression, operator.coord)
                continue
            if operator.value == "[":
                # [expr.sub]/1: a braced list can be the argument of an operator function.
                index = (self._call_argument(True) if self.template_function is None and is_class_type(expression.dtype)
                         else self._expression())
                self._expect("]")
                expression = self._subscript_expression(expression, index, operator.coord)
                continue
            if operator.value in ("++", "--"):
                expression = self._increment_expression(operator.value, expression, operator.coord, postfix=True)
                continue
            if operator.value == "->" and is_class_type(expression.dtype):
                from pcc.frontends.cpp.operators import arrow_receiver
                from pcc.frontends.cpp.references import ordinary_class_result_context
                if ordinary_class_result_context(self):
                    expression = arrow_receiver(self, expression, operator.coord)
            if self._peek().value == "~":
                from pcc.frontends.cpp.allocation import explicit_destructor
                expression = explicit_destructor(self, expression, operator)
                continue
            if self.template_function is None:
                from pcc.frontends.cpp.allocation import qualified_pseudo_destructor
                destroyed = qualified_pseudo_destructor(self, expression, operator)
                if destroyed is not None:
                    expression = destroyed
                    continue
            from pcc.frontends.cpp import conversion_functions
            from pcc.frontends.cpp.operators import declaration_name
            if self.template_function is None and conversion_functions.named_ahead(self):
                held = self._unary_expression("*", expression, operator.coord) if operator.value == "->" else expression
                if not is_class_type(held.dtype):
                    raise CppDiagnostic("cpp.invalid-member-access", "member access requires a class object",
                                        operator.coord)
                expression = conversion_functions.named(self, held, operator.coord)
                continue
            keyword = self._accept("template")
            member = declaration_name(self)
            if keyword is not None and self._peek().value != "<":
                raise CppDiagnostic("cpp.invalid-template-name",
                                    "'template' must precede the name and arguments of a template", keyword.coord)
            if member.kind == 'OPERATOR_FUNCTION_ID':
                from pcc.frontends.cpp.references import ordinary_class_result_context
                if member.value != 'operator[]' and not ordinary_class_result_context(self):
                    raise CppDiagnostic('cpp.unsupported.class-operators',
                                        'explicit calls of other or template member operators require their semantic owner', member.coord)
                # Explicit operator= syntax is an ordinary member call. Its
                # receiver precedes its argument; infix assignment has a
                # different ordering and retains its separate capability gate.
            if (self.template_function is not None and getattr(self, 'class_template_method', None) is None
                    and not getattr(self.template_function, 'ordinary_member_template', False)):
                raise CppDiagnostic("cpp.unsupported.dependent-lookup", "template member lookup is not implemented", operator.coord)
            expression = member_access(self, expression, operator.value, member)
        if self._peek().value == "(" and self.template_function is None:
            raise CppDiagnostic("cpp.not-callable", "the called expression is no function and has no call operator",
                                self._peek().coord)
        return expression

    def _subscript_expression(self, left, right, coord):
        result = self._subscripted(left, right, coord)
        if array_type(left.dtype):
            from pcc.frontends.cpp.class_temporaries import keep_object
            keep_object(result, left, lambda held: self._subscripted(held, right, coord), coord)
        return result

    def _subscripted(self, left, right, coord):
        if self.template_function is None and pending_node(left.node):
            from pcc.frontends.cpp.class_temporaries import through_object
            return through_object(self, left, coord, lambda held: self._subscript_expression(held, right, coord))
        reject_pending('subscript', coord, left)
        if self.template_function is not None:
            left, right = self._decay_array(left), self._decay_array(right)
            first_pointer = pointer_type(left.dtype)
            pointer, index = (left, right) if first_pointer else (right, left)
            if not pointer_type(pointer.dtype):
                raise CppDiagnostic("cpp.unsupported.array-templates", "dependent class/unknown subscript lookup is not implemented", coord)
            if not dependent(index.dtype) and not self.types.integral_operand(index.dtype):
                raise CppDiagnostic("cpp.invalid-subscript", "builtin subscript requires one object pointer and one integral operand", coord)
            dtype = unqualified(pointer.dtype).pointee
            if unqualified(dtype) == "void":
                raise CppDiagnostic("cpp.invalid-subscript", "void pointer cannot be subscripted", coord)
            if not dependent(dtype):
                require_complete(dtype, coord)
                require_complete_array(dtype, coord)
            return Expression(Pattern('subscript', coord, children=[left, right]), dtype, True)
        if is_class_type(left.dtype):
            owner = unqualified(left.dtype)
            require_complete(owner, coord)
            from pcc.frontends.cpp.inheritance import find_member
            group = find_member(owner, 'operator[]')[0]
            if group is None or group.kind != 'function':
                from pcc.frontends.cpp.conversion_functions import operand
                pointer = operand(self, left, coord)
                if not is_class_type(pointer.dtype):
                    return self._subscript_expression(pointer, right, coord)
                raise CppDiagnostic("cpp.no-viable-overload", "class has no operator[]", coord)
            from pcc.frontends.cpp.class_values import available, through_temporary
            if not left.lvalue and available(self, owner):
                return through_temporary(self, left, coord,
                                         lambda held: self._subscript_expression(held, right, coord))
            receiver = self._unary_expression('&', left, coord)
            from pcc.frontends.cpp.members import call_member
            return call_member(self, group, receiver, [right], coord)
        left, right = self._decay_array(left), self._decay_array(right)
        if is_class_type(right.dtype):
            from pcc.frontends.cpp.conversion_functions import operand
            right = operand(self, right, coord)
        if vector_type(left.dtype):
            return vector_types.subscript(self, left, right, coord)
        if is_class_type(left.dtype) or is_class_type(right.dtype):
            raise CppDiagnostic("cpp.unsupported.class-operators", "subscript overload lookup is not implemented", coord)
        first_pointer = pointer_type(left.dtype)
        pointer, index = (left, right) if first_pointer else (right, left)
        if not pointer_type(pointer.dtype) or not self.types.integral_operand(index.dtype):
            raise CppDiagnostic("cpp.invalid-subscript", "builtin subscript requires one object pointer and one integral operand", coord)
        dtype = unqualified(pointer.dtype).pointee
        if unqualified(dtype) == "void":
            raise CppDiagnostic("cpp.invalid-subscript", "void pointer cannot be subscripted", coord)
        require_complete(dtype, coord)
        require_complete_array(dtype, coord)
        if is_enum_type(dtype) and not unqualified(dtype).complete:
            raise CppDiagnostic("cpp.incomplete-enum", "subscript requires a complete element", coord)
        promoted = self.types.promote(index.dtype)
        # [expr.sub] sequences the syntactic left operand before the right,
        # even in i[p]. Materialize both once before normalizing pointer/index.
        serial = str(self.assignment_index)
        self.assignment_index += 1
        left_name, right_name = "__pcc_cpp_index_l_" + serial, "__pcc_cpp_index_r_" + serial
        left_type = left.dtype if first_pointer else promoted
        right_type = promoted if first_pointer else right.dtype
        declarations = [self._decl(left_name, left_type, coord, self._convert(left, left_type, coord)),
                        self._decl(right_name, right_type, coord, self._convert(right, right_type, coord))]
        p_name, i_name = (left_name, right_name) if first_pointer else (right_name, left_name)
        element = c_ast.ArrayRef(c_ast.ID(p_name, coord), c_ast.ID(i_name, coord), coord)
        class_glvalue = is_class_type(dtype)
        # A class element is a glvalue, not an eager aggregate load. Pointer
        # addition uses the existing C record layout and also permits the
        # one-past address without materializing an out-of-bounds element.
        address = (c_ast.BinaryOp("+", c_ast.ID(p_name, coord), c_ast.ID(i_name, coord), coord)
                   if class_glvalue else c_ast.UnaryOp("&", element, coord))
        body = c_ast.StmtExpr(c_ast.Compound(declarations + [address], coord), coord)
        null_glvalue = unqualified(dtype) == "nullptr"
        # Preserve left-before-right evaluation, not an &ArrayRef that shared
        # C lowering may implement by first fetching the terminal element.
        discarded = (c_ast.StmtExpr(c_ast.Compound(
            declarations + [c_ast.Constant("int", "0", coord)], coord), coord)
                     if null_glvalue or class_glvalue else None)
        return Expression(c_ast.UnaryOp("*", body, coord), dtype, True,
                          discarded_known=null_glvalue or class_glvalue, discarded_node=discarded,
                          constant_fact=glvalue_fact(dtype, self.types, coord))

    def _increment_expression(self, operator, expression, coord, postfix=False):
        reject_pending('increment', coord, expression)
        dtype = unqualified(expression.dtype)
        self._check_extended_value_type(dtype, expression.node)
        if array_type(dtype) or vector_type(dtype):
            raise CppDiagnostic("cpp.invalid-operands", "an array or a vector is not a modifiable scalar lvalue", coord)
        if is_class_type(dtype):
            from pcc.frontends.cpp.operators import call
            # [over.inc]/1: the postfix form has the argument zero.
            zero = (self._literal("int", "0", "int", coord, 0),) if postfix else ()
            called = call(self, operator, (expression, *zero), coord)
            if called is None:
                from pcc.frontends.cpp.operators import reject_without_candidate
                reject_without_candidate(self, operator, (expression,), coord)
                raise CppDiagnostic("cpp.unsupported.class-operators",
                                    "a class increment through a conversion function is not implemented", coord)
            return called
        if is_enum_type(dtype):
            from pcc.frontends.cpp.operators import enumeration_call
            zero = (self._literal("int", "0", "int", coord, 0),) if postfix else ()
            called = enumeration_call(self, operator, (expression, *zero), coord)
            if called is not None:
                return called
        from pcc.frontends.cpp.assignment_results import lvalue
        expression = lvalue(self, expression, coord)
        if not expression.lvalue:
            raise CppDiagnostic("cpp.not-lvalue", "increment/decrement requires an lvalue", coord)
        if isinstance(expression.dtype, ConstType):
            raise CppDiagnostic("cpp.const-assignment", "increment/decrement requires a modifiable lvalue", coord)
        if not dependent(dtype):
            if (dtype == "bool" or is_enum_type(dtype) or dtype in ("void", "nullptr") or member_pointer_type(dtype)
                    or pointer_type(dtype) and function_type(dtype.pointee)):
                raise CppDiagnostic("cpp.invalid-operands", "increment/decrement requires non-bool arithmetic or object pointer", coord)
            if isinstance(dtype, PointerType):
                if unqualified(dtype.pointee) == "void":
                    raise CppDiagnostic("cpp.invalid-operands", "increment/decrement requires a complete object pointer", coord)
                require_complete(dtype.pointee, coord)
                require_complete_array(dtype.pointee, coord)
                if is_enum_type(dtype.pointee) and not unqualified(dtype.pointee).complete:
                    raise CppDiagnostic("cpp.incomplete-enum", "pointer increment requires a complete enum", coord)
        if self.template_function is not None:
            return Expression(Pattern("increment", coord, (operator, postfix), [expression]),
                              dtype, not postfix)
        if expression.bit_field:
            from pcc.frontends.cpp.bit_fields import update as update_bit_field
            updated = update_bit_field(self, expression, lambda node: c_ast.UnaryOp(
                "p" + operator if postfix else operator, node, coord), coord)
            if postfix:
                updated.assignment_result, updated.bit_field = False, 0
            return updated
        fact = not_constant(dtype, "modification of a runtime object", coord)
        # Capture the typed object's address once for both forms. In
        # particular a pointer-to-array formal can arrive through C's erased
        # parameter projection; the typed local restores the actual row stride
        # before any update. Postfix must still return the old scalar value,
        # whereas prefix preserves the updated object's lvalue identity.
        name = "__pcc_cpp_increment_" + str(self.assignment_index)
        self.assignment_index += 1
        address = (expression.node.expr
                   if isinstance(expression.node, c_ast.UnaryOp) and expression.node.op == "*"
                   else c_ast.UnaryOp("&", expression.node, coord))
        temporary = self._decl(name, PointerType(dtype), coord, address)
        pointer = c_ast.ID(name, coord)
        object_node = c_ast.UnaryOp("*", pointer, coord)
        if postfix:
            old_value = c_ast.UnaryOp("p" + operator, object_node, coord)
            value = c_ast.StmtExpr(c_ast.Compound([temporary, old_value], coord), coord)
            return Expression(value, dtype, constant_fact=fact)
        update = c_ast.UnaryOp(operator, object_node, coord)
        address_expression = c_ast.StmtExpr(c_ast.Compound([temporary, update, pointer], coord), coord)
        return Expression(c_ast.UnaryOp("*", address_expression, coord), dtype, True,
                          constant_fact=fact)

    def _unary_expression(self, operator, expression, coord):
        result = self._unary_result(operator, expression, coord)
        if operator == "&" and expression.only_value is not None:
            from pcc.frontends.cpp.static_data_members import no_outer_object
            no_outer_object(expression, coord)
        if operator == "&" and expression.rvalue_object:
            result.rvalue_object = True
        if operator == "&":
            result.object_class, result.exact_object = expression.object_class, expression.exact_object
        return result

    def _unary_result(self, operator, expression, coord):
        if operator == "&" or not is_class_type(expression.dtype):
            reject_pending('unary operator', coord, expression)
        if operator == "&" and getattr(expression, "bit_field", False):
            raise CppDiagnostic("cpp.not-lvalue", "cannot take the address of a bit-field", coord)
        if operator == "&" and expression.qualified_member is not None:
            raise CppDiagnostic("cpp.unsupported.member-pointers",
                                "qualified member address requires a pointer-to-member type and representation", coord)
        from pcc.frontends.cpp.function_pointers import overloaded
        if operator == "&" and overloaded(expression) and self.template_function is None:
            return expression  # [over.over]/1: the target still selects the function
        if operator != "&":
            expression = self._decay_array(expression)
            if is_class_type(expression.dtype):
                from pcc.frontends.cpp.operators import call
                called = call(self, operator, (expression,), coord)
                if called is not None:
                    return called
                from pcc.frontends.cpp.conversion_functions import converted, operand
                if operator == "!":
                    expression = converted(self, expression, "bool", coord, direct=True)
                elif operator in ("+", "-", "~", "*"):
                    expression = operand(self, expression, coord)
                if is_class_type(expression.dtype):
                    from pcc.frontends.cpp.operators import reject_without_candidate
                    reject_without_candidate(self, operator, (expression,), coord)
                reject_pending('unary operator', coord, expression)
            elif is_enum_type(expression.dtype):
                from pcc.frontends.cpp.operators import enumeration_call
                called = enumeration_call(self, operator, (expression,), coord)
                if called is not None:
                    return called
        self._require_value(expression, allow_class=operator == "&", object_address=operator == "&")
        if operator in ("&", "*"):
            if (self.parsing_template and getattr(self, 'class_template_method', None) is None
                    and not getattr(self.template_function, 'ordinary_member_template', False)
                    and not (operator == "*" and self.template_function is not None
                             and dependent(expression.dtype))):
                raise CppDiagnostic("cpp.unsupported.pointer-templates", "pointer template expressions are not implemented", coord)
            # A dependent dereference is replayed against the concrete
            # pointer. The ordinary checked path still rejects void and
            # non-object pointees, callbacks, and const mutation. Do not
            # admit dependent address-taking or pointer declarations here.
            if operator == "&":
                from pcc.frontends.cpp.assignment_results import lvalue
                expression = lvalue(self, expression, coord)
                if not expression.lvalue:
                    raise CppDiagnostic("cpp.not-lvalue", "address-of requires an object lvalue", coord)
                dtype = PointerType(expression.dtype)
            else:
                pointer = unqualified(expression.dtype)
                if self.template_function is not None and dependent(pointer) and not isinstance(pointer, PointerType):
                    return Expression(Pattern('unary', coord, operator, [expression]), None, True)
                if not isinstance(pointer, PointerType) or unqualified(pointer.pointee) == "void":
                    raise CppDiagnostic("cpp.invalid-dereference", "dereference requires a pointer to an object", coord)
                dtype = pointer.pointee
            if self.template_function is not None:
                return Expression(Pattern('unary', coord, operator, [expression]), dtype, operator == '*')
            # Do not emit a load through the pointee merely to take its address.
            if operator == "&" and isinstance(expression.node, c_ast.UnaryOp) and expression.node.op == "*":
                return Expression(expression.node.expr, dtype, constant_fact=(
                    not_constant(dtype, "address depends on the current thread", coord)
                    if getattr(expression.symbol, "thread_function", None) is not None else None))
            class_glvalue = operator == "*" and (is_class_type(dtype) or unqualified(dtype) == "nullptr")
            result = Expression(c_ast.UnaryOp(operator, expression.node, coord), dtype, operator == "*",
                              discarded_known=class_glvalue,
                              discarded_node=expression.node if class_glvalue else None,
                              discarded_fact=self._constant_fact(expression) if class_glvalue else None,
                              constant_fact=(glvalue_fact(dtype, self.types, coord) if operator == "*"
                                             else not_constant(dtype, "address depends on the current thread", coord)
                                             if getattr(expression.symbol, "thread_local", False) else None),
                              static_address=(expression.static_address if operator == "&" and function_type(
                                                  expression.dtype) else expression.symbol if operator == "&"
                                              and not getattr(expression.symbol, "thread_local", False)
                                              and (getattr(expression.symbol, "namespace_object", False)
                                                   or getattr(expression.symbol, "static_data_member", False))
                                              else None))
            return result
        if is_class_type(expression.dtype):
            from pcc.frontends.cpp.operators import reject_without_candidate
            reject_without_candidate(self, operator, (expression,), coord)
            raise CppDiagnostic("cpp.unsupported.class-operators", "class unary operator lookup/conversion is not implemented", coord)
        if is_enum_type(expression.dtype) and unqualified(expression.dtype).scoped:
            raise CppDiagnostic("cpp.invalid-operands", "scoped enum has no builtin unary arithmetic conversion", coord)
        if vector_type(expression.dtype) and self.template_function is None:
            return vector_types.unary(self, operator, expression, coord)
        dtype = None
        if operator != "!":
            from pcc.frontends.cpp.bit_fields import promoted
            expression = promoted(self, expression, coord)
        if not dependent(expression.dtype):
            if pointer_type(expression.dtype) and operator == "+" and self.template_function is None:
                # [expr.unary.op]/7: the value of the pointer.
                return Expression(expression.node, unqualified(expression.dtype), static_address=expression.static_address,
                                  constant_fact=self._constant_fact(expression))
            if (pointer_type(expression.dtype) or unqualified(expression.dtype) == "nullptr") and operator != "!":
                raise CppDiagnostic("cpp.unsupported.pointer-operators", "unary pointer operator is not implemented", coord)
            if operator == "~" and not self.types.integral_operand(expression.dtype):
                raise CppDiagnostic("cpp.invalid-operands", "operator requires an integral operand", coord)
            dtype = "bool" if operator == "!" else self.types.promote(expression.dtype)
        if self.template_function is not None:
            fact = (None if dependent(dtype) else unary_fact(
                operator, self._constant_fact(expression), dtype, dtype, self.types, coord))
            return Expression(Pattern("unary", coord, operator, [expression]), dtype, constant_fact=fact)
        node = c_ast.UnaryOp(operator, self._convert(expression, dtype, coord, contextual=operator == "!"), coord)
        if operator == "!":
            node = self._convert(Expression(node, "int"), "bool", coord)
        return Expression(node, dtype, constant_fact=unary_fact(
            operator, self._constant_fact(expression), dtype, dtype, self.types, coord,
        ))

    def _braced_scalar(self, dtype):
        """[expr.type.conv]/2: direct-list-initialization of an arithmetic prvalue."""
        opening = self._expect("{")
        coord = opening.coord
        if self._peek().value == "}":
            expression = self._literal("int", "0", "int", coord, 0)
        else:
            if self._peek().value == "{":
                raise CppDiagnostic("cpp.invalid-scalar-initializer",
                                    "a scalar initializer list cannot contain another braced list", coord)
            expression = self._expression()
            if self.template_function is None:
                from pcc.frontends.cpp.conversion_functions import converted
                expression = converted(self, expression, unqualified(dtype), coord, direct=True)
            self._require_value(expression)
            if self.template_function is not None and value_dependent(expression):
                raise CppDiagnostic("cpp.unsupported.syntax",
                                    "a dependent list conversion in this template is not implemented", coord)
            from pcc.frontends.cpp.initializers import check_list_conversion
            check_list_conversion(expression, dtype, self.types, coord)
            if self._accept(",") and self._peek().value != "}":
                raise CppDiagnostic("cpp.too-many-initializers", "a scalar takes at most one initializer", coord)
        self._expect("}")
        return Expression(self._convert(expression, dtype, coord, force=True), dtype,
                          constant_fact=converted_fact(self._constant_fact(expression), dtype, self.types, coord))

    def _literal(self, kind, value, dtype, coord, integer_value=None):
        null_pointer = dtype == "nullptr" or kind == "int" and value.rstrip("uUlL") == "0"
        fact = (known(dtype, integer_value, coord) if integer_value is not None
                else floating(dtype, floating_constants.literal(value, dtype, self.types), coord) if kind == "float"
                else pointer(dtype, None, coord) if dtype == "nullptr"
                else unmodeled(dtype, "non-integral literal constant semantics", coord))
        if self.template_function is not None:
            return Expression(Pattern("literal", coord, (kind, value, dtype, integer_value)), dtype,
                              null_pointer=null_pointer, constant_fact=fact)
        return Expression(c_ast.Constant(kind, value, coord), dtype,
                          null_pointer=null_pointer, constant_fact=fact,
                          discarded_known=dtype == "nullptr")

    def _check_call_value_abi(self, selected, coord):
        from pcc.frontends.cpp.references import check_result, ordinary_class_result_context
        selected = selected.used_member or selected  # The call uses the function that `using Base::f;` names.
        check_result(selected.dtype, coord, allow_class=ordinary_class_result_context(self))
        from pcc.frontends.cpp.class_result_declarations import plan_specialization
        plan_specialization(self, selected, coord)
        # An independently projected, ordinary result admits a destination
        # plan. Trivially copied classes are C aggregates in either direction.
        from pcc.frontends.cpp.class_values import available
        for owner in map(unqualified, (selected.dtype, *selected.parameters)):
            if is_class_type(owner) and getattr(owner, "complete_layout", None) is not None and not owner.complete:
                # [expr.call]/11: a call needs the complete class, which only the signature named so far.
                owner.complete_layout(coord)
        result_plan = getattr(selected, 'class_result_abi', None)
        owned = result_plan is not None and ordinary_class_result_context(self)
        for position, dtype in enumerate((selected.dtype,) + selected.parameters):
            if owned and not position:
                continue
            if is_class_type(dtype):
                from pcc.frontends.cpp.empty_values import left_out, returned
                from pcc.frontends.cpp.class_parameters import indirect
                if available(self, dtype) or (left_out(self, dtype, coord) or indirect(self, dtype, coord)
                                              if position else returned(self, dtype)):
                    continue
                from pcc.frontends.cpp.classes import require_complete
                require_complete(dtype, coord)
                raise CppDiagnostic("cpp.unsupported.class-value-abi", "record declaration projection does not implement copy/materialization at a call", coord)
            self._check_extended_value_type(dtype, selected)

    def _undeclared(self, name, token):
        """The error for a name that lookup does not find. After a class or an enumeration, it names no member."""
        if name is not None and len(name.parts) > 1:
            from pcc.frontends.cpp.declarators import QualifiedName
            owner = self.scope.resolve_name(QualifiedName(name.tokens[:-1], name.global_scope, name.coord),
                                            qualifier_only=True)
            if owner is not None and owner.kind == "type" and (is_enum_type(owner.dtype) or is_class_type(owner.dtype)):
                what = "enumeration has no enumerator" if is_enum_type(owner.dtype) else "class has no member"
                return CppDiagnostic("cpp.no-member", f"the {what} '{token.value}'", token.coord)
        return CppDiagnostic("cpp.undeclared", f"undeclared name '{token.value}'", token.coord)

    def _call_expression(self, group, arguments, coord, explicit_arguments=None, unqualified_lookup=False,
                         callee=None):
        """`callee` declares the pointer that the single candidate names."""
        if (self.template_function is not None or self.instantiating_template) and any(
                isinstance(t, ReferenceType) for candidate in group.overloads for t in candidate.parameters):
            alone = len(group.overloads) == 1
            if not all(alone and candidate.scalar_reference_template or candidate.bind_signature_type and all(
                    isinstance(t.referent, TypeParameter) or not alone and array_type(t.referent)
                    for t in candidate.parameters if isinstance(t, ReferenceType)) for candidate in group.overloads):
                raise CppDiagnostic("cpp.unsupported.references", "reference calls in template replay require value-category deduction", coord)
        templates = [candidate for candidate in group.overloads if candidate.template_parameters]
        if templates:
            require_implemented(group)
            from pcc.frontends.cpp.retained_templates import select_lane
            select_lane(self, templates, arguments, ())
        retained_only = (bool(templates) and self.template_function is None and not self.instantiating_template
                         and all(candidate.bind_signature_type for candidate in templates))
        if any(contains_array(arg.dtype) for arg in arguments):
            # A class template member calling a non-template function decays
            # array arguments ([conv.array]); no deduction is involved.
            member_context = (getattr(self, 'class_template_method', None) is not None
                              or getattr(self, 'class_template_instance', None) is not None)
            if (templates and not retained_only
                    or (self.template_function is not None or self.instantiating_template) and not member_context):
                raise CppDiagnostic("cpp.unsupported.array-templates", "array-related template deduction is not implemented", coord)
        arguments = [self._decay_array(argument) for argument in arguments]
        enum_arguments = []
        for argument in arguments:
            dtype = unqualified(argument.dtype)
            enum_arguments.append(unqualified(dtype.pointee) if isinstance(dtype, PointerType) else dtype)
        if any(is_enum_type(dtype) for dtype in enum_arguments):
            if (self.template_function is not None or self.instantiating_template
                    or templates and not retained_only):
                raise CppDiagnostic("cpp.unsupported.enum-templates",
                                    "enum-related template deduction is not implemented", coord)
        if any(is_class_type(arg.dtype) for arg in arguments):
            from pcc.frontends.cpp.references import ordinary_class_result_context
            if not ordinary_class_result_context(self) or templates and not retained_only:
                raise CppDiagnostic("cpp.unsupported.class-value-abi", "class argument template deduction/replay is not implemented", coord)
        if any(pointer_type(arg.dtype) and is_class_type(unqualified(arg.dtype).pointee) for arg in arguments):
            # Class-pointer ADL has already run at the unqualified call site;
            # dependent template association/deduction remains a separate gate.
            if templates and not retained_only:
                raise CppDiagnostic("cpp.unsupported.class-templates", "class-related template deduction/ADL is not implemented", coord)
        from pcc.frontends.cpp.array_references import argument_types as types_of
        argument_types = types_of(arguments)
        null_constants = [arg.null_pointer for arg in arguments]
        if self.template_function is not None:
            # A later overload declaration must not mutate the definition-point
            # candidate set of an unqualified dependent call. N4659
            # [temp.dep.candidate] adds only what argument-dependent lookup
            # finds from the instantiated argument types.
            snapshot = Symbol(group.name, "function", group.coord)
            snapshot.overloads = list(group.overloads)
            snapshot.instantiation_adl = unqualified_lookup and any(dependent(t) for t in argument_types)
            dtype = None
            if (not any(dependent(t) for t in argument_types)
                    and not any(argument_dependent(a) for a in explicit_arguments or ())):
                selected = resolve_overload(snapshot, argument_types, self.types, coord, null_constants,
                                            [arg.lvalue or arg.assignment_result for arg in arguments],
                                            explicit_arguments=explicit_arguments)
                if len(arguments) < len(selected.parameters):
                    raise CppDiagnostic("cpp.unsupported.default-argument-context",
                                        "default arguments at template call sites are not implemented", coord)
                self._check_call_value_abi(selected, coord)
                if selected.nonthrowing or selected.noreturn:
                    raise CppDiagnostic("cpp.unsupported.exceptions", "template calls cannot discard declared function contracts", coord)
                if any(contains_function(t) for t in (selected.dtype,) + selected.parameters):
                    raise CppDiagnostic("cpp.unsupported.function-pointers", "template callback invocation is not implemented", coord)
                dtype = selected.dtype
                result = unqualified(dtype)
                nominal = unqualified(result.referent) if isinstance(result, ReferenceType) else result
                nominal = unqualified(nominal.pointee) if isinstance(nominal, PointerType) else nominal
                if contains_array(result):
                    raise CppDiagnostic("cpp.unsupported.array-templates", "array-related template call results are not implemented", coord)
                if is_enum_type(nominal):
                    raise CppDiagnostic("cpp.unsupported.enum-templates",
                                        "enum results in template definitions require dependent lookup", coord)
            call = (snapshot, explicit_arguments) if explicit_arguments is not None else snapshot
            return Expression(Pattern("call", coord, call, arguments),
                              dtype.referent if isinstance(dtype, ReferenceType) else dtype,
                              isinstance(dtype, ReferenceType))
        selected = resolve_overload(group, argument_types, self.types, coord, null_constants,
                                    [arg.lvalue or arg.assignment_result for arg in arguments], explicit_arguments)
        if self.selected_calls is not None:
            self.selected_calls.append((coord, selected))
        self._check_call_value_abi(selected, coord)
        retained = getattr(selected.template_origin, "bind_signature_type", None) is not None
        if retained:
            from pcc.frontends.cpp.retained_templates import require_specialization
            require_specialization(self, selected, coord)
        # [except.spec]/11 and [dcl.attr.noreturn] oblige the function that is
        # called, whose definition here would be diagnosed, not its caller.
        if (self.instantiating_template or selected.template_origin is not None and not retained) and any(
                contains_function(t) for t in (selected.dtype,) + selected.parameters):
            raise CppDiagnostic("cpp.unsupported.function-pointers", "callback invocation in templates is not implemented", coord)
        if (self.constant_manifest and selected.template_origin is not None
                and selected.template_origin.constexpr_function):
            self.constant_calls.used.add((selected.template_origin, selected.template_arguments))
            self.lowered.select(selected, lambda at: self.instance_registry.request(
                (selected.template_origin, selected.template_arguments), selected, context=at))
        elif selected.template_origin is not None and not self.unevaluated_depth:
            origin = selected.template_origin
            entry = self.instance_registry.request(
                (origin, selected.template_arguments), selected, context=coord,
            )
            selected = entry.value
        elif selected.template_origin is None:  # A friend that a class template specialization defines.
            from pcc.frontends.cpp.class_template_members import request_body
            request_body(self, selected, coord)
        if self.unevaluated_depth:
            from pcc.frontends.cpp.exceptions import declare_nonthrowing
            declare_nonthrowing(self, selected)
        from pcc.frontends.cpp.default_arguments import expand
        arguments = expand(self, selected, arguments, coord)
        from pcc.frontends.cpp.references import convert_call_arguments, materialize_arguments
        operands = arguments
        bound, arguments = materialize_arguments(
            self, arguments, selected.parameters, coord, result_type=selected.dtype)
        converted = convert_call_arguments(self, arguments, selected.parameters, coord)
        if selected.variadic:
            from pcc.frontends.cpp.varargs import convert_ellipsis_arguments
            converted += convert_ellipsis_arguments(self, arguments[len(selected.parameters):], coord)
        dtype = unqualified(selected.dtype)
        nominal = unqualified(dtype.referent) if isinstance(dtype, ReferenceType) else dtype
        nominal = unqualified(nominal.pointee) if isinstance(nominal, PointerType) else nominal
        if self.instantiating_template and contains_array(dtype):
            raise CppDiagnostic("cpp.unsupported.array-templates", "array-related template call results are not implemented", coord)
        if self.instantiating_template and is_enum_type(nominal):
            raise CppDiagnostic("cpp.unsupported.enum-templates",
                                "enum results in template instantiation require dependent lookup", coord)
        from pcc.frontends.cpp.references import call_result, ordinary_class_result_context
        if getattr(selected, 'class_result_abi', None) is not None:
            from pcc.frontends.cpp.class_result_calls import selected_call
            return selected_call(self, selected, converted, coord, temporaries=[*(callee or ()), *bound])
        call = c_ast.FuncCall(c_ast.ID(selected.c_name, coord), c_ast.ExprList(converted, coord), coord)
        from pcc.frontends.cpp.references import check_bound_temporaries
        check_bound_temporaries(bound, selected.dtype, coord)
        if callee is not None:
            bound = [*callee, *bound]
        if bound:
            call = c_ast.StmtExpr(c_ast.Compound([*bound, call], coord), coord)
        fact = None
        from pcc.frontends.cpp.constant_calls import call_fact, exclude
        exclude(self, selected)
        if callee is None and not isinstance(dtype, ReferenceType):
            fact = call_fact(self, selected, operands, coord)
        return call_result(call, selected.dtype, coord, allow_class=ordinary_class_result_context(self),
                           selected=selected, constant_fact=fact)

    def _grouped_type_ahead(self):
        """`* ... (*`, `* ... (&`, `* ... (&&`, `* ... (C::*` or `* ... C::*`: more than operators before the end.

        A function that the group points to can return a reference: `int &(*)()`.
        """
        from pcc.frontends.cpp.member_pointers import ahead as member_pointer_ahead
        tokens, index = self.cursor.tokens, self.cursor.position
        while tokens[index].value in ("*", "const", "volatile"):
            index += 1
        if tokens[index].value in ("&", "&&") and tokens[index + 1].value == "(":
            index += 1
        return member_pointer_ahead(self, index) or tokens[index].value == "(" and (
            tokens[index + 1].value in ("*", "&", "&&") or member_pointer_ahead(self, index + 1))

    def _template_type_argument(self, *, partial_pattern, class_argument, function_type_allowed):
        dtype = self._type(check_lowering=False)
        if function_type_allowed and self._grouped_type_ahead():
            return self._alias_declarator_type(self._type_declarator().parse_abstract(), dtype)
        dtype = self._abstract_pointer_type(dtype, partial_pattern=partial_pattern, class_argument=class_argument)
        if (class_argument or function_type_allowed) and self._peek().value == "[":
            from pcc.frontends.cpp.arrays import array_type_argument
            return array_type_argument(self, dtype, partial_pattern)
        if not function_type_allowed or self._peek().value != "(":
            return dtype
        return self._function_type_argument(dtype) or dtype

    def _function_type_argument(self, dtype):
        """The function type with this result whose parameters are here, or None before the operand of a cast."""
        with self.cursor.tentative():
            self.cursor.take()
            if self._peek().value != ")" and not self._is_type(self._peek()):
                return None
        before = self.cursor.position
        opening = self.cursor.take()
        if function_type(dtype) or array_type(dtype):
            raise CppDiagnostic("cpp.invalid-function-return",
                                "function cannot return a function or array", opening.coord)
        parent = self.scope
        self.scope = Scope(parent, kind="function")
        try:
            parameters = self._parameter_clause(check_lowering=False)
            self._expect(")")
        except CppDiagnostic as error:
            # [dcl.ambig.res]/2: `E(int(E::a) + 1)` and `E(int(1))` cannot be function types, so they are casts.
            if error.code not in ("cpp.unsupported.qualified-names", "cpp.unsupported.syntax"):
                raise
            self.cursor.position = before
            return None
        finally:
            self.scope = parent
        qualifiers = parse_cv_qualifiers(self.cursor)
        reference = self.cursor.take().value if self._peek().value in ("&", "&&") else ""
        nothrow = self._peek().value == "noexcept" and self._declaration_noexcept()
        return FunctionType(dtype, [arg for _, arg in parameters], self.language_linkage or "C++",
                            (nothrow, tuple(sorted(qualifiers)), reference))

    def _explicit_template_arguments(self, allow_class_types=False, *, partial_pattern=False,
                                     class_argument=False, class_parameters=(), type_pack=False, value_pack=False):
        """Parse type-ids or typed expressions, never re-lex or replace tokens.

        The expression parser itself owns nested parentheses and function calls.
        It stops only at an unparenthesized template closing delimiter.
        """
        from pcc.frontends.cpp.template_template_parameters import argument_here as template_argument_here
        self._expect("<")
        arguments = []
        if self._peek().value in (">", ">>"):
            self._template_arguments_end()
            return tuple(arguments)
        while True:
            start = self.cursor.position
            coord = self._peek().coord
            is_type_argument, type_argument = False, None
            position = len(arguments)
            function_type_allowed = (isinstance(class_parameters[position], TypeParameter)
                                     if position < len(class_parameters)
                                     else type_pack or allow_class_types and not class_argument)
            if self.cursor.tokens[start + 1].value == "..." and self._peek().value != "sizeof":
                from pcc.frontends.cpp.variadic_templates import reject_expansion
                reject_expansion(self)
            kept, expansion = None, self._peek().pack
            template, injected = template_argument_here(self)
            if template is None and (position < len(class_parameters) or value_pack) and not function_type_allowed:
                from pcc.frontends.cpp.retained_types import argument_here
                kept = argument_here(self)
            nondeduced = None
            if template is None and partial_pattern and function_type_allowed:
                from pcc.frontends.cpp.retained_types import partial_argument_here
                nondeduced = partial_argument_here(self)
            if (template is None and kept is None and nondeduced is None
                    and (self._peek().value in CLASS_KEYS or self._peek().value == "enum")):
                is_type_argument = True  # `struct X`, which can declare X.
            elif template is None and kept is None and nondeduced is None and self._is_type(self._peek()):
                try:
                    with self.cursor.tentative() as attempt:
                        dtype = self._template_type_argument(
                            partial_pattern=partial_pattern, class_argument=class_argument,
                            function_type_allowed=function_type_allowed)
                        is_type_argument = self._peek().value in (",", ">", ">>")
                        if is_type_argument:
                            type_argument = dtype
                            attempt.keep()
                        if self._peek().value == "[":
                            raise CppDiagnostic("cpp.unsupported.template-type-arguments",
                                                "array template type arguments are not implemented", coord)
                        if self._peek().value == "(":
                            with self.cursor.tentative():
                                self.cursor.take()
                                cast = self._is_type(self._peek())
                            with self.cursor.tentative():
                                cast = cast and self._function_type_argument(dtype) is None
                            while not cast and self._accept("("):
                                pass
                            if not cast and (self._peek().value in ("*", "&", "&&", ")", "[")
                                             or self._is_type(self._peek())):
                                # [temp.arg]/2 resolves int() to a function type-id,
                                # irrespective of whether the parameter is a value.
                                # Do not reinterpret it as integer value-initialization.
                                raise CppDiagnostic("cpp.unsupported.template-type-arguments",
                                                    "function/grouped template type arguments are not implemented", coord)
                except CppDiagnostic as error:
                    # A known specialization's enumerator/function can begin
                    # with a class-template type token but is a value argument.
                    # The normal expression owner must still check its lookup.
                    if error.code != 'cpp.template-member-not-type':
                        raise
                    is_type_argument = False
            if template is not None:
                argument = template
            elif nondeduced is not None:
                argument = TemplateArgument("type", nondeduced, coord)
            elif is_type_argument:
                dtype = type_argument
                if dtype is None:
                    dtype = self._template_type_argument(
                        partial_pattern=partial_pattern, class_argument=class_argument,
                        function_type_allowed=function_type_allowed)
                if (not allow_class_types and (
                        not isinstance(dtype, TypeParameter)
                        and not self.types.arithmetic_operand(dtype) and dtype != "void"
                        or isinstance(dtype, (ConstType, VolatileType)) or is_enum_type(dtype))):
                    raise CppDiagnostic("cpp.unsupported.template-type-arguments",
                                        "explicit template type arguments require arithmetic types", coord)
                if expansion is not None:
                    from pcc.frontends.cpp.parameter_packs import PackExpansion
                    dtype = PackExpansion(dtype)
                argument = TemplateArgument("type", dtype, coord)
                argument.template = injected
            elif kept is not None:
                argument = TemplateArgument("value", kept, coord)
            else:
                from pcc.frontends.cpp.function_pointers import overloaded
                from pcc.frontends.cpp.lowered_unit import constant_argument
                null = self._peek().value == "nullptr" and self.cursor.tokens[start + 1].value in (",", ">", ">>")
                expression = self._literal("int", "0", "nullptr", self.cursor.take().coord) if null else constant_argument(
                    self, lambda: self._expression(template_argument=True), coord)
                if not overloaded(expression):
                    if not value_dependent(expression):  # A parameter can stand for a function.
                        from pcc.frontends.cpp.object_arguments import require_operand
                        require_operand(self, expression)
                elif self.template_function is not None:
                    raise CppDiagnostic("cpp.unsupported.template-id-values",
                                        "a function as a template argument is not implemented in this template", coord)
                argument = TemplateArgument("value", expression, coord)
            argument.expansion = expansion is not None
            argument.tokens = tuple(self.cursor.tokens[start:self.cursor.position])
            if self.cursor.halved is not None:
                argument.tokens += (CppToken("PUNCT", ">", self._peek().coord),)
            arguments.append(argument)
            if self._template_arguments_end():
                break
        return tuple(arguments)

    def _template_arguments_end(self):
        """Consume the `>` that ends an argument list, or the `,` that continues it."""
        if self._accept(">"):
            return True
        if self._peek().value == ">>":
            self.cursor.take_half()
            return True
        self._expect(",")
        return False

    def _call_argument(self, allow_class):
        from pcc.frontends.cpp.braced_lists import parse_argument
        expression = parse_argument(self)
        if expression is None:
            from pcc.frontends.cpp.function_pointers import overloaded
            expression = self._expression()
            if self.template_function is not None or not overloaded(expression):
                self._require_value(expression, allow_class=allow_class,
                                    object_address=allow_class and is_class_type(expression.dtype))
        return expression

    def _call_arguments(self):
        from pcc.frontends.cpp.references import ordinary_class_result_context
        arguments = []
        if not self._accept(")"):
            while True:
                arguments.append(self._call_argument(ordinary_class_result_context(self)))
                if self._accept(")"):
                    break
                self._expect(",")
        return arguments

    def _has_implicit_object(self, owner):
        """Whether a member of `owner` belongs to the object of the function here, or to the one its closure captured."""
        from pcc.frontends.cpp.inheritance import is_proper_base
        if self.member_function is None or self.this_symbol is None:
            return False
        current = self.member_function.class_owner
        if current is not owner and current.closure is not None:
            this = current.closure.enclosing_this
            if this is None or current.closure.this is None and not self.unevaluated_depth:
                return False
            current = unqualified(unqualified(this).pointee)
        return current is owner or is_proper_base(owner, current)

    def _implicit_object(self, owner, coord):
        from pcc.frontends.cpp.inheritance import is_proper_base
        current = None if self.member_function is None else self.member_function.class_owner
        if current is not None and current is not owner and current.closure is not None:
            from pcc.frontends.cpp.closures import captured_this
            result = captured_this(self, current.closure, coord)
            enclosing = unqualified(result.dtype.pointee)
            if owner is enclosing or is_proper_base(owner, enclosing):
                return result
        if (self.member_function is None or self.this_symbol is None
                or current is not owner and not is_proper_base(owner, current)):
            raise CppDiagnostic("cpp.nonstatic-member-without-object", "a non-static member requires an object", coord)
        symbol = self.this_symbol
        if (getattr(self, 'class_template_method', None) is not None
                or getattr(self.template_function, 'ordinary_member_template', False)):
            return Expression(Pattern('member-this', coord, symbol), symbol.dtype)
        node = c_ast.ID(symbol.c_name, coord)
        receivers = getattr(self, 'default_initializer_receivers', None)
        if receivers is not None:
            receivers.append(node)
        return Expression(node, symbol.dtype,
                          constant_fact=not_constant(symbol.dtype, "implicit object parameter", coord))

    def _naming_class(self, name):
        """The class before the last `::` of a qualified name, or None."""
        from pcc.frontends.cpp.declarators import QualifiedName
        if len(name.parts) == 1:
            return None
        naming = self.scope.resolve_name(QualifiedName(name.tokens[:-1], name.global_scope, name.coord),
                                         qualifier_only=True)
        return unqualified(naming.dtype) if naming is not None and is_class_type(naming.dtype) else None

    def _functional_reference(self, dtype, coord):
        """`R(x)` is the cast `(R)x` ([expr.type.conv]/2), and `R{x}` binds a reference to x ([dcl.init.list]/3.9)."""
        if self.template_function is not None or self.parsing_template or self._peek().value != "(":
            raise CppDiagnostic("cpp.unsupported.references", "this functional cast to a reference is not implemented",
                                coord)
        self.cursor.take()
        if self._peek().value == ")":
            raise CppDiagnostic("cpp.invalid-reference-binding", "a reference requires an initializer", coord)
        expression = self._expression()
        self._expect(")")
        from pcc.frontends.cpp.cstyle_casts import convert_reference
        return convert_reference(self, dtype, expression, coord)

    def _functional_conversion(self, dtype, coord):
        """[expr.type.conv]: `T(...)` or `T{...}` after the type; a class can also qualify a member."""
        if isinstance(dtype, ReferenceType):
            return self._functional_reference(dtype, coord)
        from pcc.frontends.cpp.function_pointers import pointer_to_function
        if contains_function(dtype) and (self.template_function is not None or not pointer_to_function(dtype)):
            raise CppDiagnostic("cpp.unsupported.function-pointers", "functional callback conversions are not implemented", coord)
        if array_type(dtype):
            if self._peek().value != "{":
                raise CppDiagnostic("cpp.invalid-array-conversion", "array conversion requires a braced list", coord)
            from pcc.frontends.cpp.braced_lists import array_prvalue
            return array_prvalue(self, dtype, parse_initializer_list(self), coord)
        if is_class_type(dtype):
            from pcc.frontends.cpp.template_id_members import class_expression
            return class_expression(self, unqualified(dtype), coord)
        # [expr]/6: a non-class, non-array prvalue loses top-level cv.
        # The named alias itself and entity decltype retain their cv type.
        dtype = unqualified(dtype)
        if vector_type(dtype) and self.template_function is None:
            return vector_types.functional(self, dtype, coord)
        if self._peek().value == "{" and self.types.arithmetic_operand(dtype) and not is_enum_type(dtype):
            return self._braced_scalar(dtype)
        if self._peek().value == "{" and self.template_function is None and dtype != "void":
            from pcc.frontends.cpp.braced_lists import scalar_value
            return scalar_value(self, dtype)
        self._expect("(")
        if self._accept(")"):
            if unqualified(dtype) == "nullptr":
                return Expression(self._convert(self._literal("int", "0", "nullptr", coord),
                                                dtype, coord, force=True), dtype)
            if is_enum_type(dtype):
                return self._enum_constant_expression(dtype, 0, coord)
            zero = self._literal("int", "0", "int", coord, 0)
            return Expression(self._convert(zero, dtype, coord, force=True), dtype,
                              constant_fact=converted_fact(self._constant_fact(zero), dtype,
                                                           self.types, coord, allow_scoped=True))
        expression = self._expression()
        self._expect(")")
        if dtype == "void":
            return self._explicit_arithmetic_cast(dtype, expression, coord, "functional")
        if is_class_type(expression.dtype):
            from pcc.frontends.cpp.conversion_functions import explicit
            converted = explicit(self, expression, dtype, coord)
            if converted is not None:
                return converted
        if self.template_function is None and (pointer_type(dtype) or pointer_type(unqualified(expression.dtype))
                                               or array_type(expression.dtype)):
            # [expr.type.conv]/1: `T(x)` is the cast expression `(T)x`.
            from pcc.frontends.cpp.cstyle_casts import convert as convert_pointer
            converted = convert_pointer(self, dtype, expression, coord)
            if converted is not None:
                return converted
        return Expression(self._convert(expression, dtype, coord, force=True), dtype,
                          constant_fact=converted_fact(self._constant_fact(expression), dtype,
                                                       self.types, coord, allow_scoped=True))

    def _primary(self, address_operand=False, enclosed=False):
        """`enclosed`: parentheses around the name that starts here were left out (enclosed_callees.py)."""
        token = self.cursor.take()
        if token.value.startswith(("__is_", "__has_")):
            from pcc.frontends.cpp.type_traits_queries import QUERIES, parse as parse_query
            if token.value in QUERIES:
                return parse_query(self, token.value, token.coord)
        if token.value == "__pcc_cpp_assert_fail":
            from pcc.frontends.cpp.assertions import parse_failure
            return parse_failure(self, token)
        from pcc.frontends.cpp.varargs import BUILTINS, parse_builtin
        if token.value in BUILTINS:
            return parse_builtin(self, token)
        if token.value == "__builtin_offsetof":
            from pcc.frontends.cpp.member_offsets import parse as parse_offsetof
            return parse_offsetof(self, token)
        from pcc.frontends.cpp.builtins import FUNCTIONS, parse as parse_function
        if token.value in FUNCTIONS:
            return parse_function(self, token)
        from pcc.frontends.cpp import source_positions
        if token.value in source_positions.NAMES:
            return source_positions.expression(self, token)
        if token.value == "this":
            if self.member_function is None or self.this_symbol is None:
                raise CppDiagnostic("cpp.this-outside-member", "this requires a non-static member function", token.coord)
            from pcc.frontends.cpp.closures import active, captured_this
            if active(self) is not None:
                return captured_this(self, active(self), token.coord)
            return self._implicit_object(self.member_function.class_owner, token.coord)
        if token.value == "[":
            from pcc.frontends.cpp.closures import expression as closure_expression
            return closure_expression(self, token.coord)
        if token.value == "const_cast":
            from pcc.frontends.cpp.const_casts import parse
            return parse(self, token)
        if token.value == "static_cast":
            from pcc.frontends.cpp.static_casts import parse
            return parse(self, token)
        if token.value == "dynamic_cast":
            from pcc.frontends.cpp.type_information import parse_dynamic_cast
            return parse_dynamic_cast(self, token)
        if token.value == "typeid":
            from pcc.frontends.cpp.type_information import parse_typeid
            return parse_typeid(self, token)
        if token.value == "reinterpret_cast":
            from pcc.frontends.cpp.reinterpret_casts import parse
            return parse(self, token)
        if token.value == "nullptr":
            if self.parsing_template and getattr(self, 'class_template_method', None) is None:
                raise CppDiagnostic("cpp.unsupported.pointer-templates", "nullptr template expressions are not implemented", token.coord)
            return self._literal("int", "0", "nullptr", token.coord)
        if token.value == "(":
            from pcc.frontends.cpp.enclosed_callees import parse as parse_callee
            callee = parse_callee(self)
            if callee is not None:
                return callee
            expression = expression_sequence(self)
            self._expect(")")
            expression.qualified_member = None
            expression.decltype_entity = None
            return expression
        if token.kind in ("CHAR_CONST", "WCHAR_CONST"):
            from pcc.frontends.cpp.character_literals import character_expression
            return character_expression(self, token)
        if token.kind in ("STRING_LITERAL", "WSTRING_LITERAL"):
            from pcc.frontends.cpp.string_literals import string_expression
            return string_expression(self, token)
        if token.kind == "USER_LITERAL":
            from pcc.frontends.cpp.user_literals import expression
            return expression(self, token)
        if token.kind.startswith("INT_CONST_"):
            if (token.kind == "INT_CONST_DEC" and len(token.value) > 1
                    and token.value.startswith("0")):
                raise CppDiagnostic("cpp.invalid-literal", "invalid octal integer literal",
                                    token.coord)
            try:
                dtype, value, integer_value = self.types.integer_literal_info(token.value)
            except ValueError as error:
                raise CppDiagnostic("cpp.invalid-literal", str(error), token.coord)
            return self._literal("int", value, dtype, token.coord, integer_value)
        if token.kind in ("FLOAT_CONST", "HEX_FLOAT_CONST"):
            try:
                dtype = self.types.floating_literal_type(token.value)
            except ValueError as error:
                raise CppDiagnostic("cpp.invalid-literal", str(error), token.coord)
            self._check_value_type(dtype, token)
            return self._literal("float", token.value, dtype, token.coord)
        if token.value in ("true", "false"):
            value = "1" if token.value == "true" else "0"
            node = self._convert(self._literal("int", value, "int", token.coord, int(value)),
                                 "bool", token.coord)
            return Expression(node, "bool", constant_fact=known("bool", int(value), token.coord))
        symbol = written_type = None
        from pcc.frontends.cpp.operators import global_function_ahead, named_function
        if token.value == "typename" and self.template_function is None:
            # [expr.type.conv]/1: a typename-specifier names the type of a conversion.
            self.cursor.position -= 1
            written_type = self._type(check_lowering=False)
        elif token.value == "decltype" and self.template_function is None:
            # [dcl.type.simple]/4, [expr.prim.id.qual]/1: the type of a conversion, or a qualifier.
            from pcc.frontends.cpp.type_queries import parse_decltype
            self.cursor.position -= 1
            written_type = parse_decltype(self)
        elif token.value == "operator" or global_function_ahead(self, token):
            token, name, symbol = named_function(self, token)
        elif token.kind == "ID" and token.value not in _KEYWORDS or token.value in (":", "::"):
            self.cursor.position -= 1
            name = self._name()
            token = name.identifier
            if token.value == "operator=":
                from pcc.frontends.cpp.operators import named_assignment
                naming = self._naming_class(name)
                if naming is None:
                    raise CppDiagnostic("cpp.undeclared", "undeclared name '" + "::".join(name.parts) + "'", token.coord)
                return named_assignment(self, naming, None, token.coord)
            symbol = self._template_named(self.scope.resolve_name(name))
        elif token.value not in TYPE_WORDS:
            if token.value == "static_assert" and self.template_function is not None:
                raise CppDiagnostic("cpp.unsupported.template-static-assert",
                                    "dependent static assertions require instantiation-time assertion checking", token.coord)
            self._unsupported(token)
        if symbol is not None:
            from pcc.frontends.cpp.closures import active, captured
            closure = active(self)
            enclosing_object = (outer_object(self, symbol, token.coord) if closure is None
                                else captured(self, closure, symbol, token.coord))
            if enclosing_object is not None:
                return enclosing_object
        if symbol is not None and symbol.kind == "variable-template":
            from pcc.frontends.cpp.retained_variable_templates import parse_use as parse_retained, retained
            from pcc.frontends.cpp.variable_templates import parse_use
            return (parse_retained if retained(symbol) else parse_use)(self, symbol, token.coord)
        if symbol is not None and symbol.kind == "class-template" and self._peek().value == "<":
            if self.template_function is not None:
                from pcc.frontends.cpp.dependent_template_values import parse_member
                return parse_member(self, symbol, token.coord)
            from pcc.frontends.cpp.template_id_members import member_expression
            return member_expression(self, symbol, token.coord)
        if symbol is not None and symbol.kind == "class-template" and self._peek().value in ("(", "{"):
            written_type = deduced_conversion(self, symbol, token.coord)
        if written_type is not None or token.value in TYPE_WORDS or symbol is not None and symbol.kind in (
                "type", "template-type", "class-template"):
            dtype = (written_type if written_type is not None else
                     canonical_type([token.value]) if token.value in TYPE_WORDS else symbol.dtype)
            return self._functional_conversion(dtype, token.coord)
        if symbol is not None and symbol.kind in ("namespace", "namespace-alias"):
            raise CppDiagnostic("cpp.not-a-value", "namespace name does not denote a value", token.coord)
        if (symbol is not None and symbol.kind == "function" and symbol.name == "main"
                and any(candidate.owner is not None and candidate.owner.kind == "namespace" and not candidate.owner.namespace_path()
                        for candidate in symbol.overloads)):
            raise CppDiagnostic("cpp.main-use", "C++ does not permit use of main", token.coord)
        explicit_arguments = None
        if (symbol is not None and symbol.kind == "function" and self._peek().value == "<"
                and any(candidate.template_parameters for candidate in symbol.overloads)):
            from pcc.frontends.cpp.retained_templates import selects_lanes, select_lane
            explicit_arguments = self._explicit_template_arguments(allow_class_types=(
                getattr(symbol, "class_owner", None) is not None or selects_lanes(self)
                or any(candidate.bind_signature_type for candidate in symbol.overloads)))
            select_lane(self, symbol.overloads, (), explicit_arguments)
            if self._peek().value != "(":
                from pcc.frontends.cpp.function_pointers import template_id_designator
                return template_id_designator(self, symbol, explicit_arguments, token.coord)
        from pcc.frontends.cpp.operators import callable_object
        if (not (symbol is not None and symbol.kind in ("value", "member", "template-function")
                 and callable_object(symbol.dtype))
                and self._accept("(")):
            if symbol is not None and symbol.kind != "function":
                if symbol.dtype is not None and dependent(symbol.dtype):
                    raise CppDiagnostic("cpp.unsupported.templates",
                                        "a call of an object of a dependent type needs its template arguments", token.coord)
                raise CppDiagnostic("cpp.not-callable", f"'{token.value}' is not callable", token.coord)
            arguments = []
            from pcc.frontends.cpp.references import ordinary_class_result_context
            allow_class_arguments = ordinary_class_result_context(self)
            if not self._accept(")"):
                while True:
                    arguments.append(self._call_argument(allow_class_arguments))
                    if self._accept(")"):
                        break
                    self._expect(",")
            if getattr(symbol, "class_owner", None) is not None:
                from pcc.frontends.cpp.member_template_calls import has_templates, call as call_template
                if has_templates(symbol):
                    return call_template(self, symbol, None, arguments, token.coord,
                                         named=True, explicit=explicit_arguments, naming=self._naming_class(name),
                                         virtual_dispatch=not name.global_scope and len(name.parts) == 1)
                from pcc.frontends.cpp.members import call_named_member
                return call_named_member(self, symbol, arguments, token.coord, naming=self._naming_class(name),
                                         virtual_dispatch=not name.global_scope and len(name.parts) == 1)
            # [basic.lookup.argdep]/1: parentheses around the name prevent the lookup in associated namespaces.
            unqualified_call = not enclosed and not name.global_scope and len(name.parts) == 1
            if unqualified_call:
                if (getattr(self, 'class_template_method', None) is not None
                        and arguments and any(argument_dependent(arg) for arg in explicit_arguments or ())):
                    raise CppDiagnostic("cpp.unsupported.dependent-lookup",
                                        "dependent explicit template arguments in class template members "
                                        "require typed call replay", token.coord)
                # No actual arguments means no associated argument types for
                # ADL. A dependent explicit template argument still needs the
                # existing definition-point snapshot and typed call replay.
                # Dependent argument types associate nothing here; the call
                # Pattern repeats ADL with the instantiated types.
                symbol = argument_dependent_lookup(token.value, [arg.dtype for arg in arguments], symbol, token.coord)
            if symbol is None:
                if not (unqualified_call and self.template_function is not None
                        and any(dependent(arg.dtype) for arg in arguments)):
                    error = self._undeclared(name, token)
                    error.unfound_call = unqualified_call and bool(arguments)
                    raise error
                # [temp.dep.candidate] An empty ordinary lookup set is valid.
                # Record it without adding a declaration to the current scope.
                symbol = Symbol(token.value, "function", token.coord)
            return self._call_expression(symbol, arguments, token.coord, explicit_arguments,
                                         unqualified_lookup=unqualified_call)
        if symbol is None:
            from pcc.frontends.cpp.function_names import NAMES, expression as function_name
            if token.value in NAMES and not name.global_scope and len(name.parts) == 1:
                return function_name(self, token)
            raise self._undeclared(name, token)
        default_binding = getattr(self, "default_argument_binding", None)
        if (default_binding is not None and symbol in default_binding.parameters
                and not self.unevaluated_depth):
            raise CppDiagnostic("cpp.default-argument-parameter-use",
                                "a parameter cannot be potentially evaluated in a default argument", token.coord)
        if symbol.kind == "function":
            from pcc.frontends.cpp.function_pointers import designator
            return designator(self, symbol, token.coord,
                              self._naming_class(name) if getattr(symbol, "class_owner", None) is not None else None)
        if symbol.kind == "template-value":
            return Expression(Pattern("template-value", token.coord, symbol.template_parameter),
                              symbol.dtype, symbol=symbol)
        if symbol.kind == "template-static-constant":
            return Expression(Pattern("member-static-constant", token.coord, symbol),
                              symbol.dtype, True, symbol, decltype_entity=symbol.dtype)
        if getattr(symbol, "value_only_constant", False) and not (
                symbol.constant_referent is not None and self.template_function is not None):
            if self.template_function is not None:
                return Expression(Pattern("constant-name", token.coord, (symbol, symbol.constant_fact)),
                                  symbol.dtype, True, symbol, constant_fact=symbol.constant_fact)
            from pcc.frontends.cpp.static_data_members import constant_value
            return constant_value(self, symbol, token.coord)
        if getattr(symbol, "template_static_constant", False):
            if self.template_function is not None:
                return Expression(Pattern("concrete-static-constant", token.coord, symbol),
                                  symbol.dtype, True, symbol, decltype_entity=symbol.dtype)
            from pcc.frontends.cpp.class_template_static_constants import value_expression
            return value_expression(self, symbol, token.coord)
        if getattr(symbol, "inline_object", None) is not None or symbol.template_definition is not None or (
                getattr(symbol, "static_data_member", False) and not symbol.defined):
            from pcc.frontends.cpp.static_data_members import object_expression
            return object_expression(self, symbol, token.coord)
        if symbol.kind == "placeholder":
            raise CppDiagnostic("cpp.invalid-placeholder",
                                "'" + token.value + "' is used in the initializer that gives its type", token.coord)
        if symbol.kind == "template-enumerator":
            # A member enumerator of the current instantiation is dependent.
            return Expression(Pattern("member-enumerator", token.coord, symbol), symbol.dtype, symbol=symbol)
        if symbol.kind == "template-constant":
            # [temp.param]/6: a non-type template parameter is a prvalue.
            return self._enum_constant_projection(symbol.dtype, symbol.constant_fact.value, token.coord)
        if symbol.kind == "template-function":
            from pcc.frontends.cpp.function_arguments import value as function_value
            return function_value(self, symbol.function_argument, token.coord)
        if symbol.kind == "enumerator":
            result = self._enum_constant_expression(symbol.dtype, symbol.enum_value, token.coord)
            result.decltype_entity = symbol.dtype
            return result
        if symbol.kind == "member":
            if default_binding is not None:
                # [dcl.fct.default]/9 is stricter than the general unevaluated
                # no-object rule. Explicit obj.member is handled by member_access
                # instead; pointer-to-member defaults remain a capability gap.
                raise CppDiagnostic("cpp.unsupported.default-argument-context",
                                    "bare non-static members cannot be default values here; pointer-to-member defaults are not implemented", token.coord)
            object_available = self._has_implicit_object(symbol.class_owner)
            qualified_address = (address_operand and (name.global_scope or len(name.parts) > 1)
                                 and self._peek().value not in (".", "->", "[", "++", "--"))
            if (self.unevaluated_depth or qualified_address) and not object_available:
                # [expr.prim.id]/2.3 permits a no-object data member name in
                # an unevaluated operand, with ordinary lookup/access intact.
                # [expr.unary.op]/3 also permits the immediate qualified-id
                # operand of &: preserve its descriptor for the existing
                # pointer-to-member capability diagnostic, never emit it as T*.
                result = Expression(c_ast.ID(symbol.c_name, token.coord), symbol.dtype,
                                    True, symbol)
            else:
                # [class.mfct.non-static]/3 still transforms the id through
                # implicit this in unevaluated contexts. Reuse the same cv and
                # mutable-member checks; sizeof must not admit writes to const.
                this = self._implicit_object(symbol.class_owner, token.coord)
                if ((name.global_scope or len(name.parts) > 1)
                        and unqualified(unqualified(this.dtype).pointee) is not symbol.class_owner):
                    # A derived class can hide the member that `B::name` names, and another base can have the name.
                    from pcc.frontends.cpp.classes import named_data_member
                    result = named_data_member(self, symbol, symbol.class_owner, token.coord)
                else:
                    result = member_access(self, this, "->", token)
            result.decltype_entity = symbol.dtype
            result.bit_field = symbol.bit_width
            if name.global_scope or len(name.parts) > 1:
                result.qualified_member = symbol
            return result
        if self.template_function is not None and getattr(symbol, "namespace_object", False):
            fact = symbol.constant_fact
            if (isinstance(symbol.dtype, ConstType) and self.types.integral(symbol.dtype)
                    and symbol.initialization_complete and fact is not None and fact.status == KNOWN):
                # Capture this declaration's completed integral constant proof,
                # not its spelling or a later lookup in the caller's scope.
                return Expression(Pattern("constant-name", token.coord, (symbol, fact)),
                                  symbol.dtype, True, symbol, constant_fact=fact)
            raise CppDiagnostic("cpp.unsupported.namespace-object-templates",
                                "template namespace object bindings require a completed integral constant", token.coord)
        if self.template_function is not None:
            if (getattr(self.template_function, 'ordinary_member_template', False)
                    or getattr(self.template_function, 'scalar_reference_template', False)) and isinstance(symbol.dtype, ReferenceType):
                return Expression(Pattern('name', token.coord, symbol), symbol.dtype.referent,
                                  True, symbol, decltype_entity=symbol.dtype)
            return Expression(Pattern("name", token.coord, symbol), symbol.dtype,
                              symbol.kind == "value", symbol)
        node = None
        if getattr(symbol, "thread_local", False) and (
                getattr(symbol, "namespace_object", False) or getattr(symbol, "static_data_member", False)):
            from pcc.frontends.cpp.thread_objects import used
            node = used(self, symbol, token.coord)
        node = node or c_ast.ID(symbol.c_name, token.coord)
        if isinstance(symbol.dtype, ReferenceType):
            return self._referent_of(symbol, node, token.coord)
        fact = self._symbol_constant_fact(symbol, token.coord)
        return Expression(node, symbol.dtype,
                          symbol.kind == "value", symbol,
                          constant_fact=fact,
                          discarded_known=symbol.kind == "value" and (is_class_type(symbol.dtype)
                                                                     or unqualified(symbol.dtype) == "nullptr"),
                          discarded_fact=fact, decltype_entity=symbol.dtype)

    def _referent_of(self, symbol, address, coord):
        """The lvalue that the reference `symbol`, which has the value `address`, is bound to."""
        no_fetch = is_class_type(symbol.dtype.referent) or unqualified(symbol.dtype.referent) == "nullptr"
        # Observe the established binding without fetching its referent.
        # Keeping its address evaluation also avoids inventing an ICE proof.
        result = Expression(c_ast.UnaryOp('*', address, coord),
                            symbol.dtype.referent, True, symbol, discarded_known=no_fetch,
                            discarded_node=address if no_fetch else None,
                            constant_fact=glvalue_fact(symbol.dtype.referent, self.types, coord))
        # A structured binding is lowered as a reference to an element of the type `bound_type`.
        result.decltype_entity = getattr(symbol, "bound_type", symbol.dtype)
        return result

    def _enum_constant_expression(self, dtype, value, coord):
        # Enumerator values have no storage. Project their already-checked
        # value, but preserve the nominal type and never mark zero as a null
        # pointer literal. Definition-body enumerators still have integer type.
        if self.template_function is not None or self.instantiating_template:
            raise CppDiagnostic("cpp.unsupported.enum-templates",
                                "enum expressions in templates require dependent lookup", coord)
        return self._enum_constant_projection(dtype, value, coord)

    def _enum_constant_projection(self, dtype, value, coord):
        """Project a checked enumerator value; template contexts resolve it first."""
        if is_enum_type(dtype) and not unqualified(dtype).complete:
            raise CppDiagnostic("cpp.incomplete-enum", "enum value initialization requires a complete type", coord)
        scalar = unqualified(dtype).underlying if is_enum_type(dtype) else unqualified(dtype)
        node = integer_node(value, scalar, coord)
        typename = c_ast.Typename(None, [], self._scalar_type(None, dtype, coord), coord)
        return Expression(c_ast.Cast(typename, node, coord), dtype,
                          constant_fact=known(dtype, value, coord))

    def _substitute_pattern_type(self, dtype, bindings, coord):
        context = getattr(self, 'class_template_instance', None)
        if context is None:
            specialization = getattr(self, 'template_specialization', None)
            if specialization is not None:
                from pcc.frontends.cpp.class_templates import substitute_member
                return substitute_member(dtype, bindings, specialization, coord, self)
            if getattr(self, 'member_template_instance', None) is not None:
                from pcc.frontends.cpp.class_templates import specialization
                return substitute(dtype, bindings, instantiate_class=lambda sym, args, at: specialization(self, sym, args, at))
            return substitute(dtype, bindings)
        from pcc.frontends.cpp.class_templates import substitute_member
        return substitute_member(dtype, bindings, context.symbol.class_owner, coord, self)

    def _instantiate_expression(self, expression, bindings, environment):
        pattern = expression.node if isinstance(expression, Expression) else expression
        kind, coord = pattern.kind, pattern.coord
        if kind == 'sizeof':
            from pcc.frontends.cpp.size_queries import sizeof_type
            self.unevaluated_depth += 1
            try:
                if pattern.children:
                    operand = self._instantiate_expression(pattern.children[0], bindings, environment)
                    dtype = operand.dtype
                else:
                    dtype = self._substitute_pattern_type(pattern.value, bindings, coord)
                size = sizeof_type(dtype, self.types, coord)
            finally:
                self.unevaluated_depth -= 1
            return self._sizeof_result(size, coord)
        if kind == "literal":
            literal_kind, value, dtype, integer_value = pattern.value
            return self._literal(literal_kind, value, dtype, coord, integer_value)
        if kind == 'assertion-failure':
            from pcc.frontends.cpp.assertions import failure
            return failure(self, pattern.value, coord)
        if kind == "function-name":
            from pcc.frontends.cpp.function_names import instantiate as instantiate_function_name
            return instantiate_function_name(self, pattern, environment)
        if kind == "string-literal":
            from pcc.frontends.cpp.string_literals import literal_expression
            spelling, length = pattern.value
            return literal_expression(spelling, length, coord)
        if kind in ("template-value", "constant-name"):
            argument = (bindings[pattern.value.index] if kind == "template-value" else pattern.value[1])
            # Project a checked typed value; bool/character/small integers need
            # an explicit C cast because an integer AST token alone is int.
            node = integer_node(argument.value, argument.dtype, coord)
            typename = c_ast.Typename(None, [], self._scalar_type(None, argument.dtype, coord), coord)
            return Expression(c_ast.Cast(typename, node, coord), argument.dtype,
                              constant_fact=known(argument.dtype, argument.value, coord))
        if kind == "dependent-qualified-value":
            from pcc.frontends.cpp.dependent_template_values import replay_member
            return replay_member(self, pattern.value, bindings, coord)
        if kind == "variable-template-value":
            from pcc.frontends.cpp.variable_templates import replay_use
            return replay_use(self, pattern.value, bindings, coord)
        if kind == "type-query":
            from pcc.frontends.cpp.type_traits_queries import replay
            return replay(self, pattern.value, bindings, coord)
        if kind in ("member-static-constant", "concrete-static-constant"):
            from pcc.frontends.cpp.class_template_static_constants import replay_constant
            return replay_constant(self, pattern.value, coord)
        if kind == "member-enumerator":
            from pcc.frontends.cpp.class_template_enums import enumerator_expression
            return enumerator_expression(self, pattern.value, coord)
        if kind in ("name", "member-this"):
            symbol = pattern.value
            return environment[id(symbol)]
        if kind == 'member-field':
            member, operator, token = pattern.value
            base = self._instantiate_expression(pattern.children[0], bindings, environment)
            return member_access(self, base, operator, token)
        if kind in ('function-member-field', 'function-member-call'):
            from pcc.frontends.cpp.member_template_patterns import replay
            return replay(self, pattern, bindings, environment)
        if kind == 'member-placement-new':
            from pcc.frontends.cpp.member_placement_patterns import instantiate
            return instantiate(self, pattern, bindings, environment)
        if kind == 'new-array':
            from pcc.frontends.cpp.allocation_patterns import instantiate_array_new
            return instantiate_array_new(self, pattern, bindings, environment)
        if kind == 'new-object':
            from pcc.frontends.cpp.allocation import instantiate_new
            return instantiate_new(self, pattern, bindings, environment)
        if kind == 'static-cast':
            target = self._substitute_pattern_type(pattern.value, bindings, coord)
            operand = self._instantiate_expression(pattern.children[0], bindings, environment)
            return self._explicit_arithmetic_cast(target, operand, coord, 'static_cast')
        arguments = [self._instantiate_expression(child, bindings, environment)
                     for child in pattern.children]
        if kind == 'conditional':
            from pcc.frontends.cpp.conditional_expressions import conditional_expression
            return conditional_expression(self, arguments[0], arguments[1], arguments[2], coord)
        if kind == 'comma':
            from pcc.frontends.cpp.conditional_expressions import comma_expression
            return comma_expression(self, arguments[0], arguments[1], coord)
        if kind == 'subscript':
            return self._subscript_expression(arguments[0], arguments[1], coord)
        if kind == 'array-decay':
            return self._decay_array(arguments[0])
        if kind == 'delete':
            from pcc.frontends.cpp.allocation import lower_delete
            global_only, array = pattern.value
            return lower_delete(self, arguments[0], global_only, array, coord)
        if kind == 'dependent-member-call':
            from pcc.frontends.cpp.classes import ClassType, require_complete
            from pcc.frontends.cpp.members import call_member, call_static_member, is_static_group
            token, operator = pattern.value
            receiver, arguments = arguments[0], arguments[1:]
            owner = unqualified(receiver.dtype)
            if operator == '->':
                owner = unqualified(owner.pointee) if isinstance(owner, PointerType) else None
            if not isinstance(owner, ClassType):
                raise CppDiagnostic('cpp.invalid-member-access', 'member call requires a class object', coord)
            require_complete(owner, coord)
            group = owner.definition.scope.names.get(token.value)
            if group is None or group.kind != 'function':
                raise CppDiagnostic('cpp.no-member', "class '" + owner.name + "' has no member function '"
                                    + token.value + "'", coord)
            if is_static_group(group):
                return call_static_member(self, group, arguments, coord, receiver.node)
            if operator == '.':
                receiver = self._unary_expression('&', receiver, coord)
            return call_member(self, group, receiver, arguments, coord, True)
        if kind == 'member-call':
            from pcc.frontends.cpp.members import call_member, call_static_member
            group, static, has_receiver, address_available = pattern.value
            context = self.class_template_instance
            concrete = context.symbol.class_owner.template_member_groups[group]
            receiver = arguments.pop(0) if has_receiver else None
            if static:
                return call_static_member(self, concrete, arguments, coord,
                                          None if receiver is None else receiver.node)
            return call_member(self, concrete, receiver, arguments, coord, address_available)
        if kind == "cast":
            original_type, force, contextual = pattern.value
            dtype = self._substitute_pattern_type(original_type, bindings, coord)
            return Expression(self._convert(arguments[0], dtype, coord, force=force, contextual=contextual), dtype,
                              constant_fact=converted_fact(self._constant_fact(arguments[0]), dtype,
                                                           self.types, coord, allow_scoped=force))
        if kind == "binary":
            return self._binary_expression(pattern.value, arguments[0], arguments[1], coord)
        if kind == "unary":
            return self._unary_expression(pattern.value, arguments[0], coord)
        if kind == "increment":
            operator, postfix = pattern.value
            return self._increment_expression(operator, arguments[0], coord, postfix)
        if kind == "assignment":
            return self._assignment_expression(arguments[0], arguments[1], coord)
        if kind == "compound-assignment":
            return self._compound_assignment_expression(pattern.value, arguments[0], arguments[1], coord)
        if kind == "call":
            if isinstance(pattern.value, tuple):
                group, explicit = pattern.value
                substituted = tuple(TemplateArgument(
                    argument.kind,
                    substitute(argument.value, bindings) if argument.kind != "value" else
                    self._instantiate_expression(argument.value, bindings, environment),
                    argument.coord, argument.tokens) for argument in explicit)
                return self._call_expression(self._instantiation_candidates(group, arguments, coord),
                                             arguments, coord, substituted)
            return self._call_expression(self._instantiation_candidates(pattern.value, arguments, coord),
                                         arguments, coord)
        raise CppDiagnostic("cpp.internal-pattern", "unknown expression pattern", coord)

    def _instantiation_candidates(self, group, arguments, coord):
        """N4659 [temp.dep.candidate]: an unqualified dependent call keeps its
        definition-point candidates and adds those argument-dependent lookup
        finds from the instantiated argument types. Qualified, member and
        non-dependent calls keep exactly their recorded group."""
        if not getattr(group, "instantiation_adl", False):
            return group
        ordinary = group if group.overloads else None
        candidates = argument_dependent_lookup(group.name, [argument.dtype for argument in arguments],
                                               ordinary, coord)
        if candidates is None:
            raise CppDiagnostic("cpp.undeclared", f"undeclared name '{group.name}'", coord)
        return candidates

    def _instantiate_statements(self, patterns, bindings, environment):
        """Statements of one block; a declaration list adds no scope of its own."""
        items = []
        for pattern in patterns:
            if pattern.kind == "declaration-list":
                items.extend(self._instantiate_statements(pattern.children, bindings, environment))
            else:
                items.append(self._instantiate_statement(pattern, bindings, environment))
        return items

    def _instantiate_statement(self, pattern, bindings, environment):
        kind, coord = pattern.kind, pattern.coord
        if kind == "block":
            return c_ast.Compound(self._instantiate_statements(pattern.children, bindings, environment), coord)
        if kind == "declaration-list":
            return c_ast.Compound(self._instantiate_statements([pattern], bindings, environment), coord)
        if kind == "empty":
            return c_ast.EmptyStatement(coord)
        if kind == "if":
            condition = self._instantiate_expression(pattern.children[0], bindings, environment)
            consequent = self._instantiate_statement(pattern.children[1], bindings, environment)
            alternative = (self._instantiate_statement(pattern.children[2], bindings, environment)
                           if len(pattern.children) > 2 else None)
            from pcc.frontends.cpp.inline_functions import if_statement
            return if_statement(self._constant_fact(condition), condition.node, consequent, alternative, coord)
        if kind == "if-constexpr":
            # [stmt.if]/2: the discarded substatement is not instantiated.
            condition = self._constant_condition_value(
                self._instantiate_expression(pattern.children[0], bindings, environment))
            taken = pattern.children[1:][0 if condition.constant_fact.value else 1:][:1]
            return (self._instantiate_statement(taken[0], bindings, environment) if taken
                    else c_ast.EmptyStatement(coord))
        if kind == "for":
            local = dict(environment)
            init, condition, step, body = pattern.children
            before = []
            if init is not None and init.kind == "declaration-list":
                before, init = self._instantiate_statements([init], bindings, local), None
            init_node = None if init is None else self._instantiate_statement(init, bindings, local)
            condition_node = None if condition is None else self._instantiate_expression(condition, bindings, local).node
            step_node = None if step is None else self._instantiate_statement(step, bindings, local)
            body_node = self._instantiate_statement(body, bindings, local)
            return c_ast.Compound([*before, c_ast.For(init_node, condition_node, step_node, body_node, coord)], coord)
        if kind == "discarded-sequence":
            return c_ast.ExprList([self._discarded_value_node(self._instantiate_expression(child, bindings, environment))
                                   for child in pattern.children], coord)
        if kind == "do-while":
            condition = self._instantiate_expression(pattern.children[0], bindings, environment)
            body = self._instantiate_statement(pattern.children[1], bindings, dict(environment))
            return c_ast.DoWhile(condition.node, body, coord)
        if kind == "while":
            condition = self._instantiate_expression(pattern.children[0], bindings, environment)
            body = self._instantiate_statement(pattern.children[1], bindings, environment)
            return c_ast.While(condition.node, body, coord)
        if kind in ("break", "continue"):
            return c_ast.Break(coord) if kind == "break" else c_ast.Continue(coord)
        if kind == "decl":
            symbol, direct_initializer = pattern.value
            dtype = self._substitute_pattern_type(symbol.dtype, bindings, coord)
            if (getattr(self, 'class_template_instance', None) is not None
                    and (is_class_type(dtype) or isinstance(dtype, ReferenceType) or contains_array(dtype))):
                raise CppDiagnostic('cpp.unsupported.member-templates',
                                    'class template local subobjects/references/arrays require lifetime-aware Pattern replay', coord)
            self._check_object_type(dtype, coord)
            if isinstance(dtype, ConstType) and not pattern.children:
                raise CppDiagnostic("cpp.const-initializer", "const objects require an initializer", coord)
            environment[id(symbol)] = Expression(c_ast.ID(symbol.c_name, coord), dtype, True)
            init = None
            if pattern.children:
                expression = self._instantiate_expression(pattern.children[0], bindings, environment)
                init = self._convert(expression, dtype, coord, contextual=direct_initializer)
            return self._decl(symbol.c_name, dtype, coord, init)
        if kind == "return":
            expression = (self._instantiate_expression(pattern.children[0], bindings, environment)
                          if pattern.children else None)
            return self._return_statement(expression, coord)
        return self._discarded_value_node(self._instantiate_expression(pattern, bindings, environment))

    def _instantiate_body(self, instance, request_coord):
        if getattr(instance, 'class_owner', None) is not None:
            from pcc.frontends.cpp.member_template_instances import instantiate_body
            return instantiate_body(self, instance, request_coord)
        origin = instance.template_origin
        if self.templates_bind_tokens and origin.kept_definition is not None:
            from pcc.frontends.cpp.retained_templates import bind_tokens
            bind_tokens(self, origin)
        if origin.retained_body is not None:
            from pcc.frontends.cpp.retained_templates import instantiate_body
            return instantiate_body(self, instance, request_coord)
        if origin.bind_signature_type is not None or origin.pattern is None:
            from pcc.frontends.cpp.retained_templates import external_declaration
            return external_declaration(self, instance, request_coord)
        parameters = []
        environment = {}
        for symbol, dtype in zip(origin.parameter_symbols, instance.parameters):
            if dtype == "void":
                raise CppDiagnostic("cpp.invalid-parameter",
                                    "template substitution formed a void parameter", symbol.coord)
            parameters.append(self._decl(symbol.c_name, dtype, symbol.coord))
            address = c_ast.ID(symbol.c_name, symbol.coord)
            if isinstance(dtype, ReferenceType):
                if not getattr(origin, "scalar_reference_template", False):
                    raise CppDiagnostic("cpp.unsupported.references", "reference template projection is not implemented", symbol.coord)
                environment[id(symbol)] = Expression(c_ast.UnaryOp("*", address, symbol.coord),
                                                    dtype.referent, True)
            else:
                environment[id(symbol)] = Expression(address, dtype, True)
        declaration = self._decl(instance.c_name, instance.dtype, origin.coord)
        from pcc.backend.definition_linkage import supports_external_odr_function_definitions
        if instance.internal_linkage:
            declaration.storage = ["static"]
        elif supports_external_odr_function_definitions(self.types.target_triple):
            instance.definition_linkage = declaration.definition_linkage = "external_odr"
        declaration.type = c_ast.FuncDecl(c_ast.ParamList(parameters, origin.coord),
                                          declaration.type, origin.coord)
        previous_return = self.return_type
        previous_instantiating = self.instantiating_template
        self.return_type = instance.dtype
        self.instantiating_template = True
        try:
            body = self._instantiate_statement(origin.pattern, instance.template_arguments, environment)
        except CppDiagnostic as error:
            raise CppDiagnostic(error.code, error.message + " (while instantiating " + instance.c_name
                                + " requested at " + str(request_coord) + ")", error.coord)
        finally:
            self.return_type = previous_return
            self.instantiating_template = previous_instantiating
        return c_ast.FuncDef(declaration, None, body, origin.coord)
