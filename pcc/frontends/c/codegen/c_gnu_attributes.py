"""GNU __attribute__ semantics for the C frontend: honored, inert or an explicit gap.

The parser keeps every attribute (GnuAttribute) on its declaration, typedef or
record. This owner decides, before code generation, what each one means:

* inert: attributes that only steer diagnostics, optimization or symbol
  visibility in a way this compiler does not depend on (noinline, unused,
  format, noreturn, visibility, ...). Ignoring them preserves C semantics.
  ``dllimport`` and ``dllexport`` are among them: the owned linker resolves an
  imported name like any other, and it writes executables, not libraries.
* honored: ``aligned`` on objects, members, records and typedefs, ``packed``
  on records, members and bit-fields, integer ``mode`` and ``vector_size``
  (rewritten by the parser), ``transparent_union`` on a union or its typedef when every member
  is an 8-byte pointer or integer, ``weak``, ``constructor`` and ``destructor`` on file-scope
  function definitions, ``weak`` on file-scope object definitions, ``section`` on object
  definitions, and an asm label
  (``__asm("sym")``) on a file-scope extern object or external function declaration.
  ``aligned`` on a function is honored only up to its natural alignment.
  ``#pragma pack`` arrives as an attribute of the record too (pragma_pack.py).
* every other attribute, or an honored one in a position this owner does not
  model, is a CodegenError gap, never a silently erased semantic.
"""
import weakref

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.parse.pragma_pack import ATTRIBUTE as PACK_ATTRIBUTE

INERT = frozenset({
    "noinline", "noipa", "noclone", "always_inline", "flatten", "hot", "cold", "optimize", "target",
    "unused", "used", "maybe_unused", "deprecated", "unavailable", "warn_unused_result", "nodiscard",
    "noreturn", "const", "pure", "malloc", "alloc_size", "alloc_align", "assume_aligned",
    "nonnull", "returns_nonnull", "format", "format_arg", "sentinel", "nothrow", "leaf", "artificial",
    "access", "no_instrument_function", "no_sanitize", "no_sanitize_address", "no_sanitize_thread",
    "no_sanitize_undefined", "no_stack_protector", "stack_protect", "nonstring", "may_alias",
    "designated_init", "fallthrough", "externally_visible", "no_icf", "no_reorder", "retain",
    "visibility", "tls_model", "error", "warning", "warn_if_not_aligned", "no_split_stack", "noplt",
    "regparm", "cdecl", "stdcall", "fastcall", "no_profile_instrument_function", "patchable_function_entry",
    "nocommon", "common", "uninitialized", "strict_flex_array", "counted_by", "copy",
    "dllimport", "dllexport",
})
HONORED = frozenset({"aligned", "packed", PACK_ATTRIBUTE})


def gnu_name(attribute):
    return attribute.base_name


def attributes_named(attributes, name):
    return [attribute for attribute in attributes or () if gnu_name(attribute) == name]


def gnu_alignment(attributes, evaluate):
    """The strictest ``aligned`` of a list; bare ``aligned`` is the target maximum (16)."""
    values = []
    for attribute in attributes_named(attributes, "aligned"):
        if not attribute.args:
            values.append(16)
            continue
        if len(attribute.args) != 1:
            raise CodegenError("GNU aligned takes at most one argument")
        value = evaluate(attribute.args[0])
        if value <= 0 or value & (value - 1):
            raise CodegenError(f"GNU aligned({value}) is not a positive power of two")
        values.append(value)
    return max(values) if values else None


def _gap(attribute, where):
    location = f"{attribute.coord}: " if attribute.coord else ""
    raise CodegenError(f"{location}GNU attribute '{attribute.name}' on {where} is not implemented")


def _string_argument(attribute, what):
    """The text of an attribute's single narrow string literal, without escapes."""
    location = f"{attribute.coord}: " if attribute.coord else ""
    args = attribute.args or ()
    literal = args[0] if len(args) == 1 else None
    if not (isinstance(literal, c_ast.Constant) and literal.type == "string"
            and literal.value.startswith('"') and literal.value.endswith('"')):
        raise CodegenError(f"{location}{what} takes one string literal")
    text = literal.value[1:-1]
    if not text or "\\" in text or '"' in text:
        raise CodegenError(f"{location}{what} {literal.value} must be a non-empty string without escapes")
    return text


