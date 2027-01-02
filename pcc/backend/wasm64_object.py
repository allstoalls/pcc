"""One pcc IR module as a relocatable WebAssembly object for wasm64.

The object follows the tool-conventions "Linking.md" format: undefined
functions, the memory, the stack pointer and the function table are imports of
``env``, and the ``linking`` and ``reloc.*`` custom sections name every symbol
and every field the linker has to fill in.
"""

from __future__ import annotations

import re

from . import BackendUnavailable
from .definition_linkage import function_definition_linkage, has_weak_data_linkage
from .self_backend_ir import GlobalDef, ParsedModule, TypeDesc, _align_to
from .self_backend_literals import const_int_from_value, fp_bitcast_initializer_bits, struct_literal
from .self_backend_parse import (
    decode_global_name, decode_llvm_c_string, decode_value_token, extract_leading_type_token,
    parse_constant_gep, parse_ir_type, split_top_level, strip_typed_initializer,
)
from .wasm64_encode import (
    EXCEPTION_SIGNATURE, EXTERNAL_FUNCTION, EXTERNAL_GLOBAL, EXTERNAL_MEMORY, EXTERNAL_TABLE, FLAG_HIDDEN, FLAG_LOCAL,
    FLAG_UNDEFINED, FLAG_WEAK, FUNCREF, FUNCTION_TABLE, I32, I64, I64_BINARY, LIMITS_I64,
    LINKING_INIT_FUNCS, LINKING_SEGMENT_INFO, LINKING_SYMBOL_TABLE, LINKING_VERSION, MAGIC,
    OP_CALL, OP_DROP, OP_END, OP_I64_CONST, OP_LOCAL_GET, OP_LOCAL_SET, R_FUNCTION_INDEX_LEB,
    R_MEMORY_ADDR_I64, R_TABLE_INDEX_I64, R_TABLE_INDEX_SLEB64, R_TYPE_INDEX_LEB, RELOCATIONS_WITH_ADDEND, SECTION_CODE, SECTION_DATA,
    SECTION_FUNCTION, SECTION_IMPORT, SECTION_TAG, SECTION_TYPE, STACK_POINTER, SYMBOL_DATA, SYMBOL_FUNCTION,
    SYMBOL_GLOBAL, SYMBOL_TABLE, custom_section, function_type, local_declarations, padded_sleb,
    padded_uleb, section, sleb, text, uleb, vector,
)
from .wasm64_select import UMULH_HELPER, FunctionCode, FunctionEmitter, takes_variadic_arguments
from .wasm64_types import TypeLayouts
from .wide_float import encode_float_bits, float_bytes

Signature = tuple[tuple[int, ...], tuple[int, ...]]

_ZERO_TEXT = frozenset(("null", "poison", "undef", "false", "zeroinitializer"))
_DECLARED_GLOBAL = re.compile(r'^@(?P<name>"[^"]+"|[^\s=]+)\s*=\s*(?P<prefix>[^@]*?)\b(?:global|constant)\b')


class DataImage:
    """The bytes of one global and the addresses stored in them."""

    def __init__(self, size: int) -> None:
        self.data = bytearray(size)
        self.relocations: list[tuple[int, int, str, int]] = []


class DataSymbol:
    def __init__(self, name: str, image: DataImage, alignment: int, flags: int) -> None:
        self.name = name
        self.image = image
        self.alignment = alignment
        self.flags = flags


def _umulh_code() -> FunctionCode:
    """High 64 bits of an unsigned product, from four 32-bit products."""
    get, put = OP_LOCAL_GET, OP_LOCAL_SET
    add, mul = I64_BINARY["add"], I64_BINARY["mul"]
    both, right = I64_BINARY["and"], I64_BINARY["lshr"]
    low = bytes([OP_I64_CONST]) + sleb(0xFFFFFFFF) + bytes([both])
    high = bytes([OP_I64_CONST, 32, right])
    a, b, a_low, a_high, b_low, b_high, middle, carry = range(8)
    code = local_declarations([I64] * 6)
    code += bytes([get, a]) + low + bytes([put, a_low, get, a]) + high + bytes([put, a_high])
    code += bytes([get, b]) + low + bytes([put, b_low, get, b]) + high + bytes([put, b_high])
    code += bytes([get, a_high, get, b_low, mul, get, a_low, get, b_low, mul]) + high + bytes([add, put, middle])
    code += bytes([get, a_low, get, b_high, mul, get, middle]) + low + bytes([add, put, carry])
    code += bytes([get, a_high, get, b_high, mul, get, middle]) + high + bytes([add, get, carry]) + high
    code += bytes([add, OP_END])
    return FunctionCode(code, [])


