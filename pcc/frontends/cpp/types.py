"""C++ arithmetic, pointer and reference identity over PCC's target-owned C ABI.

Equal storage widths do not make distinct C++ types equal (long and long long
are a common example). Keep language identity/rank until Sema inserts explicit
conversions, then project the selected type to the ordinary C AST.
"""

from pcc.frontends.c.c_abi_layout import (
    builtin_integer_is_unsigned, builtin_scalar_layout, c_target_triple,
    integer_literal_type_name, integer_literal_value, long_double_width, vector_alignment,
)


TYPE_WORDS = frozenset("void bool char wchar_t char16_t char32_t short int long signed unsigned float double __fp16 __int128".split())
_CODES = {
    "void": "v",
    "bool": "b", "char": "c", "wchar_t": "w", "char16_t": "Ds", "char32_t": "Di", "signed char": "a", "unsigned char": "h",
    "short": "s", "unsigned short": "t", "int": "i", "unsigned int": "j",
    "long": "l", "unsigned long": "m", "long long": "x",
    "unsigned long long": "y", "float": "f", "double": "d", "long double": "e",
    "__fp16": "Dh", "__int128": "n", "unsigned __int128": "o",
}
_RANKS = {"bool": 0, "char": 1, "signed char": 1, "unsigned char": 1,
          "short": 2, "unsigned short": 2, "char16_t": 2, "int": 3, "unsigned int": 3, "wchar_t": 3, "char32_t": 3,
          "long": 4, "unsigned long": 4, "long long": 5, "unsigned long long": 5,
          "__int128": 6, "unsigned __int128": 6}  # An extended integer type of GCC and Clang.
# [basic.fundamental]/5: distinct types with the representation of these. The
# Arm C Language Extensions make `__fp16` a storage format, promoted to float.
_STORAGE = {"char16_t": "unsigned short", "char32_t": "unsigned int", "__fp16": "_Float16"}
FLOAT_RANKS = {"__fp16": 0, "float": 1, "double": 2, "long double": 3}


def _builtin_type_spellings():
    spellings = {}
    for name in _CODES:
        variants = [name.split()]
        if name in ("short", "long", "long long"):
            variants += [(name + " int").split(), ("signed " + name).split(),
                         ("signed " + name + " int").split()]
        elif name in ("unsigned short", "unsigned long", "unsigned long long"):
            variants.append((name + " int").split())
        elif name == "__int128":
            variants.append(["signed", name])
        elif name == "int":
            variants += [["signed"], ["signed", "int"]]
        elif name == "unsigned int":
            variants.append(["unsigned"])
        for variant in variants:
            spellings[tuple(sorted(variant))] = name
    return spellings


_BUILTIN_TYPE_SPELLINGS = _builtin_type_spellings()


def canonical_type(words):
    """Keep duplicate specifiers significant while allowing any word order."""
    name = _BUILTIN_TYPE_SPELLINGS.get(tuple(sorted(words)))
    if name is not None:
        return name
    raise ValueError("invalid or unsupported arithmetic type: " + " ".join(words))


def c_type_names(name):
    if is_enum_type(name):
        name = unqualified(name).underlying
    return ["_Bool"] if name == "bool" else _STORAGE.get(name, name).split()


class ConstType:
    """Top-level const is distinct from const on a pointer's pointee."""

    def __init__(self, base):
        self.base = base

    def __eq__(self, other):
        return isinstance(other, ConstType) and self.base == other.base

    def __hash__(self):
        return hash(("const", self.base))


class VolatileType:
    """Top-level volatile. `const volatile T` is ConstType(VolatileType(T))."""

    def __init__(self, base):
        self.base = base

    def __eq__(self, other):
        return isinstance(other, VolatileType) and self.base == other.base

    def __hash__(self):
        return hash(("volatile", self.base))


class ArrayType:
    """An array is not a pointer alias: retain element type and bound."""

    def __init__(self, element, bound):
        self.element = element
        self.bound = bound

    def __eq__(self, other):
        return isinstance(other, ArrayType) and self.element == other.element and self.bound == other.bound

    def __hash__(self):
        return hash(("array", self.element, self.bound))


class FlexibleBound(int):
    """The bound of `T last[];` in a class, a GNU extension: the member adds no size and holds no element of the object."""

    def __str__(self):
        return ""


def array_type(dtype):
    return isinstance(dtype, ArrayType)


class VectorType:
    """A GNU vector (vector_types.py). The alignment that a typedef lowers is no part of the identity, as in GCC."""

    def __init__(self, element, count, alignment=None):
        self.element = element
        self.count = count
        self.alignment = alignment

    def __eq__(self, other):
        return isinstance(other, VectorType) and self.element == other.element and self.count == other.count

    def __hash__(self):
        return hash(("vector", self.element, self.count))


def vector_type(dtype):
    return isinstance(unqualified(dtype), VectorType)


def contains_array(dtype):
    dtype = unqualified(dtype)
    return (array_type(dtype) or isinstance(dtype, PointerType) and contains_array(dtype.pointee)
            or isinstance(dtype, ReferenceType) and contains_array(dtype.referent))


