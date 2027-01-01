"""Nominal C++ class identity and checked projection to PCC's C object model.

This layer owns class declaration/completeness, non-static data members and
access. It does not erase class syntax or give a C struct C++ constructor
semantics. Implicit trivial special members and bounded complete-object
constructors use this layout; constructors.py owns explicit construction of
scalar/pointer subobjects and declared C1 members.
destructors.py and lifetimes.py own explicitly declared member destruction on
every exit. inheritance.py owns single non-virtual bases and
virtual_functions.py the table pointer, overriding and dispatch.
implicit_members.py makes the special members that a class leaves out. Multiple
and virtual bases, union member functions and non-trivial union members remain
gaps. A union is a class whose data members share offset 0 ([class.union]);
only trivial members are admitted, so its implicit special members are trivial.

The parser and this module share ``Scope``/``Symbol``. There is no second
ordinary-name lookup implementation. Physical layout is performed by the
existing C aggregate layout and self backend, not calculated here. Empty
complete classes receive one storage byte, as required by the Itanium ABI.

Rules: C++17 draft N4659 [class], [class.mem], [class.access], [dcl.init],
[class.default.ctor], with the CWG 2394 defect resolution for const class
members; Itanium C++ ABI sections 2.2 and 2.4. Tests are original
PCC cases, not copied compiler-suite inputs.
"""

from pcc.frontends.cpp import constinit
from pcc.frontends.cpp.class_result_guards import pending_node, reject_pending

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import deduced_results
from pcc.frontends.cpp.base_graph import inherited
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.elaborated_types import final_specifier, names_type
from pcc.frontends.cpp.constants import NOT_CONSTANT, glvalue_fact, not_constant, unmodeled
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import (
    TYPE_WORDS, ArrayType, ConstType, FlexibleBound, PointerType, ReferenceType, array_type, contains_function, is_enum_type, local_entity,
    pointer_type, qualify_const, qualify_volatile, unqualified, volatile_qualified,
)


class ClassType:
    """One declaration identity, retained through forwards, aliases and cv.

    Equality is deliberately object identity. Equal spelling in two scopes is
    not equal C++ type identity, and a definition must complete its earlier
    declaration rather than replace it with a structurally equal object.
    ``qualified_name`` is a source name, whereas ``c_tag`` is an internal C AST
    tag and must never be used as a C++ ABI type encoding.
    """

    cpp_class_type = True

    def __init__(self, name, qualified_name, coord, internal_linkage=False,
                 declaration_scope=None):
        self.name = name
        self.qualified_name = tuple(qualified_name)
        self.coord = coord
        self.internal_linkage = internal_linkage
        self.declaration_scope = declaration_scope
        self.declaration_symbol = None
        self.c_tag = "__pcc_cpp_class_" + "".join(
            str(len(part)) + part for part in self.qualified_name
        )
        self.definition = None
        self.definition_read = False  # Whether the parser has reached the bases or members of an ordinary class.
        # Fixed by the first declaration's class-key ([dcl.type.elab]/3).
        self.is_union = False
        self.member_union = False  # The union of a `union { ... };` or `union { ... } a;` in a class.
        self.requested_alignment = 0
        self.gnu_alignment = False  # Whether the GNU attribute requests it.
        self.pack_limit = 0  # The largest alignment of its members under `#pragma pack`, or 0.
        self.empty_base_alignment = 0
        # A class-virt-specifier belongs to this canonical nominal identity,
        # not a spelling, typedef, projected C tag or individual declaration.
        self.is_final = False
        # What the body of a lambda-expression can name, if this is its class (closures.py).
        self.closure = None
        # The function around this class, its name there and the discriminator (types.local_entity).
        self.local_name = None
        # The classes that name this class as a friend.
        self.friend_of = []
        # Functions declared with this class before its definition (pending_signatures.py).
        self.awaiting_functions = []
        self.awaiting_prototypes = []  # What fills the C types that such a function has in virtual tables.
        self.awaiting_friends = []
        self.awaiting_outside = []  # Members of class templates that are defined with this class (outside_members.py).
        self.select_layout = None  # Chooses again between the partial specializations that define this class.

    def selected_pattern(self):
        """The template or partial specialization that defines this specialization.

        [temp.class.spec.match]: the instantiation chooses it. A class that is
        only named may have been matched against a class without a definition.
        """
        if self.select_layout is not None and self.layout_state == "incomplete":
            self.select_layout()
        return self.layout_pattern

    @property
    def complete(self):
        return self.definition is not None and self.definition.complete

    @property
    def friends_need_layout(self):
        """Whether completing this specialization declares friends that a call can find."""
        return (getattr(self, "layout_state", None) == "incomplete"
                and getattr(self.selected_pattern(), "declares_friends", False))


def is_class_type(dtype):
    return isinstance(unqualified(dtype), ClassType)


def complete_if_defined(dtype, coord=None):
    """The class, complete if its template has a definition ([temp.inst]/2)."""
    owner = unqualified(dtype)
    if (getattr(owner, "complete_layout", None) is not None and getattr(owner, "layout_state", None) == "incomplete"
            and owner.selected_pattern().members is not None):
        owner.complete_layout(coord)
    return owner


def being_completed(dtype):
    """Whether the definition of this class is being read now, such as that of the class that names this base."""
    return (dtype.definition_read or getattr(dtype, "layout_state", None) == "in-progress") and not dtype.complete


def require_complete(dtype, coord):
    """Require an object type to be complete, without completing pointees."""
    dtype = unqualified(dtype)
    if isinstance(dtype, ClassType) and getattr(dtype, 'layout_state', None) == 'failed':
        # A late layout/emission check can fail after a definition was marked
        # complete. Never let that predicate erase the original sticky error.
        raise dtype.layout_failure
    if isinstance(dtype, ClassType) and not dtype.complete:
        complete_layout = getattr(dtype, "complete_layout", None)
        if complete_layout is not None:
            complete_layout(coord)
    if isinstance(dtype, ClassType) and not dtype.complete:
        raise CppDiagnostic(
            "cpp.incomplete-class", "incomplete class '" + dtype.name + "'", coord
        )


def c_record(dtype, declarations, coord):
    """The C record of a class: a union's members share offset 0."""
    record = c_ast.Union if getattr(dtype, "is_union", False) else c_ast.Struct
    attributes = ()
    alignment = max(dtype.requested_alignment, dtype.empty_base_alignment)
    if declarations is not None and alignment:
        amount = c_ast.Constant("int", str(alignment), coord)
        attributes = (c_ast.GnuAttribute("aligned", [amount], coord),)
    if declarations is not None and dtype.pack_limit:
        from pcc.frontends.c.parse.pragma_pack import attribute
        attributes += (attribute(dtype.pack_limit, coord),)
    return record(dtype.c_tag, declarations, coord, attributes=attributes)


def c_class_type(name, dtype, coord):
    """Project a class type reference, retaining top-level cv-qualifiers."""
    qualifiers = ["const"] if isinstance(dtype, ConstType) else []
    if volatile_qualified(dtype):
        qualifiers.append("volatile")
    dtype = unqualified(dtype)
    if not isinstance(dtype, ClassType):
        raise TypeError("c_class_type requires a C++ class type")
    return c_ast.TypeDecl(name, qualifiers, c_record(dtype, None, coord), coord)


def element_class(dtype):
    """The class of an object of this type, or of the elements of an array, or None."""
    dtype = unqualified(dtype)
    while array_type(dtype):
        dtype = unqualified(dtype.element)
    return dtype if is_class_type(dtype) else None


def trivial_special_members(dtype, derived=False):
    """Whether every special member of this object type is implicit and trivial.

    Scalars, pointers, enums, arrays of them and classes without declared
    constructors/destructor, virtual functions, bases or default member
    initializers whose members are themselves trivial. A union may hold such
    a member with its own special members staying trivial ([class.union]/2),
    and an array of such a class needs no element lifetime actions. `derived`
    admits a class with such a base.
    """
    plain = unqualified(dtype)
    while array_type(plain):
        plain = unqualified(plain.element)
    if not isinstance(plain, ClassType):
        return True
    definition = plain.definition
    if definition is None:
        return False
    return (not definition.constructors.overloads and not definition.calls_destructor()
            and not definition.dynamic
            and (derived or not definition.bases)
            and all([trivial_special_members(specifier.dtype, True) for specifier in definition.bases])
            and all(getattr(member, "default_initializer_tokens", None) is None
                    and trivial_special_members(member.dtype, derived) for member in definition.members))


