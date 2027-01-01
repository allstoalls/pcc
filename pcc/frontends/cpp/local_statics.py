"""Constant-initialized block statics, N4659 [basic.start.static], [stmt.dcl].

Admitted are scalars with a constant initializer or none, explicit-brace
arrays, and class objects whose default constructor and destructor are trivial.
An object without an initializer is zero-initialized ([dcl.init]/10).
The shared C declaration owner supplies persistent internal
storage, not a runtime guard. Every other object is initialized when control
reaches it (local_static_objects.py).

The object of an inline function or a template specialization belongs to every
unit that defines the function ([dcl.inline]/6). One of integral or
enumeration type, or an array of arithmetic elements, gets its Itanium name and
a definition that the linker keeps one copy of. So does a thread_local object of
these types. Those in constructors and destructors stay gated.

`thread_local` implies `static` at block scope ([dcl.stc]/4). Each thread's
object starts from the constant initializer ([basic.start.static]/2), so
reaching the declaration of one of these objects does nothing.
"""
import copy

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.constants import KNOWN, NOT_CONSTANT, converted_fact
from pcc.frontends.cpp.constinit import claim
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.lowered_unit import required_fact
from pcc.frontends.cpp.objects import static_initializer, static_value, zero_initializer
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, array_type, is_enum_type, member_pointer_type, pointer_type, qualify_const,
    unqualified,
)


def storage_first(parser):
    """Read `const static T x;` as `static const T x;`: [dcl.spec] gives the order of specifiers no meaning."""
    tokens, start = parser.cursor.tokens, parser.cursor.position
    parser.cursor.tokens = [*tokens[:start], tokens[start + 1], tokens[start], *tokens[start + 2:]]
    return parser._peek()


def separate_declarators(parser, start, first=None):
    """Read `static T a = x, b = y;` as `static T a = x; static T b = y;`.

    [dcl.decl]/3: each init-declarator is analyzed as if it was in a declaration by itself. The specifiers are
    the tokens from `start` to `first`, or to the declarator ahead. One that defines a class has no such second
    reading.
    """
    tokens, index = parser.cursor.tokens, parser.cursor.position
    specifiers, depth = tokens[start:index if first is None else first], 0
    if any([token.value in ('{', 'struct', 'class', 'union', 'enum') for token in specifiers]):
        return
    while tokens[index].kind != 'EOF':
        value = tokens[index].value
        if value == '<' and depth == 0:
            return  # A template-id or a comparison: the declaration owner reads it.
        depth += (value in ('(', '[', '{')) - (value in (')', ']', '}'))
        if depth < 0 or depth == 0 and value in (';', ','):
            break
        index += 1
    if tokens[index].value != ',' or depth:
        return
    comma = tokens[index]
    parser.cursor.tokens = [*tokens[:index], type(comma)(comma.kind, ';', comma.coord), *specifiers, *tokens[index + 1:]]