def gnu_section(attributes):
    """The section an object's ``section`` attributes name, or None.

    GCC "Common Variable Attributes": the object is placed in that section.
    Several attributes on one declaration must agree.
    """
    names = {_string_argument(attribute, "GNU section") for attribute in attributes_named(attributes, "section")}
    if len(names) > 1:
        raise CodegenError(f"conflicting GNU sections {sorted(names)!r}")
    return names.pop() if names else None


def asm_label(attributes):
    """The symbol an asm label (``__asm("sym")``) gives a declaration, or None.

    GCC "Controlling Names Used in Assembler Code": the label is the
    assembler symbol itself, without the target's C prefix (Mach-O's '_').
    """
    labels = {_string_argument(attribute, "an asm label")
              for attribute in attributes or () if attribute.name == "__asm_label__"}
    if len(labels) > 1:
        raise CodegenError(f"conflicting asm labels {sorted(labels)!r}")
    return labels.pop() if labels else None


def _check(attributes, where, honored, asm_label_allowed=False):
    for attribute in attributes or ():
        if attribute.name == "__asm_label__":
            if asm_label_allowed:
                continue
            location = f"{attribute.coord}: " if attribute.coord else ""
            raise CodegenError(f"{location}asm labels that rename a declaration's symbol are implemented "
                               "only on file-scope extern object or external function declarations")
        name = gnu_name(attribute)
        if name in INERT or name in honored:
            continue
        _gap(attribute, where)


class TypedefAlignment(c_ast.GnuAttribute):
    """An ``aligned`` attribute a declaration inherits from its typedef name."""
    __slots__ = ('typedef',)

    def __init__(self, attribute, typedef):
        super().__init__(attribute.name, attribute.args, attribute.coord)
        self.typedef = typedef


def _typedef_name(type_node):
    """The single typedef name a TypeDecl spells, or None."""
    if isinstance(type_node, c_ast.TypeDecl) and isinstance(type_node.type, c_ast.IdentifierType):
        names = type_node.type.names
        if len(names) == 1:
            return names[0]
    return None


def propagate_typedef_alignment(ast):
    """Give each object or member declared with an aligned typedef name that alignment.

    GCC "Common Type Attributes": ``aligned`` on a typedef applies to every
    object of that typedef. Objects and members spelled with the name inherit
    it (codegen honors it and rejects a lowering); every other use of the
    name (casts, sizeof/_Alignof, pointers, arrays, parameters) is a gap.
    """
    aligned = {}
    contexts = {c_ast.Typename: "type name", c_ast.PtrDecl: "pointer declarator",
                c_ast.ArrayDecl: "array declarator", c_ast.FuncDecl: "function declarator"}
    pending = [(ast, "declaration")]
    while pending:
        node, context = pending.pop()
        if node is None:
            continue
        if isinstance(node, c_ast.Typedef):
            name = _typedef_name(node.type)
            inherited = list(aligned.get(name, ())) if name else []
            own = list(attributes_named(node.attributes, "aligned"))
            if own or inherited:
                aligned[node.name] = inherited + own
            if not inherited:
                pending.append((node.type, "typedef"))
            continue
        if isinstance(node, c_ast.Decl) and context != "parameter":
            name = _typedef_name(node.type)
            if name in aligned and node.bitsize is None:
                if not any(isinstance(attribute, TypedefAlignment) for attribute in node.attributes or ()):
                    node.attributes = tuple(node.attributes or ()) + tuple(
                        TypedefAlignment(attribute, name) for attribute in aligned[name])
                pending.append((node.init, "expression"))
                continue
        if isinstance(node, c_ast.IdentifierType):
            for name in node.names:
                if name in aligned:
                    _gap(aligned[name][0], f"a typedef ('{name}') used in a {context}")
            continue
        if isinstance(node, c_ast.ParamList):
            pending.extend((param, "parameter") for param in reversed(node.params or ()))
            continue
        child_context = contexts.get(type(node), context)
        pending.extend((child, child_context) for _name, child in reversed(node.children()))
    return ast


DEFINITION_ATTRIBUTES = ("weak", "constructor", "destructor")