class ClassDefinition:
    def __init__(self, dtype, parent, class_key="struct"):
        if class_key not in ("class", "struct", "union"):
            raise ValueError("invalid class-key")
        if dtype.definition is not None:
            raise CppDiagnostic(
                "cpp.class-redefinition", "redefinition of class '" + dtype.name + "'",
                dtype.coord,
            )
        self.dtype = dtype
        self.scope = Scope(parent, kind="class", name=dtype.name)
        self.scope.class_type = dtype
        self.cpp20 = self.scope.global_scope().cpp20
        self.empty_byte = self.scope.global_scope().empty_byte
        self.class_key = class_key
        self.access = "private" if class_key == "class" else "public"
        self.members = []
        self.unnamed_bit_fields = []
        self.method_declarations = []
        self.awaited_declarations = []  # Of functions that are no members (pending_signatures.py).
        self.nested_definitions = []
        self.nested_declarations = []
        self.inline_constructors = []
        self.delegations = {}  # Of its constructors, by linker names.
        self.inherits_constructors = None
        self.defaulted_constructors = []
        # Copy and move members defaulted here, by name (defaulted_copies.py).
        self.defaulted_copies = {}
        self.defaulted_copy_access = {}  # Of those that are not public.
        self.nonthrowing_copies = set()
        # The implicit copies by whether they assign (implicit_members.py).
        self.implicit_copies = {}
        self.inline_methods = []
        self.conversion_functions = []
        self.member_templates = []
        self.pending_member_templates = []
        self.default_arguments = []
        # Where members take this class by value before it is complete.
        self.own_value_parameters = []
        self.awaiting_definitions = []  # The functions that use a member class defined later (pending_signatures.py).
        # Member functions whose exception specification awaits the complete class.
        self.exception_conditions = []
        # Nominal class identities, not copied declarations or access flags.
        # Forward completion must not replace the nominated friend's identity.
        # A class template or an undeclared name is a FriendName (friend_classes.py).
        self.friend_classes = []
        # The friend functions (friend_functions.py), declared when the class is
        # complete from the tokens in `friend_declarations`, and those defined here.
        self.friend_functions, self.friend_declarations, self.friend_bodies = [], [], []
        # ABI lexical ordinal for unnamed class-scope types, including empty ones.
        self.unnamed_type_count = 0
        self.constructors = Symbol(dtype.name, "function", dtype.coord)
        self.destructor = None
        self.requires_destruction = None  # Of a complete class (member_initialization.py).
        self.trivial_destructor = False  # A public `~C() = default;` that destroys nothing.
        # Virtual members in declaration order: the table entry order.
        self.virtual_functions = []
        # The BaseSpecifiers of the direct bases (base_graph.py).
        self.bases = ()
        self.inherited = None  # What the class has from them (base_graph.inherited).
        self.using_declarations = []  # member_using.py
        self.used_assignments = []  # The same for `operator=`.
        # The tables of a complete dynamic class (virtual_tables.py) and its layout (base_layout.py).
        self.virtual_tables, self.record = [], None
        self.pod, self.empty_subobjects = None, None  # Of a complete class, for the layout of others (base_layout.py).
        self.tables_from_caller = False  # Whether constructors get the tables from their callers (virtual_tables.py).
        self.uses_tables = False  # Whether a constructor or destructor of this unit stores their addresses.
        self.complete = False
        # The enclosing declaration provides the injected name for the current
        # ordinary non-template class boundary. A data member can hide it just
        # as it can hide another enclosing type name; no lexer reclassification.
        dtype.definition = self

    def set_access(self, access):
        if access not in ("public", "protected", "private"):
            raise ValueError("invalid class access specifier")
        self.access = access

    def add_member(self, symbol, mutable=False):
        if self.complete:
            raise ValueError("cannot append a member to a completed class")
        dtype = unqualified(symbol.dtype)
        if isinstance(dtype, ReferenceType):
            from pcc.frontends.cpp.reference_members import check_declared
            check_declared(self.dtype, symbol, mutable)
            return self._declare_member(symbol, mutable)
        leaf = dtype
        while array_type(leaf):
            leaf = unqualified(leaf.element)
        if contains_function(leaf) and not pointer_type(leaf):
            raise CppDiagnostic("cpp.unsupported.function-pointers",
                                "only pointers to functions are implemented as function data members", symbol.coord)
        from pcc.frontends.cpp.data_member_pointers import require_storage
        if self.dtype.closure is None:  # Nothing fills a closure object with zeros.
            require_storage(dtype, symbol.coord)
        last = self.members[-1].dtype if self.members else None
        if array_type(last) and isinstance(last.bound, FlexibleBound):
            raise CppDiagnostic("cpp.invalid-flexible-array", "a flexible array must be the last member of its class",
                                symbol.coord)
        if array_type(dtype) and dtype.bound is None:
            if self.dtype.is_union:
                raise CppDiagnostic("cpp.invalid-flexible-array", "a union cannot have a flexible array member", symbol.coord)
            if not self.members:
                raise CppDiagnostic("cpp.invalid-array-bound", "a class cannot have only a flexible array member", symbol.coord)
            element = element_class(dtype)
            if element is not None:
                require_complete(element, symbol.coord)
                if element.definition.calls_destructor():
                    raise CppDiagnostic("cpp.invalid-flexible-array",
                                        "the elements of a flexible array need a trivial destructor", symbol.coord)
            symbol.dtype = ArrayType(symbol.dtype.element, FlexibleBound())
            dtype = unqualified(symbol.dtype)
        if array_type(dtype):
            from pcc.frontends.cpp.arrays import require_trivial_member_array
            require_trivial_member_array(dtype, symbol.coord, allow_class=True)
        if dtype == "void":
            raise CppDiagnostic(
                "cpp.invalid-object-type", "a data member cannot have type void", symbol.coord
            )
        require_complete(dtype, symbol.coord)
        from pcc.frontends.cpp.virtual_functions import require_concrete
        require_concrete(dtype, symbol.coord)
        from pcc.frontends.cpp.arrays import const_array_elements
        if mutable and const_array_elements(symbol.dtype):
            raise CppDiagnostic(
                "cpp.invalid-mutable", "a mutable member cannot be const-qualified", symbol.coord
            )
        return self._declare_member(symbol, mutable)

    def _declare_member(self, symbol, mutable):
        symbol.kind = "member"
        symbol.access = self.access
        symbol.mutable = mutable
        symbol.class_owner = self.dtype
        self.scope.declare(symbol)
        self.members.append(symbol)
        return symbol

    def add_unnamed_member(self, symbol):
        """The object of an anonymous union, which no name in the scope denotes."""
        symbol.unnamed_object = True
        symbol.access, symbol.mutable, symbol.class_owner = self.access, False, self.dtype
        self.members.append(symbol)

    def calls_destructor(self):
        """Whether this class declares a destructor that is not trivial ([class.dtor]/6) or not usable everywhere."""
        return self.destructor is not None and not self.trivial_destructor

    def finish(self):
        from pcc.frontends.cpp.anonymous_unions import is_unnamed
        from pcc.frontends.cpp.member_initialization import require_declared_constructor
        if self.destructor is not None and not getattr(self.destructor, 'destructor_defaulted', False):
            from pcc.frontends.cpp.destructors import member_destructors
            member_destructors(self)
        if self.constructors.overloads:
            for member in self.members:
                # [class.base.init]/9: a constructor does not initialize a variant member that it does not name.
                if element_class(member.dtype) is not None and not self.dtype.is_union and not is_unnamed(member):
                    require_declared_constructor(member)
                if member.name == self.dtype.name and not all(
                        getattr(item, "constructor_implicit", False) for item in self.constructors.overloads):
                    raise CppDiagnostic("cpp.class-name-member",
                                        "a class with a constructor cannot have a same-named data member", member.coord)
        from pcc.frontends.cpp.inheritance import check_derived_definition
        check_derived_definition(self)
        from pcc.frontends.cpp.destructors import bind_exception_specification
        bind_exception_specification(self)
        self.complete = True
        from pcc.frontends.cpp.defaulted_copies import check_completed
        check_completed(self)
        return self

    @property
    def polymorphic(self):
        # [class.virtual]/1: declared or inherited virtual functions.
        return bool(self.virtual_functions) or inherited(self).polymorphic

    @property
    def dynamic(self):
        """Whether the objects have a table pointer, for virtual functions or for virtual bases."""
        return bool(self.virtual_functions) or inherited(self).dynamic

    @property
    def abstract(self):
        from pcc.frontends.cpp.virtual_functions import abstract
        return abstract(self)

    @property
    def aggregate(self):
        # C++17 excludes user-provided/explicit constructors, not every
        # user-declared constructor. A first-declaration, non-explicit defaulted
        # C1 does not prevent aggregate initialization, even if private/deleted.
        # C++20 excludes every class with a user-declared constructor.
        # [dcl.init.aggr]/1 also excludes classes with virtual functions, and
        # admits public bases that are not virtual.
        # The class of a lambda-expression is none ([expr.prim.lambda.closure]/1).
        return (not self.dynamic and self.dtype.closure is None and self.inherits_constructors is None
                and not (self.cpp20 and self.declares_constructor)
                and all([specifier.access == "public" for specifier in self.bases])
                and all(not getattr(constructor, "constructor_user_provided", True)
                        and not getattr(constructor, "constructor_explicit", False)
                        for constructor in self.constructors.overloads)
                and all(member.access == "public" for member in self.members))

    @property
    def elements(self):
        """[dcl.init.aggr]/2: the direct bases of an aggregate, each a BaseSlot, and then its members."""
        from pcc.frontends.cpp.inheritance import base_slots
        return [*base_slots(self), *self.members] if self.bases else self.members

    @property
    def declares_constructor(self):
        """Whether the class has a user-declared constructor, also one that is defaulted or deleted."""
        from pcc.frontends.cpp.defaulted_copies import COPY_CONSTRUCTOR, MOVE_CONSTRUCTOR
        return (COPY_CONSTRUCTOR in self.defaulted_copies or MOVE_CONSTRUCTOR in self.defaulted_copies
                or any([not getattr(constructor, "constructor_implicit", False)
                        and getattr(constructor, "constructor_inherited", None) is None
                        for constructor in self.constructors.overloads]))

    @property
    def user_default_constructor(self):
        """Whether a user-provided constructor needs no argument ([class.ctor]/4)."""
        return any(getattr(constructor, "constructor_user_provided", False)
                   and all(default is not None for default in getattr(constructor, "default_arguments", None)
                           or (None,) * len(constructor.parameters))
                   for constructor in self.constructors.overloads)

    @property
    def const_default_constructible(self):
        # Scalar DMI initializes its member; remaining subobjects recurse.
        # Empty classes satisfy this vacuously; scalar members do not.
        # [dcl.init]/7: so does a class with a user-provided default constructor.
        if self.user_default_constructor:
            return True
        if not all([specifier.dtype.definition.const_default_constructible for specifier in self.bases]):
            return False
        return all(
            getattr(member, "default_initializer_tokens", None) is not None
            or (element_class(member.dtype) is not None
                and element_class(member.dtype).definition.const_default_constructible)
            for member in self.members
        )

    @property
    def default_constructor_deleted(self):
        from pcc.frontends.cpp.deleted_functions import declares_default_constructor
        if self.user_default_constructor:
            return False
        return declares_default_constructor(self) or self.default_initialization_deleted()

    def default_initialization_deleted(self, constructed=None):
        """[class.ctor]/5: whether a member or a base other than `constructed` has no default initialization."""
        from pcc.frontends.cpp.arrays import const_array_elements
        from pcc.frontends.cpp.reference_members import reference
        if any([specifier.dtype.definition.default_constructor_deleted for specifier in self.bases
                if specifier is not constructed]):
            return True
        if self.dtype.is_union:
            from pcc.frontends.cpp.variant_members import default_constructor_deleted
            return default_constructor_deleted(self)
        for member in self.members:
            if getattr(member, "default_initializer_tokens", None) is not None:
                continue
            owner = element_class(member.dtype)
            if owner is not None:
                definition = owner.definition
                if definition.default_constructor_deleted:
                    return True
                if ((isinstance(member.dtype, ConstType) or const_array_elements(member.dtype))
                        and not definition.const_default_constructible):
                    return True
            elif const_array_elements(member.dtype) or reference(member.dtype):
                return True
        return False

    @property
    def copy_assignment_deleted(self):
        from pcc.frontends.cpp.arrays import const_array_elements
        from pcc.frontends.cpp.reference_members import reference
        if any([specifier.dtype.definition.copy_assignment_deleted for specifier in self.bases]):
            return True
        return any(
            const_array_elements(member.dtype) or reference(member.dtype)
            or element_class(member.dtype) is not None
            and element_class(member.dtype).definition.copy_assignment_deleted
            for member in self.members
        )

    def c_declaration(self, project_type):
        require_complete(self.dtype, self.dtype.coord)
        from pcc.frontends.cpp.bit_fields import c_field, in_order
        from pcc.frontends.cpp.vector_types import require_natural_alignment
        for member in self.members:
            require_natural_alignment(member.dtype, member.coord)
        declarations = [
            c_field(project_type, member.c_name, member.dtype, member.bit_width, member.coord) if member.bit_width else
            c_field(project_type, None, member.dtype, member.width, member.coord) if member.kind == "unnamed" else
            c_ast.Decl(
                member.c_name, [], [], [], project_type(member.c_name, member.dtype, member.coord),
                None, None, member.coord,
                align=() if not member.member_alignment else (c_ast.Alignas(
                    c_ast.Constant("int", str(member.member_alignment), member.coord), member.coord),),
            )
            for member in in_order(self)
        ]
        if self.bases:
            from pcc.frontends.cpp.base_layout import base_fields
            declarations = [*base_fields(self, virtual=False), *declarations, *base_fields(self, virtual=True)]
        from pcc.frontends.cpp.virtual_functions import owns_vptr
        if owns_vptr(self):
            # A dynamic primary base already holds the shared table pointer.
            from pcc.frontends.cpp.virtual_functions import vptr_field
            declarations.insert(0, vptr_field(self))
        if self.bases:
            from pcc.frontends.cpp.base_layout import with_padding
            declarations = with_padding(self, declarations)
        if not declarations:
            name = "__pcc_cpp_empty_byte"
            declarations.append(c_ast.Decl(
                name, [], [], [], project_type(name, "unsigned char", self.dtype.coord),
                None, None, self.dtype.coord,
            ))
        return c_ast.Decl(
            None, [], [], [], c_record(self.dtype, declarations, self.dtype.coord),
            None, None, self.dtype.coord,
        )