def declare(parser, keyword=None, *, for_init=False, constexpr=False, constant=False, start=None):
    if keyword is None:
        keyword = parser._expect('static')
    if start is None:
        start = parser.cursor.position - 1  # Otherwise where the specifiers that the caller took begin.
    # A constructor can be bound lazily while a calling function is active.
    # Its member owner, not the caller's current_function, owns this storage.
    owner = parser.member_function or parser.current_function
    if getattr(owner, 'constexpr_function', False):
        raise CppDiagnostic('cpp.invalid-constexpr-function',
                            'a C++17 constexpr function cannot define a static variable', keyword.coord)
    if (owner is None or parser.parsing_template or parser.template_function is not None
            or parser.instantiating_template or getattr(parser, 'class_template_method', None) is not None):
        raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                            'local statics require a non-template, non-inline function definition', keyword.coord)
    thread = keyword.value == 'thread_local'
    if parser._peek().value == ('static' if thread else 'thread_local'):
        parser.cursor.take()
        thread = True
    if parser._peek().value in ('static', 'extern', 'thread_local'):
        raise CppDiagnostic('cpp.invalid-storage-specifier',
                            'multiple storage class specifiers', parser._peek().coord)
    storage = ['static', 'thread_local'] if thread else ['static']
    from pcc.frontends.cpp.placeholder_types import ahead as placeholder_ahead, deduced_type
    dtype = deduced_type(parser) if placeholder_ahead(parser) else parser._type(storage_specifiers=[keyword])
    if constant:
        dtype = qualify_const(dtype)
    if not for_init and parser.scope.kind == 'block':
        separate_declarators(parser, start)
    from pcc.frontends.cpp.list_objects import block_static
    listed = block_static(parser, owner, dtype, keyword, for_init=for_init, constexpr=constexpr, thread=thread)
    if listed is not None:
        return listed
    position, names = parser.cursor.position, dict(parser.scope.names)
    required = claim(parser) is not None
    try:
        declaration = _constant(parser, owner, dtype, storage, for_init=for_init, constexpr=constexpr, thread=thread)
        return _at_file_scope(parser, declaration) if isinstance(declaration, c_ast.Decl) else declaration
    except CppDiagnostic as error:
        # An object that a jump can pass has its constant value nevertheless ([basic.start.static]/2).
        unknown = parser.switch_contexts and not getattr(error, 'proven', False) and not is_class_type(dtype)
        if constexpr or unknown or not error.code.startswith('cpp.unsupported.'):
            raise
        parser.cursor.position = position
        parser.scope.names.clear()
        parser.scope.names.update(names)
        name, _ = parser._declarator(dtype, allow_class_element=True)
        parser.cursor.position = position
        parser.scope.names.clear()
        parser.scope.names.update(names)
        from pcc.frontends.cpp.local_static_objects import declare as declare_object
        return declare_object(parser, owner, dtype, name, for_init, required, thread)


def _at_file_scope(parser, declaration):
    """Define the object, whose name is unique, outside its function.

    A closure and a class in the function can then name it, and no C switch
    crosses its initializer. That comes after everything that it can name.
    """
    announced = copy.copy(declaration)
    announced.init = None
    parser.static_storage.append(announced)
    if declaration.init is not None:
        parser.inline_constant_objects.append(declaration)
    parser.function_projection_names.add(declaration.name)
    return c_ast.EmptyStatement(declaration.coord)


