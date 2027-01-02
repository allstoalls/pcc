"""The owned java.* source directory and the intrinsics of its native methods."""
from .object_library_lang import MATH_METHODS, WORD_INTRINSICS, SOURCES as LANG
from .object_library_math import SOURCES as MATH
from .object_library_util import SOURCES as UTIL


LIBRARY = {**LANG, **UTIL, **MATH}

# (binary class, method, descriptor) of each `native` method that
# source_object_lowering implements directly.
INTRINSICS = frozenset((
    *WORD_INTRINSICS,
    ("java/lang/String", "findUnits", "([C[CI)I"),
    ("java/lang/String", "concatUnits", "([C[C[C)V"),
    ("java/lang/String", "replacementLength", "([C[C[C)I"),
    ("java/lang/String", "replaceUnits", "([C[C[C[C)V"),
    ("java/lang/StringBuilder", "grownCapacity", "(II)I"),
    ("java/lang/StringBuilder", "reverseUnits", "([CI)V"),
    ("java/lang/String", "lastUnits", "([C[CI)I"),
    *(("java/lang/Math", name, desc) for name, desc in MATH_METHODS.items()),
    ("java/lang/Object", "hashCode", "()I"),
    ("java/lang/PccRuntime", "className", "(Ljava/lang/Object;)Ljava/lang/String;"),
    ("java/lang/PccRuntime", "identity", "(Ljava/lang/Object;)I"),
    ("java/lang/PccRuntime", "write", "(I[BI)V"),
    ("java/lang/PccRuntime", "halt", "(I)V"),
    ("java/lang/PccRuntime", "initializing", "()Z"),
    ("java/lang/PccRuntime", "arrayLength", "(Ljava/lang/Object;)I"),
    ("java/lang/PccRuntime", "sameClass", "(Ljava/lang/Object;Ljava/lang/Object;)Z"),
    ("java/lang/PccRuntime", "copyBytes", "(Ljava/lang/Object;ILjava/lang/Object;II)V"),
    ("java/lang/Double", "doubleToRawLongBits", "(D)J"),
    ("java/lang/Double", "longBitsToDouble", "(J)D"),
    ("java/lang/Float", "floatToRawIntBits", "(F)I"),
    ("java/lang/Float", "intBitsToFloat", "(I)F"),
))