def _unsupported(token, detail):
    raise CppDiagnostic("cpp.unsupported.classes", detail, token.coord)


def _class_for_key(symbol, keyword, name):
    # [dcl.type.elab] requires a class-name, not a typedef for a class.
    if not getattr(symbol, "class_declaration", False):
        raise CppDiagnostic(
            "cpp.redeclaration", "'" + name.value + "' is not a class declaration", name.coord
        )
    if symbol.dtype.is_union != (keyword.value == "union"):
        raise CppDiagnostic("cpp.class-key-mismatch",
                            "'" + name.value + "' was declared with a different class-key", name.coord)
    return symbol.dtype


def check_class_key(dtype, keyword, name):
    """[dcl.type.elab]/2, 3 for the type that a name with template arguments gives after a class-key."""
    if not is_class_type(dtype) or dtype.name.partition("<")[0] != name.value:
        raise CppDiagnostic("cpp.redeclaration", "'" + name.value + "' is not a class declaration", name.coord)
    if dtype.is_union != (keyword.value == "union"):
        raise CppDiagnostic("cpp.class-key-mismatch",
                            "'" + name.value + "' was declared with a different class-key", name.coord)


def _declare_class(parser, keyword, name):
    """Introduce or redeclare a class in this scope, retaining its identity."""
    enclosing = getattr(parser.scope, "class_type", None)
    if enclosing is not None and name.value == enclosing.name:
        raise CppDiagnostic("cpp.class-name-member", "nested class cannot have its enclosing class name", name.coord)
    previous = parser.scope.tag(name.value)
    if previous is None:
        dtype = ClassType(
            name.value, (enclosing.qualified_name if enclosing is not None else parser.scope.namespace_path()) + (name.value,), name.coord,
            internal_linkage=parser.scope.namespace().internal_linkage or getattr(enclosing, "internal_linkage", False),
            declaration_scope=parser.scope,
        )
        dtype.is_union = keyword.value == "union"
        if getattr(enclosing, "instantiation", None) is not None or enclosing is not None and local_entity(enclosing):
            # Itanium 5.1.2: a nested-name under this specialization.
            dtype.instantiation, dtype.enclosing_class = getattr(enclosing, "instantiation", None), enclosing
            dtype.c_tag = enclosing.c_tag + "_" + str(len(name.value)) + name.value
            if dtype.instantiation is not None and dtype.instantiation.dtype is enclosing:
                from pcc.frontends.cpp.outside_members import announce_class
                announce_class(parser, dtype)
        parser.lowered.records.add(dtype)
        previous = Symbol(name.value, "type", name.coord, dtype=dtype)
        previous.class_declaration = True
        previous = parser.scope.declare(previous)
        if enclosing is not None:
            previous.access = enclosing.definition.access
            previous.class_owner = enclosing
    dtype = _class_for_key(previous, keyword, name)
    if previous.owner is not parser.scope:
        _unsupported(name, "redeclaration of an imported class outside its declaring namespace is not implemented")
    if enclosing is not None and previous.access != enclosing.definition.access:
        raise CppDiagnostic("cpp.redeclaration", "nested class redeclared with different access", name.coord)
    dtype.declaration_symbol = previous
    return dtype


def _forward_declaration(dtype, coord):
    return c_ast.Decl(None, [], [], [], c_record(dtype, None, coord), None, None, coord)


def _allocated(tokens, index):
    """Whether the type at `index` belongs to a new-expression."""
    index -= 1
    if tokens[index].value == ")":
        depth = 1
        while depth:
            index -= 1
            depth += {")": 1, "(": -1}.get(tokens[index].value, 0)
        index -= 1
    return tokens[index].value == "new"


def parse_elaborated_type(parser):
    """[dcl.type.elab] in a decl-specifier-seq or a parameter declaration.

    A name that lookup does not find is declared in the nearest enclosing
    namespace ([basic.scope.pdecl]/7), also when it is first used in a class
    member or a parameter list.
    """
    from pcc.frontends.cpp.declarators import parse_qualified_name

    keyword = parser.cursor.take()
    tokens, position = parser.cursor.tokens, parser.cursor.position
    if parser.scope.kind == "block" and parser.current_function is not None and _definition_ahead(parser, position):
        return _local_class(parser, keyword)
    if _definition_ahead(parser, position):
        return _defined_in_declaration(parser, keyword)
    if parser._peek().value == "{":
        _unsupported(keyword, "a class definition is not implemented in this declaration")
    path = parse_qualified_name(parser.cursor, parser._identifier)
    if parser._peek().value == "{" and not _allocated(tokens, position - 1):
        _unsupported(keyword, "a class definition is not implemented in this declaration")
    symbol = parser.scope.resolve_name(path, elaborated_type=True)
    if (parser._peek().value == ";" and parser.current_function is not None and parser.scope.kind == "block"
            and len(path.parts) == 1 and not path.global_scope and tokens[position - 2].value != "="
            and not _allocated(tokens, position - 1)):
        symbol = None  # [basic.scope.pdecl]/7: `struct S;` declares the name in this scope.
    if symbol is not None:
        return _class_for_key(symbol, keyword, path.identifier)
    if path.global_scope or len(path.parts) != 1:
        raise CppDiagnostic("cpp.undeclared", "qualified class has not been declared", path.coord)
    if parser.current_function is not None:
        dtype = _declare_class(parser, keyword, path.identifier)
        _name_local(parser, dtype)
        parser.introduced_classes.append(_forward_declaration(dtype, path.coord))
        return dtype
    # A tentative parse may declare the name too: no expression begins with a class-key.
    scope = parser.scope
    parser.scope = scope.namespace()
    try:
        dtype = _declare_class(parser, keyword, path.identifier)
    finally:
        parser.scope = scope
    parser.introduced_classes.append(_forward_declaration(dtype, path.coord))
    return dtype


def _definition_ahead(parser, index):
    """Whether the class-key before `index` starts the definition of a class with an unqualified name, or with none."""
    from pcc.frontends.cpp.declarators import separator_at
    tokens = parser.cursor.tokens
    if _allocated(tokens, index - 1):
        return False
    if tokens[index].value == "alignas":
        index, depth = index + 1, 0
        while depth or tokens[index].value == "(":
            depth += {"(": 1, ")": -1}.get(tokens[index].value, 0)
            index += 1
    if tokens[index].value == "{":
        return True
    following = tokens[index + 1].value
    return tokens[index].kind == "ID" and (
        following == "{" or final_specifier(tokens, index + 1)
        or following == ":" and not separator_at(tokens, index + 1))


def declared_alone(parser):
    """Whether the class-key here starts a declaration that declares nothing but the class."""
    from pcc.frontends.cpp.inline_constructors import collect_body
    from pcc.frontends.cpp.parameter_packs import class_body
    if not _definition_ahead(parser, parser.cursor.position + 1):
        return True
    with parser.cursor.tentative():
        parser.cursor.take()
        while parser._peek().value == "alignas":  # Its operand can have braces.
            from pcc.frontends.cpp.retained_templates import attribute_end
            parser.cursor.position = attribute_end(parser.cursor.tokens, parser.cursor.position)
        parser.cursor.position = class_body(parser.cursor.tokens, parser.cursor.position)
        collect_body(parser)
        parser._inert_attributes()
        return parser._peek().value == ";" or parser._peek().kind == "EOF"


def _defined_in_declaration(parser, keyword):
    """The class that a declaration at namespace scope defines before its declarators ([dcl.type]/3, [class]/1).

    A class without a name has no linkage. Its encoding is the one that Clang gives it.
    """
    before = parser.cursor.tokens[max(0, parser.cursor.position - 2)].value
    if before in ("(", ",", "<", "->"):
        raise CppDiagnostic("cpp.type-definition", "a class cannot be defined in a parameter or a type-id", keyword.coord)
    scope = parser.scope
    while parser.current_function is None and scope.kind not in ("namespace", "class"):
        scope = scope.parent
    if scope.kind != "namespace" or parser.parsing_template or parser.cursor.tentative_depth:
        _unsupported(keyword, "a class definition is not implemented in this declaration")
    enclosing, parser.scope = parser.scope, scope
    try:
        requested, gnu = _class_alignment(parser)
        if parser._peek().value == "{":
            path = scope.namespace_path() + ("$_" + str(parser.unnamed_enums),)
            parser.unnamed_enums += 1
            dtype = ClassType("<unnamed>", path, keyword.coord, internal_linkage=True, declaration_scope=scope)
            dtype.is_union = keyword.value == "union"
        else:
            dtype = _declare_class(parser, keyword, parser._identifier())
            if dtype.requested_alignment not in (0, requested):
                raise CppDiagnostic("cpp.invalid-alignment", "class declarations specify different alignments",
                                    keyword.coord)
        dtype.requested_alignment, dtype.gnu_alignment = requested, gnu
        declaration = _parse_class_definition(parser, keyword, dtype)
    finally:
        parser.scope = enclosing
    parser.defined_types += 1
    parser.introduced_classes.extend(project_class_declarations(declaration, dtype.definition))
    return dtype


def _name_local(parser, dtype):
    """Name the class, which was declared in this function, unless an earlier declaration did."""
    from pcc.frontends.cpp.local_static_objects import local_name
    if dtype.local_name is None:
        dtype.internal_linkage = True
        dtype.c_tag = parser._fresh_projection_name("__pcc_cpp_local_class_")
        dtype.local_name = local_name(parser.current_function, None if dtype.name == "<unnamed>" else dtype.name)


def _local_class(parser, keyword):
    """A class that is defined in a function ([class.local]).

    It has no linkage, so nothing outside the function can name it. Its C tag
    is unique: each instantiation of a template defines its own class. Its
    functions are static functions of this unit, bound where the class is
    complete. They see the names around the class, but no automatic object.
    """
    from pcc.frontends.cpp.inline_constructors import _balanced
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    if parser.template_function is not None or parser.cursor.tentative_depth:
        _unsupported(keyword, "local classes are not implemented in this context")
    requested, gnu = _class_alignment(parser)
    if parser._peek().value == "{":
        dtype = ClassType("<unnamed>", ("<unnamed>",), keyword.coord, declaration_scope=parser.scope)
        dtype.is_union = keyword.value == "union"
    else:
        dtype = _declare_class(parser, keyword, parser._identifier())
    dtype.requested_alignment, dtype.gnu_alignment = requested, gnu
    _name_local(parser, dtype)
    from pcc.frontends.cpp.parameter_packs import class_body
    start = parser.cursor.position
    parser.cursor.position = class_body(parser.cursor.tokens, start)
    _balanced(parser, "{")
    tokens = parser.cursor.tokens[start:parser.cursor.position]
    saved = enter(parser, tokens, parser.scope, parser.retained_parameters,
                  parser.scope.global_scope().definition_horizon)
    try:
        declaration = _parse_class_definition(parser, keyword, dtype)
    finally:
        leave(parser, saved)
    definition = dtype.definition
    for symbol in definition.scope.names.values():
        if getattr(symbol, "static_data_member", False):
            raise CppDiagnostic("cpp.invalid-local-class", "a local class cannot have a static data member", symbol.coord)
    if definition.member_templates or any(symbol.kind == "class-template" for symbol in definition.scope.names.values()):
        raise CppDiagnostic("cpp.invalid-local-class", "a local class cannot have a member template", keyword.coord)
    if definition.friend_classes or definition.friend_declarations:
        _unsupported(keyword, "friends of local classes are not implemented")
    for declared in project_class_declarations(declaration, definition):
        (parser.closure_definitions if isinstance(declared, c_ast.FuncDef) else parser.introduced_classes).append(declared)
    return dtype


