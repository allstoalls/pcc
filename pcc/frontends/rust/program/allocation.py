"""The functions between the library and the allocator of a program (Reference: the global allocator).

The library calls `__rust_alloc` and its relatives. What they do is known when a whole program is put together: the
methods of the static with `#[global_allocator]`, or the functions that std has for a program without one.
"""
from __future__ import annotations

from .items import type_of
from .lowering import nothing
from .names import VALUES
from .tokens import RustError
from .types import U8, UNIT, USIZE, make, pointer, reference

_METHODS = {"__rust_alloc": "alloc", "__rust_dealloc": "dealloc", "__rust_realloc": "realloc",
            "__rust_alloc_zeroed": "alloc_zeroed"}
_BYTES = pointer(U8, True)


class Allocation:
    def __init__(self, emitter):
        self.emitter, self.instances, self.program = emitter, emitter.instances, emitter.program
        self.static, self.handler = None, None
        self.internal = {}  # The functions with a name of their own.
        for crate in self.program.crates.values():
            if crate.name == "panic_abort":
                continue  # `std` always depends on it. A panic unwinds.
            for item in crate.items:
                attributes = item.attributes
                if item.kind == "fn" and item.node.body is not None and crate.name != "compiler_builtins" and (
                        "rustc_std_internal_symbol" in attributes or "no_mangle" in attributes
                        or "export_name" in attributes):
                    self.internal[attributes.text("export_name") or item.name] = item
                elif "panic_handler" in attributes:
                    self.internal["rust_begin_unwind"] = item
                elif item.kind == "static" and "global_allocator" in item.attributes:
                    self.static = item
                elif item.kind == "fn" and "alloc_error_handler" in item.attributes:
                    self.handler = item

    def provide(self, name):
        """The instance behind a symbol that the library expects, or None."""
        method = _METHODS.get(name)
        if method is not None:
            if self.static is not None:
                return self.shim(name, method)
            return self.function("__rdl_" + method)
        if name == "__rust_no_alloc_shim_is_unstable_v2":
            return self.instances.shim(name, name, [], UNIT, lambda shim: None)
        if name == "__rust_alloc_error_handler_should_panic_v2":
            zero = "constant", ("scalar", 0), U8
            return self.instances.shim(name, name, [], U8, lambda shim: shim.set((0, ()), ("use", zero)))
        if name == "__rust_alloc_error_handler":
            return self.shim(name, None) if self.handler is not None else self.function("__rdl_alloc_error_handler")
        return self.function(name)

    def function(self, name):
        item = self.internal.get(name)
        return self.instances.resolve(item, ()) if item is not None else None

    def layout_type(self):
        for item in self.program.crates["core"].items:
            if item.kind == "struct" and item.name == "Layout" and item.path().startswith("core::alloc::"):
                return make("adt", item, ())
        raise RustError("internal error: no `Layout`")

    def member(self, type, name):
        self.program.index()
        for item in self.program.inherent[("adt", type.item)]:
            found = item.members.get((VALUES, name))
            if found is not None:
                return found
        raise RustError("internal error: no `" + name + "`")

    def shim(self, name, method):
        """`__rust_alloc(size, align)` as `GlobalAlloc::alloc(&ALLOCATOR, Layout { size, align })`."""
        layout = self.layout_type()
        if method is None:
            inputs, output, sizes, rest = [USIZE, USIZE], make("never"), (1, 2), ()
            function = nothing(make("item", self.handler, ()))
        else:
            own = type_of(self.static)
            trait = next(item for item in self.program.crates["core"].items
                         if item.kind == "trait" and item.name == "GlobalAlloc")
            function = nothing(make("item", trait.members[VALUES, method], (own,)))
            if method in ("alloc", "alloc_zeroed"):
                inputs, output, sizes, rest = [USIZE, USIZE], _BYTES, (1, 2), ()
            elif method == "dealloc":
                inputs, output, sizes, rest = [_BYTES, USIZE, USIZE], UNIT, (2, 3), ()
            else:
                inputs, output, sizes, rest = [_BYTES, USIZE, USIZE, USIZE], _BYTES, (2, 3), (4,)

        def build(shim):
            made = shim.local(layout)
            shim.call(made, nothing(make("item", self.member(layout, "from_size_align_unchecked"), ())),
                      *[("copy", (n, ())) for n in sizes])
            operands = [("move", made), *[("copy", (n, ())) for n in rest]]
            if method is not None:
                if inputs[0] is _BYTES:
                    operands.insert(0, ("copy", (1, ())))
                operands.insert(0, ("constant", ("static", self.static), reference(own)))
            shim.call((0, ()), function, *operands)
        return self.instances.shim(name, name, inputs, output, build)
