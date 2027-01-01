"""The members that the namespaces of the builtin types hold, for the tests
that compare the runtime's tables with them.

``dict.get(d, k)``, ``Exception.__str__(e)`` and the like resolve on the type
object, whose namespace py_class_members.py and py_class_builtin_types.py make.
"""

NATIVE_EXCEPTION_NAMESPACE_MEMBERS = frozenset((
    "__init__", "__str__", "__repr__", "__reduce__", "__setstate__", "add_note",
    "with_traceback",
))
# object's callable members (py_class_members.py, _object_namespace_build).
NATIVE_OBJECT_NAMESPACE_MEMBERS = frozenset((
    "__init__", "__repr__", "__str__", "__hash__", "__eq__", "__ne__", "__lt__",
    "__le__", "__gt__", "__ge__", "__format__", "__getattribute__",
    "__setattr__", "__delattr__", "__sizeof__", "__getstate__", "__reduce__",
    "__reduce_ex__", "__dir__", "__init_subclass__", "__subclasshook__",
    "__new__",
))
NATIVE_DICT_NAMESPACE_MEMBERS = frozenset((
    "__init__", "__getitem__", "__setitem__", "__delitem__", "__contains__",
    "__len__", "__iter__", "__reversed__", "__repr__", "__eq__", "__ne__",
    "__lt__", "__le__", "__gt__", "__ge__", "__or__", "__ror__", "__ior__",
    "get", "keys",
    "values", "items", "pop", "popitem", "setdefault", "update", "clear",
    "copy",
))
NATIVE_BYTES_UNBOUND_MEMBERS = frozenset(("find",))
# The str, bytes and bytearray type namespaces (py_class_builtin_types.py,
# _str_type_member_names and _bytes_type_member_names): ``str.upper(s)`` and
# ``bytes.split(b)`` call the namespace function, which binds the CPython
# signature and rejects a receiver of another type.
NATIVE_STR_TYPE_MEMBERS = frozenset((
    "count", "startswith", "endswith", "find", "__len__", "upper", "lower",
    "capitalize", "swapcase", "title", "casefold", "strip", "lstrip", "rstrip",
    "split", "rsplit", "partition", "rpartition", "translate", "removeprefix",
    "removesuffix", "rjust", "ljust", "center", "zfill", "expandtabs", "join",
    "replace", "rfind", "index", "rindex", "encode", "splitlines", "isdigit",
    "isalpha", "isspace", "isalnum", "isupper", "islower", "isascii",
    "isidentifier", "isprintable", "isnumeric", "isdecimal", "istitle",
    "format", "format_map", "__add__", "__mul__", "__rmul__", "__mod__",
    "__rmod__", "__eq__", "__ne__", "__lt__", "__le__", "__gt__", "__ge__",
    "__contains__", "__getitem__", "__hash__", "__repr__", "__str__",
    "__iter__", "__format__", "__getnewargs__",
))
NATIVE_BYTES_TYPE_MEMBERS = frozenset((
    "capitalize", "center", "count", "decode", "endswith", "expandtabs", "hex",
    "index", "isalnum", "isalpha", "isascii", "isdigit", "islower", "isspace",
    "istitle", "isupper", "join", "ljust", "lower", "lstrip", "partition",
    "removeprefix", "removesuffix", "replace", "rfind", "rindex", "rjust",
    "rpartition", "rsplit", "rstrip", "split", "splitlines", "startswith",
    "strip", "swapcase", "title", "translate", "upper", "zfill",
))
NATIVE_BYTEARRAY_TYPE_MEMBERS = NATIVE_BYTES_TYPE_MEMBERS | {"take_bytes"}
# The special methods and alternate constructors both namespaces hold, which a
# bytes subclass reaches through its MRO: ``bytes.__len__(b)``.
_BYTES_AND_BYTEARRAY_SPECIAL_MEMBERS = frozenset((
    "__len__", "__add__", "__mul__", "__rmul__", "__mod__", "__rmod__",
    "__eq__", "__ne__", "__lt__", "__le__", "__gt__", "__ge__", "__contains__",
    "__getitem__", "__repr__", "__str__", "__iter__", "__buffer__", "fromhex",
    "maketrans",
))
# ... and those of one type (_bytes_type_special_names and
# _bytearray_type_member_names). ``bytearray.__hash__`` is None.
NATIVE_BYTES_SPECIAL_MEMBERS = _BYTES_AND_BYTEARRAY_SPECIAL_MEMBERS | frozenset((
    "__hash__", "__getnewargs__", "__bytes__",
))
NATIVE_BYTEARRAY_SPECIAL_MEMBERS = _BYTES_AND_BYTEARRAY_SPECIAL_MEMBERS | frozenset((
    "__hash__", "__setitem__", "__delitem__", "__iadd__", "__imul__", "__init__",
    "__release_buffer__", "__alloc__", "__reduce__", "__reduce_ex__",
    "__sizeof__", "clear", "copy", "remove", "resize",
))
# The bytearray mutators an instance binds without its type's namespace.
NATIVE_BYTEARRAY_BOUND_MEMBERS = frozenset(("append", "extend", "insert", "pop", "reverse"))
# The int and float type namespaces (py_class_builtin_types.py, _number_type_member_names):
# ``int.__add__(3, 4)`` and ``float.hex(x)`` call the namespace function, as
# an int or float subclass's MRO lookup does. ``__new__`` is lowered apart,
# and so are direct ``int.from_bytes(...)`` and ``float.fromhex(...)`` calls
# (above); their classmethods serve subclasses and attribute access.
NATIVE_FLOAT_TYPE_MEMBERS = frozenset((
    "real", "imag", "conjugate", "as_integer_ratio", "is_integer", "hex", "fromhex", "from_number",
    "__add__", "__sub__", "__mul__", "__truediv__", "__floordiv__", "__mod__",
    "__divmod__", "__pow__", "__radd__", "__rsub__", "__rmul__",
    "__rtruediv__", "__rfloordiv__", "__rmod__", "__rdivmod__", "__rpow__",
    "__eq__", "__ne__", "__lt__", "__le__", "__gt__", "__ge__", "__neg__",
    "__pos__", "__abs__", "__bool__", "__int__", "__float__", "__trunc__",
    "__floor__", "__ceil__", "__hash__", "__repr__", "__getnewargs__",
    "__round__", "__format__",
))
NATIVE_INT_TYPE_MEMBERS = (NATIVE_FLOAT_TYPE_MEMBERS - {"hex", "fromhex", "from_number"}) | frozenset((
    "numerator", "denominator", "bit_length", "bit_count", "to_bytes", "from_bytes",
    "__and__", "__or__", "__xor__", "__lshift__", "__rshift__", "__rand__",
    "__ror__", "__rxor__", "__rlshift__", "__rrshift__", "__invert__",
    "__index__", "__sizeof__",
))
NATIVE_COMPLEX_TYPE_MEMBERS = frozenset((
    "real", "imag", "conjugate", "from_number", "__add__", "__sub__", "__mul__", "__truediv__",
    "__pow__", "__radd__", "__rsub__", "__rmul__", "__rtruediv__", "__rpow__",
    "__eq__", "__ne__", "__lt__", "__le__", "__gt__", "__ge__", "__neg__",
    "__pos__", "__abs__", "__bool__", "__complex__", "__hash__", "__repr__",
    "__getnewargs__", "__format__",
))