def _constant(parser, owner, dtype, storage, *, for_init, constexpr, thread):
    """The declaration of an object that needs no code."""
    name, dtype = parser._declarator(dtype, allow_class_element=True)
    shared = getattr(owner, 'definition_linkage', None) == 'external_odr'
    # A constexpr reference denotes its statically checked referent
    # directly. It has no storage for the linker to coalesce.
    if shared and not (constexpr and isinstance(dtype, ReferenceType) and not thread):
        _check_shared(parser, owner, name, dtype, constexpr)
    if constexpr and array_type(dtype):
        from pcc.frontends.cpp.block_constexpr import array_object
        declaration = array_object(parser, name, dtype, parser._fresh_projection_name('__pcc_cpp_static_'), 'static')
        parser._expect(';')
        declaration.storage = storage
        return _share(parser, owner, name, declaration) if shared else declaration
    if array_type(dtype):
        from pcc.frontends.cpp.local_static_arrays import declare
        declaration = declare(parser, name, dtype, for_init=for_init)
        declaration.storage = storage
        return _share(parser, owner, name, declaration) if shared else declaration
    if isinstance(dtype, ReferenceType) and constexpr and not thread:
        from pcc.frontends.cpp.block_constexpr import reference
        declaration = reference(parser, name, dtype)
        parser.scope.names[name.value].jump_entry = 'static'
        parser._expect(';')
        return declaration
    if isinstance(dtype, ReferenceType):
        raise CppDiagnostic('cpp.unsupported.references',
                            'static reference initialization is not implemented', name.coord)
    if constexpr and is_class_type(dtype) and not thread:
        from pcc.frontends.cpp.block_constexpr import class_object
        declaration = class_object(parser, name, dtype, parser._fresh_projection_name('__pcc_cpp_static_'), 'static')
        parser._expect(';')
        declaration.storage = storage
        return _share(parser, owner, name, declaration) if shared else declaration
    if constexpr:
        from pcc.frontends.cpp.block_constexpr import object_type
        dtype = object_type(parser, dtype, name.coord)
    string_pointer = unqualified(dtype) == PointerType(qualify_const("char"))
    if is_class_type(dtype):
        if thread:
            raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                                'a thread_local class object is not implemented', name.coord)
        return _class_object(parser, name, dtype)
    if not (parser.types.arithmetic_operand(dtype) or is_enum_type(dtype) or pointer_type(dtype)
            or member_pointer_type(dtype)):
        raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                            'local statics currently require scalar, array or trivial class objects', name.coord)
    parser._check_object_type(dtype, name.coord)
    # C's static symbol identity contains the function and projected name.
    # Sibling C++ blocks may reuse a spelling but must not share one object.
    symbol = parser.scope.declare(Symbol(
        name.value, 'value', name.coord, dtype=dtype,
        c_name=parser._fresh_projection_name('__pcc_cpp_static_'),
    ))
    symbol.thread_local, symbol.jump_entry = thread, 'static'
    proof = None
    if constexpr:
        from pcc.frontends.cpp.block_constexpr import initializer as constant_initializer
        initializer, proof = constant_initializer(parser, dtype, name.coord)
        symbol.constexpr_object = True
    elif (parser._peek().value == '=' and not string_pointer
          and not parser.types.integral(dtype) and not is_enum_type(dtype)):
        initializer, proof = static_initializer(parser, dtype, name.coord)
    elif parser._accept('='):
        if parser._peek().value == '{':
            if not string_pointer:
                raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                                    'local static list initialization is not implemented', name.coord)
            from pcc.frontends.cpp.initializers import ListInitializer, parse_initializer_list
            initializer_list = parse_initializer_list(parser)
            if len(initializer_list.clauses) != 1 or isinstance(initializer_list.clauses[0], ListInitializer):
                raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                                    'local static const-char pointer copy-list initialization requires one literal',
                                    initializer_list.coord)
            expression = initializer_list.clauses[0]
        else:
            from pcc.frontends.cpp.conversion_functions import converted
            expression = converted(parser, parser._expression(), unqualified(dtype), name.coord)
        parser._require_value(expression)
        if string_pointer:
            if not isinstance(expression.node, c_ast.Constant) or expression.node.type != "string":
                raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                                    'a local static const-char pointer requires an ordinary string literal', name.coord)
            initializer, _ = static_value(parser, expression, dtype, name.coord)
        else:
            parser._convert(expression, dtype, name.coord)
            proof = converted_fact(required_fact(parser, expression), dtype, parser.types, name.coord)
            if proof.status != KNOWN:
                from pcc.frontends.cpp.dynamic_initialization import NotStatic
                raise NotStatic('cpp.unsupported.dynamic-initialization',
                                'a local static initializer requires a modeled target constant', name.coord,
                                None, proof.status == NOT_CONSTANT)
            initializer = parser._enum_constant_expression(dtype, proof.value, name.coord).node
    elif parser._peek().value in ('{', '('):
        raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                            'local statics currently require an equals initializer', name.coord)
    else:
        if string_pointer:
            raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                                'a local static const-char pointer requires an ordinary string literal', name.coord)
        initializer = zero_initializer(parser, dtype, name.coord)
    if parser._peek().value == ',':
        code = 'cpp.unsupported.for-declaration-list' if for_init else 'cpp.unsupported.init-declarator-list'
        raise CppDiagnostic(code, 'multiple static init-declarators are not implemented', parser._peek().coord)
    parser._expect(';')
    symbol.initialization_complete = True
    if isinstance(dtype, ConstType) and proof is not None:
        symbol.constant_fact = proof
    parser.lowered.publish(symbol, initializer)
    declaration = parser._decl(symbol.c_name, dtype, name.coord, initializer)
    declaration.storage = storage
    return _share(parser, owner, name, declaration) if shared else declaration