class ObjectBuilder:
    """Collects the functions, data and references of one module."""

    def __init__(self, module: ParsedModule, ir_text: str) -> None:
        self.context = module.type_context
        self.layouts = TypeLayouts()
        self.types: list[Signature] = []
        self.type_numbers: dict[Signature, int] = {}
        self.type_keys: dict[str, int] = {}
        self.signatures: dict[str, Signature] = {}
        self.declared: dict[str, Signature | None] = {}
        self.variadic: set[str] = set()
        self.weak_references: set[str] = set()
        self.uses_exceptions = False
        self.imported: dict[str, Signature] = {}
        self.bodies: list[tuple[str, Signature, FunctionCode, int]] = []
        self.helpers: dict[str, bool] = {}
        self.data: list[DataSymbol] = []
        self.defined_data: set[str] = set()
        self.undefined_data: dict[str, int] = {}
        self.constants: dict[tuple[str, str], str] = {}
        self.constructors: list[tuple[int, str]] = []
        self.destructors: list[tuple[int, str]] = []
        self.functions = module.functions
        self.globals = module.globals_
        for func in self.functions:
            variadic = takes_variadic_arguments(func)
            if variadic:
                self.variadic.add(func.name)
            self.signatures[func.name] = self.layouts.signature(
                func.ret_type, [arg.type for arg in func.args], variadic,
            )
        self._read_declarations(ir_text)

    # What a function emitter asks for

    def type_number(self, signature: Signature) -> int:
        number = self.type_numbers.get(signature)
        if number is None:
            number = len(self.types)
            self.types.append(signature)
            self.type_numbers[signature] = number
        return number

    def type_key(self, signature: Signature) -> str:
        number = self.type_number(signature)
        key = "type:" + str(number)
        self.type_keys[key] = number
        return key

    def is_function(self, name: str) -> bool:
        if name in self.defined_data:
            return False
        return name in self.signatures or name in self.declared or name in self.imported or name in self.helpers

    def is_variadic(self, name: str) -> bool:
        return name in self.variadic

    def defines_function(self, name: str) -> bool:
        return name in self.signatures

    def function_signature(self, name: str, wanted: Signature) -> Signature:
        """The type of a called function; the first caller settles an unknown one."""
        known = self.signatures.get(name) or self.imported.get(name)
        if known is None:
            known = self.declared.get(name) or wanted
            self.imported[name] = known
        return known

    def use_helper(self, name: str) -> None:
        self.helpers[name] = True

    def use_data(self, name: str) -> None:
        if name not in self.defined_data:
            self.undefined_data.setdefault(name, FLAG_WEAK if name in self.weak_references else 0)

    def constant_symbol(self, type_desc: TypeDesc, value: str) -> str:
        key = (type_desc.describe() + ":" + str(type_desc.slot_size), value)
        name = self.constants.get(key)
        if name is None:
            name = ".Lconstant." + str(len(self.constants))
            self.constants[key] = name
            image = DataImage(type_desc.slot_size)
            self._fill(image, type_desc, value, 0, name)
            self.data.append(DataSymbol(name, image, max(1, type_desc.align), FLAG_LOCAL))
            self.defined_data.add(name)
        return name

    # Declarations

    def _read_declarations(self, ir_text: str) -> None:
        for line in ir_text.splitlines():
            if line.startswith("declare "):
                self._read_function_declaration(line)
            elif line.startswith("@"):
                match = _DECLARED_GLOBAL.match(line)
                if match is None:
                    if re.match(r"^@\S+\s*=.*\b(?:alias|ifunc)\b", line):
                        raise BackendUnavailable("wasm64 self backend: symbol aliases are unsupported: " + line[:120])
                    continue
                if "extern_weak" in match.group("prefix").split():
                    self.weak_references.add(decode_global_name("@" + match.group("name")))

    def _read_function_declaration(self, line: str) -> None:
        start = line.find("@")
        opening = line.find("(", start)
        if start < 0 or opening < 0:
            raise BackendUnavailable("wasm64 self backend: malformed declaration " + line[:120])
        name = decode_global_name(line[start:opening])
        if name.startswith("llvm.") or name in self.signatures:
            return
        depth = 0
        closing = opening
        while closing < len(line):
            if line[closing] == "(":
                depth += 1
            elif line[closing] == ")":
                depth -= 1
                if depth == 0:
                    break
            closing += 1
        prefix = line[len("declare "):start].strip()
        if "extern_weak" in prefix.split():
            self.weak_references.add(name)
        self.declared[name] = None
        try:
            ret_type = self._result_type(prefix)
            args: list[TypeDesc] = []
            variadic = False
            body = line[opening + 1:closing].strip()
            for item in split_top_level(body) if body else []:
                if item.strip() == "...":
                    variadic = True
                    continue
                type_text, _rest = extract_leading_type_token(item.strip(), type_context=self.context)
                args.append(parse_ir_type(type_text, type_context=self.context))
            if variadic and not args:
                # No prototype: the first call settles the type.
                return
            self.declared[name] = self.layouts.signature(ret_type, args, variadic)
        except BackendUnavailable:
            # Only a use needs the type, and a call then supplies its own.
            self.declared[name] = None

    def _result_type(self, prefix: str) -> TypeDesc:
        """The type after the linkage, visibility and attribute words."""
        rest = prefix
        while rest:
            try:
                type_text, tail = extract_leading_type_token(rest, type_context=self.context)
                if not tail.strip():
                    return parse_ir_type(type_text, type_context=self.context)
            except BackendUnavailable:
                pass
            pieces = rest.split(None, 1)
            if len(pieces) != 2:
                break
            rest = pieces[1]
        raise BackendUnavailable("unknown result type " + prefix)

    # Data

    def _address(self, image: DataImage, offset: int, name: str, addend: int, owner: str) -> None:
        if self.is_function(name):
            if addend:
                raise BackendUnavailable("wasm64 self backend: @" + owner + " points inside a function")
            image.relocations.append((offset, R_TABLE_INDEX_I64, name, 0))
            return
        self.use_data(name)
        image.relocations.append((offset, R_MEMORY_ADDR_I64, name, addend))

    def _fill(self, image: DataImage, type_desc: TypeDesc, value: str, offset: int, owner: str) -> None:
        value = value.strip()
        if value in _ZERO_TEXT:
            return
        if type_desc.is_array:
            element = type_desc.elem
            assert element is not None
            if value.startswith('c"'):
                data = decode_llvm_c_string(value)
                if len(data) != type_desc.count or element.width != 8:
                    raise BackendUnavailable("wasm64 self backend: string of the wrong size in @" + owner)
                image.data[offset:offset + len(data)] = data
                return
            if value[:1] not in "[<":
                raise BackendUnavailable("wasm64 self backend: array initializer " + value[:80] + " in @" + owner)
            body = value[1:-1].strip()
            items = split_top_level(body) if body else []
            if len(items) != type_desc.count:
                raise BackendUnavailable("wasm64 self backend: array of the wrong length in @" + owner)
            stride = _align_to(element.slot_size, element.align)
            for index, item in enumerate(items):
                self._fill(image, element, strip_typed_initializer(item, type_context=self.context),
                           offset + index * stride, owner)
            return
        if type_desc.is_struct:
            value = struct_literal(value)
            if not value.startswith("{"):
                raise BackendUnavailable("wasm64 self backend: record initializer " + value[:80] + " in @" + owner)
            body = value[1:-1].strip()
            items = split_top_level(body) if body else []
            if len(items) != len(type_desc.fields):
                raise BackendUnavailable("wasm64 self backend: record of the wrong length in @" + owner)
            for index, item in enumerate(items):
                self._fill(image, type_desc.fields[index], strip_typed_initializer(item, type_context=self.context),
                           offset + type_desc.field_offset(index), owner)
            return
        size = type_desc.slot_size
        if type_desc.is_fp:
            pattern = fp_bitcast_initializer_bits(value)
            if pattern is not None and pattern[0] == type_desc.width:
                image.data[offset:offset + pattern[0] // 8] = pattern[1].to_bytes(pattern[0] // 8, "little")
                return
            token = decode_value_token(value, type_context=self.context)
            data = float_bytes(token, 80) if type_desc.width == 80 else encode_float_bits(
                token, type_desc.width).to_bytes(type_desc.width // 8, "little")
            image.data[offset:offset + len(data)] = data
            return
        self._fill_word(image, type_desc, value, offset, size, owner)

    def _fill_word(
        self, image: DataImage, type_desc: TypeDesc, value: str, offset: int, size: int, owner: str,
    ) -> None:
        token = value
        if not token.startswith(("gep0:", "gepconst:", "inttoptrconst:")):
            if token.startswith("getelementptr"):
                name, addend = parse_constant_gep(token, type_context=self.context)
                self._address(image, offset, name, addend, owner)
                return
            token = decode_value_token(token, type_context=self.context)
        if token.startswith("ptrtointconst:"):
            token = token.split(":", 1)[1]
        if token.startswith("inttoptrconst:"):
            token = token.split(":", 1)[1]
        number = 0 if token in _ZERO_TEXT else const_int_from_value(token)
        if number is not None:
            number &= (1 << (size * 8)) - 1
            image.data[offset:offset + size] = number.to_bytes(size, "little")
            return
        if size != 8:
            raise BackendUnavailable("wasm64 self backend: narrow address in @" + owner)
        if token.startswith("@"):
            self._address(image, offset, token[1:], 0, owner)
        elif token.startswith("gep0:"):
            self._address(image, offset, token[len("gep0:"):], 0, owner)
        elif token.startswith("gepconst:"):
            name, addend = token[len("gepconst:"):].rsplit(":", 1)
            self._address(image, offset, name, int(addend), owner)
        else:
            raise BackendUnavailable("wasm64 self backend: initializer " + value[:80] + " in @" + owner)

    def _add_global(self, global_: GlobalDef) -> None:
        if global_.name == "llvm.global_ctors":
            self.constructors.extend(self._priority_list(global_))
            return
        if global_.name == "llvm.global_dtors":
            self.destructors.extend(self._priority_list(global_))
            return
        if global_.name.startswith("llvm."):
            if global_.name in ("llvm.used", "llvm.compiler.used"):
                return
            raise BackendUnavailable("wasm64 self backend: special global @" + global_.name)
        if not global_.initializer:
            # An external thread-local declaration; one thread, so plain data.
            return
        image = DataImage(global_.type.slot_size)
        self._fill(image, global_.type, global_.initializer, 0, global_.name)
        words = global_.ir_prefix.split()
        flags = 0
        if global_.is_internal:
            flags = FLAG_LOCAL
        elif "common" in words or has_weak_data_linkage(global_.ir_prefix):
            flags = FLAG_WEAK
        if "hidden" in words:
            flags |= FLAG_HIDDEN
        alignment = global_.alignment or global_.type.align
        self.data.append(DataSymbol(global_.name, image, max(1, alignment), flags))

    def _priority_list(self, global_: GlobalDef) -> list[tuple[int, str]]:
        out: list[tuple[int, str]] = []
        body = global_.initializer.strip()
        if body in _ZERO_TEXT:
            return out
        for item in split_top_level(body[1:-1].strip()):
            fields = split_top_level(strip_typed_initializer(item, type_context=self.context).strip()[1:-1])
            priority = const_int_from_value(strip_typed_initializer(fields[0], type_context=self.context).strip())
            target = strip_typed_initializer(fields[1], type_context=self.context).strip()
            if priority is None or not target.startswith("@"):
                raise BackendUnavailable("wasm64 self backend: malformed constructor list")
            out.append((priority, decode_global_name(target)))
        return out

    def _register_destructors(self) -> None:
        """Pass the destructors to atexit from the first constructor.

        The format has no destructor list. atexit runs its functions last
        registered first, so the ones that run last are registered first,
        and all of them run after what the program itself registers.
        """
        code = bytearray(local_declarations([]))
        relocations: list[tuple[int, int, str, int]] = []
        atexit = ((I64,), (I32,))
        actual = self.function_signature("atexit", atexit)
        if actual != atexit:
            raise BackendUnavailable("wasm64 self backend: destructors need the C library's atexit")
        for _priority, name in sorted(self.destructors, key=lambda entry: entry[0]):
            code.append(OP_I64_CONST)
            relocations.append((len(code), R_TABLE_INDEX_SLEB64, name, 0))
            code.extend(padded_sleb(0, 10))
            code.append(OP_CALL)
            relocations.append((len(code), R_FUNCTION_INDEX_LEB, "atexit", 0))
            code.extend(padded_uleb(0, 5))
            code.append(OP_DROP)
        code.append(OP_END)
        register = ".register_destructors"
        self.bodies.append((register, ((), ()), FunctionCode(bytes(code), relocations), FLAG_LOCAL))
        self.type_number(((), ()))
        self.constructors.insert(0, (0, register))

    # Whole module

    def build(self) -> bytes:
        for global_ in self.globals:
            if global_.initializer and not global_.name.startswith("llvm."):
                self.defined_data.add(global_.name)
        for global_ in self.globals:
            self._add_global(global_)
        for func in self.functions:
            linkage = function_definition_linkage(func)
            flags = {"internal": FLAG_LOCAL, "external_odr": FLAG_WEAK}.get(linkage, 0)
            code = FunctionEmitter(self, func).emit()
            self.bodies.append((func.name, self.signatures[func.name], code, flags))
            self.type_number(self.signatures[func.name])
        if UMULH_HELPER in self.helpers:
            signature = ((I64, I64), (I64,))
            self.bodies.append((UMULH_HELPER, signature, _umulh_code(), FLAG_WEAK | FLAG_HIDDEN))
            self.type_number(signature)
        if self.destructors:
            self._register_destructors()
        if self.uses_exceptions:
            self.type_number(EXCEPTION_SIGNATURE)
        return self._encode()

    def _encode(self) -> bytes:
        used_functions: set[str] = set()
        uses_table = False
        for _name, _signature, code, _flags in self.bodies:
            for _offset, _kind, symbol, _addend in code.relocations:
                used_functions.add(symbol)
                uses_table = uses_table or symbol == FUNCTION_TABLE
        for data in self.data:
            for _offset, _kind, symbol, _addend in data.image.relocations:
                used_functions.add(symbol)
        for _priority, name in self.constructors:
            used_functions.add(name)
        defined = {name for name, _signature, _code, _flags in self.bodies}
        for name in used_functions:
            if name in defined or name in self.defined_data or name in self.imported:
                continue
            if name in self.declared:
                self.imported[name] = self.declared[name] or ((), ())
        imports: list[bytes] = [
            text("env") + text("__linear_memory") + bytes([EXTERNAL_MEMORY, LIMITS_I64]) + uleb(0),
            text("env") + text(STACK_POINTER) + bytes([EXTERNAL_GLOBAL, I64, 1]),
        ]
        symbols: list[bytes] = []
        numbers: dict[str, int] = {}
        imported = [name for name in self.imported if name in used_functions and name not in defined]
        for index, name in enumerate(imported):
            number = self.type_number(self.imported[name])
            imports.append(text("env") + text(name) + bytes([EXTERNAL_FUNCTION]) + uleb(number))
            flags = FLAG_UNDEFINED | (FLAG_WEAK if name in self.weak_references else 0)
            numbers[name] = len(symbols)
            symbols.append(bytes([SYMBOL_FUNCTION]) + uleb(flags) + uleb(index))
        for index, (name, _signature, _code, flags) in enumerate(self.bodies):
            numbers[name] = len(symbols)
            symbols.append(bytes([SYMBOL_FUNCTION]) + uleb(flags) + uleb(len(imported) + index) + text(name))
        for index, data in enumerate(self.data):
            numbers[data.name] = len(symbols)
            symbols.append(bytes([SYMBOL_DATA]) + uleb(data.flags) + text(data.name) + uleb(index)
                           + uleb(0) + uleb(len(data.image.data)))
        for name, flags in self.undefined_data.items():
            if name in numbers:
                continue
            numbers[name] = len(symbols)
            symbols.append(bytes([SYMBOL_DATA]) + uleb(FLAG_UNDEFINED | flags) + text(name))
        numbers[STACK_POINTER] = len(symbols)
        symbols.append(bytes([SYMBOL_GLOBAL]) + uleb(FLAG_UNDEFINED) + uleb(0))
        if uses_table:
            imports.append(text("env") + text(FUNCTION_TABLE)
                           + bytes([EXTERNAL_TABLE, FUNCREF, LIMITS_I64]) + uleb(0))
            numbers[FUNCTION_TABLE] = len(symbols)
            symbols.append(bytes([SYMBOL_TABLE]) + uleb(FLAG_UNDEFINED) + uleb(0))
        code_payload, code_relocations = self._code(numbers)
        data_payload, data_relocations = self._data(numbers)
        out = bytearray(MAGIC)
        sections = 0
        out.extend(section(SECTION_TYPE, vector([function_type(params, results) for params, results in self.types])))
        out.extend(section(SECTION_IMPORT, vector(imports)))
        sections = 2
        code_index = data_index = 0
        if self.bodies:
            out.extend(section(SECTION_FUNCTION, vector(
                [uleb(self.type_number(signature)) for _name, signature, _code, _flags in self.bodies])))
            if self.uses_exceptions:
                out.extend(section(SECTION_TAG, vector([b"\x00" + uleb(self.type_number(EXCEPTION_SIGNATURE))])))
                sections += 1
            out.extend(section(SECTION_CODE, code_payload))
            code_index = sections + 1
            sections += 2
        if self.data:
            out.extend(section(SECTION_DATA, data_payload))
            data_index = sections
            sections += 1
        out.extend(custom_section("linking", self._linking(symbols, numbers)))
        if code_relocations:
            out.extend(custom_section("reloc.CODE", uleb(code_index) + vector(code_relocations)))
        if data_relocations:
            out.extend(custom_section("reloc.DATA", uleb(data_index) + vector(data_relocations)))
        return bytes(out)

    def _relocation(self, numbers: dict[str, int], kind: int, offset: int, symbol: str, addend: int) -> bytes:
        target = self.type_keys[symbol] if kind == R_TYPE_INDEX_LEB else numbers[symbol]
        record = bytes([kind]) + uleb(offset) + uleb(target)
        return record + sleb(addend) if kind in RELOCATIONS_WITH_ADDEND else record

    def _code(self, numbers: dict[str, int]) -> tuple[bytes, list[bytes]]:
        payload = bytearray(uleb(len(self.bodies)))
        relocations: list[bytes] = []
        for _name, _signature, code, _flags in self.bodies:
            payload.extend(uleb(len(code.body)))
            start = len(payload)
            for offset, kind, symbol, addend in code.relocations:
                relocations.append(self._relocation(numbers, kind, start + offset, symbol, addend))
            payload.extend(code.body)
        return bytes(payload), relocations

    def _data(self, numbers: dict[str, int]) -> tuple[bytes, list[bytes]]:
        payload = bytearray(uleb(len(self.data)))
        relocations: list[bytes] = []
        for data in self.data:
            # The linker assigns the address; an object's segments start at 0.
            payload.extend(b"\x00" + bytes([OP_I64_CONST]) + sleb(0) + bytes([OP_END]))
            payload.extend(uleb(len(data.image.data)))
            start = len(payload)
            for offset, kind, symbol, addend in sorted(data.image.relocations):
                relocations.append(self._relocation(numbers, kind, start + offset, symbol, addend))
            payload.extend(data.image.data)
        return bytes(payload), relocations

    def _linking(self, symbols: list[bytes], numbers: dict[str, int]) -> bytes:
        out = bytearray(uleb(LINKING_VERSION))
        if self.data:
            segments = []
            for data in self.data:
                zero = not data.image.relocations and not any(data.image.data)
                prefix = ".bss." if zero else ".data."
                segments.append(text(prefix + data.name) + uleb(data.alignment.bit_length() - 1) + uleb(0))
            payload = vector(segments)
            out.extend(bytes([LINKING_SEGMENT_INFO]) + uleb(len(payload)) + payload)
        if self.constructors:
            payload = vector([uleb(priority) + uleb(numbers[name]) for priority, name in self.constructors])
            out.extend(bytes([LINKING_INIT_FUNCS]) + uleb(len(payload)) + payload)
        payload = vector(symbols)
        out.extend(bytes([LINKING_SYMBOL_TABLE]) + uleb(len(payload)) + payload)
        return bytes(out)


def emit_wasm64_object(module: ParsedModule, ir_text: str) -> bytes:
    """Encode one parsed module; ``ir_text`` supplies the declarations."""
    return ObjectBuilder(module, ir_text).build()