class PlaceholderType:
    """`auto` or `decltype(auto)` as the result type of a function (deduced_results.py)."""

    def __init__(self, exact):
        self.exact = exact  # `decltype(auto)`


class FunctionType:
    """Function type identity, independent of an entity's name linkage.

    N4659 [dcl.fct]. Callback declarations retain this structure
    through the C AST projection; it is never replaced by an object pointer.

    [dcl.link]/1 makes the language linkage a part of the type. GCC and Clang
    do not, and C libraries define functions that their headers declare in
    `extern "C"`, so the linkage takes no part in the identity or the mangling.

    `form` has what else the type says ([dcl.fct]/1,6): whether it is
    `noexcept`, its cv-qualifiers in order, and "&", "&&" or "".
    """
    def __init__(self, result, parameters, language_linkage="C++", form=(False, (), "")):
        self.result = result
        self.parameters = tuple(unqualified(p) for p in parameters)
        self.language_linkage = language_linkage
        self.form = form

    @property
    def nothrow(self):
        return self.form[0]

    @property
    def member_only(self):
        """[dcl.fct]/6: only a non-static member function can have this type."""
        return bool(self.form[1] or self.form[2])

    def rebuilt(self, result, parameters):
        return FunctionType(result, parameters, self.language_linkage, self.form)

    def formed(self, **changes):
        """The same function type with another part of its form."""
        nothrow, qualifiers, reference = self.form
        return FunctionType(self.result, self.parameters, self.language_linkage, (
            changes.get("nothrow", nothrow), changes.get("qualifiers", qualifiers), changes.get("reference", reference)))

    def __eq__(self, other):
        return (isinstance(other, FunctionType) and self.result == other.result
                and self.parameters == other.parameters and self.form == other.form)

    def __hash__(self):
        return hash((FunctionType, self.result, self.parameters, self.form))


class MemberPointerType:
    """A pointer to a non-static member function of `owner` ([dcl.mptr])."""

    def __init__(self, owner, function, const=False):
        if isinstance(function, FunctionType) and "const" in function.form[1]:
            const, function = True, function.formed(qualifiers=tuple(
                [qualifier for qualifier in function.form[1] if qualifier != "const"]))
        self.owner, self.function, self.const = owner, function, const

    @property
    def member(self):
        """The type of the member, which a const member function qualifies itself (Itanium 5.1.5.3)."""
        return self.function if not self.const else self.function.formed(
            qualifiers=("const", *self.function.form[1]))

    def __eq__(self, other):
        return (isinstance(other, MemberPointerType) and self.owner == other.owner
                and self.function == other.function and self.const == other.const)

    def __hash__(self):
        return hash((MemberPointerType, self.owner, self.function, self.const))


def member_pointer_type(dtype):
    return isinstance(unqualified(dtype), MemberPointerType)


def function_type(dtype):
    return isinstance(unqualified(dtype), FunctionType)


def contains_function(dtype):
    dtype = unqualified(dtype)
    if isinstance(dtype, ReferenceType):
        return contains_function(dtype.referent)
    if isinstance(dtype, (PointerType, ArrayType)):
        return contains_function(dtype.pointee if isinstance(dtype, PointerType) else dtype.element)
    return isinstance(dtype, FunctionType)


class ReferenceType:
    """An lvalue reference has identity, not nullable/rebindable pointer semantics."""

    rvalue = False

    def __init__(self, referent):
        self.referent = referent

    def __eq__(self, other):
        return (isinstance(other, ReferenceType) and self.rvalue == other.rvalue
                and self.referent == other.referent)

    def __hash__(self):
        return hash(("rvalue-reference" if self.rvalue else "lvalue-reference", self.referent))


class RvalueReferenceType(ReferenceType):
    """`T &&` in a type argument or the signature of a deleted function."""

    rvalue = True


def reference_type(dtype):
    return isinstance(dtype, ReferenceType)


class PointerType:
    def __init__(self, pointee, restricted=False, coord=None):
        if restricted and function_type(pointee):
            from pcc.frontends.cpp.diagnostics import CppDiagnostic
            raise CppDiagnostic("cpp.invalid-declarator",
                                "a function pointer cannot be restrict qualified", coord)
        self.pointee = pointee
        self.restricted = restricted

    def __eq__(self, other):
        return (isinstance(other, PointerType) and self.restricted == other.restricted
                and self.pointee == other.pointee)

    def __hash__(self):
        return hash(("restrict-pointer" if self.restricted else "pointer", self.pointee))


def restrict_qualified(dtype):
    while isinstance(dtype, (ConstType, VolatileType)):
        dtype = dtype.base
    return isinstance(dtype, PointerType) and dtype.restricted


def const_qualified(dtype):
    return isinstance(dtype, ConstType) or array_type(dtype) and const_qualified(dtype.element)


def volatile_qualified(dtype):
    if array_type(dtype):
        return volatile_qualified(dtype.element)
    return isinstance(dtype.base if isinstance(dtype, ConstType) else dtype, VolatileType)


