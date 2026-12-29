"""The owned static linker for wasm64 relocatable objects.

It joins objects into one module, keeps only what the exported symbols reach,
and lays memory out with the stack first: the stack grows down towards
address zero, so an overflow leaves memory and traps instead of overwriting
data. Function addresses are indices into one table whose first entries are empty.
"""

from __future__ import annotations

from . import BackendUnavailable
from .self_backend_ir import _align_to
from .wasm64_encode import (
    EXCEPTION_SIGNATURE, EXCEPTION_TAG, EXTERNAL_FUNCTION, EXTERNAL_GLOBAL, EXTERNAL_MEMORY, EXTERNAL_TABLE, F32, F64,
    FLAG_EXPLICIT_NAME, FLAG_LOCAL, FLAG_UNDEFINED, FLAG_WEAK, FUNCREF, I32, I32_WRAP_I64, I64,
    I64_EXTEND_I32_U, LIMITS_I64, LIMITS_I64_MAX, LINKING_INIT_FUNCS, LINKING_SEGMENT_INFO,
    LINKING_SYMBOL_TABLE, LINKING_VERSION, MAGIC, OP_BLOCK, OP_BR, OP_CALL, OP_DROP, OP_END, OP_F32_CONST,
    OP_F64_CONST, OP_I32_CONST, OP_I64_CONST, OP_LOCAL_GET, OP_TRY_TABLE, OP_UNREACHABLE, R_FUNCTION_INDEX_LEB,
    R_GLOBAL_INDEX_LEB, R_MEMORY_ADDR_I64, R_MEMORY_ADDR_LEB64, R_MEMORY_ADDR_SLEB64,
    R_TABLE_INDEX_I64, R_TABLE_INDEX_SLEB64, R_TABLE_NUMBER_LEB, R_TYPE_INDEX_LEB,
    RELOCATIONS_WITH_ADDEND, SECTION_CODE, SECTION_CUSTOM, SECTION_DATA, SECTION_ELEMENT,
    SECTION_EXPORT, SECTION_FUNCTION, SECTION_GLOBAL, SECTION_IMPORT, SECTION_MEMORY,
    SECTION_TABLE, SECTION_TAG, SECTION_TYPE, STACK_POINTER, SYMBOL_DATA, SYMBOL_FUNCTION, SYMBOL_GLOBAL,
    SYMBOL_SECTION, SYMBOL_TABLE, UNWIND_ENDED, VOID_BLOCK, Reader, custom_section, function_type, section, sleb, text,
    uleb, vector,
)

PAGE = 65536
DEFAULT_STACK_SIZE = 4 << 20
CONSTRUCTORS = "__wasm_call_ctors"
# The address of the first function in the table. C gives small numbers a
# meaning where an address could stand: SIG_IGN is 1, for one.
FIRST_FUNCTION = 4
# Addresses that the linker itself decides.
LINKER_ADDRESSES = (
    "__heap_base", "__data_end", "__stack_low", "__stack_high", "__dso_handle",
    # Empty: constructors run through CONSTRUCTORS and destructors are
    # registered with atexit (wasm64_object.py).
    "__init_array_start", "__init_array_end", "__fini_array_start", "__fini_array_end",
)

Signature = tuple[tuple[int, ...], tuple[int, ...]]


class WasmLinkError(BackendUnavailable):
    pass


class LinkFunction:
    def __init__(self, name: str, signature: Signature, body: bytes, owner: "WasmInput | None") -> None:
        self.name = name
        self.signature = signature
        self.body = body
        self.owner = owner
        # (offset in body, kind, symbol or type index, addend)
        self.relocations: list[tuple[int, int, int, int]] = []
        # For linker-made code: (offset, kind, target) with a resolved target.
        self.direct: list[tuple[int, LinkFunction]] = []
        self.index = -1
        self.table_index = 0


class LinkData:
    def __init__(self, name: str, data: bytes, alignment: int, owner: "WasmInput") -> None:
        self.name = name
        self.data = data
        self.alignment = alignment
        self.owner = owner
        self.relocations: list[tuple[int, int, int, int]] = []
        self.address = -1