def outer_object(parser, symbol, coord):
    """What the name of an object of an enclosing function denotes in a local class, or None for another name.

    [class.local]/1: a function of the class cannot odr-use an automatic object.
    """
    from pcc.frontends.cpp.constants import KNOWN
    owner = getattr(parser.member_function, "class_owner", None)
    while owner is not None and getattr(owner, "local_name", None) is None:
        owner = getattr(owner, "enclosing_class", None)
    if owner is None or symbol.kind != "value" or symbol.owner is None:
        return None
    scope = owner.declaration_scope
    while scope is not None and scope is not symbol.owner:
        scope = scope.parent
    if scope is None or scope.kind == "namespace" or getattr(symbol, "class_owner", None) is not None:
        return None
    if getattr(symbol, "value_only_constant", False) or getattr(symbol, "inline_object", None) is not None:
        return None
    if getattr(symbol, "jump_entry", None) == "static":
        return None
    fact = symbol.constant_fact if isinstance(symbol.dtype, ConstType) else None
    if fact is not None and fact.status == KNOWN and symbol.initialization_complete:
        from pcc.frontends.cpp.static_data_members import outer_value
        return outer_value(parser, symbol, "cpp.local-class-automatic", coord)
    if not parser.unevaluated_depth:
        raise CppDiagnostic("cpp.local-class-automatic", "a local class cannot use the automatic object '" + symbol.name
                            + "' of the enclosing function", coord)
    return None


def parse_elaborated_alias_type(parser, declarations, *, typedef=False):
    """[basic.lookup.elab] Look up a visible type before introducing a tag."""
    from pcc.frontends.cpp.declarators import parse_qualified_name

    keyword = parser.cursor.take()
    requested, gnu = _class_alignment(parser) if typedef and not parser.parsing_template else (0, False)
    if typedef and parser._peek().value == "{" and not parser.parsing_template:
        return _unnamed_typedef(parser, keyword, declarations, requested, gnu)
    if parser.parsing_template or parser._peek().value == "{":
        _unsupported(keyword, "expected a named non-template class in an alias")
    path = parse_qualified_name(parser.cursor, parser._identifier)
    if (typedef and parser._peek().value == "{" and not path.global_scope
            and len(path.parts) == 1):
        # A definition declares the tag here, even if an outer class is
        # visible. The tag is in scope for self pointers before the alias.
        dtype = _declare_class(parser, keyword, path.identifier)
        if dtype.requested_alignment not in (0, requested):
            raise CppDiagnostic("cpp.invalid-alignment", "class declarations specify different alignments", keyword.coord)
        dtype.requested_alignment, dtype.gnu_alignment = requested, gnu
        requested = 0
        declaration = _parse_class_definition(parser, keyword, dtype)
        declarations.extend(project_class_declarations(declaration, dtype.definition))
        return dtype
    if requested:
        raise CppDiagnostic("cpp.invalid-alignment", "alignas requires the definition of the class here", keyword.coord)
    if parser._peek().value in ("{", ":"):
        _unsupported(keyword, "expected an unqualified class definition in a typedef")
    symbol = parser.scope.resolve_name(path, elaborated_type=True)
    if symbol is not None:
        return _class_for_key(symbol, keyword, path.identifier)
    if path.global_scope or len(path.parts) != 1:
        raise CppDiagnostic("cpp.undeclared", "qualified class has not been declared", path.coord)
    dtype = _declare_class(parser, keyword, path.identifier)
    declarations.append(_forward_declaration(dtype, path.coord))
    return dtype


def _unnamed_typedef(parser, keyword, declarations, requested, gnu):
    """[dcl.typedef] A plain typedef supplies linkage, not an injected tag."""
    from pcc.frontends.cpp.inline_constructors import collect_body

    with parser.cursor.tentative():
        collect_body(parser)
        if parser._peek().kind != "ID":
            _unsupported(keyword, "unnamed class requires a direct typedef name")
        name = parser._identifier()
        if parser._peek().value != ";":
            _unsupported(keyword, "unnamed class requires a single direct typedef name")
    # The typedef is not visible while parsing the members. In particular,
    # looking up the same spelling can still select an outer declaration.
    dtype = ClassType(name.value, parser.scope.namespace_path() + (name.value,),
                      keyword.coord, internal_linkage=parser.scope.internal_linkage,
                      declaration_scope=parser.scope)
    dtype.is_union = keyword.value == "union"
    dtype.requested_alignment, dtype.gnu_alignment = requested, gnu
    declaration = _parse_class_definition(parser, keyword, dtype)
    if not _data_and_types(dtype.definition):
        _unsupported(keyword, "only data members and member types are supported in unnamed class typedefs")
    declarations.extend(project_class_declarations(declaration, dtype.definition))
    return dtype


def requested_alignment(parser, entity):
    """[dcl.align] The strictest nonzero alignment applies to the record or the member."""
    from pcc.frontends.cpp.block_alignment import take_specifiers
    token = parser._peek()
    requested, parser.requested_gnu_alignment = take_specifiers(parser), token.gnu
    if requested > 4096:
        raise CppDiagnostic("cpp.unsupported.extended-alignment",
                            entity + " alignment above 4096 bytes is not implemented", token.coord)
    return requested


def _class_alignment(parser):
    """The alignment that the class head at the cursor requests, and whether the GNU attribute does so."""
    requested = requested_alignment(parser, "class") if parser._peek().value == "alignas" else 0
    return requested, bool(requested and parser.requested_gnu_alignment)


def parse_class(parser, member=False):
    """Parse an ordinary namespace-scope or member class declaration.

    The caller reads what follows the definition of a `member` class, which can be its declarators.
    """
    parser.last_class_definition = None
    keyword = parser.cursor.take()
    if keyword.value not in ("class", "struct", "union"):
        _unsupported(keyword, "unknown class-key")
    if parser.parsing_template:
        _unsupported(keyword, "class template semantics are not implemented")
    if parser.scope.kind not in ("namespace", "class") and parser.outside_member is None:
        _unsupported(keyword, "local and nested class semantics are not implemented")
    requested, gnu = _class_alignment(parser)
    if _qualified_ahead(parser):
        return _define_declared_class(parser, keyword, requested, gnu)
    name = parser._identifier()
    dtype = _declare_class(parser, keyword, name)
    if requested:
        if ((dtype.complete or dtype.requested_alignment)
                and requested != dtype.requested_alignment):
            raise CppDiagnostic("cpp.invalid-alignment",
                                "class declarations specify different alignments", name.coord)
        dtype.requested_alignment, dtype.gnu_alignment = requested, gnu
    elif dtype.requested_alignment and not dtype.gnu_alignment and parser._peek().value != ";":
        raise CppDiagnostic("cpp.invalid-alignment",
                            "class definition omits the declared alignment", name.coord)
    if parser._accept(";"):
        return _forward_declaration(dtype, name.coord)
    declaration = (_member_class_definition if member else _parse_class_definition)(parser, keyword, dtype)
    if not member:
        parser._expect(";")
    return declaration


def _declarator_group_ahead(parser, index):
    """Whether the `(` at `index` after the class name starts `(*p)(...)`, and not the parameters of a constructor."""
    from pcc.frontends.cpp.member_pointers import ahead
    return parser.cursor.tokens[index + 1].value in ("*", "&", "&&") or ahead(parser, index + 1)


def _member_class_definition(parser, keyword, dtype):
    """The definition of a member class.

    [temp.inst]/2,3: a specialization of a class template has the declaration of
    a member class. What is wrong in its definition for these template
    arguments is an error only where a use needs the definition.
    """
    from pcc.frontends.cpp.parameter_packs import balanced_end, class_body
    instantiation = getattr(dtype, "instantiation", None)
    if instantiation is None or instantiation.pattern.full_specialization or dtype.definition is not None:
        return _parse_class_definition(parser, keyword, dtype)
    cursor, scope = parser.cursor, parser.scope
    end, halved = class_body(cursor.tokens, cursor.position), cursor.halved
    try:
        return _parse_class_definition(parser, keyword, dtype)
    except CppDiagnostic as error:
        if cursor.tokens[end].value != "{":
            raise
        dtype.definition, dtype.layout_state, dtype.layout_failure = None, "failed", error
    parser.cursor, parser.scope, parser.last_class_definition = cursor, scope, None
    cursor.position, cursor.halved = balanced_end(cursor.tokens, end), halved
    return _forward_declaration(dtype, dtype.coord)


def _qualified_ahead(parser):
    from pcc.frontends.cpp.declarators import separator_at

    tokens, index = parser.cursor.tokens, parser.cursor.position
    if tokens[index].value == "::" or separator_at(tokens, index):
        return True
    # The inheritance colon in `struct D : ::B` is not part of a scope
    # operator. Use the same adjacency rule as the qualified-name parser.
    return tokens[index].kind == "ID" and (
        tokens[index + 1].value == "::" or separator_at(tokens, index + 1))


def declared_member(parser, name):
    """The type that a definition with the qualified `name` defines, which its scope declares ([class]/12)."""
    from pcc.frontends.cpp.declarators import QualifiedName
    scope = target = None
    if len(name.tokens) == 1:
        scope = parser.scope
        while scope.parent is not None:
            scope = scope.parent
    else:
        lookup = Scope(parser.scope)
        lookup.deferred_member_access = []  # [class.access]/6: the member that is defined can name them.
        target = lookup.resolve_name(QualifiedName(name.tokens[:-1], name.global_scope, name.coord), qualifier_only=True)
    if target is not None and target.kind == "namespace":
        scope = target.namespace_scope
    elif target is not None and target.kind == "type" and is_class_type(target.dtype):
        if parser.outside_member is None:
            if getattr(target.dtype, "template_origin", None) is not None:
                _unsupported(name.identifier, "a member class of a class template is not defined here")
            require_complete(target.dtype, name.coord)
        scope = target.dtype.definition.scope
    symbol = None if scope is None else scope.names.get(name.identifier.value)
    if symbol is None or symbol.kind != "type" or symbol.owner is not scope or not (
            is_class_type(symbol.dtype) or is_enum_type(symbol.dtype)):
        raise CppDiagnostic("cpp.no-matching-member", "a qualified definition needs a declaration in its scope", name.coord)
    enclosing = scope
    while enclosing is not None and enclosing is not parser.scope:
        enclosing = enclosing.parent
    if enclosing is None:
        raise CppDiagnostic("cpp.member-definition-namespace", "a member definition must be in an enclosing namespace",
                            name.coord)
    return symbol, scope


def _define_declared_class(parser, keyword, requested, gnu):
    """`struct A::B { ... };` for a class that `A` declares."""
    from pcc.frontends.cpp.declarators import parse_qualified_name
    name = parse_qualified_name(parser.cursor, parser._identifier)
    symbol, scope = declared_member(parser, name)
    dtype = _class_for_key(symbol, keyword, name.identifier)
    if requested != dtype.requested_alignment and (requested or not dtype.gnu_alignment):
        if dtype.requested_alignment:
            raise CppDiagnostic("cpp.invalid-alignment", "class declarations specify different alignments", name.coord)
        dtype.requested_alignment, dtype.gnu_alignment = requested, gnu
    if dtype.complete:
        raise CppDiagnostic("cpp.redefinition", "class '" + dtype.name + "' is already defined", name.coord)
    if parser._peek().value not in ("{", ":", "final"):
        raise CppDiagnostic("cpp.redeclaration", "a declaration of a member class outside its class defines it",
                            name.coord)
    enclosing, parser.scope = parser.scope, scope
    try:
        declaration = _parse_class_definition(parser, keyword, dtype, outside=True)
    finally:
        parser.scope = enclosing
    parser._expect(";")
    return declaration