def unqualified(dtype):
    if isinstance(dtype, str):
        return dtype
    if array_type(dtype):
        return ArrayType(unqualified(dtype.element), dtype.bound)
    while isinstance(dtype, (ConstType, VolatileType)):
        dtype = dtype.base
    if isinstance(dtype, PointerType) and dtype.restricted:
        return PointerType(dtype.pointee)
    return dtype


def qualify_const(dtype):
    if reference_type(dtype):
        return dtype  # [dcl.ref]: cv introduced through a typedef is ignored.
    if function_type(dtype):
        return dtype  # [dcl.fct]: cv added through a typedef-name is ignored.
    if array_type(dtype):
        return ArrayType(qualify_const(dtype.element), dtype.bound)
    return dtype if isinstance(dtype, ConstType) else ConstType(dtype)


def qualify_volatile(dtype):
    """The volatile counterpart of qualify_const, which keeps const outermost."""
    if reference_type(dtype) or function_type(dtype) or volatile_qualified(dtype):
        return dtype
    if array_type(dtype):
        return ArrayType(qualify_volatile(dtype.element), dtype.bound)
    return ConstType(VolatileType(dtype.base)) if isinstance(dtype, ConstType) else VolatileType(dtype)


def without_qualifier(dtype, qualifier):
    """The T for which `cv T` is this type, or None. `qualifier` is ConstType or VolatileType.

    [basic.type.qualifier]/5: an array has the qualification of its elements.
    """
    if array_type(dtype):
        element = without_qualifier(dtype.element, qualifier)
        return None if element is None else ArrayType(element, dtype.bound)
    if isinstance(dtype, qualifier):
        return dtype.base
    if isinstance(dtype, ConstType):
        base = without_qualifier(dtype.base, qualifier)
        return None if base is None else ConstType(base)
    return None


def with_qualifiers(dtype, other):
    """The unqualified `dtype` with the const and volatile of `other`."""
    dtype = qualify_volatile(dtype) if volatile_qualified(other) else dtype
    return qualify_const(dtype) if const_qualified(other) else dtype


def retains_qualifiers(source, destination):
    """Whether binding a `destination` glvalue to a `source` one discards no const or volatile."""
    return ((not const_qualified(source) or const_qualified(destination))
            and (not volatile_qualified(source) or volatile_qualified(destination)))


def qualifier_code(dtype):
    """The Itanium <CV-qualifiers> of a type that is not an array."""
    return (("r" if restrict_qualified(dtype) else "") + ("V" if volatile_qualified(dtype) else "")
            + ("K" if isinstance(dtype, ConstType) else ""))


def pointer_type(dtype):
    return isinstance(unqualified(dtype), PointerType)


_CONST = 1
_RESTRICT = 2
_VOLATILE = 4


def _qualifier_flags(dtype):
    return (_CONST if const_qualified(dtype) else 0) | (_VOLATILE if volatile_qualified(dtype) else 0)


def pointer_qualification_signature(dtype):
    """[conv.qual] decomposition for ordinary pointers and GNU restrict.

    Arrays remain a leaf here; existing array-of-pointer capability gates stay
    separate. The outermost pointer cv is not part of a value conversion.
    """
    qualifiers = []
    while pointer_type(dtype):
        flags = _qualifier_flags(dtype)
        qualifiers.append(flags | _RESTRICT if restrict_qualified(dtype) else flags)
        dtype = unqualified(dtype).pointee
    qualifiers.append(_qualifier_flags(dtype))
    return unqualified(dtype), tuple(qualifiers)


def preserves_qualifiers(before, after):
    """Only const on an intermediate pointer prevents a write through it."""
    intermediates_const = True
    for i in range(1, min(len(before), len(after))):
        if before[i] & ~after[i]:
            return False
        if before[i] != after[i] and not intermediates_const:
            return False
        if not after[i] & _CONST:
            intermediates_const = False
    return True


def pointer_qualification_conversion(source, destination):
    if not pointer_type(source) or not pointer_type(destination):
        return False
    a, src = pointer_qualification_signature(source)
    b, dst = pointer_qualification_signature(destination)
    if a != b or len(src) != len(dst):
        return False
    return preserves_qualifiers(src, dst)


def composite_qualified_pointer(first, second):
    """[expr.type] qualification-combined type of two similar pointers."""
    a, left = pointer_qualification_signature(first)
    b, right = pointer_qualification_signature(second)
    if (isinstance(a, FunctionType) and isinstance(b, FunctionType) and a.nothrow != b.nothrow
            and len(left) == len(right) == 2):
        a, b = a.formed(nothrow=False), b.formed(nothrow=False)
    if a != b or len(left) != len(right):
        return None
    qualifiers = [x | y for x, y in zip(left, right)]
    for i in range(1, len(left)):
        if left[i] != right[i]:
            for j in range(1, i):
                qualifiers[j] |= _CONST
    result = _with_flags(a, qualifiers[-1])
    for i in range(len(qualifiers) - 2, -1, -1):
        result = PointerType(result, restricted=bool(i and qualifiers[i] & _RESTRICT))
        if i:
            result = _with_flags(result, qualifiers[i])
    return result


