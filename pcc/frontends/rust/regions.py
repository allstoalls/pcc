"""Signature regions: rustc's lifetime elision over the region slots of a type.

https://doc.rust-lang.org/reference/lifetime-elision.html#lifetime-elision-in-functions
A value has up to two region slots (stage 6): an outer one for a reference or
a data type with one lifetime parameter (`&'a T`, `W<'a>`), and an inner one
for a reference to such a data type (`&'s W<'a>`: outer 's, inner 'a).
A canonical Option/Result success chain may carry one shared reference slot
(the error type is region-free). Other nested regions, tuples, arrays and
multiple/mutable payload slots remain explicit boundaries.

Each slot of a parameter has a region: its written lifetime, or a fresh
anonymous one when elided (a data type's lifetime may be elided in a path).
Lifetime arguments are erased from normalized types, so names come from the
types as written (Function.written_signature, and the impl's written owner
for `Self`). An elided output slot takes `self`'s outer region for a
`&self`/`&mut self` method, else the region of the only input lifetime
position (rustc counts positions, not names); otherwise it is rustc E0106.
These are the function's universal regions.
"""
from __future__ import annotations

STATIC = "'static"


def written(lifetime):
    return lifetime if lifetime not in (None, "'_") else None


def data_lifetime(ty, checker):
    """Whether a normalized type is a data type with a lifetime parameter."""
    declaration = checker.generics.definitions.get(ty) if isinstance(ty, str) else None
    return declaration is not None and bool(declaration.lifetime_parameters)


def shared_str_pair(ty):
    """Both sides of a string split carry the receiver's single region."""
    from .types import TupleType, is_borrowed_str
    return (isinstance(ty, TupleType) and len(ty.elements) == 2
            and all(is_borrowed_str(t) for t in ty.elements)
            and ty.elements[0].lifetime == ty.elements[1].lifetime)


def owned_sum_slots(ty, checker):
    """None = unsupported; 0/1 for canonical finite success-only sum slots.

    Exactly one chain of Option/Result success variants may carry a shared
    reference to region-free data. No error borrow, mutable payload, second
    slot, or ordinary aggregate gets this capability by matching a name.
    """
    from .call_inference import partial
    from .reference_admission import has_regions
    from .standard_enums import STANDARD_ENUM_IDS
    from .types import SharedReference, TypeApplication
    ty = partial(ty)
    if not isinstance(ty, TypeApplication) or ty.name not in STANDARD_ENUM_IDS:
        return None
    success = ty.arguments[0]
    if any(has_regions(argument, checker) for argument in ty.arguments[1:]):
        return None
    if not has_regions(success, checker):
        return 0
    if shared_str_pair(success):
        return 1
    if isinstance(success, SharedReference):
        return 1 if not success.mutable and slot_count(success.referent, checker) == 0 else None
    if isinstance(success, TypeApplication) and success.name in STANDARD_ENUM_IDS:
        return owned_sum_slots(success, checker)
    return None


def supported_borrowed_sum(ty, checker):
    return owned_sum_slots(ty, checker) == 1


def slot_count(ty, checker):
    """Region slots of a normalized type: 0, 1 or 2, or None when its regions
    are nested beyond what the owned model represents."""
    from .call_inference import partial
    from .reference_admission import has_regions
    from .types import SharedReference, TypeApplication
    from .standard_enums import STANDARD_ENUM_IDS
    ty = partial(ty)
    if isinstance(ty, TypeApplication) and ty.name in STANDARD_ENUM_IDS:
        return owned_sum_slots(ty, checker)
    if isinstance(ty, SharedReference):
        inner = slot_count(ty.referent, checker)
        return None if inner is None or inner > 1 else 1 + inner
    if data_lifetime(ty, checker):
        return 1
    return None if has_regions(ty, checker) else 0


def slot_names(normalized, written_ty, owner, fresh, checker):
    """Region names of a normalized type's slots, read from the written type."""
    from .call_inference import partial
    from .types import SharedReference, TypeApplication
    normalized = partial(normalized)
    if written_ty == "Self":
        written_ty = owner
    if supported_borrowed_sum(normalized, checker):
        # The single slot belongs to the source-written success argument,
        # not to a fresh enum lifetime or to the inactive error variant.
        argument = written_ty.arguments[0] if isinstance(written_ty, TypeApplication) else None
        if shared_str_pair(normalized.arguments[0]):
            from .types import TupleType
            first = argument.elements[0] if isinstance(argument, TupleType) else None
            return slot_names(normalized.arguments[0].elements[0], first, owner, fresh, checker)
        return slot_names(normalized.arguments[0], argument, owner, fresh, checker)
    if isinstance(normalized, SharedReference):
        lifetime = written(written_ty.lifetime) if isinstance(written_ty, SharedReference) else None
        referent = written_ty.referent if isinstance(written_ty, SharedReference) else None
        return [lifetime or fresh()] + slot_names(normalized.referent, referent, owner, fresh, checker)
    if data_lifetime(normalized, checker):
        lifetime = None
        if isinstance(written_ty, TypeApplication) and written_ty.lifetimes:
            lifetime = written(written_ty.lifetimes[0])
        return [lifetime or fresh()]
    return []


def signature_regions(fn, checker):
    """(per-parameter slot regions, output slot regions) of fn."""
    params_written, result_written = fn.written_signature or (
        tuple(ty for _, ty, _ in fn.params), fn.result)
    owner = fn.implementation.owner if fn.implementation is not None else None
    counter = iter(range(1 << 30))

    def fresh():
        return f"'_{next(counter)}"

    regions = tuple(tuple(slot_names(ty, written_ty, owner, fresh, checker))
                    for (_, ty, _), written_ty in zip(fn.params, params_written))
    elided = []

    def output():
        elided.append(None)
        return None

    out = slot_names(fn.result, result_written, owner, output, checker)
    if elided:
        from .call_inference import partial
        from .types import SharedReference
        if fn.params and fn.params[0][0].text == "self" and isinstance(partial(fn.params[0][1]), SharedReference):
            source = regions[0][0]  # &self / &mut self: its reference's region
        else:
            # rustc counts input lifetime positions, not distinct names.
            inputs = [region for slots in regions for region in slots]
            if len(inputs) != 1:
                raise fn.token.error("missing lifetime specifier: an elided output needs one input or self "
                                     "lifetime (E0106)")
            source = inputs[0]
        out = [source if region is None else region for region in out]
    return regions, tuple(out)