def _getter_property(parser, definition):
    """Declare a scalar __declspec(property(get=...)) without allocating storage."""
    parser._expect("__declspec")
    parser._expect("(")
    parser._expect("property")
    parser._expect("(")
    parser._expect("get")
    parser._expect("=")
    getter = parser._identifier()
    parser._expect(")")
    parser._expect(")")
    name, dtype = parser._declarator(parser._type())
    if array_type(dtype) or is_class_type(dtype) or isinstance(dtype, ReferenceType):
        _unsupported(name, "only scalar getter properties are implemented")
    parser._expect(";")
    symbol = Symbol(name.value, "property", name.coord, dtype=dtype)
    symbol.getter = getter.value
    symbol.class_owner = definition.dtype
    symbol.access = definition.access
    definition.scope.declare(symbol)


def _parse_class_definition(parser, keyword, dtype, *, outside=False):
    """Complete and project one class, leaving any declarator to the caller."""
    dtype.pack_limit = keyword.pack_limit
    from pcc.frontends.cpp.friend_functions import ahead as friend_ahead
    enclosing = None if outside else getattr(parser.scope, "class_type", None)
    # [class]/2: final is an identifier outside the class-virt-specifier
    # position. In particular, the class may itself be named final.
    final = parser._accept("final")
    if final is not None and parser._peek().value not in (":", "{"):
        raise CppDiagnostic("cpp.invalid-class-final",
                            "final requires a class definition and can appear only once", final.coord)
    bases, dtype.definition_read = (), True
    if dtype.is_union and parser._peek().value == ":":
        raise CppDiagnostic("cpp.invalid-union-base", "a union cannot have base classes", parser._peek().coord)
    if parser._peek().value == ":":
        from pcc.frontends.cpp.inheritance import parse_base_clause
        bases = parse_base_clause(parser, keyword.value, dtype)
    if parser._peek().value != "{":
        _unsupported(parser._peek(), "elaborated class declarations are not implemented here")
    parser._expect("{")
    definition = ClassDefinition(dtype, parser.scope, keyword.value)
    dtype.is_final = final is not None
    definition.bases = bases
    definition.layout_types = parser.types
    parser.lowered.records.add(definition.dtype)
    parent = parser.scope
    parser.scope = definition.scope
    enclosing_constinit, parser.constinit = parser.constinit, None
    try:
        while not parser._accept("}"):
            constinit.take(parser)
            token, specified = parser._peek(), None
            if token.kind == "EOF":
                parser._expect("}")
            if parser._accept(";"):
                continue
            if token.value == "__declspec":
                _getter_property(parser, definition)
                continue
            if token.value in ("public", "protected", "private"):
                parser.cursor.take()
                parser._expect(":")
                definition.set_access(token.value)
                continue
            if dtype.is_union and token.value == "virtual":
                raise CppDiagnostic("cpp.invalid-union-member", "a union cannot have virtual functions", token.coord)
            if friend_ahead(parser):
                from pcc.frontends.cpp.friend_functions import parse as parse_friend
                parse_friend(parser, definition)
                continue
            if token.value == "static_assert":
                from pcc.frontends.cpp.static_asserts import parse as parse_static_assert
                parse_static_assert(parser)
                continue
            if token.value in ("using", "typedef"):
                if (token.value == "using"
                        and parser.cursor.tokens[parser.cursor.position + 1].value == "namespace"):
                    raise CppDiagnostic(
                        "cpp.using-directive-scope", "using-directives are not permitted in class scope",
                        token.coord,
                    )
                if token.value == "using":
                    alias_index = parser.cursor.position + 2
                    if (alias_index >= len(parser.cursor.tokens)
                            or parser.cursor.tokens[alias_index].value != "="):
                        from pcc.frontends.cpp.member_using import parse as parse_using_declaration
                        parse_using_declaration(parser, definition)
                        continue
                prior_names = set(definition.scope.names)
                member_count = len(prior_names)
                parser._alias()
                class_name = definition.scope.names.get(dtype.name)
                if class_name is not None and class_name.kind == "type":
                    # [class.mem]/18 permits a same-named ordinary data member
                    # when there is no user-declared constructor, but not a
                    # member type alias which replaces the injected class name.
                    raise CppDiagnostic(
                        "cpp.class-name-member", "a member type alias cannot have its enclosing class name",
                        class_name.coord,
                    )
                if len(definition.scope.names) == member_count:
                    # Unlike namespace/block typedef redeclarations, the same
                    # member cannot be declared twice in one member-specification
                    # ([class.mem]/5). _alias installs one name and never removes
                    # names; unchanged membership means its same-type exemption
                    # reused a previously declared member alias.
                    raise CppDiagnostic(
                        "cpp.redeclaration", "a member type alias cannot be redeclared in its class",
                        token.coord,
                    )
                for added in set(definition.scope.names) - prior_names:
                    alias = definition.scope.names[added]
                    alias.access, alias.class_owner = definition.access, dtype
                continue
            inline_destructor = (token.value == "inline"
                                 and parser.cursor.tokens[parser.cursor.position + 1].value == "~")
            if token.value == "~" or inline_destructor:
                from pcc.frontends.cpp.destructors import parse_destructor
                if inline_destructor:
                    parser.cursor.take()
                _append_member(definition, parse_destructor(parser, definition, inline=inline_destructor))
                continue
            special = _special_member_specifiers(parser, dtype)
            if special is not None:
                explicit, inline, constexpr, virtual = special
                if parser._peek().value == "operator":
                    from pcc.frontends.cpp.conversion_functions import parse as parse_conversion
                    _append_member(definition, parse_conversion(
                        parser, definition, explicit, constexpr, inline, virtual))
                    continue
                from pcc.frontends.cpp.constructors import parse_constructor
                _append_member(definition, parse_constructor(
                    parser, definition, explicit=explicit, constexpr=constexpr, inline=inline))
                continue
            if token.value == "virtual":
                from pcc.frontends.cpp.virtual_functions import parse_virtual_member
                _append_member(definition, parse_virtual_member(parser, definition))
                continue
            if _unnamed_class_ahead(parser):
                _unnamed_member_class(parser, definition)
                continue
            if token.value in ("class", "struct", "union") and not names_type(parser.cursor.tokens, parser.cursor.position):
                declaration = parse_class(parser, member=True)
                nested = parser.last_class_definition
                definition.nested_declarations.append(declaration)
                if nested is not None:
                    definition.nested_definitions.append(nested)
                if nested is None or parser._accept(";"):
                    continue
                specified = nested.dtype
            if token.value == "__attribute__" and not _internal_linkage_ahead(parser):
                parser._leading_member_attributes()
                continue
            if token.value == "template":
                parser._template(member_definition=definition)
                continue
            if token.value == "[":  # An attribute: `[[noreturn]]`.
                from pcc.frontends.cpp.noreturn import skip_before_destructor
                if skip_before_destructor(parser):
                    continue
                _append_member(definition, parser._function(member_definition=definition))
                continue
            if token.value in ("static", "constexpr", "inline"):
                from pcc.frontends.cpp.static_data_members import declare_placeholder
                if declare_placeholder(parser, definition):
                    continue
            if (token.value in ("constexpr", "thread_local") or token.value == "__attribute__" and _internal_linkage_ahead(parser)
                    or token.value in ("auto", "const", "decltype") and deduced_results.ahead(parser)):
                _append_member(definition, parser._function(member_definition=definition))
                continue
            if token.value == "enum":
                from pcc.frontends.cpp.enums import declared_alone, parse_enum
                if declared_alone(parser):
                    parse_enum(parser)
                    continue
            if (token.value == dtype.name and parser.cursor.tokens[parser.cursor.position + 1].value == "("
                    and not _declarator_group_ahead(parser, parser.cursor.position + 1)):
                from pcc.frontends.cpp.constructors import parse_constructor
                _append_member(definition, parse_constructor(parser, definition))
                continue
            alignment = requested_alignment(parser, "member") if token.value == "alignas" else 0
            member_start = parser.cursor.position
            mutable = parser._accept("mutable") is not None
            if alignment and parser._peek().value in ("static", "extern", "inline", "constexpr", "class", "struct", "union"):
                raise CppDiagnostic("cpp.unsupported.alignment",
                                    "alignas is not implemented for this member", token.coord)
            if parser._peek().value in ("static", "extern", "inline"):
                if mutable:
                    raise CppDiagnostic("cpp.invalid-mutable", "mutable applies only to non-static data members", token.coord)
                _append_member(definition, parser._function(member_definition=definition))
                continue
            storage, inline_specifiers = [], []
            type_token = parser._peek()
            base = specified or parser._type(check_lowering=False, storage_specifiers=storage,
                                             inline_specifiers=inline_specifiers)
            extended_storage = False
            if unqualified(base) == "long double" and not dtype.is_union:
                from pcc.backend.self_backend_target_match import is_x86_64_linux_triple
                extended_storage = is_x86_64_linux_triple(parser.types.target_triple)
            if not extended_storage or storage or inline_specifiers:
                parser._check_value_type(base, type_token)
            if storage or inline_specifiers:
                if mutable:
                    raise CppDiagnostic("cpp.invalid-mutable", "mutable applies only to non-static data members", token.coord)
                parser.cursor.position = member_start
                _append_member(definition, parser._function(member_definition=definition))
                continue
            if parser._peek().value == "operator":
                if extended_storage:
                    parser._check_value_type(base, type_token)
                if mutable:
                    raise CppDiagnostic("cpp.invalid-mutable", "mutable applies only to data members", token.coord)
                parser.cursor.position = member_start
                _append_member(definition, parser._function(member_definition=definition))
                continue
            prior_data = False
            function_member = False
            first_declarator = parser.cursor.position
            while True:
                from pcc.frontends.cpp.bit_fields import declare_unnamed, width as bit_width
                from pcc.frontends.cpp.operators import ALLOCATION_FUNCTIONS, declaration_name, invalid_declaration
                if parser._peek().value == ":":
                    if alignment:
                        raise CppDiagnostic("cpp.invalid-alignment", "alignas cannot apply to a bit-field", token.coord)
                    declare_unnamed(parser, definition, base)
                    prior_data = True
                    if not parser._accept(","):
                        break
                    continue
                from pcc.frontends.cpp.declarators import groups_function
                declarator = parser.cursor.position
                if groups_function(parser.cursor.tokens, parser.cursor.position):
                    if prior_data:
                        _declare_separately(parser, member_start, first_declarator, declarator)
                        break
                    if mutable:
                        raise CppDiagnostic("cpp.invalid-mutable", "mutable applies only to data members", token.coord)
                    if alignment:
                        raise CppDiagnostic("cpp.invalid-alignment", "alignas applies only to data members", token.coord)
                    parser.cursor.position = member_start
                    _append_member(definition, parser._function(member_definition=definition))
                    function_member = True
                    break
                # add_member() requires trivial special members of an array's class.
                member, member_type = parser._declarator(
                    base, allow_class_element=True, parse_name=lambda: declaration_name(parser))
                # The x86-64 Linux backend already lays out x86_fp80
                # arrays. Only a complete non-static array subobject uses
                # that storage path. Scalar operations and calling ABI keep
                # their ordinary value guards in the parser and verifier.
                if extended_storage and not (
                        array_type(member_type) and member_type.bound is not None
                        and unqualified(member_type.element) == "long double"):
                    parser._check_value_type(base, type_token)
                if (member.kind == 'OPERATOR_FUNCTION_ID' and member.value.startswith('operator ')
                        and member.value not in ALLOCATION_FUNCTIONS):
                    _unsupported(member, 'this prefixed operator declarator requires separate operator semantics')
                if member.kind == 'OPERATOR_FUNCTION_ID' and parser._peek().value != '(':
                    invalid_declaration(member.value, member.coord)
                if parser._peek().value == "(":
                    if prior_data:
                        _declare_separately(parser, member_start, first_declarator, declarator)
                        break
                    if mutable:
                        raise CppDiagnostic("cpp.invalid-mutable", "mutable applies only to data members", member.coord)
                    if alignment:
                        raise CppDiagnostic("cpp.invalid-alignment", "alignas applies only to data members", token.coord)
                    parser.cursor.position = member_start
                    _append_member(definition, parser._function(member_definition=definition))
                    function_member = True
                    break
                bit_field = parser._accept(":")
                bits = 0 if bit_field is None else bit_width(parser, member_type, bit_field, True)
                symbol = definition.add_member(Symbol(member.value, "member", member.coord, dtype=member_type), mutable)
                symbol.bit_width = bits
                if token.gnu:
                    from pcc.frontends.cpp.size_queries import member_layout
                    alignment = 0 if alignment < member_layout(symbol, parser.types).alignment else alignment
                symbol.member_alignment = alignment
                if alignment and bit_field is not None:
                    raise CppDiagnostic("cpp.invalid-alignment", "alignas cannot apply to a bit-field", token.coord)
                _take_default_initializer(parser, definition, symbol)
                prior_data = True
                if not parser._accept(","):
                    break
            # _function consumes its own declaration/body terminator. Only
            # data-member declarators share the semicolon requirement here.
            if not function_member and parser.cursor.tokens[parser.cursor.position - 1].value != ";":
                parser._expect(";")
        constinit.reject_unclaimed(parser)
    finally:
        parser.scope, parser.constinit = parent, enclosing_constinit
    from pcc.frontends.cpp.member_using import declare as declare_used_members
    declare_used_members(definition)
    from pcc.frontends.cpp.implicit_members import declare as declare_implicit_members
    definition.method_declarations.extend(declare_implicit_members(parser, definition))
    # A deleted D1 cannot override a non-deleted base D1. Check that rule
    # on the complete member list before checking constructor capabilities.
    from pcc.frontends.cpp.default_destructors import bind_definition, require_usable
    destructor = definition.destructor
    defaulted_overrider = (getattr(destructor, "destructor_defaulted", False)
                           and getattr(destructor, "overridden", None) is not None)
    if defaulted_overrider:
        bind_definition(definition)
        require_usable(destructor, destructor.coord)
    definition.finish()
    if definition.dynamic:
        # After every member prototype and before any published body.
        from pcc.frontends.cpp.virtual_functions import complete_class
        definition.method_declarations.extend(complete_class(parser, definition))
    from pcc.frontends.cpp.inherited_constructors import declare as declare_inherited
    definition.method_declarations.extend(declare_inherited(parser, definition))
    if dtype.requested_alignment or any(array_type(member.dtype) or member.member_alignment
                                        for member in definition.members):
        from pcc.frontends.cpp.size_queries import sizeof_type
        sizeof_type(dtype, parser.types, dtype.coord)
    # Complete deletion/triviality before binding any deferred expression:
    # even an unevaluated D1 call in a class default argument checks deletion.
    if not defaulted_overrider:
        bind_definition(definition)
    from pcc.frontends.cpp.friend_functions import bind as bind_friends, declare as declare_friends
    if enclosing is None:
        from pcc.frontends.cpp.constant_calls import publish_members
        publish_members(definition)
    declare_friends(parser, definition)
    if enclosing is None:
        _prepare_completed_class_tree(parser, definition)
        _declare_completed_class_tree(parser, definition)
        _bind_completed_class_tree(parser, definition)
        bind_friends(parser, definition)
    parser.last_class_definition = definition
    return definition.c_declaration(parser._scalar_type)