def _with_flags(dtype, flags):
    if flags & _VOLATILE:
        dtype = qualify_volatile(dtype)
    return qualify_const(dtype) if flags & _CONST else dtype


def is_enum_type(dtype):
    return bool(getattr(unqualified(dtype), "cpp_enum_type", False))


def _substitution(index):
    if index == 0:
        return "S_"
    digits, number = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ", ""
    index -= 1
    while True:
        number = digits[index % 36] + number
        index //= 36
        if index == 0:
            return "S" + number + "_"


def local_entity(dtype):
    """How a class in a function, or a member class of one, is encoded (Itanium C++ ABI 5.1.6), or None.

    Returns the function, the names from the class in the function to this one, and the discriminator.
    """
    names = []
    while dtype is not None:
        ordinal, local = getattr(dtype, "unnamed_ordinal", None), getattr(dtype, "local_name", None)
        if local is not None:
            return local[0], [local[1], *reversed(names)], local[2]
        names.append("Ut" + (str(ordinal - 1) if ordinal else "") + "_" if ordinal is not None
                     else str(len(dtype.name)) + dtype.name)
        dtype = getattr(dtype, "enclosing_class", None)
    return None


def _named_by_its_class(enclosing_class):
    """Whether a member's path of names does not say which class this enclosing one is."""
    while enclosing_class is not None:
        if (getattr(enclosing_class, "template_origin", None) is not None
                or getattr(enclosing_class, "unnamed_ordinal", None) is not None):
            return True
        enclosing_class = getattr(enclosing_class, "enclosing_class", None)
    return False


def _mangle_class(dtype, substitutions):
    local = local_entity(dtype)
    if local is not None:
        function, names, discriminator = local
        return "Z" + function + "E" + (names[0] if len(names) == 1 else "N" + "".join(names) + "E") + discriminator
    parts = dtype.qualified_name
    ordinal = getattr(dtype, "unnamed_ordinal", None)
    # Itanium 5.1.5.5: this is an unnamed-type-name, not a source-name.
    name = ("Ut" + (str(ordinal - 1) if ordinal else "") + "_"
            if ordinal is not None else str(len(parts[-1])) + parts[-1])
    namespaces = parts[:-1]
    enclosing_class = getattr(dtype, "enclosing_class", None)
    # For a member enum the last prefix is a nominal class type, not a
    # namespace with the same spelling. It shares the substitution entry
    # subsequently used by that enclosing class as a parameter/pointee type.
    def prefix_key(count):
        if enclosing_class is not None and count == len(namespaces):
            return enclosing_class
        return ("namespace-prefix", namespaces[:count])
    template_origin = getattr(dtype, "template_origin", None)
    template_prefix = ("class-template-prefix", template_origin)
    def encode_arguments():
        from pcc.frontends.cpp.template_abi import mangle_class_arguments
        return mangle_class_arguments(template_origin.dtype, dtype.template_arguments, substitutions)
    if template_origin is not None and template_prefix in substitutions:
        encoded = _substitution(substitutions.index(template_prefix)) + "I" + encode_arguments() + "E"
        # Namespace template members keep nested-name framing even when the
        # entire template prefix is substituted (Itanium ABI 5.1.2). std is
        # the ABI's explicit unscoped-name exception, just like global scope.
        return "N" + encoded + "E" if namespaces and namespaces != ("std",) else encoded
    def template_name():
        if template_origin is None:
            return name
        key = ("class-template-prefix", template_origin)
        if key not in substitutions:
            substitutions.append(key)
        return name + "I" + encode_arguments() + "E"
    if _named_by_its_class(enclosing_class):
        # Itanium 5.1.2: a member of a class template specialization is a
        # nested-name whose prefix is that specialization (itself a
        # substitution candidate), not the template's source name.
        outer = _mangle_type(enclosing_class, substitutions)
        prefix = outer[1:-1] if outer.startswith("N") else outer
        return "N" + prefix + template_name() + "E"
    if not namespaces:
        return template_name()
    if namespaces == ("std",) and enclosing_class is None:
        return "St" + template_name()
    prefix, start = "", 0
    for count in range(len(namespaces), 0, -1):
        key = prefix_key(count)
        if key in substitutions:
            prefix, start = _substitution(substitutions.index(key)), count
            break
    if not prefix and namespaces[0] == "std" and (len(namespaces) > 1 or enclosing_class is None):
        prefix, start = "St", 1
    for index in range(start, len(namespaces)):
        part = namespaces[index]
        prefix += str(len(part)) + part
        key = prefix_key(index + 1)
        if key not in substitutions:
            substitutions.append(key)
    return "N" + prefix + template_name() + "E"


