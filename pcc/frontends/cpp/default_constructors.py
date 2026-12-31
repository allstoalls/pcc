"""First-declaration defaulted default C1s, not user-written empty bodies.

N4659 [dcl.fct.def.default], [class.ctor], [dcl.init], [dcl.init.aggr].
This owner retains defaulting, deletion and triviality independently of the
generated initialization body, which implicit_members.py makes on use. The
implicit default constructor of a class takes the same path. One that is
defaulted after its class has an empty body (defaulted_copies.empty_body).
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.inline_constructors import DeferredConstructor
from pcc.frontends.cpp.inline_methods import own_definition
from pcc.frontends.cpp.types import ConstType, PointerType


class DefaultedConstructorDefinition(DeferredConstructor):
    """A checked body plan, published only when selected in evaluated code."""


def defer_definition(definition, symbol, parameter_scope, declaration, this):
    symbol.defined = True
    symbol.constructor_deleted = False
    symbol.constructor_trivial = None  # Determined only after class completion.
    own_definition(symbol)
    pending = DefaultedConstructorDefinition(
        symbol, parameter_scope, declaration, this, (), symbol.coord,
    )
    symbol.defaulted_definition = pending
    definition.defaulted_constructors.append(pending)


def declare_implicit_default_constructor(parser, definition):
    """[class.ctor]/4-7: a class without a user-declared constructor has an
    implicitly-declared default constructor: public, defaulted on its first
    declaration, hence not user-provided (value-initialization zeroes the
    object first). It is defined like `T() = default;`: the base, the class's
    own table pointer ([class.cdtor]/4) and members, through the same deferred
    owner, and is emitted only when construction selects it."""
    from pcc.frontends.cpp.constructors import _complete_name, _declaration
    from pcc.frontends.cpp.sema import Scope, Symbol
    owner = definition.dtype
    coord = owner.coord
    symbol = Symbol(owner.name, 'function', coord, dtype='void', parameters=())
    symbol.class_owner, symbol.access = owner, 'public'
    symbol.owner = definition.scope
    symbol.constructor = True
    symbol.constructor_explicit = False
    symbol.constructor_user_provided = False
    symbol.constructor_defaulted = True
    symbol.constructor_defaulted_on_first_declaration = True
    symbol.constructor_implicit = True
    symbol.constructor_trivial = False
    symbol.constructor_deleted = False
    symbol.method_static = False
    symbol.method_const = False
    symbol.internal_linkage = owner.internal_linkage
    symbol.c_name = _complete_name(owner, ())
    definition.constructors.overloads.append(symbol)
    parser.function_projection_names.add(symbol.c_name)
    declaration, this = _declaration(parser, symbol, [], [], True)
    defer_definition(definition, symbol, Scope(definition.scope), declaration, this)
    return declaration


def bind_defaulted_definitions(parser, definition):
    """Decide deletion, triviality and the exception specification of a completed class.

    [class.ctor]/7: an unused constructor is not defined, so its body is made
    by the request that first uses it. An unused deleted one is valid.
    """
    for pending in definition.defaulted_constructors:
        plan(parser, definition, pending.symbol)


def plan(parser, definition, symbol):
    from pcc.frontends.cpp.implicit_members import plan_default
    plan_default(parser, definition, symbol)
    if symbol.constexpr and not symbol.constructor_deleted:
        _check_constexpr(definition, symbol)
    elif symbol.constexpr and getattr(definition.dtype, 'instantiation', None) is None:
        raise CppDiagnostic('cpp.invalid-defaulted-constructor',
                            'a constexpr defaulted constructor is deleted', symbol.coord)


def decide(parser, symbol):
    """Plan the constructor of a member class now, if its enclosing class still awaits completion."""
    if getattr(symbol, 'constructor_trivial', False) is None:
        plan(parser, symbol.class_owner.definition, symbol)


def _check_constexpr(definition, symbol):
    """[dcl.fct.def.default]/2, [dcl.constexpr]/4,6: `constexpr T() = default;`.

    The implicit constructor is constexpr if it initializes every member and
    base. One that does not is an error, but in a class template specialization
    it is an ordinary constructor. The values of the members are not modeled:
    an object that needs them in a constant expression reports the gap.
    """
    from pcc.frontends.cpp.inheritance import base_chain
    classes = [definition, *(base.definition for base in base_chain(definition.dtype))]
    if not any(item.members or item.dynamic for item in classes):
        return
    if not all([_initialized(member) for member in definition.members]):
        if getattr(definition.dtype, 'instantiation', None) is None:
            raise CppDiagnostic('cpp.invalid-defaulted-constructor',
                                'a constexpr constructor must initialize every member', symbol.coord)
        symbol.constexpr = False


def _initialized(member):
    """Whether a constexpr constructor without a mem-initializer for this member initializes it."""
    from pcc.frontends.cpp.classes import element_class
    if getattr(member, 'default_initializer_tokens', None) is not None:
        return True
    owner = element_class(member.dtype)
    if owner is None or owner.definition is None:
        return False
    definition = owner.definition
    for constructor in definition.constructors.overloads:
        defaults = getattr(constructor, 'default_arguments', ()) or ()
        if len(constructor.parameters) == len([default for default in defaults if default is not None]):
            if constructor.constexpr or not constructor.constructor_defaulted:
                return constructor.constexpr
            break
    else:
        if definition.constructors.overloads:
            return False
    return not definition.dynamic and all([_initialized(part) for part in [*definition.bases, *definition.members]])


def request_definition(parser, symbol):
    context = getattr(symbol, 'defaulted_definition', None)
    if context is None or parser.unevaluated_depth:
        return
    # The common call owner has already checked selection/access/deletion and
    # all supported effects. Use the session's sole worklist, not a C1 queue.
    parser.instance_registry.request((symbol, ()), symbol, context)


def emit_definition(parser, context):
    from pcc.frontends.cpp.implicit_members import bind_default
    from pcc.frontends.cpp.inline_constructors import project_definition
    bind_default(parser, context)
    return project_definition(parser, context)


def require_usable(symbol, coord, *, object_type=None, initialization_kind='default'):
    if initialization_kind not in ('default', 'value'):
        raise ValueError('unknown constructor initialization kind')
    if not getattr(symbol, 'constructor_defaulted', False):
        return
    if symbol.parameters and getattr(symbol, 'constructor_inherited', None) is None:
        return  # An implicit or defaulted copy (implicit_members.py).
    if symbol.constructor_deleted:
        raise CppDiagnostic('cpp.deleted-default-constructor',
                            'selected defaulted default constructor is deleted', coord)
    if symbol.parameters:
        return  # An inherited constructor with arguments is no default-initialization.
    if (isinstance(object_type, ConstType)
            and not symbol.class_owner.definition.const_default_constructible):
        if initialization_kind == 'value' and symbol.class_owner.definition.aggregate:
            return  # [dcl.init.aggr]/8: each member has an initializer or is initialized from {}.
        if initialization_kind == 'value':
            # Preserve the existing const nonaggregate value-init capability
            # boundary instead of silently deciding its N4659/DR constraints.
            raise CppDiagnostic('cpp.unsupported.const-class-initialization',
                                'const nonaggregate value-initialization constraints are not qualified', coord)
        raise CppDiagnostic('cpp.const-initializer',
                            'const class default initialization requires initialized subobjects', coord)


def value_initialization_prefix(parser, selected, address, coord, initialization_kind):
    if (initialization_kind != 'value'
            or not getattr(selected, 'constructor_defaulted', False)
            or getattr(selected, 'constructor_user_provided', True)):
        return [], address
    # The selected constructor is defaulted on its first declaration, hence
    # not user-provided. [dcl.init]/8.2 requires zero initialization before its
    # default initialization. Do not put these stores in C1: default-init calls
    # the same function but must leave omitted scalar members untouched.
    owner = selected.class_owner
    name = parser._fresh_projection_name('__pcc_cpp_value_init_')
    pointer = c_ast.ID(name, coord)
    temporary = parser._decl(name, PointerType(owner), coord, address)
    typename = c_ast.Typename(None, [], parser._scalar_type(None, owner, coord), coord)
    zero_object = c_ast.CompoundLiteral(typename, c_ast.InitList([], coord), coord)
    # The existing C aggregate-zero and whole-object store owners cover
    # interior/tail padding too. Member-by-member zero assignments would not.
    # This is initialization of the target storage, not source C++ assignment
    # or construction/destruction of an additional class object.
    zero = c_ast.Assignment('=', c_ast.UnaryOp('*', pointer, coord), zero_object, coord)
    return [temporary, zero], c_ast.ID(name, coord)