def _unnamed_class_ahead(parser):
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value in ("mutable", "const"):
        index += 1
    if tokens[index].value not in ("class", "struct", "union"):
        return False
    from pcc.frontends.cpp.retained_templates import attribute_end
    index += 1
    while tokens[index].value == "alignas":
        index = attribute_end(tokens, index)
    return tokens[index].value == "{"


def _declare_separately(parser, start, first, declarator):
    """Read `T a, f();` as `T a; T f();` ([dcl.decl]/3). `T` is the tokens from `start` to `first`."""
    tokens = parser.cursor.tokens
    comma = tokens[declarator - 1]
    parser.cursor.tokens = [*tokens[:declarator - 1], type(comma)(comma.kind, ";", comma.coord), *tokens[start:first],
                            *tokens[declarator:]]
    parser.cursor.position = declarator


def _take_default_initializer(parser, definition, symbol):
    """The default member initializer of `symbol`, if one is ahead. The class binds its tokens when it is complete."""
    if parser._peek().value not in ("=", "{"):
        return
    from pcc.frontends.cpp.default_member_initializers import collect
    if definition.dtype.member_union:  # The enclosing class binds it (anonymous_unions.py).
        symbol.variant_initializer_tokens = collect(parser)
        return
    if definition.dtype.is_union:
        from pcc.frontends.cpp.variant_members import check_default
        check_default(definition, symbol)
    symbol.default_initializer_tokens = collect(parser)


def _anonymous_ahead(parser):
    """Whether the body ahead is that of an anonymous union or structure, which no declarator follows ([class.union.anon])."""
    from pcc.frontends.cpp.inline_constructors import collect_body
    with parser.cursor.tentative():
        collect_body(parser)
        parser._accept("const")
        return parser._peek().value == ";"


def _unnamed_member_class(parser, definition):
    """`struct { ... } a, *b;` in a class ([class.mem]).

    The class has no name: only its members' declarators use it. Its ABI name
    is the unnamed-type-name counted in the enclosing class. Without a
    declarator its members belong to the enclosing class
    (anonymous_unions.py).
    """
    mutable = const = False
    while parser._peek().value in ("mutable", "const"):
        specifier = parser.cursor.take()
        if (mutable if specifier.value == "mutable" else const):
            raise CppDiagnostic("cpp.duplicate-cv-qualifier" if specifier.value == "const" else "cpp.invalid-mutable",
                                "duplicate " + specifier.value, specifier.coord)
        mutable, const = mutable or specifier.value == "mutable", const or specifier.value == "const"
    keyword = parser.cursor.take()
    owner = definition.dtype
    requested, gnu = _class_alignment(parser)
    if parser.parsing_template:
        _unsupported(keyword, "unnamed member classes of class templates are not implemented")
    dtype = ClassType("<unnamed>", owner.qualified_name + ("<unnamed>",), keyword.coord,
                      internal_linkage=owner.internal_linkage, declaration_scope=parser.scope)
    dtype.is_union, dtype.enclosing_class = keyword.value == "union", owner
    dtype.requested_alignment, dtype.gnu_alignment = requested, gnu
    anonymous = _anonymous_ahead(parser)
    dtype.member_union = dtype.is_union and anonymous
    if getattr(owner, "instantiation", None) is not None:
        dtype.instantiation = owner.instantiation  # As for a named member class.
    dtype.unnamed_ordinal = definition.unnamed_type_count
    definition.unnamed_type_count += 1
    dtype.c_tag = owner.c_tag + "_unnamed_" + str(dtype.unnamed_ordinal)
    declaration = _parse_class_definition(parser, keyword, dtype)
    nested = parser.last_class_definition
    if anonymous and not _plain_data_members(nested):
        _unsupported(keyword, "only plain data members are supported in anonymous unions and structures")
    definition.nested_declarations.append(declaration)
    definition.nested_definitions.append(nested)
    const = parser._accept("const") is not None or const
    if parser._peek().value == ";":
        if mutable or const:
            _unsupported(keyword, "a qualified anonymous union or structure is not implemented")
        from pcc.frontends.cpp.anonymous_unions import declare
        declare(parser, definition, nested, keyword)
        parser._expect(";")
        return
    base = qualify_const(dtype) if const else dtype
    while True:
        # add_member() requires trivial special members of an array's class.
        member, member_type = parser._declarator(base, allow_class_element=True)
        if parser._peek().value not in (";", ",", "=", "{"):
            _unsupported(parser._peek(), "this declarator of an unnamed member class is not implemented")
        symbol = definition.add_member(Symbol(member.value, "member", member.coord, dtype=member_type), mutable)
        _take_default_initializer(parser, definition, symbol)
        if not parser._accept(","):
            break
    parser._expect(";")


def _data_and_types(definition):
    """[dcl.typedef]/11: what a class that a typedef names for linkage can declare."""
    return not (definition.method_declarations or definition.friend_classes or definition.friend_declarations
                or definition.member_templates
                or not all(map(_data_and_types, definition.nested_definitions))
                or any(getattr(member, "default_initializer_tokens", None) for member in definition.members))


def _plain_data_members(definition):
    """Only data members, at any depth of unnamed member classes."""
    return not (definition.method_declarations or definition.friend_classes or definition.friend_declarations
                or definition.member_templates
                or any(nested.dtype.name != "<unnamed>" or not _plain_data_members(nested)
                       for nested in definition.nested_definitions)
                or len(definition.nested_declarations) != len(definition.nested_definitions)
                or any(getattr(member, "default_initializer_tokens", None) for member in definition.members))


def _internal_linkage_ahead(parser):
    """Whether the GNU attribute here names `internal_linkage`, which only a member function takes."""
    index, depth = parser.cursor.position + 1, 0
    while True:
        token = parser.cursor.tokens[index]
        if token.value in ("internal_linkage", "__internal_linkage__"):
            return True
        depth += (token.value == "(") - (token.value == ")")
        if depth <= 0:
            return False
        index += 1


def _append_member(definition, declaration):
    # A constant static data member has no declaration to project.
    if declaration is not None:
        definition.method_declarations.append(declaration)


def _special_member_specifiers(parser, dtype):
    """(explicit, inline, constexpr, the `virtual` token) of a constructor or conversion function.

    GNU attributes may stand among the specifiers. None leaves every token to
    the owner of ordinary member declarations.
    """
    from pcc.frontends.cpp.retained_templates import attribute_end
    tokens, start = parser.cursor.tokens, parser.cursor.position
    index, words, attributes, virtual = start, [], [], None
    while tokens[index].value in ("explicit", "inline", "constexpr", "virtual", "__attribute__"):
        if tokens[index].value == "__attribute__":
            attributes.append(index)
            index = attribute_end(tokens, index)
        else:
            virtual = tokens[index] if tokens[index].value == "virtual" else virtual
            words.append(tokens[index].value)
            index += 1
    conversion = tokens[index].value == "operator" and (
        tokens[index + 1].kind == "ID" or tokens[index + 1].value in (
            *TYPE_WORDS, "const", "volatile", ":", "::", "decltype", "typename")) and (
                tokens[index + 1].value not in ("new", "delete"))
    if not conversion and not (index > start and tokens[index].value == dtype.name and tokens[index + 1].value == "("):
        if "explicit" in words:
            if tokens[index].value == "(":
                _unsupported(tokens[start], "parenthesized explicit specifiers are not implemented")
            raise CppDiagnostic("cpp.invalid-explicit",
                                "explicit requires a constructor or conversion function", tokens[start].coord)
        return None
    if virtual is not None and not conversion:
        raise CppDiagnostic("cpp.invalid-virtual", "a constructor cannot be virtual", virtual.coord)
    if len(words) != len(set(words)):
        raise CppDiagnostic("cpp.invalid-explicit" if words.count("explicit") > 1 else
                            "cpp.duplicate-virtual-specifier" if words.count("virtual") > 1 else
                            "cpp.duplicate-inline-specifier",
                            "a declaration specifier may occur only once", tokens[start].coord)
    for attribute in attributes:
        parser.cursor.position = attribute
        parser._inert_attribute()
    parser.cursor.position = index
    return "explicit" in words, "inline" in words, "constexpr" in words, virtual