def _mangle_template_name(symbol, substitutions):
    """The name of a template that is a template argument. It shares the substitution of a specialization's name."""
    key = ("class-template-prefix", symbol)
    if key in substitutions:
        return _substitution(substitutions.index(key))
    owner, name = getattr(symbol, "class_owner", None), str(len(symbol.name)) + symbol.name
    if owner is not None:
        prefix = _mangle_type(owner, substitutions)
        encoded = "N" + (prefix[1:-1] if prefix.startswith("N") else prefix) + name + "E"
    else:
        path = symbol.owner.namespace_path()
        encoded = encode_namespaces(path, substitutions) + name
        if path and path != ("std",):
            encoded = "N" + encoded + "E"
    substitutions.append(key)
    return encoded


class Substitutions(list):
    """The substitution table of a symbol, and the place in the symbol that is being encoded.

    The name of a function parameter in a signature (5.1.6) tells how many functions and function types
    are around it, apart from the one in whose result type it is. That number is `nesting`.
    """

    def __init__(self, depth=0):
        super().__init__()
        self.depth, self.in_result = depth, 0

    @property
    def nesting(self):
        return self.depth - self.in_result

    def inside(self, depth, in_result, encode):
        saved = self.depth, self.in_result
        self.depth, self.in_result = depth, in_result
        try:
            return encode()
        finally:
            self.depth, self.in_result = saved


def in_function(substitutions, encode):
    """What `encode` gives for the parts of one more function or function type."""
    return encode() if substitutions is None else substitutions.inside(substitutions.depth + 1, 0, encode)


def in_result(substitutions, encode):
    """What `encode` gives for the result type of the innermost function."""
    return encode() if substitutions is None else substitutions.inside(substitutions.depth, 1, encode)


def function_code(dtype, encode, substitutions):
    """Itanium 5.1.5.3: the encoding of a function type, whose parts `encode` encodes."""
    nothrow, qualifiers, reference = dtype.form
    parts = in_function(substitutions, lambda: in_result(substitutions, lambda: encode(dtype.result)) + (
        "".join([encode(parameter) for parameter in dtype.parameters]) or "v"))
    return ("V" * ("volatile" in qualifiers) + "K" * ("const" in qualifiers) + "Do" * bool(nothrow) + "F" + parts
            + {"": "", "&": "R", "&&": "O"}[reference] + "E")


def _mangle_type(dtype, substitutions):
    if dtype == "nullptr":
        return "Dn"
    if isinstance(dtype, PlaceholderType):
        return "Dc" if dtype.exact else "Da"
    if getattr(dtype, "cpp_template_name", False):
        return _mangle_template_name(dtype.symbol, substitutions)
    if dtype in substitutions:
        return _substitution(substitutions.index(dtype))
    qualifiers = "" if isinstance(dtype, ArrayType) else qualifier_code(dtype)
    if qualifiers:
        encoded = qualifiers + _mangle_type(unqualified(dtype), substitutions)
    elif isinstance(dtype, ArrayType):
        encoded = "A" + ("" if dtype.bound is None else str(dtype.bound)) + "_" + _mangle_type(dtype.element, substitutions)
    elif isinstance(dtype, VectorType):
        encoded = "Dv" + str(dtype.count) + "_" + _mangle_type(dtype.element, substitutions)
    elif isinstance(dtype, FunctionType):
        encoded = function_code(dtype, lambda part: _mangle_type(part, substitutions), substitutions)
    elif isinstance(dtype, MemberPointerType):
        encoded = "M" + _mangle_type(dtype.owner, substitutions)
        encoded += _mangle_type(dtype.member, substitutions)
    elif isinstance(dtype, ReferenceType):
        encoded = ("O" if dtype.rvalue else "R") + _mangle_type(dtype.referent, substitutions)
    elif isinstance(dtype, PointerType):
        encoded = "P" + _mangle_type(dtype.pointee, substitutions)
    elif getattr(dtype, "cpp_class_type", False) or is_enum_type(dtype):
        encoded = _mangle_class(dtype, substitutions)
    else:
        return _CODES[dtype]
    substitutions.append(dtype)
    return encoded


# Itanium C++ ABI 5.1.3: the codes with one and with two operands.
OPERATOR_CODES = {
    "operator+": ("ps", "pl"), "operator-": ("ng", "mi"), "operator*": ("de", "ml"), "operator/": (None, "dv"),
    "operator%": (None, "rm"), "operator&": (None, "an"), "operator|": (None, "or"), "operator^": (None, "eo"),
    "operator~": ("co", None), "operator!": ("nt", None), "operator++": ("pp", "pp"), "operator--": ("mm", "mm"),
    "operator==": (None, "eq"), "operator!=": (None, "ne"), "operator<": (None, "lt"), "operator>": (None, "gt"),
    "operator<=": (None, "le"), "operator>=": (None, "ge"), "operator+=": (None, "pL"), "operator-=": (None, "mI"),
    "operator*=": (None, "mL"), "operator/=": (None, "dV"), "operator%=": (None, "rM"), "operator&=": (None, "aN"),
    "operator|=": (None, "oR"), "operator^=": (None, "eO"), "operator=": (None, "aS"), "operator[]": (None, "ix"),
    "operator<<=": (None, "lS"), "operator>>=": (None, "rS"),
    "operator()": ("cl", "cl"), "operator<<": (None, "ls"), "operator>>": (None, "rs"),
    "operator->": ("pt", None), "operator<=>": (None, "ss"), "operator,": (None, "cm"),
    "operator&&": (None, "aa"), "operator||": (None, "oo"),
}