def _check_shared(parser, owner, name, dtype, constexpr):
    from pcc.frontends.cpp.static_data_members import has_inline_definitions
    leaf = dtype
    while array_type(leaf):
        leaf = leaf.element
    if (not parser.types.arithmetic_operand(unqualified(leaf)) and not is_enum_type(leaf) and not pointer_type(leaf)
            and not (constexpr and is_class_type(leaf))
            or getattr(owner, 'constructor', False) or getattr(owner, 'destructor', False)
            or not has_inline_definitions(parser)):
        raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                            'this static object of an inline function or a template specialization is not implemented',
                            name.coord)


def _share(parser, owner, name, declaration):
    """The object that every unit defining `owner` shares; its block declares nothing."""
    symbol = parser.scope.names[name.value]
    from pcc.frontends.cpp.local_static_objects import shared_name
    private, symbol.c_name = symbol.c_name, '_Z' + shared_name(owner, name.value)
    if declaration.init is not None:
        _SelfReferences(private, symbol.c_name).visit(declaration.init)
    parser.lowered.publish(symbol, declaration.init)
    parser.function_projection_names.add(symbol.c_name)
    announced = parser._decl(symbol.c_name, symbol.dtype, name.coord)
    thread = ['thread_local'] if 'thread_local' in declaration.storage else []
    announced.storage = ['extern'] + thread
    parser.class_template_declarations.append(announced)
    # A public definition without an initializer would be a tentative one in C.
    initializer = c_ast.InitList([], name.coord) if declaration.init is None else declaration.init
    definition = parser._decl(symbol.c_name, symbol.dtype, name.coord, initializer)
    definition.definition_linkage = 'external_odr_data'
    if thread:
        definition.storage = thread
    parser.inline_constant_objects.append(definition)
    return c_ast.EmptyStatement(name.coord)


class _SelfReferences(c_ast.NodeVisitor):
    """Give the object its shared name where its own initializer names it."""

    def __init__(self, private, shared):
        self.private, self.shared = private, shared

    def visit_ID(self, node):
        if node.name == self.private:
            node.name = self.shared


def _class_object(parser, name, dtype):
    """`static C object;`: zero-initialized storage that needs no code, now or at exit."""
    from pcc.frontends.cpp.classes import require_complete, trivial_special_members
    from pcc.frontends.cpp.default_constructors import require_usable
    coord = name.coord
    require_complete(dtype, coord)
    owner = unqualified(dtype)
    definition = owner.definition
    selected = next((symbol for symbol in definition.constructors.overloads if not symbol.parameters), None)
    trivial = (trivial_special_members(dtype) if not definition.constructors.overloads
               else getattr(selected, 'constructor_trivial', False) and not definition.calls_destructor())
    if not trivial or isinstance(dtype, ConstType) or parser._peek().value != ';':
        raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                            'a local static class object requires a trivial default constructor and destructor, '
                            'and no initializer', coord)
    if selected is not None:
        parser.scope.check_member_access(selected, coord)
        require_usable(selected, coord, object_type=dtype)
    parser._check_object_type(dtype, coord)
    symbol = parser.scope.declare(Symbol(name.value, 'value', coord, dtype=dtype,
                                         c_name=parser._fresh_projection_name('__pcc_cpp_static_')))
    parser._expect(';')
    symbol.initialization_complete, symbol.jump_entry = True, 'static'
    declaration = parser._decl(symbol.c_name, dtype, coord, c_ast.InitList([], coord))
    declaration.storage = ['static']
    return declaration