def function_definition_attributes(ast):
    """Attach a file-scope function's weak/constructor/destructor to its definition.

    GCC "Common Function Attributes": a weak definition is emitted as a weak
    symbol that a strong definition elsewhere overrides; a constructor runs
    before main and a destructor after it. Each must name a function this
    unit defines (an undefined weak reference and a constructor defined
    elsewhere are gaps); a weak static function is an error. Returns the ids
    of the declarations allowed these attributes.
    """
    found, definitions, declarations = {}, {}, {}
    for ext in getattr(ast, "ext", None) or ():
        decl = ext.decl if isinstance(ext, c_ast.FuncDef) else ext if isinstance(ext, c_ast.Decl) else None
        if decl is None or not isinstance(decl.type, c_ast.FuncDecl):
            continue
        declarations.setdefault(decl.name, []).append(decl)
        for name in DEFINITION_ATTRIBUTES:
            for attribute in attributes_named(decl.attributes, name):
                found.setdefault(decl.name, {}).setdefault(name, attribute)
        if isinstance(ext, c_ast.FuncDef):
            definitions[decl.name] = ext
    allowed = set()
    for function, attributes in found.items():
        definition = definitions.get(function)
        for name, attribute in attributes.items():
            if definition is None:
                where = (f"the undefined function '{function}' (a weak reference)" if name == "weak"
                         else f"'{function}', which this translation unit does not define")
                _gap(attribute, where)
            if name == "weak" and any("static" in decl.storage for decl in declarations[function]):
                raise CodegenError(f"weak declaration of '{function}' must be public")
            if not attributes_named(definition.decl.attributes, name):
                definition.decl.attributes = tuple(definition.decl.attributes or ()) + (attribute,)
        allowed.update(id(decl) for decl in declarations[function])
    return allowed


def weak_object_declarations(ast):
    """Attach a file-scope object's ``weak`` to its definitions; returns the ids of the declarations that have it.

    GCC "Common Variable Attributes": the object is a weak symbol that a strong
    definition elsewhere overrides. A declaration without a definition in this
    unit is a weak reference, which is a gap; a weak static object is an error.
    """
    found, declarations = {}, {}
    for ext in getattr(ast, "ext", None) or ():
        if not isinstance(ext, c_ast.Decl) or ext.name is None or isinstance(ext.type, c_ast.FuncDecl):
            continue
        declarations.setdefault(ext.name, []).append(ext)
        for attribute in attributes_named(ext.attributes, "weak"):
            found.setdefault(ext.name, attribute)
    allowed = set()
    for name, attribute in found.items():
        if any("static" in (decl.storage or ()) for decl in declarations[name]):
            raise CodegenError(f"weak declaration of '{name}' must be public")
        definitions = [decl for decl in declarations[name]
                       if decl.init is not None or "extern" not in (decl.storage or ())]
        if not definitions:
            _gap(attribute, f"the undefined object '{name}' (a weak reference)")
        for decl in definitions:
            if not attributes_named(decl.attributes, "weak"):
                decl.attributes = tuple(decl.attributes or ()) + (attribute,)
        allowed.update(id(decl) for decl in declarations[name])
    return allowed


def _check_function_asm_declarations(ast):
    """Check original declarations before an AST pass can remove a prototype."""
    seen = {}
    for ext in getattr(ast, "ext", None) or ():
        definition = isinstance(ext, c_ast.FuncDef)
        decl = ext.decl if definition else ext
        if not isinstance(decl, c_ast.Decl) or not isinstance(decl.type, c_ast.FuncDecl):
            continue
        name = decl.name
        label = asm_label(decl.attributes)
        if name in seen:
            prior = seen[name]
            if prior is None and label is not None:
                raise CodegenError(f"asm label on '{name}' after a declaration without it is not implemented")
            if prior is not None and label is not None and prior != label:
                raise CodegenError(f"conflicting asm labels for '{name}'")
            if prior is not None and definition:
                raise CodegenError(f"'{name}' has an asm label; defining it in this translation unit is not implemented")
        else:
            seen[name] = label


_CHECKED_UNITS = weakref.WeakSet()


