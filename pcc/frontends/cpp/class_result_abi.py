"""Results of classes that the caller's storage holds, not their lifetime semantics.

Itanium ABI 3.1.3.1 and 3.1.2.1: the caller passes the address of the result
object. The C function takes that address as its first parameter and returns it.
On x86-64 this is the AMD64 psABI MEMORY convention. AArch64 passes the address
in x8, so the first parameter is a record there that the backend puts in that
register (`c_declaration`). A callee need not return the address, and no caller
may use the C function's result.
Source signatures and mangled names must never be changed by this projection.
This module does not grant admission to class expressions or skip construction.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import AARCH64_RESULT_ADDRESS_TAG
from pcc.backend.self_backend_target_match import (
    is_aarch64_darwin_triple, is_aarch64_linux_triple, is_wasm64_triple, is_x86_64_linux_triple,
    is_x86_64_windows_triple,
)
from pcc.frontends.cpp.classes import is_class_type, trivial_special_members
from pcc.frontends.cpp.constructors import is_copy_constructor
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import PointerType, ReferenceType, array_type, unqualified


def _unsupported(coord, message):
    raise CppDiagnostic('cpp.unsupported.class-value-abi', message, coord)


def classify_result(parser, dtype, coord):
    """Return 'indirect'/'c-aggregate'/None, or explicitly reject unknown forms.

    'c-aggregate' is classification only, NOT admission of class value semantics.
    A class is 'indirect' (Itanium ABI 3.1.1, "non-trivial for the purposes of
    calls") when it has a nontrivial destructor, a virtual function or a
    user-provided copy constructor, or when its copy constructors are deleted.
    A declared copy suffices even when its body resides in another TU.
    """
    plain = unqualified(dtype)
    if not is_class_type(plain):
        return None
    if not plain.complete:
        _unsupported(coord, 'class result ABI needs a complete class definition')
    from pcc.frontends.cpp.class_values import trivially_copied
    from pcc.frontends.cpp.empty_values import empty_value
    if (is_x86_64_windows_triple(parser.types.target_triple)
            and any(isinstance(member.dtype, ReferenceType) for member in plain.definition.members)):
        # Microsoft's ABI returns such a class through memory.
        _unsupported(coord, 'the result of a class with a reference member is not implemented for Windows')
    if trivial_special_members(plain):
        # Classification only. Preserve the old declaration-only record path
        # without imposing this new physical transport's target requirement.
        return 'c-aggregate'
    if trivially_copied(plain) or empty_value(plain):
        # Itanium ABI 3.1.1 looks at copies and destructors alone. Microsoft's
        # returns a class with a user-provided constructor through memory.
        if is_x86_64_windows_triple(parser.types.target_triple):
            _unsupported(coord, 'the result of a class with constructors is not implemented for Windows')
        return 'c-aggregate'
    if not (is_x86_64_linux_triple(parser.types.target_triple) or is_wasm64_triple(parser.types.target_triple)
            or _result_register(parser)):
        _unsupported(coord, 'class result transport requires x86_64 Linux, AArch64 or wasm64')
    from pcc.frontends.cpp.member_initialization import requires_destruction
    if plain.definition.dynamic or requires_destruction(plain) or _copied_by_call(plain):
        return 'indirect'
    _unsupported(coord, 'non-trivial-for-calls status is not structurally proven')


def in_memory(dtype, coord):
    """Whether a function gets or gives an object of this complete class through its address.

    The C type of a function type needs the answer without a parser.
    """
    from types import SimpleNamespace
    from pcc.frontends.cpp.class_values import trivially_copied
    from pcc.frontends.cpp.empty_values import empty_value
    plain = unqualified(dtype)
    if (not is_class_type(plain) or not plain.complete or trivial_special_members(plain)
            or trivially_copied(plain) or empty_value(plain)):
        return False
    return classify_result(SimpleNamespace(types=plain.definition.layout_types), plain, coord) == 'indirect'


def function_type(parameters, result, dtype, coord):
    """The C type of a function whose result `dtype` is in memory."""
    types = unqualified(dtype).definition.layout_types
    hidden = c_ast.PtrDecl([], result, coord)
    if _in_x8(types.target_triple):
        types.uses_result_register = True
        hidden = _record(None, coord)
    parameters = [c_ast.Decl(None, [], [], [], hidden, None, None, coord), *parameters]
    return c_ast.FuncDecl(c_ast.ParamList(parameters, coord), c_ast.PtrDecl([], result, coord), coord)


def _copied_by_call(plain):
    """Whether a copy of the class runs a constructor, or no copy is possible."""
    definition = plain.definition
    copies = [ctor for ctor in definition.constructors.overloads if is_copy_constructor(ctor, plain)]
    if copies:
        usable = [ctor for ctor in copies if not getattr(ctor, 'constructor_deleted', False)]
        return not usable or any(getattr(ctor, 'constructor_user_provided', False)
                                 and not getattr(ctor, 'constructor_defaulted', False) for ctor in usable)
    return any(_copied_by_call(part) for part in class_parts(definition))


def class_parts(definition):
    """The classes of the bases and the members, whose copies the implicit copy uses."""
    parts = [part.dtype for part in (*definition.members, *definition.bases)]
    found = []
    for dtype in parts:
        dtype = unqualified(dtype)
        while array_type(dtype):
            dtype = unqualified(dtype.element)
        if is_class_type(dtype):
            found.append(dtype)
    return found


def _result_register(parser):
    """AAPCS64 6.9: x8 holds the address of a result in memory."""
    return _in_x8(parser.types.target_triple)


def _in_x8(triple):
    return is_aarch64_darwin_triple(triple) or is_aarch64_linux_triple(triple)


def _record(name, coord):
    return c_ast.TypeDecl(name, [], c_ast.Struct(AARCH64_RESULT_ADDRESS_TAG, None, coord), coord)


def c_declaration(coord):
    """The record whose only member is the address that x8 holds."""
    address = c_ast.Decl("address", [], [], [], c_ast.PtrDecl(
        [], c_ast.TypeDecl("address", [], c_ast.IdentifierType(["void"], coord), coord), coord), None, None, coord)
    return c_ast.Decl(None, [], [], [], c_ast.Struct(AARCH64_RESULT_ADDRESS_TAG, [address], coord), None, None, coord)


class IndirectResult:
    """A separately owned C projection. Never attach this type to source Symbol.

    The physical function returns the supplied address, on x86-64 in RAX.
    Explicitly expressing that pointer return also prevents C aggregate size
    classifiers from returning a one-word nontrivial class in a GP register.
    """
    def __init__(self, parser, symbol, coord):
        if classify_result(parser, symbol.dtype, coord) != 'indirect':
            _unsupported(coord, 'indirect result requires a proven nontrivial class')
        origin = getattr(symbol, 'template_origin', None)
        if (getattr(symbol, 'variadic', False)
                or getattr(symbol, 'template_parameters', ())
                or origin is not None and getattr(origin, 'bind_signature_type', None) is None):
            _unsupported(coord, 'variadic/template class result ABI is not owned')
        from pcc.frontends.cpp.class_values import trivially_copied
        from pcc.frontends.cpp.class_parameters import indirect
        from pcc.frontends.cpp.empty_values import left_out
        if any(is_class_type(t) and not (
                trivially_copied(t) or left_out(parser, t, coord) or indirect(parser, t, coord))
               for t in symbol.parameters):
            _unsupported(coord, 'this class argument needs its own calling convention')
        self.result_type = unqualified(symbol.dtype)
        self.pointer_type = PointerType(self.result_type)
        self.linkage_name = symbol.c_name
        self.in_register = _result_register(parser)
        parser.types.uses_result_register = parser.types.uses_result_register or self.in_register

    def declaration(self, parser, parameter_declarations, hidden_name, coord):
        """Input parameters already include this FIRST when non-static.

        The result pointer is inserted before this, not after it. Caller chooses
        a fresh projection-only name; it is not installed in source Scope.
        Preserve existing storage/inline attributes on the returned declaration.
        """
        if self.in_register:
            name = hidden_name + '_register'
            hidden = c_ast.Decl(name, [], [], [], _record(name, coord), None, None, coord)
        else:
            hidden = parser._decl(hidden_name, self.pointer_type, coord)
        declaration = parser._decl(self.linkage_name, self.pointer_type, coord)
        declaration.type = c_ast.FuncDecl(
            c_ast.ParamList([hidden] + list(parameter_declarations), coord),
            declaration.type, coord)
        return declaration

    def received(self, parser, hidden_name, coord):
        """The first statements of a definition, which name the address."""
        if not self.in_register:
            return []
        address = c_ast.StructRef(c_ast.ID(hidden_name + '_register', coord), '.', c_ast.ID('address', coord), coord)
        return [parser._decl(hidden_name, self.pointer_type, coord, address)]

    def call(self, result_address, projected_arguments, coord, function=None):
        """Arguments include this first; address is evaluated once in the call.

        The lifetime owner must supply fresh, aligned destination storage and
        expose a class prvalue, not this internal pointer result, to C++ users.
        """
        if self.in_register:
            result_address = c_ast.CompoundLiteral(c_ast.Typename(None, [], _record(None, coord), coord),
                                                   c_ast.InitList([result_address], coord), coord)
        return c_ast.FuncCall(c_ast.ID(self.linkage_name, coord) if function is None else function,
                              c_ast.ExprList([result_address] + list(projected_arguments), coord), coord)

    def return_after_construction(self, hidden_name, coord):
        """Invoke only after successful initialization of the result object.

        Construction, copy access/deletion, elision and local cleanup remain
        explicit obligations of the return-expression/lifetime owner.
        """
        return c_ast.Return(c_ast.ID(hidden_name, coord), coord)