def require_enclosing_scope(parser, owner, scope, coord):
    """[class.mfct]/2, [class.static.data]/2: where a member of the class `owner` can be defined."""
    if parser.outside_member is not None and parser.outside_member.dtype is owner:
        return  # Checked for the class template.
    enclosing = owner.declaration_scope
    while enclosing is not None and enclosing is not scope:
        enclosing = enclosing.parent
    if enclosing is None:
        raise CppDiagnostic("cpp.member-definition-namespace", "a member definition must be in an enclosing namespace",
                            coord)


def _prepare_completed_class_tree(parser, definition):
    for nested in definition.nested_definitions:
        _prepare_completed_class_tree(parser, nested)
    from pcc.frontends.cpp.default_arguments import bind_class
    bind_class(parser, definition)
    from pcc.frontends.cpp.default_member_initializers import bind
    bind(parser, definition)
    from pcc.frontends.cpp.default_constructors import bind_defaulted_definitions
    bind_defaulted_definitions(parser, definition)


def _declare_completed_class_tree(parser, definition):
    """A function of a nested class can await the class around it, so this precedes every body."""
    for nested in definition.nested_definitions:
        _declare_completed_class_tree(parser, nested)
    from pcc.frontends.cpp.class_result_declarations import materialize_completed_class
    materialize_completed_class(parser, definition)
    from pcc.frontends.cpp.pending_signatures import declarations
    definition.awaited_declarations = declarations(parser, definition.dtype)
    if getattr(definition.dtype, "instantiation", None) is None:
        from pcc.frontends.cpp.inline_methods import deduce_on_use
        deduce_on_use(parser, definition)


def _bind_completed_class_tree(parser, definition):
    for nested in definition.nested_definitions:
        _bind_completed_class_tree(parser, nested)
    from pcc.frontends.cpp.pending_signatures import require_definitions
    require_definitions(definition)
    from pcc.frontends.cpp.exception_specifications import bind_class
    bind_class(parser, definition)
    instantiation = getattr(definition.dtype, "instantiation", None)
    if instantiation is not None:
        instantiation.defer(parser, definition)
        return
    from pcc.frontends.cpp.inline_constructors import bind_definitions
    bind_definitions(parser, definition)
    from pcc.frontends.cpp.inline_methods import bind_methods
    bind_methods(parser, definition)
    from pcc.frontends.cpp.member_templates import bind_member_templates
    bind_member_templates(parser, definition)


def _nested_record_declarations(definition):
    records = []
    for nested in definition.nested_definitions:
        records.extend(_nested_record_declarations(nested))
    records.extend(definition.nested_declarations)
    return records


def _class_method_declarations(definition):
    methods = [*definition.method_declarations, *definition.awaited_declarations]
    for nested in definition.nested_definitions:
        methods.extend(_class_method_declarations(nested))
    return methods


def project_class_declarations(declaration, definition):
    if definition is None:
        return [declaration]
    # Member classes have their own record identities and no field in the
    # enclosing layout. Inner records precede outer records that contain them.
    declarations = _nested_record_declarations(definition) + [declaration]
    methods = _class_method_declarations(definition)
    # All prototypes must precede any body across the complete class tree.
    declarations.extend(item for item in methods if not isinstance(item, c_ast.FuncDef))
    declarations.extend(item for item in methods if isinstance(item, c_ast.FuncDef))
    return declarations


def _member_of_xvalue(parser, result, member):
    """[expr.ref]/4.2: a nonstatic data member of an xvalue is an xvalue.

    A static or reference member stays an lvalue, and a member function keeps
    its object. A reference to a bit-field binds a copy of its value.
    """
    if not result.lvalue or not isinstance(result.node, c_ast.StructRef):
        return result
    if result.bit_field:
        value = parser._nullptr_rvalue(result)
        value.lvalue = False
        return value
    from pcc.frontends.cpp.references import xvalue
    entity = result.decltype_entity
    result = xvalue(result, member.coord)
    result.decltype_entity = entity
    return result


def member_access(parser, expression, operator, member):
    """Resolve a member. A data member of a temporary object keeps what a reference needs to extend the object's life."""
    result = _member_access(parser, expression, operator, member)
    if operator == "." and is_class_type(expression.dtype):
        found = _data_member(expression.dtype, member.value)
        if found is not None and not isinstance(found.dtype, ReferenceType):
            from pcc.frontends.cpp.class_temporaries import keep_object
            keep_object(result, expression, lambda held: _member_access(parser, held, operator, member), member.coord)
    return result


def _data_member(dtype, name):
    from pcc.frontends.cpp.inheritance import find_member
    owner = unqualified(dtype)
    found = owner.definition.scope.names.get(name) if owner.definition is not None else None
    if found is None and owner.definition is not None and owner.definition.bases:
        found, _declaring = find_member(owner, name)
    return found if found is not None and found.kind == "member" else None


def _member_access(parser, expression, operator, member):
    """Resolve a data member, check access, then emit the shared C StructRef."""
    if operator == '.' and expression.xvalue_object is not None:
        from pcc.frontends.cpp.references import object_of_xvalue
        return _member_of_xvalue(parser, member_access(parser, object_of_xvalue(expression), operator, member), member)
    if operator == '.' and pending_node(expression.node):
        from pcc.frontends.cpp.class_temporaries import through_object
        return through_object(parser, expression, member.coord,
                              lambda held: member_access(parser, held, operator, member))
    reject_pending('member receiver', member.coord, expression)
    if getattr(parser, 'class_template_method', None) is not None:
        from pcc.frontends.cpp.class_template_members import pattern_member_access
        return pattern_member_access(parser, expression, operator, member)
    if getattr(getattr(parser, 'template_function', None), 'ordinary_member_template', False):
        from pcc.frontends.cpp.member_template_patterns import pattern_member_access
        return pattern_member_access(parser, expression, operator, member)
    dtype = expression.dtype
    if operator == "->":
        if array_type(dtype):  # [expr.ref]/2: the operand is a prvalue.
            expression = parser._decay_array(expression)
            dtype = expression.dtype
        pointer = unqualified(dtype)
        if not isinstance(pointer, PointerType):
            raise CppDiagnostic("cpp.invalid-member-access", "'->' requires a class pointer", member.coord)
        dtype = pointer.pointee
    elif operator != ".":
        raise ValueError("invalid member access operator")
    owner = unqualified(dtype)
    if not isinstance(owner, ClassType):
        raise CppDiagnostic("cpp.invalid-member-access", "member access requires a class object", member.coord)
    require_complete(owner, member.coord)
    if operator == "." and not expression.lvalue:
        from pcc.frontends.cpp.class_values import available, through_temporary
        from pcc.frontends.cpp.empty_values import empty_value
        from pcc.frontends.cpp.references import ordinary_class_result_context
        if available(parser, owner) or empty_value(owner) and ordinary_class_result_context(parser):
            return through_temporary(parser, expression, member.coord,
                                     lambda held: member_access(parser, held, operator, member))
    cursor = getattr(parser, 'cursor', None)
    if member.value == 'operator=' and getattr(owner, 'template_origin', None) is not None:
        if getattr(owner, 'instantiation', None) is None:
            raise CppDiagnostic('cpp.unsupported.class-operators',
                                'class-template assignment calls require their own body owner', member.coord)
        if cursor.peek().value == '(':
            from pcc.frontends.cpp.operators import named_assignment
            return named_assignment(parser, owner, expression if operator == '.' else
                                    parser._unary_expression('*', expression, member.coord), member.coord)
    from pcc.frontends.cpp.declarators import separator_at
    if cursor is not None and separator_at(cursor.tokens, cursor.position):
        from pcc.frontends.cpp.qualified_member_calls import call
        return call(parser, expression, operator, member, owner)
    definition = owner.definition
    object_class = owner
    # Qualified member lookup must not find an unrelated enclosing declaration.
    symbol = definition.scope.names.get(member.value)
    inherited = False
    if symbol is None and definition.bases:
        from pcc.frontends.cpp.inheritance import base_pointer, base_subobject, find_member, require_member_access
        found, declaring = find_member(owner, member.value)
        if found is not None:
            if found.kind in ("member", "function", "property") and not getattr(found, "static_member", False):
                require_member_access(parser.scope, found, owner, owner, member.coord)
            elif getattr(found, "access", "public") != "public":
                require_member_access(parser.scope, found, owner, None, member.coord)
            if found.kind in ("member", "property") or found.kind == "function" and not all(
                    [candidate.method_static for candidate in found.overloads]):
                expression = (base_pointer(parser, expression, declaring, member.coord) if operator == "->"
                              else base_subobject(parser, expression, declaring, member.coord))
                dtype = expression.dtype if operator == "." else unqualified(expression.dtype).pointee
            owner, definition, symbol, inherited = declaring, declaring.definition, found, True
    if symbol is None:
        if member.value == 'operator=':
            raise CppDiagnostic('cpp.unsupported.class-assignment',
                                'implicit assignment operator lookup and synthesis are not implemented', member.coord)
        if cursor is not None and cursor.peek().value == "<":
            # [basic.lookup.classref]/1: a name that is no member can start `object.C<T>::member`.
            from pcc.frontends.cpp.qualified_member_calls import call
            return call(parser, expression, operator, member, owner)
        raise CppDiagnostic("cpp.no-member", "class '" + owner.name + "' has no member '" + member.value + "'", member.coord)
    if symbol.kind == "property":
        from pcc.frontends.cpp.members import call_member, is_static_group
        if not inherited:
            parser.scope.check_member_access(symbol, member.coord)
        getter = definition.scope.names.get(symbol.getter)
        if getter is None or getter.kind != "function" or is_static_group(getter):
            raise CppDiagnostic("cpp.no-member", "expected a non-static property getter", member.coord)
        receiver = parser._unary_expression("&", expression, member.coord) if operator == "." else expression
        result = call_member(parser, getter, receiver, [], member.coord, object_class=object_class)
        if result.lvalue or result.dtype != symbol.dtype:
            _unsupported(member, "a getter must return the declared scalar type by value")
        return result
    if symbol.kind == "function":
        from pcc.frontends.cpp.members import call_member, call_static_member, is_static_group
        from pcc.frontends.cpp.member_template_calls import has_templates, call as call_template
        if has_templates(symbol):
            explicit = parser._explicit_template_arguments(allow_class_types=True) if parser._peek().value == '<' else None
            if not parser._accept('('):
                raise CppDiagnostic('cpp.unsupported.member-pointers', 'a member template-id requires an immediate call', member.coord)
            arguments = parser._call_arguments()
            if operator == '.' and not expression.lvalue:
                _unsupported(member, 'class temporary materialization is not implemented')
            receiver = parser._unary_expression('&', expression, member.coord) if operator == '.' else expression
            return call_template(parser, symbol, receiver, arguments, member.coord, explicit=explicit,
                                 object_class=object_class)
        if is_static_group(symbol):
            called = parser._accept("(") is not None
            arguments = parser._call_arguments() if called else None
            if operator == ".":
                if not expression.lvalue or not expression.discarded_known:
                    raise CppDiagnostic("cpp.unsupported.discarded-class-expression",
                                        "static call base needs modeled discarded class evaluation", member.coord)
                discarded = expression.discarded_node
            else:
                discarded = expression.node
            if not called:
                from pcc.frontends.cpp.function_pointers import object_designator
                return object_designator(parser, symbol, discarded, member.coord, object_class)
            return call_static_member(parser, symbol, arguments, member.coord, discarded)
        if operator == ".":
            if not expression.lvalue:
                _unsupported(member, "class temporary materialization is not implemented")
            # The common C address-only owner now lowers this glvalue without
            # fetching its aggregate value. Keep exact nominal/cv identity;
            # call_member captures the resulting address before every argument.
            object_expression = parser._unary_expression("&", expression, member.coord)
        else:
            object_expression = expression
        if not parser._accept("("):
            raise CppDiagnostic("cpp.unsupported.member-pointers", "a member function name requires an immediate call", member.coord)
        arguments = parser._call_arguments()
        if member.value == 'operator=':
            from pcc.frontends.cpp.operators import require_explicit_assignment_candidates
            require_explicit_assignment_candidates(owner, symbol, arguments, member.coord)
        return call_member(parser, symbol, object_expression, arguments, member.coord,
                           address_available=True, object_class=object_class)
    if not inherited:
        parser.scope.check_member_access(symbol, member.coord)
    if symbol.kind == "enumerator":
        if operator == ".":
            if not expression.lvalue:
                _unsupported(member, "class temporary materialization is not implemented")
            if not expression.discarded_known:
                raise CppDiagnostic("cpp.unsupported.discarded-class-expression",
                                    "class glvalue discarded evaluation is not modeled", member.coord)
            discarded, fact = expression.discarded_node, expression.discarded_fact
        else:
            discarded = expression.node
            fact = parser._constant_fact(expression)
        result = parser._enum_constant_expression(symbol.dtype, symbol.enum_value, member.coord)
        if discarded is not None:
            result.node = c_ast.ExprList([discarded, result.node], member.coord)
        if fact is not None and fact.status == NOT_CONSTANT:
            result.constant_fact = not_constant(result.dtype, fact.reason, fact.coord)
        else:
            # A known enumerator value does not prove the evaluated base is a
            # core constant expression. Object/pointer constexpr analysis is a
            # separate dependency; do not erase calls or invent such a proof.
            result.constant_fact = unmodeled(result.dtype, "object enumerator base constant evaluation", member.coord)
        return result
    if getattr(symbol, "static_data_member", False):
        symbol = symbol.used_member or symbol
        from pcc.frontends.cpp.static_data_members import object_member_access
        return object_member_access(parser, expression, operator, symbol, member)
    if symbol.kind != "member":
        raise CppDiagnostic("cpp.member-not-value", "member '" + member.value + "' is not a data member", member.coord)
    if operator == "." and expression.assignment_result:
        from pcc.frontends.cpp.assignment_results import lvalue
        expression = lvalue(parser, expression, member.coord)
    if not expression.lvalue and operator == ".":
        _unsupported(member, "class temporary materialization and xvalue members are not implemented")
    return data_member(parser, expression, operator, symbol, dtype, member.coord)