def encoded_operator(name, operands):
    """The <operator-name> of an operator function that has this many operands."""
    if name.startswith('operator""'):
        return "li" + str(len(name) - len('operator""')) + name[len('operator""'):]
    if name in ALLOCATION_OPERATOR_CODES:
        return ALLOCATION_OPERATOR_CODES[name]
    codes = OPERATOR_CODES.get(name)
    return None if codes is None else codes[0 if operands < 2 else 1]


ALLOCATION_OPERATOR_CODES = {"operator new": "nw", "operator new[]": "na",
                             "operator delete": "dl", "operator delete[]": "da"}


def encode_namespaces(path, substitutions):
    """The <prefix> of namespaces. They enter the table before any type does."""
    prefix, start = "", 0
    for count in range(len(path), 0, -1):
        if ("namespace-prefix", path[:count]) in substitutions:
            prefix, start = _substitution(substitutions.index(("namespace-prefix", path[:count]))), count
            break
    if not prefix and path and path[0] == "std":
        prefix, start = "St", 1
    for index in range(start, len(path)):
        prefix += str(len(path[index])) + path[index]
        substitutions.append(("namespace-prefix", path[:index + 1]))
    return prefix


def encode_scoped_name(path, name, substitutions):
    """`name` in its namespace: nested, except at global scope and directly in std."""
    prefix = encode_namespaces(path, substitutions)
    return prefix + name if path in ((), ("std",)) else "N" + prefix + name + "E"


def mangle_function(name, parameters, namespace_path=(), variadic=False, local_name=False, substitutions=None):
    """The symbol, or its encoding inside another one that shares `substitutions`."""
    if name == "main" and not namespace_path:
        return name
    substitutions = Substitutions(1) if substitutions is None else substitutions
    # Like a namespace-scope data object, an explicitly static function
    # uses the local-source-name marker on its leaf, not before the namespace.
    encoded_name = ("L" if local_name else "") + (
        encoded_operator(name, len(parameters)) or str(len(name)) + name)
    encoded_name = encode_scoped_name(namespace_path, encoded_name, substitutions)
    return "_Z" + encoded_name + (
        "".join(_mangle_type(unqualified(p), substitutions) for p in parameters)
        + ("z" if variadic else "") or "v")



def mangle_object(name, namespace_path=(), local_name=False):
    """Itanium data encoding; externally linked global variables keep C names.

    Internal names are TU-private. Use the conventional GNU local-source-name
    'L' marker for explicit static/default-const objects, independently of an
    unnamed namespace's internal linkage.
    """
    encoded = ("L" if local_name else "") + str(len(name)) + name
    if not namespace_path:
        return "_Z" + encoded if local_name else name
    if namespace_path == ("std",):
        return "_ZSt" + encoded
    parts = namespace_path
    prefix = ""
    if parts[0] == "std":
        prefix, parts = "St", parts[1:]
    return "_ZN" + prefix + "".join(str(len(p)) + p for p in parts) + encoded + "E"


def scalar_mangling_code(name):
    return _CODES[name]