def check_translation_unit(ast, target_triple=""):
    """Reject unmodeled attributes and unsupported complex types before IR.

    The evaluator checks right after parsing and codegen checks again for
    direct callers; an AST already checked is not walked twice. Complex syntax remains in the parser AST and may not be dropped by
    optimization or projected as a real scalar. Returns None for a unit
    without complex values, else the names of its complex-signature functions.
    """
    try:
        if ast in _CHECKED_UNITS:
            return None
    except TypeError:
        pass
    _check_function_asm_declarations(ast)
    propagate_typedef_alignment(ast)
    definition_declarations = function_definition_attributes(ast)
    weak_objects = weak_object_declarations(ast)
    # An asm label names the external assembler symbol, not a C definition.
    # Only direct file-scope object and function declarations are admitted.
    extern_object_declarations = {
        id(ext) for ext in getattr(ast, "ext", None) or ()
        if isinstance(ext, c_ast.Decl) and not isinstance(ext.type, c_ast.FuncDecl)
        and "extern" in (ext.storage or ()) and ext.init is None
    }
    external_function_declarations = {
        id(ext) for ext in getattr(ast, "ext", None) or ()
        if isinstance(ext, c_ast.Decl) and isinstance(ext.type, c_ast.FuncDecl)
        and "static" not in (ext.storage or ()) and not ext.funcspec
    }
    from pcc.frontends.c.codegen.c_types import direct_complex_query_names

    complex_types = []
    complex_constructor = None
    # Members and parameters are Decl nodes that codegen lays out without
    # storage of their own, and AST passes may fold an automatic object away,
    # so a section on any of them would be silently dropped (GCC rejects one
    # on a local variable).
    unplaced_declarations = set()
    pending = [(ast, False)]
    while pending:
        node, in_function = pending.pop()
        if node is None:
            continue
        if (isinstance(node, c_ast.UnaryOp)
                and node.op in ("sizeof", "_Alignof", "__alignof", "__alignof__")
                and direct_complex_query_names(node.expr) is not None):
            # The validated subtree is just Typename -> TypeDecl ->
            # IdentifierType. Its enclosing unary query owns layout only.
            continue
        if isinstance(node, (c_ast.Struct, c_ast.Union)):
            _check(node.attributes, "a struct or union",
                   HONORED | {"transparent_union"} if isinstance(node, c_ast.Union) else HONORED)
            unplaced_declarations.update(id(decl) for decl in node.decls or ())
        elif isinstance(node, c_ast.ParamList):
            unplaced_declarations.update(id(param) for param in node.params or ())
        elif isinstance(node, c_ast.FuncDef):
            unplaced_declarations.update(id(param) for param in node.param_decls or ())
        elif isinstance(node, c_ast.Enum):
            _check(node.attributes, "an enum", frozenset())
        elif isinstance(node, c_ast.Typedef):
            _check(node.attributes, "a typedef", frozenset({"aligned", "transparent_union"}))
        elif isinstance(node, c_ast.Decl):
            honored = HONORED | set(DEFINITION_ATTRIBUTES) if id(node) in definition_declarations else HONORED
            automatic = in_function and not any(word in (node.storage or ()) for word in ("static", "extern"))
            if (not isinstance(node.type, c_ast.FuncDecl) and id(node) not in unplaced_declarations
                    and not automatic):
                # Codegen places only an object with static storage duration.
                honored = honored | {"section"}
            if id(node) in weak_objects:
                honored = honored | {"weak"}
            _check(node.attributes, "a declaration", honored,
                   asm_label_allowed=id(node) in extern_object_declarations or id(node) in external_function_declarations)
        elif isinstance(node, c_ast.PtrDecl):
            _check(getattr(node, "attributes", ()), "a pointer declarator", frozenset())
        elif isinstance(node, c_ast.IdentifierType) and "_Complex" in node.names:
            complex_types.append(node)
        elif isinstance(node, c_ast.FuncCall) and isinstance(node.name, c_ast.ID) and node.name.name == "__builtin_complex":
            complex_constructor = node
        in_function = in_function or isinstance(node, c_ast.FuncDef)
        pending.extend((child, in_function) for _name, child in node.children())
    if complex_types or complex_constructor is not None:
        from pcc.frontends.c.codegen.c_complex_admission import admit_complex_unit
        # Recheck these units for each target/actual AST, never cache an
        # admission across target changes or transformations.
        return admit_complex_unit(ast, complex_types, target_triple, complex_constructor)
    try:
        _CHECKED_UNITS.add(ast)
    except TypeError:
        pass
    return None