def named_data_member(parser, symbol, naming, coord):
    """[class.mfct.non-static]/3: `naming::member` inside a member function is `(*this).naming::member`."""
    from pcc.frontends.cpp.inheritance import base_pointer, require_member_access
    this = parser._implicit_object(symbol.class_owner, coord)
    current = unqualified(unqualified(this.dtype).pointee)
    require_member_access(parser.scope, symbol, naming, current, coord)
    if current is not symbol.class_owner:
        this = base_pointer(parser, this, symbol.class_owner, coord)
    return data_member(parser, this, "->", symbol, unqualified(this.dtype).pointee, coord)


def data_member(parser, expression, operator, symbol, dtype, coord):
    """The non-static data member `symbol` of an object of type `dtype` ([expr.ref]/4)."""
    if symbol.used_member is not None:
        from pcc.frontends.cpp.inheritance import base_pointer, base_subobject
        symbol = symbol.used_member
        expression = (base_pointer if operator == "->" else base_subobject)(parser, expression, symbol.class_owner, coord)
        dtype = expression.dtype if operator == "." else unqualified(expression.dtype).pointee
    result_type = symbol.dtype
    if isinstance(dtype, ConstType) and not symbol.mutable:
        result_type = qualify_const(result_type)
    if volatile_qualified(dtype):
        result_type = qualify_volatile(result_type)
    from pcc.frontends.cpp.anonymous_unions import field
    node = field(expression.node, operator, symbol, coord)
    from pcc.frontends.cpp.reference_members import named, reference
    if reference(symbol.dtype):
        return named(type(expression), node, symbol, coord)
    result = type(expression)(node, result_type, lvalue=True, decltype_entity=symbol.dtype,
                              constant_fact=glvalue_fact(result_type, parser.types, coord))
    result.bit_field = symbol.bit_width
    if is_class_type(result_type) or unqualified(result_type) == "nullptr":
        # Selecting a class or nullptr_t subobject as a glvalue does not load that object.
        # Keep only evaluation required by its base, with the nominal/member
        # checks already performed above. No C-AST pattern guessing is needed.
        result.discarded_known = operator == "->" or expression.discarded_known
        result.discarded_node = expression.node if operator == "->" else expression.discarded_node
        result.discarded_fact = (parser._constant_fact(expression) if operator == "->"
                                 else expression.discarded_fact)
    return result


def _check_implicit_default_destructor_access(definition):
    """Check each implicit constructor in its own member-access context."""
    pending = [definition]
    while pending:
        current = pending.pop()
        if current.constructors.overloads:
            # A user-declared constructor owns its subobject initialization.
            continue
        for member in current.members:
            if element_class(member.dtype) is None:
                continue
            child = element_class(member.dtype).definition
            # [class.ctor]/5.8,7: a declared enclosing D1 does not supply
            # this constructor check. No destructor body proof is needed.
            if child.destructor is not None:
                from pcc.frontends.cpp.destructors import check_usable
                check_usable(current.scope, child.destructor, member.coord)
            pending.append(child)


def default_initialize(dtype, coord):
    """Check implicit trivial default construction; no synthetic constructor."""
    require_complete(dtype, coord)
    owner = unqualified(dtype)
    if not isinstance(owner, ClassType):
        raise TypeError("default_initialize requires a class type")
    from pcc.frontends.cpp.variant_members import constructs_trivially
    pending = [owner.definition]
    while pending:
        current = pending.pop()
        if constructs_trivially(current):
            continue
        if current.constructors.overloads:
            raise CppDiagnostic("cpp.unsupported.constructor-subobjects",
                                "implicit subobject construction requires lifetime integration", coord)
        children = [element_class(member.dtype).definition for member in current.members
                    if element_class(member.dtype) is not None]
        # A base subobject is default-initialized like a member subobject.
        children.extend([specifier.dtype.definition for specifier in current.bases])
        from pcc.frontends.cpp.default_member_initializers import has_initializers, unsupported
        if any(has_initializers(child) for child in children):
            unsupported(coord)
        pending.extend(children)
    _check_implicit_default_destructor_access(owner.definition)
    if owner.definition.default_constructor_deleted:
        raise CppDiagnostic("cpp.deleted-default-constructor", "default constructor of '" + owner.name + "' is deleted", coord)
    if isinstance(dtype, ConstType) and not owner.definition.const_default_constructible:
        raise CppDiagnostic("cpp.const-initializer", "const class requires initialization of its subobjects", coord)
    return None


def check_aggregate_destructor_access(definition, scope):
    """CWG2227: actual aggregate elements use their initializer's context.

    This explicit-brace owner initializes every aggregate element, including
    omissions. A nonaggregate instead invokes its constructor; do not borrow
    the caller's privileges for that constructor's own subobjects.
    """
    pending = [definition]
    while pending:
        current = pending.pop()
        if not current.aggregate:
            continue
        for member in current.elements:
            if element_class(member.dtype) is None:
                continue
            child = element_class(member.dtype).definition
            if child.destructor is not None:
                from pcc.frontends.cpp.destructors import check_usable
                check_usable(scope, child.destructor, member.coord)
            pending.append(child)


def empty_list_initialize(dtype, coord, *, scope):
    """Validate real list-initialization before projecting its zero storage."""
    require_complete(dtype, coord)
    if not is_class_type(dtype):
        raise TypeError("empty_list_initialize requires a class type")
    check_aggregate_destructor_access(unqualified(dtype).definition, scope)
    return _empty_list_initialize(dtype, coord)


def _empty_list_initialize(dtype, coord):
    """Empty-list initialization at the no-user-constructor boundary.

    An aggregate's omitted elements are value-initialized even if a const scalar
    member deletes its default constructor. A non-aggregate instead invokes its
    constructor, so that deleted-default-constructor distinction must survive.
    """
    require_complete(dtype, coord)
    owner = unqualified(dtype)
    if not isinstance(owner, ClassType):
        raise TypeError("empty_list_initialize requires a class type")
    definition = owner.definition
    from pcc.frontends.cpp.default_member_initializers import has_initializers, unsupported
    if has_initializers(definition):
        unsupported(coord)
    from pcc.frontends.cpp.base_layout import trivial_default
    if not definition.aggregate and not trivial_default(definition):
        raise CppDiagnostic("cpp.unsupported.constructor-list-initialization",
                            "constructor list initialization requires separate overload rules", coord)
    if not definition.aggregate:
        # Only a nonaggregate's empty list invokes its implicit default
        # constructor. Aggregate lists may bypass a deleted default ctor.
        _check_implicit_default_destructor_access(definition)
    if not definition.aggregate and definition.default_constructor_deleted:
        raise CppDiagnostic("cpp.deleted-default-constructor", "default constructor of '" + owner.name + "' is deleted", coord)
    if (not definition.aggregate and isinstance(dtype, ConstType)
            and not definition.const_default_constructible):
        # Keep the value-init/default-init const constraint boundary explicit
        # until N4659 [dcl.init]/8.2 and its later DR handling are qualified.
        raise CppDiagnostic("cpp.unsupported.const-class-initialization",
                            "const non-aggregate value-initialization constraints are not qualified", coord)
    members = definition.members
    if owner.is_union:
        members = members[:1]  # The C initializer zeroes the whole object before it stores the member.
    if definition.aggregate:
        for base in definition.elements[:len(definition.bases)]:
            _empty_list_initialize(base.dtype, coord)  # The zeros of the members leave the bases zero too.
    values = []
    for member in members:
        if is_class_type(member.dtype):
            # Under a nonaggregate this InitList is only zero-storage
            # projection, not a new caller-context aggregate initialization.
            values.append(_empty_list_initialize(member.dtype, coord))
        elif array_type(member.dtype):
            from pcc.frontends.cpp.arrays import zero_array_initializer
            values.append(zero_array_initializer(member.dtype, coord))
        elif isinstance(member.dtype, ReferenceType):
            raise CppDiagnostic("cpp.reference-initializer-required",
                                "a reference member needs an initializer", coord)
        else:
            # All admitted scalar/pointer members have ordinary C zero-init
            # semantics; no class conversion or user constructor is bypassed.
            values.append(c_ast.Constant("int", "0", coord))
    if not values:
        values.append(c_ast.Constant("int", "0", coord))
    return c_ast.InitList(values, coord)