class LinkSymbol:
    def __init__(self, kind: int, name: str, flags: int) -> None:
        self.kind = kind
        self.name = name
        self.flags = flags
        self.function: LinkFunction | None = None
        self.data: LinkData | None = None
        self.offset = 0
        # The type an importing object expects of an undefined function.
        self.signature: Signature = ((), ())

    @property
    def undefined(self) -> bool:
        return bool(self.flags & FLAG_UNDEFINED)

    @property
    def weak(self) -> bool:
        return bool(self.flags & FLAG_WEAK)

    @property
    def local(self) -> bool:
        return bool(self.flags & FLAG_LOCAL)


def _type_section(reader: Reader) -> list[Signature]:
    out: list[Signature] = []
    for _index in range(reader.uleb()):
        if reader.byte() != 0x60:
            raise WasmLinkError("wasm object has an unknown type form")
        params = tuple(reader.take(reader.uleb()))
        results = tuple(reader.take(reader.uleb()))
        out.append((params, results))
    return out


class WasmInput:
    """One parsed relocatable object."""

    def __init__(self, data: bytes, name: str) -> None:
        self.name = name
        self.types: list[Signature] = []
        self.functions: list[LinkFunction] = []
        self.segments: list[LinkData] = []
        self.symbols: list[LinkSymbol] = []
        self.constructors: list[tuple[int, LinkSymbol]] = []
        # Every object that throws or catches numbers the one tag 0.
        self.uses_exceptions = False
        self._imported_functions: list[tuple[str, Signature]] = []
        self._imported_globals: list[str] = []
        self._function_starts: list[int] = []
        self._segment_starts: list[int] = []
        if data[:8] != MAGIC:
            raise WasmLinkError(name + " is not a wasm object")
        reader = Reader(data, 8)
        signatures: list[int] = []
        custom: list[tuple[str, Reader]] = []
        while not reader.done():
            section_id = reader.byte()
            size = reader.uleb()
            start = reader.position
            body = Reader(data, start, start + size)
            reader.take(size)
            if section_id == SECTION_TYPE:
                self.types = _type_section(body)
            elif section_id == SECTION_IMPORT:
                self._read_imports(body)
            elif section_id == SECTION_FUNCTION:
                signatures = [body.uleb() for _index in range(body.uleb())]
            elif section_id == SECTION_TAG:
                if (body.uleb(), body.byte(), self.types[body.uleb()]) != (1, 0, EXCEPTION_SIGNATURE):
                    raise WasmLinkError(name + " has another exception tag")
                self.uses_exceptions = True
            elif section_id == SECTION_CODE:
                self._read_code(body, start, signatures)
            elif section_id == SECTION_DATA:
                self._read_data(body, start)
            elif section_id == SECTION_CUSTOM:
                custom.append((body.text(), body))
        linking = [body for title, body in custom if title == "linking"]
        if len(linking) != 1:
            raise WasmLinkError(name + " is not relocatable: it has no linking section")
        self._read_linking(linking[0])
        for title, body in custom:
            if title == "reloc.CODE":
                body.uleb()
                self._read_relocations(body, self._function_starts, self.functions)
            elif title == "reloc.DATA":
                body.uleb()
                self._read_relocations(body, self._segment_starts, self.segments)

    def _read_imports(self, reader: Reader) -> None:
        for _index in range(reader.uleb()):
            reader.text()
            name = reader.text()
            kind = reader.byte()
            if kind == EXTERNAL_FUNCTION:
                self._imported_functions.append((name, self.types[reader.uleb()]))
            elif kind == EXTERNAL_GLOBAL:
                reader.take(2)
                self._imported_globals.append(name)
            else:
                if kind == EXTERNAL_TABLE:
                    reader.byte()
                elif kind != EXTERNAL_MEMORY:
                    raise WasmLinkError(self.name + " imports an unknown kind of item")
                flags = reader.byte()
                if not flags & LIMITS_I64:
                    raise WasmLinkError(self.name + " uses a 32-bit memory or table")
                reader.uleb()
                if flags & 1:
                    reader.uleb()

    def _read_code(self, reader: Reader, start: int, signatures: list[int]) -> None:
        for index in range(reader.uleb()):
            size = reader.uleb()
            self._function_starts.append(reader.position - start)
            self.functions.append(LinkFunction("", self.types[signatures[index]], reader.take(size), self))

    def _read_data(self, reader: Reader, start: int) -> None:
        for _index in range(reader.uleb()):
            if reader.uleb() != 0:
                raise WasmLinkError(self.name + " has a passive data segment")
            if reader.byte() not in (OP_I32_CONST, OP_I64_CONST):
                raise WasmLinkError(self.name + " has a computed data address")
            reader.sleb()
            if reader.byte() != OP_END:
                raise WasmLinkError(self.name + " has a computed data address")
            size = reader.uleb()
            self._segment_starts.append(reader.position - start)
            self.segments.append(LinkData("", reader.take(size), 1, self))

    def _read_linking(self, reader: Reader) -> None:
        if reader.uleb() != LINKING_VERSION:
            raise WasmLinkError(self.name + " has another linking format version")
        constructors: list[tuple[int, int]] = []
        while not reader.done():
            kind = reader.byte()
            size = reader.uleb()
            start = reader.position
            body = Reader(reader.data, start, start + size)
            reader.take(size)
            if kind == LINKING_SEGMENT_INFO:
                for index in range(body.uleb()):
                    self.segments[index].name = body.text()
                    self.segments[index].alignment = 1 << body.uleb()
                    body.uleb()
            elif kind == LINKING_INIT_FUNCS:
                constructors = [(body.uleb(), body.uleb()) for _index in range(body.uleb())]
            elif kind == LINKING_SYMBOL_TABLE:
                for _index in range(body.uleb()):
                    self.symbols.append(self._read_symbol(body))
        for priority, symbol in constructors:
            self.constructors.append((priority, self.symbols[symbol]))

    def _read_symbol(self, reader: Reader) -> LinkSymbol:
        kind = reader.byte()
        flags = reader.uleb()
        if kind == SYMBOL_DATA:
            symbol = LinkSymbol(kind, reader.text(), flags)
            if not symbol.undefined:
                symbol.data = self.segments[reader.uleb()]
                symbol.offset = reader.uleb()
                reader.uleb()
            return symbol
        if kind == SYMBOL_SECTION:
            reader.uleb()
            return LinkSymbol(kind, "", flags)
        if kind not in (SYMBOL_FUNCTION, SYMBOL_GLOBAL, SYMBOL_TABLE):
            raise WasmLinkError(self.name + " has a symbol of unknown kind " + str(kind))
        index = reader.uleb()
        named = not flags & FLAG_UNDEFINED or flags & FLAG_EXPLICIT_NAME
        symbol = LinkSymbol(kind, reader.text() if named else "", flags)
        if kind == SYMBOL_FUNCTION:
            if symbol.undefined:
                imported = self._imported_functions[index]
                symbol.name = symbol.name or imported[0]
                symbol.signature = imported[1]
            else:
                symbol.function = self.functions[index - len(self._imported_functions)]
                symbol.function.name = symbol.name
                symbol.signature = symbol.function.signature
        elif kind == SYMBOL_GLOBAL:
            if not symbol.undefined or self._imported_globals[index] != STACK_POINTER:
                raise WasmLinkError(self.name + " uses a WebAssembly global other than the stack pointer")
            symbol.name = STACK_POINTER
        return symbol

    def _read_relocations(self, reader: Reader, starts: list[int], owners: list) -> None:
        owner = 0
        for _index in range(reader.uleb()):
            kind = reader.byte()
            offset = reader.uleb()
            target = reader.uleb()
            addend = reader.sleb() if kind in RELOCATIONS_WITH_ADDEND else 0
            while owner + 1 < len(starts) and starts[owner + 1] <= offset:
                owner += 1
            owners[owner].relocations.append((offset - starts[owner], kind, target, addend))


