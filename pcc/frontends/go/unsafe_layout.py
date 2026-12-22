"""Go size, alignment and field offset constants of the selected 64-bit target.

https://go.dev/ref/spec#Size_and_alignment_guarantees. The shared backend's
TypeDesc is the one owner of stored layout, so a constant seen by the source
always describes the storage PCC really allocates. The two layouts differ in
one case, which is refused: Go pads a record that ends in a zero-sized field.
"""
from pcc.frontends.go.callables import CallableType
from pcc.frontends.go.diagnostics import UnsupportedGo
from pcc.frontends.go.records import InterfaceType, StructType, underlying
from pcc.frontends.go.types import (
    ArrayType, FLOAT_TYPES, INTEGER_TYPES, SliceType, is_pointer, is_string,
)


def layout(dtype, token):
    """The backend description of one Go value: slot_size, align, field_offset."""
    from pcc.backend.self_backend_ir import TypeDesc
    word = TypeDesc("int", 64)
    pointer = TypeDesc("ptr", pointee=TypeDesc("int", 8))
    base = underlying(dtype)
    if is_pointer(base) or isinstance(base, CallableType):
        return pointer
    if is_string(base):
        return TypeDesc("struct", fields=(pointer, word))
    if isinstance(base, SliceType):
        return TypeDesc("struct", fields=(pointer, word, word))
    if isinstance(base, InterfaceType):
        # Dynamic type and value words. No admitted storage has this layout.
        return TypeDesc("struct", fields=(pointer, pointer))
    if base == "bool":
        return TypeDesc("int", 1)
    if base in INTEGER_TYPES:
        return TypeDesc("int", INTEGER_TYPES[base][0])
    if base in FLOAT_TYPES:
        return TypeDesc("fp", 32 if base == "float32" else 64)
    if isinstance(base, ArrayType):
        return TypeDesc("array", count=base.count, elem=layout(base.element, token))
    if isinstance(base, StructType):
        fields = tuple(layout(field.type, token) for field in base.fields)
        result = TypeDesc("struct", fields=fields)
        if fields and fields[-1].slot_size == 0 and result.slot_size:
            raise UnsupportedGo(token, 'go.unsupported.unsafe-operations',
                                "Go pads a record that ends in a zero-sized field; its stored layout has no padding")
        return result
    raise AssertionError("Go type without a layout: " + str(dtype))