class ArithmeticTypes:
    def __init__(self, target_triple=None):
        self.target_triple = c_target_triple(target_triple)
        # Whether the unit needs the record of class_result_abi.c_declaration().
        self.uses_result_register = False
        self._builtin = {}  # The width and the signedness of each fundamental type.
        self.ranges = {}  # The least and the greatest value of each integral type (constants.py).

    def _builtin_layout(self, name):
        found = self._builtin.get(name) if isinstance(name, str) else None
        if found is None:
            names = c_type_names(name)
            found = (builtin_scalar_layout(names, self.target_triple).size * 8,
                     name == "bool" or builtin_integer_is_unsigned(names, self.target_triple))
            if isinstance(name, str):
                self._builtin[name] = found
        return found

    def width(self, name):
        return self._builtin_layout(unqualified(name))[0]

    def unsigned(self, name):
        return self._builtin_layout(unqualified(name))[1]

    def vector_size(self, dtype):
        return dtype.count * (self.width(dtype.element) // 8)

    def vector_alignment(self, dtype):
        return vector_alignment(self.vector_size(dtype), self.target_triple)

    def integral(self, name):
        return unqualified(name) in _RANKS

    def integral_operand(self, name):
        name = unqualified(name)
        return self.integral(name) or is_enum_type(name) and not name.scoped

    def arithmetic_operand(self, name):
        name = unqualified(name)
        return (name in _CODES and name != "void"
                or is_enum_type(name) and not name.scoped)

    def value_lowering_supported(self, name):
        name = unqualified(name)
        if name == "__fp16":
            from pcc.backend.self_backend_target_match import is_aarch64_apple_triple, is_aarch64_linux_triple
            return is_aarch64_apple_triple(self.target_triple) or is_aarch64_linux_triple(self.target_triple)
        if name != "long double":
            return True
        from pcc.backend.self_backend_target_match import is_x86_64_linux_triple
        width = long_double_width(self.target_triple)
        return width == 64 or (width == 80 and is_x86_64_linux_triple(self.target_triple))

    def promote(self, name):
        name = unqualified(name)
        if is_enum_type(name):
            return name.promotion_type(self)
        if name == "__fp16":
            return "float"
        if name in ("wchar_t", "char16_t", "char32_t"):
            # [conv.prom]/2: a distinct wide-character type promotes to the
            # first standard integer type covering its entire target range.
            width, unsigned = self.width(name), self.unsigned(name)
            low = 0 if unsigned else -(1 << (width - 1))
            high = (1 << (width if unsigned else width - 1)) - 1
            for candidate in ("int", "unsigned int", "long", "unsigned long", "long long", "unsigned long long"):
                bits, signless = self.width(candidate), self.unsigned(candidate)
                minimum = 0 if signless else -(1 << (bits - 1))
                maximum = (1 << (bits if signless else bits - 1)) - 1
                if minimum <= low and high <= maximum:
                    return candidate
            raise ValueError("target wide character range has no standard integer promotion")
        if self.integral(name) and _RANKS[name] < _RANKS["int"]:
            if self.width(name) < self.width("int") or not self.unsigned(name):
                return "int"
            return "unsigned int"
        return name

    def conversion_rank(self, source, destination, null_pointer=False):
        if array_type(source):
            source = PointerType(source.element)
        source, destination = unqualified(source), unqualified(destination)
        if array_type(destination):
            return None
        if source == "void" or destination == "void":
            return None
        if source == destination:
            return 0
        if destination == "nullptr":
            return 2 if null_pointer else None  # [conv.ptr]/1
        if isinstance(destination, MemberPointerType):
            from pcc.frontends.cpp.data_member_pointers import convertible
            if isinstance(source, MemberPointerType) and convertible(source, destination):
                return 0 if source.owner == destination.owner else 2
            return 2 if null_pointer or source == "nullptr" else None  # [conv.mem]/1
        if isinstance(source, MemberPointerType):
            return 2 if destination == "bool" else None
        if isinstance(destination, PointerType):
            if null_pointer or source == "nullptr":
                return 2
            if isinstance(source, PointerType):
                if pointer_qualification_conversion(source, destination):
                    return 0
                from pcc.frontends.cpp.inheritance import derived_to_base_pointer
                if derived_to_base_pointer(source, destination):
                    return 2  # [over.ics.scs] Table 12: pointer conversion
                if (unqualified(destination.pointee) == "void"
                        and not function_type(source.pointee)
                        and retains_qualifiers(source.pointee, destination.pointee)):
                    return 2
                from pcc.frontends.cpp.function_pointers import linkage_conversion
                if linkage_conversion(source, destination):
                    return 0  # [over.ics.scs] Table 12: a function pointer conversion is an exact match.
            return None
        if isinstance(source, PointerType):
            return 2 if destination == "bool" else None
        if isinstance(source, VectorType) and isinstance(destination, VectorType):
            # A comparison gives signed integers, so vectors that differ in the sign only convert.
            return 2 if (source.count == destination.count and self.integral(source.element)
                         and self.integral(destination.element)
                         and self.width(source.element) == self.width(destination.element)) else None
        if is_enum_type(destination):
            return None
        if is_enum_type(source):
            if source.scoped or destination not in _CODES:
                return None
            return 1 if destination in source.promotion_types(self) else 2
        if source not in _CODES or destination not in _CODES:
            return None
        if ((self.integral(source) or source == "__fp16") and self.promote(source) == destination
                or source == "float" and destination == "double"):
            return 1
        return 2

    def compare_conversions(self, source, first, second, null_pointer=False):
        """-1/0/1 means better/indistinguishable/worse for one argument.

        Conversion rank is not the complete ordering: qualification signatures
        and pointer-to-bool have C++ tie-breaks. Null pointer conversions do not
        acquire a qualification step merely because their target is const.
        """
        a = self.conversion_rank(source, first, null_pointer)
        b = self.conversion_rank(source, second, null_pointer)
        if a != b:
            return -1 if a < b else 1
        # Normalize the three fixed owners directly. This requires neither
        # a temporary tuple nor the generic map iterator in the native frontend.
        source = unqualified(source)
        first = unqualified(first)
        second = unqualified(second)
        if is_enum_type(source) and source.fixed and not source.scoped:
            promotions = source.promotion_types(self)
            if first in promotions and second in promotions:
                if first == source.underlying and second != source.underlying:
                    return -1
                if second == source.underlying and first != source.underlying:
                    return 1
        if isinstance(source, PointerType):
            if (first == "bool") != (second == "bool"):
                return 1 if first == "bool" else -1
            if isinstance(first, PointerType) and isinstance(second, PointerType):
                a = pointer_qualification_conversion(first, second)
                b = pointer_qualification_conversion(second, first)
                if a != b:
                    return -1 if a else 1
                from pcc.frontends.cpp.function_pointers import linkage_conversion
                a, b = linkage_conversion(first, second), linkage_conversion(second, first)
                if a != b:
                    return -1 if a else 1
                # [over.ics.rank]/4.4: D* to B* beats D* to void*, and a nearer
                # base beats a farther one.
                from pcc.frontends.cpp.inheritance import derived_to_base_pointer, is_proper_base
                to_first = derived_to_base_pointer(source, first)
                to_second = derived_to_base_pointer(source, second)
                if to_first and unqualified(second.pointee) == "void":
                    return -1
                if to_second and unqualified(first.pointee) == "void":
                    return 1
                if to_first and to_second:
                    a, b = unqualified(first.pointee), unqualified(second.pointee)
                    if is_proper_base(b, a):
                        return -1
                    if is_proper_base(a, b):
                        return 1
        return 0

    def common(self, lhs, rhs):
        """Usual arithmetic conversions, preserving type rank and signedness."""
        lhs, rhs = unqualified(lhs), unqualified(rhs)
        if is_enum_type(lhs) or lhs == "__fp16":
            lhs = self.promote(lhs)
        if is_enum_type(rhs) or rhs == "__fp16":
            rhs = self.promote(rhs)
        if lhs in FLOAT_RANKS or rhs in FLOAT_RANKS:
            return lhs if FLOAT_RANKS.get(lhs, 0) >= FLOAT_RANKS.get(rhs, 0) else rhs
        lhs, rhs = self.promote(lhs), self.promote(rhs)
        if lhs == rhs:
            return lhs
        if self.unsigned(lhs) == self.unsigned(rhs):
            return lhs if _RANKS[lhs] >= _RANKS[rhs] else rhs
        unsigned = lhs if self.unsigned(lhs) else rhs
        signed = rhs if self.unsigned(lhs) else lhs
        if _RANKS[unsigned] >= _RANKS[signed]:
            return unsigned
        if self.width(signed) > self.width(unsigned):
            return signed
        return "unsigned " + signed

    def integer_literal(self, raw):
        name, spelling, _ = self.integer_literal_info(raw)
        return name, spelling

    def integer_literal_info(self, raw):
        """Validate once and retain the target-typed integer's exact value."""
        # The shared C rules match C++17's ordinary integer literal candidates.
        # Validate suffix syntax first: the C utility intentionally only strips
        # suffix characters and must not admit e.g. 1lL as a C++ long-long token.
        if not raw.isascii():
            raise ValueError("non-ASCII integer literal")
        value = raw.rstrip("uUlL")
        suffix = raw[len(value):]
        valid = ("", "u", "U", "l", "L", "ll", "LL", "ul", "uL", "Ul", "UL",
                 "lu", "lU", "Lu", "LU", "ull", "uLL", "Ull", "ULL",
                 "llu", "llU", "LLu", "LLU")
        if suffix not in valid:
            raise ValueError("invalid integer literal suffix")
        name = integer_literal_type_name(raw, self.target_triple)
        number = integer_literal_value(raw)
        # Preserve the resolved literal type through the C AST, even when a
        # nondecimal source spelling chose an unsigned candidate.
        suffix = {"int": "", "unsigned int": "u", "long": "l", "unsigned long": "ul",
                  "long long": "ll", "unsigned long long": "ull"}[name]
        return name, str(number) + suffix, number

    def floating_literal_type(self, raw):
        """Validate syntax the reused C lexer intentionally leaves to Sema."""
        if not raw.isascii():
            raise ValueError("non-ASCII floating literal")
        suffix = raw[-1:] if raw[-1:] in ("f", "F", "l", "L") else ""
        body = raw[:-1] if suffix else raw
        body = body.lower()
        hexadecimal = body.startswith("0x")
        if hexadecimal:
            body = body[2:]
        marker = "p" if hexadecimal else "e"
        parts = body.split(marker)
        if len(parts) > 2 or hexadecimal and len(parts) != 2:
            raise ValueError("invalid floating literal exponent")
        if len(parts) == 2:
            exponent = parts[1]
            if exponent[:1] in ("+", "-"):
                exponent = exponent[1:]
            if not exponent or not all(c in "0123456789" for c in exponent):
                raise ValueError("invalid floating literal exponent")
        mantissa = parts[0]
        if mantissa.count(".") > 1 or (len(parts) == 1 and "." not in mantissa):
            raise ValueError("invalid floating literal mantissa")
        digits = mantissa.replace(".", "")
        alphabet = "0123456789abcdef" if hexadecimal else "0123456789"
        if not digits or not all(c in alphabet for c in digits):
            raise ValueError("invalid floating literal mantissa")
        return "float" if suffix in ("f", "F") else (
            "long double" if suffix in ("l", "L") else "double")