class WasmLinker:
    def __init__(self, stack_size: int = DEFAULT_STACK_SIZE) -> None:
        self.stack_size = _align_to(stack_size, 16)
        self.inputs: list[WasmInput] = []
        self.archive: dict[str, tuple[str, bytes]] = {}
        # Second names of functions, for names that nothing defines.
        self.aliases: dict[str, str] = {}
        self.members: dict[str, WasmInput] = {}
        self.symbols: dict[str, LinkSymbol] = {}
        # The library's own definitions of names that the program defines too.
        self.library: dict[str, LinkSymbol] = {}
        self.undefined: dict[str, LinkSymbol] = {}
        self.thunks: dict[tuple[str, Signature], LinkFunction] = {}
        self.imports: dict[str, Signature] = {}
        self.import_order: list[str] = []
        self.import_numbers: dict[str, int] = {}
        self.functions: list[LinkFunction] = []
        self.segments: list[LinkData] = []
        self.table: list[object] = []
        self.table_numbers: dict[object, int] = {}
        self.addresses: dict[str, int] = {}
        self.types: list[Signature] = []
        self.type_numbers: dict[Signature, int] = {}

    # Symbol resolution

    def add_object(self, data: bytes, name: str) -> None:
        self._include(WasmInput(data, name))

    def add_archive(self, definitions: dict[str, tuple[str, bytes]]) -> None:
        """Members join the link, and are parsed, once a symbol needs them."""
        for name, member in definitions.items():
            self.archive.setdefault(name, member)

    def _include(self, item: WasmInput) -> None:
        if item in self.inputs:
            return
        self.inputs.append(item)
        for symbol in item.symbols:
            if symbol.kind not in (SYMBOL_FUNCTION, SYMBOL_DATA) or symbol.local:
                continue
            if symbol.undefined:
                known = self.undefined.get(symbol.name)
                if known is None or known.weak and not symbol.weak:
                    self.undefined[symbol.name] = symbol
                continue
            other = self.symbols.get(symbol.name)
            if other is None or other.weak and not symbol.weak:
                self.symbols[symbol.name] = symbol
            elif not symbol.weak and not other.weak:
                first = other.function.owner if other.function is not None else other.data.owner
                if item.name in self.members and first.name not in self.members:
                    # A program may define a name of the library, as C allows
                    # for a function of its own. The module that has the
                    # library's keeps using it.
                    symbol.flags |= FLAG_LOCAL
                    self.library[symbol.name] = symbol
                    continue
                raise WasmLinkError(
                    "duplicate symbol " + symbol.name + " in " + first.name + " and " + item.name)

    def _load_archive_members(self, roots: list[str]) -> None:
        pending = list(roots) + list(self.undefined)
        seen: set[str] = set()
        while pending:
            name = pending.pop()
            if name in seen or name in self.symbols:
                continue
            seen.add(name)
            wanted = self.undefined.get(name)
            if wanted is not None and wanted.weak:
                seen.discard(name)
                continue
            found = self.archive.get(name)
            if found is None and name in self.aliases:
                pending.append(self.aliases[name])
                continue
            if found is None or found[0] in self.members:
                continue
            member = WasmInput(found[1], found[0])
            self.members[found[0]] = member
            self._include(member)
            pending.extend(symbol.name for symbol in member.symbols if symbol.undefined)
        for name, meant in self.aliases.items():
            if name not in self.symbols and meant in self.symbols:
                self.symbols[name] = self.symbols[meant]

    def _definition(self, symbol: LinkSymbol) -> LinkSymbol | None:
        if symbol.local:
            return symbol
        return self.symbols.get(symbol.name)

    # Reachability

    def _function_target(self, symbol: LinkSymbol, called: bool) -> object:
        """A defined function, or the name of a host function, or None."""
        found = self._definition(symbol)
        if found is None:
            if symbol.weak:
                return None
            known = self.imports.get(symbol.name)
            if known is None:
                self.imports[symbol.name] = symbol.signature
                self.import_order.append(symbol.name)
            elif known != symbol.signature and called:
                raise WasmLinkError("host function " + symbol.name + " is called with two different types")
            return symbol.name
        if found.function is None:
            # Only the library can mean its function by the name of a variable.
            found = self.library.get(symbol.name, found)
        if found.function is None:
            raise WasmLinkError("symbol " + symbol.name + " is data, not a function")
        if found.function.signature == symbol.signature:
            return found.function
        if not called and len(found.function.signature[0]) != len(symbol.signature[0]):
            # A bare reference declares no prototype; its users know the type.
            return found.function
        return self._thunk(symbol, found.function)

    def _thunk(self, symbol: LinkSymbol, target: LinkFunction) -> LinkFunction:
        """Adapt a call through another prototype, as C allows between files."""
        key = (symbol.name, symbol.signature)
        thunk = self.thunks.get(key)
        if thunk is not None:
            return thunk
        given, wanted_results = symbol.signature
        wanted, results = target.signature
        code = bytearray(b"\x00")
        for index, kind in enumerate(wanted):
            if index >= len(given):
                code.extend(_zero(kind))
                continue
            code.append(OP_LOCAL_GET)
            code.extend(uleb(index))
            code.extend(_conversion(given[index], kind, symbol.name))
        code.append(OP_CALL)
        place = len(code)
        code.extend(bytes(5))
        if len(wanted_results) == 1 and len(results) == 1:
            code.extend(_conversion(results[0], wanted_results[0], symbol.name))
        else:
            code.extend(bytes([OP_DROP]) * len(results))
            for kind in wanted_results:
                code.extend(_zero(kind))
        code.append(OP_END)
        thunk = LinkFunction(symbol.name + ".adapter", symbol.signature, bytes(code), None)
        thunk.direct.append((place, target))
        self.thunks[key] = thunk
        return thunk

    def _ending_program(self, target: LinkFunction) -> LinkFunction:
        """An export that ends the program for an exception that nothing caught."""
        ended = self.symbols.get(UNWIND_ENDED)
        params, results = target.signature
        if (ended is None or ended.function is None or ended.function.signature != EXCEPTION_SIGNATURE
                or len(results) > 1
                or not any(item.uses_exceptions for item in self.inputs)):
            return target
        result = results[0] if results else VOID_BLOCK
        wrapper = LinkFunction(target.name, target.signature, b"", None)
        code = bytearray([0, OP_BLOCK, result, OP_BLOCK, I64, OP_TRY_TABLE, result, 1, 0])
        code.extend(uleb(EXCEPTION_TAG) + uleb(0))
        for index in range(len(params)):
            code.append(OP_LOCAL_GET)
            code.extend(uleb(index))
        code.append(OP_CALL)
        wrapper.direct.append((len(code), target))
        code.extend(bytes(5) + bytes([OP_END, OP_BR, 1, OP_END, OP_CALL]))
        wrapper.direct.append((len(code), ended.function))
        code.extend(bytes(5) + bytes([OP_UNREACHABLE, OP_END, OP_END]))
        wrapper.body = bytes(code)
        return wrapper

    def _mark(self, roots: list[LinkFunction | LinkData]) -> None:
        work = list(roots)
        live: set[object] = set()
        while work:
            item = work.pop()
            if item is None or isinstance(item, str) or item in live:
                continue
            live.add(item)
            if isinstance(item, LinkFunction):
                self.functions.append(item)
                for _place, target in item.direct:
                    work.append(target)
            else:
                self.segments.append(item)
            owner = item.owner
            for _offset, kind, number, _addend in item.relocations:
                if kind in (R_TYPE_INDEX_LEB, R_GLOBAL_INDEX_LEB, R_TABLE_NUMBER_LEB):
                    continue
                symbol = owner.symbols[number]
                if kind == R_FUNCTION_INDEX_LEB:
                    work.append(self._function_target(symbol, True))
                elif kind in (R_TABLE_INDEX_SLEB64, R_TABLE_INDEX_I64):
                    self._place_in_table(self._function_target(symbol, False), work)
                elif symbol.kind == SYMBOL_DATA:
                    found = self._definition(symbol)
                    if found is not None and found.data is None:
                        # Declared as a bare external: its address is wanted.
                        self._place_in_table(found.function, work)
                    elif found is not None:
                        work.append(found.data)

    def _place_in_table(self, target: object, work: list) -> None:
        """Give a function whose address is taken its place in the table."""
        work.append(target)
        if target is not None and target not in self.table_numbers:
            self.table_numbers[target] = len(self.table) + FIRST_FUNCTION
            self.table.append(target)

    # Layout and output

    def _type_number(self, signature: Signature) -> int:
        number = self.type_numbers.get(signature)
        if number is None:
            number = len(self.types)
            self.types.append(signature)
            self.type_numbers[signature] = number
        return number

    def _data_address(self, symbol: LinkSymbol) -> int:
        found = self._definition(symbol)
        if found is not None:
            if found.data is None:
                return self.table_numbers[found.function]
            return found.data.address + found.offset
        if symbol.name in self.addresses:
            return self.addresses[symbol.name]
        if symbol.weak:
            return 0
        raise WasmLinkError("undefined data symbol " + symbol.name)

    def _lay_out_data(self) -> bytes:
        """Assign addresses, zero-filled data last; return the image."""
        filled = [item for item in self.segments if item.relocations or any(item.data)]
        empty = [item for item in self.segments if not item.relocations and not any(item.data)]
        address = self.stack_size
        for item in filled:
            address = _align_to(address, item.alignment)
            item.address = address
            address += len(item.data)
        image_end = address
        for item in empty:
            address = _align_to(address, item.alignment)
            item.address = address
            address += len(item.data)
        self.addresses = dict.fromkeys(LINKER_ADDRESSES, self.stack_size)
        self.addresses.update({
            "__heap_base": _align_to(address, 16), "__data_end": address, "__stack_low": 0,
        })
        image = bytearray(image_end - self.stack_size)
        for item in filled:
            start = item.address - self.stack_size
            image[start:start + len(item.data)] = item.data
            for offset, kind, number, addend in item.relocations:
                symbol = item.owner.symbols[number]
                if kind == R_MEMORY_ADDR_I64:
                    value = self._data_address(symbol) + addend
                elif kind == R_TABLE_INDEX_I64:
                    value = self._table_number(symbol)
                else:
                    raise WasmLinkError(item.owner.name + " has data relocation " + str(kind))
                value &= (1 << 64) - 1
                image[start + offset:start + offset + 8] = value.to_bytes(8, "little")
        return bytes(image)

    def _table_number(self, symbol: LinkSymbol) -> int:
        target = self._function_target(symbol, False)
        return 0 if target is None else self.table_numbers[target]

    def _function_index(self, target: object) -> int:
        if isinstance(target, str):
            return self.import_numbers[target]
        return target.index

    def _final_body(self, function: LinkFunction) -> bytes:
        """The body with every relocated field in its shortest encoding."""
        body = function.body
        if function.owner is None:
            out = bytearray()
            position = 0
            for place, target in function.direct:
                out.extend(body[position:place])
                out.extend(uleb(target.index))
                position = place + 5
            out.extend(body[position:])
            return bytes(out)
        out = bytearray()
        position = 0
        symbols = function.owner.symbols
        for offset, kind, number, addend in function.relocations:
            out.extend(body[position:offset])
            width = 5
            if kind == R_FUNCTION_INDEX_LEB:
                target = self._function_target(symbols[number], True)
                if target is None:
                    # A call of an absent weak function: unreachable instead.
                    out[-1] = OP_UNREACHABLE
                else:
                    out.extend(uleb(self._function_index(target)))
            elif kind == R_TYPE_INDEX_LEB:
                out.extend(uleb(self._type_number(function.owner.types[number])))
            elif kind in (R_GLOBAL_INDEX_LEB, R_TABLE_NUMBER_LEB):
                out.extend(uleb(0))
            elif kind == R_MEMORY_ADDR_SLEB64:
                width = 10
                value = self._data_address(symbols[number]) + addend
                out.extend(sleb(value))
            elif kind == R_MEMORY_ADDR_LEB64:
                width = 10
                out.extend(uleb(self._data_address(symbols[number]) + addend))
            elif kind == R_TABLE_INDEX_SLEB64:
                width = 10
                out.extend(sleb(self._table_number(symbols[number])))
            else:
                raise WasmLinkError(function.owner.name + " has code relocation " + str(kind))
            position = offset + width
        out.extend(body[position:])
        return bytes(out)

    def link(
        self, exports: list[str], *, host_functions: frozenset[str] | None = None,
        initial_heap: int = PAGE, names: bool = True,
    ) -> bytes:
        """The finished module, exporting ``exports`` and ``memory``.

        ``host_functions`` lists what the JavaScript host supplies; any other
        undefined function is an error. None accepts every name.
        """
        self._load_archive_members([name for name in exports if name != CONSTRUCTORS])
        roots: list[LinkFunction | LinkData] = []
        exported: list[tuple[str, LinkFunction]] = []
        constructors: list[tuple[int, LinkFunction]] = []
        for item in self.inputs:
            for priority, symbol in item.constructors:
                target = self._function_target(symbol, False)
                if not isinstance(target, LinkFunction):
                    raise WasmLinkError("constructor " + symbol.name + " is undefined")
                constructors.append((priority, target))
        constructors.sort(key=lambda entry: entry[0])
        starter = LinkFunction(CONSTRUCTORS, ((), ()), b"", None)
        code = bytearray(b"\x00")
        for _priority, target in constructors:
            code.append(OP_CALL)
            starter.direct.append((len(code), target))
            code.extend(bytes(5))
            code.extend(bytes([OP_DROP]) * len(target.signature[1]))
            if target.signature[0]:
                raise WasmLinkError("constructor " + target.name + " takes arguments")
        code.append(OP_END)
        starter.body = bytes(code)
        symbol = LinkSymbol(SYMBOL_FUNCTION, CONSTRUCTORS, 0)
        symbol.function = starter
        self.symbols[CONSTRUCTORS] = symbol
        for name in exports:
            if name == CONSTRUCTORS:
                exported.append((name, starter))
                roots.append(starter)
                continue
            found = self.symbols.get(name)
            if found is None or found.function is None:
                raise WasmLinkError("exported function " + name + " is undefined")
            function = self._ending_program(found.function)
            exported.append((name, function))
            roots.append(function)
        self._mark(roots)
        if host_functions is not None:
            missing = sorted(name for name in self.import_order if name not in host_functions)
            if missing:
                raise WasmLinkError("undefined functions: " + ", ".join(missing))
        self._check_undefined_data()
        self.import_numbers = {name: index for index, name in enumerate(self.import_order)}
        for index, function in enumerate(self.functions):
            function.index = len(self.import_order) + index
        image = self._lay_out_data()
        imports = [
            text("env") + text(name) + bytes([EXTERNAL_FUNCTION]) + uleb(self._type_number(self.imports[name]))
            for name in self.import_order
        ]
        declared = vector([uleb(self._type_number(function.signature)) for function in self.functions])
        bodies: list[bytes] = []
        for function in self.functions:
            body = self._final_body(function)
            bodies.append(uleb(len(body)) + body)
        exception_type = -1
        if any(item.uses_exceptions for item in self.inputs):
            exception_type = self._type_number(EXCEPTION_SIGNATURE)
        heap = self.addresses["__heap_base"]
        pages = (heap + initial_heap + PAGE - 1) // PAGE
        out = bytearray(MAGIC)
        out.extend(section(SECTION_TYPE, vector(
            [function_type(params, results) for params, results in self.types])))
        if imports:
            out.extend(section(SECTION_IMPORT, vector(imports)))
        out.extend(section(SECTION_FUNCTION, declared))
        entries = len(self.table) + FIRST_FUNCTION
        out.extend(section(SECTION_TABLE, vector(
            [bytes([FUNCREF, LIMITS_I64_MAX]) + uleb(entries) + uleb(entries)])))
        out.extend(section(SECTION_MEMORY, vector([bytes([LIMITS_I64]) + uleb(pages)])))
        if exception_type >= 0:
            out.extend(section(SECTION_TAG, vector([b"\x00" + uleb(exception_type)])))
        out.extend(section(SECTION_GLOBAL, vector([
            bytes([I64, 1, OP_I64_CONST]) + sleb(self.stack_size) + bytes([OP_END]),
            bytes([I64, 0, OP_I64_CONST]) + sleb(heap) + bytes([OP_END]),
        ])))
        out.extend(section(SECTION_EXPORT, vector(
            [text("memory") + bytes([EXTERNAL_MEMORY, 0]),
             text("__heap_base") + bytes([EXTERNAL_GLOBAL, 1]),
             text("__stack_pointer") + bytes([EXTERNAL_GLOBAL, 0]),
             text("__indirect_function_table") + bytes([EXTERNAL_TABLE, 0])]
            + [text(name) + bytes([EXTERNAL_FUNCTION]) + uleb(function.index) for name, function in exported])))
        if self.table:
            out.extend(section(SECTION_ELEMENT, vector([
                b"\x00" + bytes([OP_I64_CONST]) + sleb(FIRST_FUNCTION) + bytes([OP_END])
                + vector([uleb(self._function_index(target)) for target in self.table])])))
        out.extend(section(SECTION_CODE, vector(bodies)))
        if image:
            out.extend(section(SECTION_DATA, vector(_data_segments(image, self.stack_size))))
        if names:
            out.extend(self._name_section())
        return bytes(out)

    def _check_undefined_data(self) -> None:
        missing: set[str] = set()
        for item in list(self.functions) + list(self.segments):
            owner = item.owner
            if owner is None:
                continue
            for _offset, kind, number, _addend in item.relocations:
                if kind not in RELOCATIONS_WITH_ADDEND:
                    continue
                symbol = owner.symbols[number]
                if (self._definition(symbol) is None and not symbol.weak
                        and symbol.name not in LINKER_ADDRESSES):
                    missing.add(symbol.name)
        if missing:
            raise WasmLinkError("undefined data symbols: " + ", ".join(sorted(missing)))

    def _name_section(self) -> bytes:
        entries = [uleb(index) + text(name) for index, name in enumerate(self.import_order)]
        entries.extend(uleb(function.index) + text(function.name) for function in self.functions)
        payload = vector(entries)
        return custom_section("name", b"\x01" + uleb(len(payload)) + payload)


def _zero(kind: int) -> bytes:
    if kind == I32:
        return bytes([OP_I32_CONST, 0])
    if kind == I64:
        return bytes([OP_I64_CONST, 0])
    if kind == F32:
        return bytes([OP_F32_CONST]) + bytes(4)
    assert kind == F64
    return bytes([OP_F64_CONST]) + bytes(8)


def _conversion(source: int, target: int, name: str) -> bytes:
    if source == target:
        return b""
    if source == I64 and target == I32:
        return bytes([I32_WRAP_I64])
    if source == I32 and target == I64:
        return bytes([I64_EXTEND_I32_U])
    raise WasmLinkError("symbol " + name + " is used with a float where it has an integer")


def _data_segments(image: bytes, base: int) -> list[bytes]:
    """Split the image at long runs of zeros, which memory already holds."""
    out: list[bytes] = []
    gap = bytes(64)
    start = 0
    while start < len(image):
        while start < len(image) and image[start] == 0:
            start += 1
        if start == len(image):
            break
        end = image.find(gap, start)
        if end < 0:
            end = len(image)
            while image[end - 1] == 0:
                end -= 1
        out.append(b"\x00" + bytes([OP_I64_CONST]) + sleb(base + start) + bytes([OP_END])
                   + uleb(end - start) + image[start:end])
        start = end
    return out


def archive_definitions(data: bytes) -> dict[str, tuple[str, bytes]]:
    """Each symbol of a pcc archive with the member that defines it."""
    from .ar import read_members

    out: dict[str, tuple[str, bytes]] = {}
    for name, member in read_members(data):
        for symbol in defined_symbols(member):
            out.setdefault(symbol, (name, member))
    return out


def defined_symbols(data: bytes) -> list[str]:
    """The public functions and data that an object defines."""
    return [symbol.name for symbol in WasmInput(data, "object").symbols
            if symbol.kind in (SYMBOL_FUNCTION, SYMBOL_DATA) and not symbol.undefined and not symbol.local]


def link_wasm64(
    objects: list[tuple[str, bytes]], exports: list[str], *,
    archive: dict[str, tuple[str, bytes]] | None = None, host_functions: frozenset[str] | None = None,
    stack_size: int = DEFAULT_STACK_SIZE, names: bool = True, aliases: dict[str, str] | None = None,
) -> bytes:
    linker = WasmLinker(stack_size)
    for name, data in objects:
        linker.add_object(data, name)
    if archive:
        linker.add_archive(archive)
    if aliases:
        linker.aliases = aliases
    return linker.link(exports, host_functions=host_functions, names=names)
