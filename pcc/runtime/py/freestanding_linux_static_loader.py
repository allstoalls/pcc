"""The dynamic loader of the owned static Linux runtime.

``dlopen`` maps an ELF shared library (ET_DYN) itself. A library's imports
come from the table of names that the program's linker publishes, then from
libraries that were opened with RTLD_GLOBAL. That table is the program's C
library, so it also stands for the host's: a library that was linked with
libc.so.6 uses the owned one. On ARM the host's loader belongs to it too,
which has the value that every library's stack guards are compared with.
RTLD_NOW refuses a library when a name is missing; RTLD_LAZY lets it open
and ends the program where the missing function is called. A library that
needs any other library, thread-local storage or an indirect function is
refused through ``dlerror``. No external loader is consulted.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_int64, c_ptr, extern
from pcc.unsafe import (
    atomic_cas_i64, atomic_store_i64, calloc, call_void_ptr0, close, cstr, define_global_i64,
    define_global_ptr_null, define_thread_local_i64_block, free, fstat_fields, function_addr,
    global_addr, int_to_ptr, load_i32, load_i64, load_i8, load_ptr, memset, null, open_readonly,
    process_exit, ptr_add, ptr_is_null, ptr_to_int, read, stack_alloc, store_i32, store_i64,
    store_i8, store_ptr, strlen, syscall6, target_platform_machine, write,
)

__pcc_freestanding__ = True

mmap = extern("mmap", (c_int64, c_int64, c_int32, c_int32, c_int32, c_int64), c_int64)
munmap = extern("munmap", (c_int64, c_int64), c_int32)
mprotect = extern("mprotect", (c_int64, c_int64, c_int32), c_int32)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
atexit = extern("atexit", (c_ptr,), c_int32)
atfork_forget = extern("pcc_c_atfork_forget", (c_int64, c_int64), c_void)

# Whether a message waits for dlerror, then its text.
define_thread_local_i64_block("pcc_library_error", 32)
_ERROR_TEXT = 8
_ERROR_BYTES = 256

# The libraries that are open, newest first, and the thread that works on them.
define_global_ptr_null("pcc_shared_libraries")
define_global_i64("pcc_shared_library_owner", 0)
define_global_i64("pcc_shared_library_depth", 0)
define_global_i64("pcc_shared_library_exit_hook", 0)
# The value of stack guards on ARM; x86-64 keeps it beside the thread pointer.
define_global_i64("__stack_chk_guard", 0)

# One open library. Every address in the record lies inside its mapping.
_NEXT = 0
_REFERENCES = 8
_DEVICE = 16
_INODE = 24
_GLOBAL = 32
_MAPPING = 40
_MAPPING_SIZE = 48
_BASE = 56          # what the file's addresses are relative to
_SYMBOLS = 64
_STRINGS = 72
_STRING_SIZE = 80
_HASH = 88          # DT_HASH, or NULL when only DT_GNU_HASH is there
_INITIALIZER = 96
_INITIALIZERS = 104
_INITIALIZER_SIZE = 112
_FINALIZER = 120
_FINALIZERS = 128
_FINALIZER_SIZE = 136
_FINISHED = 144
_GNU_HASH = 152
_VERSIONS = 160      # DT_VERSYM: one half word for each symbol, or NULL
_SYMBOL_COUNT = 168
_STUBS = 176         # code for functions that nobody provides, see _absent
_STUB_BYTES = 184
_STUBS_USED = 192
_RECORD_SIZE = 200

_PAGE = 4096
_PATH_SIZE = 4096
_HEAD_SIZE = 4096   # the ELF header and the program headers must fit in it
_PROGRAM_HEADER = 56
_RELOCATION = 24
_SYMBOL = 24
_STUB = 32


@c_abi_export("pcc_linux_library__append")
def _append(position: i64, text: c_ptr) -> i64:
    error = global_addr("pcc_library_error")
    index: i64 = 0
    while position < _ERROR_BYTES - 1 and load_i8(text, index) != 0:
        store_i8(error, position, load_i8(text, index))
        position = position + 1
        index = index + 1
    store_i8(error, position, 0)
    return position


@c_abi_export("pcc_linux_library__fail")
def _fail(subject: c_ptr, reason: c_ptr, detail: c_ptr) -> i64:
    """Leave ``subject: reason: detail`` for this thread's next dlerror."""
    position: i64 = _append(_ERROR_TEXT, subject)
    position = _append(position, cstr(": "))
    position = _append(position, reason)
    if not ptr_is_null(detail):
        position = _append(position, cstr(": "))
        _append(position, detail)
    store_i64(global_addr("pcc_library_error"), 0, 1)
    return 0


@c_abi_export("pcc_linux_library__acquire")
def _acquire() -> None:
    # A constructor may open another library, so the owner can come back. The
    # address of a thread-local variable names the thread.
    me: i64 = ptr_to_int(global_addr("pcc_library_error"))
    owner = global_addr("pcc_shared_library_owner")
    sched_yield: i64 = 124 if load_i8(target_platform_machine(), 0) == 97 else 24
    while 1:
        seen: i64 = atomic_cas_i64(owner, 0, 0, me, "acquire", "relaxed")
        if seen == 0 or seen == me:
            break
        syscall6(sched_yield, 0, 0, 0, 0, 0, 0)
    depth = global_addr("pcc_shared_library_depth")
    store_i64(depth, 0, load_i64(depth, 0) + 1)


@c_abi_export("pcc_linux_library__release")
def _release() -> None:
    depth = global_addr("pcc_shared_library_depth")
    store_i64(depth, 0, load_i64(depth, 0) - 1)
    if load_i64(depth, 0) == 0:
        atomic_store_i64(global_addr("pcc_shared_library_owner"), 0, 0, "release")


@c_abi_export("pcc_linux_library__same")
def _same(left: c_ptr, right: c_ptr) -> i64:
    index: i64 = 0
    while load_i8(left, index) == load_i8(right, index):
        if load_i8(left, index) == 0:
            return 1
        index = index + 1
    return 0


@c_abi_export("pcc_linux_library__u16")
def _u16(data: c_ptr, offset: i64) -> i64:
    return (load_i8(data, offset) & 255) | ((load_i8(data, offset + 1) & 255) << 8)


@c_abi_export("pcc_linux_library__u32")
def _u32(data: c_ptr, offset: i64) -> i64:
    return load_i32(data, offset) & 4294967295


@c_abi_export("pcc_linux_library__covers")
def _covers(head: c_ptr, address: i64, length: i64, flag: i64) -> i64:
    """Whether one loaded segment with this access flag holds the whole range."""
    if address < 0 or length < 0:
        return 0
    index: i64 = 0
    while index < _u16(head, 56):
        row = ptr_add(head, load_i64(head, 32) + index * _PROGRAM_HEADER)
        if _u32(row, 0) == 1 and _u32(row, 4) & flag:
            start: i64 = load_i64(row, 16)
            size: i64 = load_i64(row, 40)
            if address >= start and length <= size and address - start <= size - length:
                return 1
        index = index + 1
    return 0


@c_abi_export("pcc_linux_library__check_head")
def _check_head(head: c_ptr, size: i64) -> c_ptr:
    """The reason to refuse the file, or NULL."""
    if (size < 64 or _u32(head, 0) != 1179403647 or load_i8(head, 4) != 2
            or load_i8(head, 5) != 1 or load_i8(head, 6) != 1):
        return cstr("not a 64-bit little-endian ELF file")
    if _u16(head, 16) != 3:
        return cstr("not a shared library")
    machine: i64 = 183 if load_i8(target_platform_machine(), 0) == 97 else 62
    if _u16(head, 18) != machine:
        return cstr("made for another machine")
    count: i64 = _u16(head, 56)
    table: i64 = load_i64(head, 32)
    if (_u16(head, 54) != _PROGRAM_HEADER or count == 0 or table < 64
            or count * _PROGRAM_HEADER > size or table > size - count * _PROGRAM_HEADER):
        return cstr("invalid program headers")
    return null()


@c_abi_export("pcc_linux_library__map")
def _map(library: c_ptr, head: c_ptr, fd: i64, file_size: i64) -> c_ptr:
    """Map the loaded segments. Return the reason for a failure, or NULL."""
    count: i64 = _u16(head, 56)
    low: i64 = -1
    high: i64 = 0
    index: i64 = 0
    while index < count:
        row = ptr_add(head, load_i64(head, 32) + index * _PROGRAM_HEADER)
        kind: i64 = _u32(row, 0)
        if kind == 7:
            return cstr("thread-local storage in a shared library is not supported")
        if kind == 1:
            flags: i64 = _u32(row, 4)
            offset: i64 = load_i64(row, 8)
            address: i64 = load_i64(row, 16)
            in_file: i64 = load_i64(row, 32)
            size: i64 = load_i64(row, 40)
            if (offset < 0 or address < high or size <= 0 or size > 1099511627776
                    or address > 1099511627776 or in_file < 0 or in_file > size
                    or in_file > file_size or offset > file_size - in_file
                    or (address - offset) % _PAGE != 0
                    or flags & 3 == 3 or in_file < size and not flags & 2):
                return cstr("invalid loaded segment")
            if low < 0:
                low = address // _PAGE * _PAGE
            high = (address + size + _PAGE - 1) // _PAGE * _PAGE
        index = index + 1
    if low < 0:
        return cstr("no loaded segment")
    # Reserve one range first, so that no segment lands on another mapping.
    mapping: i64 = mmap(0, high - low, 0, 34, -1, 0)
    if mapping == -1:
        return cstr("cannot reserve memory")
    store_i64(library, _MAPPING, mapping)
    store_i64(library, _MAPPING_SIZE, high - low)
    base: i64 = mapping - low
    store_i64(library, _BASE, base)
    index = 0
    while index < count:
        row = ptr_add(head, load_i64(head, 32) + index * _PROGRAM_HEADER)
        if _u32(row, 0) == 1:
            flags = _u32(row, 4)
            access: i64 = (flags >> 2 & 1) | (flags & 2) | (flags & 1) << 2
            address = load_i64(row, 16)
            in_file = load_i64(row, 32)
            start: i64 = base + address // _PAGE * _PAGE
            file_end: i64 = base + address + in_file
            page_end: i64 = (file_end + _PAGE - 1) // _PAGE * _PAGE
            end: i64 = (base + address + load_i64(row, 40) + _PAGE - 1) // _PAGE * _PAGE
            if in_file == 0:
                page_end = start
            elif mmap(start, page_end - start, access, 18, fd, load_i64(row, 8) // _PAGE * _PAGE) != start:
                return cstr("cannot map a segment")
            elif load_i64(row, 40) > in_file:
                memset(int_to_ptr(file_end), 0, page_end - file_end)
            if end > page_end and mmap(page_end, end - page_end, access, 50, -1, 0) != page_end:
                return cstr("cannot map zeroed memory")
        index = index + 1
    return null()


@c_abi_export("pcc_linux_library__defines")
def _defines(library: c_ptr, index: i64, name: c_ptr) -> i64:
    """Whether a dynamic symbol is the library's current definition of a name."""
    if index <= 0 or index >= load_i64(library, _SYMBOL_COUNT):
        return 0
    symbol = ptr_add(load_ptr(library, _SYMBOLS), index * _SYMBOL)
    kind: i64 = load_i8(symbol, 4) & 15
    binding: i64 = load_i8(symbol, 4) >> 4 & 15
    if _u16(symbol, 6) == 0 or binding != 1 and binding != 2 or kind > 3:
        return 0
    versions = load_ptr(library, _VERSIONS)
    if not ptr_is_null(versions) and _u16(versions, index * 2) & 32768:
        return 0  # an old version, for programs that were linked with it
    text: i64 = _u32(symbol, 0)
    if text >= load_i64(library, _STRING_SIZE):
        return 0
    return _same(ptr_add(load_ptr(library, _STRINGS), text), name)


@c_abi_export("pcc_linux_library__definition")
def _definition(library: c_ptr, name: c_ptr) -> c_ptr:
    """The symbol by which the library defines a name, or NULL."""
    value: i64 = 0
    gnu_value: i64 = 5381
    position: i64 = 0
    while load_i8(name, position) != 0:
        byte: i64 = load_i8(name, position) & 255
        value = (value << 4) + byte
        top: i64 = value & 4026531840
        value = (value ^ (top >> 24)) & (4294967295 - top)
        gnu_value = (gnu_value * 33 + byte) & 4294967295
        position = position + 1
    table = load_ptr(library, _HASH)
    count: i64 = load_i64(library, _SYMBOL_COUNT)
    index: i64 = 0
    if not ptr_is_null(table):
        buckets: i64 = _u32(table, 0)
        index = _u32(table, 8 + value % buckets * 4)
        left: i64 = count
        while index != 0 and index < count and left > 0:
            if _defines(library, index, name):
                return ptr_add(load_ptr(library, _SYMBOLS), index * _SYMBOL)
            index = _u32(table, 8 + (buckets + index) * 4)
            left = left - 1
        return null()
    table = load_ptr(library, _GNU_HASH)
    buckets = _u32(table, 0)
    first: i64 = _u32(table, 4)
    starts = ptr_add(table, 16 + _u32(table, 8) * 8)
    index = _u32(starts, gnu_value % buckets * 4)
    while index >= first and index < count:
        link: i64 = _u32(starts, (buckets + index - first) * 4)
        if link | 1 == gnu_value | 1 and _defines(library, index, name):
            return ptr_add(load_ptr(library, _SYMBOLS), index * _SYMBOL)
        if link & 1:
            break
        index = index + 1
    return null()


@c_abi_export("pcc_linux_library__gnu_symbol_count")
def _gnu_symbol_count(head: c_ptr, base: i64, table: i64) -> i64:
    """The length of a symbol table that only DT_GNU_HASH describes, or 0."""
    if not _covers(head, table, 16, 4):
        return 0
    words = int_to_ptr(base + table)
    buckets: i64 = _u32(words, 0)
    count: i64 = _u32(words, 4)
    starts: i64 = 16 + _u32(words, 8) * 8
    if buckets == 0 or not _covers(head, table, starts + buckets * 4, 4):
        return 0
    first: i64 = count
    index: i64 = 0
    while index < buckets:
        chain: i64 = _u32(words, starts + index * 4)
        # Chains follow each other, so only the last one has to be walked.
        if chain != 0 and chain < first:
            return 0
        if chain >= count:
            count = chain + 1
        index = index + 1
    while count > first:
        link: i64 = starts + (buckets + count - 1 - first) * 4
        if not _covers(head, table, link + 4, 4):
            return 0
        if _u32(words, link) & 1:
            break
        count = count + 1
    return count


@c_abi_export("pcc_linux_library__address")
def _address(library: c_ptr, symbol: c_ptr) -> i64:
    if _u16(symbol, 6) == 65521:  # SHN_ABS
        return load_i64(symbol, 8)
    return load_i64(library, _BASE) + load_i64(symbol, 8)


@c_abi_export("pcc_linux_library__published")
def _published(name: c_ptr) -> i64:
    """The address the program publishes for a name, or -1."""
    table = global_addr("__pcc_elf_host_exports")
    length: i64 = strlen(name)
    # On a 64-bit machine open64 is open, and so is every large-file name.
    plain: i64 = -1
    if length > 2 and load_i8(name, length - 2) == 54 and load_i8(name, length - 1) == 52:
        plain = length - 2
    found: i64 = -1
    index: i64 = 0
    while index < load_i64(table, 8):
        published = load_ptr(table, 16 + index * 16)
        same: i64 = 0
        while load_i8(published, same) == load_i8(name, same) and same < length:
            same = same + 1
        if load_i8(published, same) == 0:
            if same == length:
                return load_i64(table, 24 + index * 16)
            if same == plain:
                found = load_i64(table, 24 + index * 16)
        index = index + 1
    return found


@c_abi_export("pcc_linux_library__shared_name")
def _shared_name(name: c_ptr) -> i64:
    """The address the program or an RTLD_GLOBAL library gives a name, or -1."""
    published: i64 = _published(name)
    if published != -1:
        return published
    library = load_ptr(global_addr("pcc_shared_libraries"), 0)
    while not ptr_is_null(library):
        if load_i64(library, _GLOBAL):
            symbol = _definition(library, name)
            if not ptr_is_null(symbol):
                return _address(library, symbol)
        library = load_ptr(library, _NEXT)
    return -1


@c_abi_typed_export("pcc_linux_library__called_absent", "void", ("ptr",))
def _called_absent(name: c_ptr) -> None:
    message = cstr("a shared library called an undefined symbol: ")
    write(2, message, strlen(message))
    write(2, name, strlen(name))
    write(2, cstr("\n"), 1)
    process_exit(127)


@c_abi_export("pcc_linux_library__absent")
def _absent(library: c_ptr, name: c_ptr, most: i64) -> i64:
    """Code that ends the program when it is called, by name, or 0.

    RTLD_LAZY lets a library open although a function it may never call is
    missing. most is how many functions the library can ask for.
    """
    if load_i64(library, _STUB_BYTES) == 0:
        size: i64 = (most * _STUB + _PAGE - 1) // _PAGE * _PAGE
        stubs: i64 = mmap(0, size, 3, 34, -1, 0)
        if stubs == -1:
            return 0
        store_i64(library, _STUBS, stubs)
        store_i64(library, _STUB_BYTES, size)
    stub = ptr_add(load_ptr(library, _STUBS), load_i64(library, _STUBS_USED))
    store_i64(library, _STUBS_USED, load_i64(library, _STUBS_USED) + _STUB)
    report = function_addr("pcc_linux_library__called_absent")
    if load_i8(target_platform_machine(), 0) == 97:
        store_i32(stub, 0, 1476395136)  # ldr x0, name
        store_i32(stub, 4, 1476395184)  # ldr x16, report
        store_i32(stub, 8, -702610944)  # br x16
        store_ptr(stub, 16, name)
        store_ptr(stub, 24, report)
    else:
        store_i32(stub, 0, 48968)       # mov rdi, name
        store_ptr(stub, 2, name)
        store_i32(stub, 10, 47176)      # mov rax, report
        store_ptr(stub, 12, report)
        store_i32(stub, 20, 57599)      # jmp rax
    return ptr_to_int(stub)


@c_abi_export("pcc_linux_library__relocate")
def _relocate(library: c_ptr, head: c_ptr, path: c_ptr, table: i64, size: i64, lazy: i64) -> i64:
    """Complete the addresses that one relocation table names."""
    base: i64 = load_i64(library, _BASE)
    if size % _RELOCATION != 0 or size and not _covers(head, table, size, 4):
        return _fail(path, cstr("invalid relocation table"), null())
    relative: i64 = 8
    absolute: i64 = 1
    if load_i8(target_platform_machine(), 0) == 97:
        relative = 1027
        absolute = 257
    position: i64 = base + table
    end: i64 = position + size
    while position < end:
        row = int_to_ptr(position)
        position = position + _RELOCATION
        place: i64 = load_i64(row, 0)
        kind: i64 = _u32(row, 8)
        value: i64 = load_i64(row, 16)
        if kind == 0:
            continue
        if not _covers(head, place, 8, 2):
            return _fail(path, cstr("relocation outside writable data"), null())
        if kind == relative:
            value = value + base
        elif kind == absolute or kind == relative - 1 or kind == relative - 2:
            # An address, a function slot or an address slot of a symbol.
            index: i64 = _u32(row, 12)
            symbol = ptr_add(load_ptr(library, _SYMBOLS), index * _SYMBOL)
            if (index == 0 or index >= load_i64(library, _SYMBOL_COUNT)
                    or _u32(symbol, 0) >= load_i64(library, _STRING_SIZE)):
                return _fail(path, cstr("invalid relocation symbol"), null())
            name = ptr_add(load_ptr(library, _STRINGS), _u32(symbol, 0))
            if load_i8(symbol, 4) & 15 == 6 or load_i8(symbol, 4) & 15 == 10:
                return _fail(path, cstr("unsupported symbol"), name)
            target: i64 = 0
            if _u16(symbol, 6) != 0:
                target = _address(library, symbol)
            else:
                target = _shared_name(name)
                if target == -1:
                    target = 0
                    if load_i8(symbol, 4) >> 4 & 15 != 2:
                        if lazy and kind == relative - 1:
                            target = _absent(library, name, size // _RELOCATION)
                        if target == 0:
                            return _fail(path, cstr("undefined symbol"), name)
            value = value + target
        else:
            return _fail(path, cstr("unsupported relocation"), null())
        store_i64(int_to_ptr(base + place), 0, value)
    return 1


@c_abi_export("pcc_linux_library__is_c_library")
def _is_c_library(name: c_ptr) -> i64:
    """Whether the program itself stands for this library of the host."""
    if (_same(name, cstr("libc.so.6")) or _same(name, cstr("libm.so.6"))
            or _same(name, cstr("libdl.so.2")) or _same(name, cstr("libpthread.so.0"))
            or _same(name, cstr("ld-linux-aarch64.so.1"))):
        return 1
    return 0


@c_abi_export("pcc_linux_library__link")
def _link(library: c_ptr, head: c_ptr, path: c_ptr, lazy: i64) -> i64:
    """Read the dynamic section, apply the relocations and seal the result."""
    base: i64 = load_i64(library, _BASE)
    dynamic: i64 = 0
    dynamic_size: i64 = 0
    sealed: i64 = 0
    sealed_end: i64 = 0
    index: i64 = 0
    while index < _u16(head, 56):
        row = ptr_add(head, load_i64(head, 32) + index * _PROGRAM_HEADER)
        if _u32(row, 0) == 2:
            dynamic = load_i64(row, 16)
            dynamic_size = load_i64(row, 40)
        elif _u32(row, 0) == 1685382482:  # PT_GNU_RELRO
            sealed = load_i64(row, 16)
            sealed_end = sealed + load_i64(row, 40)
            if not _covers(head, sealed, load_i64(row, 40), 2):
                return _fail(path, cstr("invalid read-only data"), null())
        index = index + 1
    if not _covers(head, dynamic, dynamic_size, 4) or dynamic_size < 16:
        return _fail(path, cstr("no dynamic section"), null())
    symbols: i64 = 0
    strings: i64 = 0
    string_size: i64 = 0
    names: i64 = 0
    gnu_names: i64 = 0
    versions: i64 = 0
    relocations: i64 = 0
    relocation_size: i64 = 0
    slots: i64 = 0
    slot_size: i64 = 0
    position: i64 = base + dynamic
    while position <= base + dynamic + dynamic_size - 16:
        tag: i64 = load_i64(int_to_ptr(position), 0)
        value: i64 = load_i64(int_to_ptr(position), 8)
        position = position + 16
        if tag == 0:
            break
        if tag == 2:
            slot_size = value
        elif tag == 4:
            names = value
        elif tag == 5:
            strings = value
        elif tag == 6:
            symbols = value
        elif tag == 7:
            relocations = value
        elif tag == 8:
            relocation_size = value
        elif tag == 10:
            string_size = value
        elif tag == 12:
            store_i64(library, _INITIALIZER, base + value)
        elif tag == 13:
            store_i64(library, _FINALIZER, base + value)
        elif tag == 23:
            slots = value
        elif tag == 25:
            store_i64(library, _INITIALIZERS, value)
        elif tag == 26:
            store_i64(library, _FINALIZERS, value)
        elif tag == 27:
            store_i64(library, _INITIALIZER_SIZE, value)
        elif tag == 28:
            store_i64(library, _FINALIZER_SIZE, value)
        elif tag == 1879047925:  # DT_GNU_HASH
            gnu_names = value
        elif tag == 1879048176:  # DT_VERSYM
            versions = value
        elif tag == 17 or tag == 22 or tag == 36:
            # DT_REL, DT_TEXTREL, DT_RELR
            return _fail(path, cstr("unsupported relocation table"), null())
    if string_size <= 0 or not _covers(head, strings, string_size, 4):
        return _fail(path, cstr("invalid string table"), null())
    if load_i8(int_to_ptr(base + strings), string_size - 1) != 0:
        return _fail(path, cstr("invalid string table"), null())
    store_i64(library, _STRINGS, base + strings)
    store_i64(library, _STRING_SIZE, string_size)
    position = base + dynamic
    while position <= base + dynamic + dynamic_size - 16 and load_i64(int_to_ptr(position), 0) != 0:
        if load_i64(int_to_ptr(position), 0) == 1:  # DT_NEEDED
            value = load_i64(int_to_ptr(position), 8)
            if value < 0 or value >= string_size:
                return _fail(path, cstr("invalid string table"), null())
            if not _is_c_library(int_to_ptr(base + strings + value)):
                return _fail(path, cstr("needs another library, which this runtime does not load"),
                             int_to_ptr(base + strings + value))
        position = position + 16
    count: i64 = 0
    if names != 0 and _covers(head, names, 8, 4):
        count = _u32(int_to_ptr(base + names), 4)
        index = _u32(int_to_ptr(base + names), 0)
        if index == 0 or not _covers(head, names, 8 + (index + count) * 4, 4):
            count = 0
        store_i64(library, _HASH, base + names)
    elif gnu_names != 0:
        count = _gnu_symbol_count(head, base, gnu_names)
        store_i64(library, _GNU_HASH, base + gnu_names)
    if count == 0 or not _covers(head, symbols, count * _SYMBOL, 4):
        return _fail(path, cstr("invalid symbol table"), null())
    store_i64(library, _SYMBOL_COUNT, count)
    if versions != 0:
        if not _covers(head, versions, count * 2, 4):
            return _fail(path, cstr("invalid symbol table"), null())
        store_i64(library, _VERSIONS, base + versions)
    store_i64(library, _SYMBOLS, base + symbols)
    index = _INITIALIZERS
    while index <= _FINALIZERS:
        value = load_i64(library, index)
        size: i64 = load_i64(library, index + 8)
        if size % 8 != 0 or size and not _covers(head, value, size, 4):
            return _fail(path, cstr("invalid constructor table"), null())
        store_i64(library, index, base + value)
        index = index + _FINALIZERS - _INITIALIZERS
    if not _relocate(library, head, path, relocations, relocation_size, 0):
        return 0
    if not _relocate(library, head, path, slots, slot_size, lazy):
        return 0
    if load_i64(library, _STUB_BYTES):
        if mprotect(load_i64(library, _STUBS), load_i64(library, _STUB_BYTES), 5) != 0:
            return _fail(path, cstr("cannot protect its data"), null())
    sealed = sealed // _PAGE * _PAGE
    sealed_end = sealed_end // _PAGE * _PAGE
    if sealed_end > sealed:
        if mprotect(base + sealed, sealed_end - sealed, 1) != 0:
            return _fail(path, cstr("cannot protect its data"), null())
    return 1


@c_abi_export("pcc_linux_library__discard")
def _discard(library: c_ptr) -> None:
    if load_i64(library, _MAPPING_SIZE):
        atfork_forget(load_i64(library, _MAPPING), load_i64(library, _MAPPING_SIZE))
        munmap(load_i64(library, _MAPPING), load_i64(library, _MAPPING_SIZE))
    if load_i64(library, _STUB_BYTES):
        munmap(load_i64(library, _STUBS), load_i64(library, _STUB_BYTES))
    free(library)


@c_abi_export("pcc_linux_library__finish")
def _finish(library: c_ptr) -> None:
    """Run the destructors once, the last constructor's partner first."""
    if load_i64(library, _FINISHED):
        return
    store_i64(library, _FINISHED, 1)
    position: i64 = load_i64(library, _FINALIZER_SIZE) - 8
    while position >= 0:
        call_void_ptr0(load_ptr(load_ptr(library, _FINALIZERS), position))
        position = position - 8
    if load_i64(library, _FINALIZER):
        call_void_ptr0(load_ptr(library, _FINALIZER))


@c_abi_typed_export("pcc_linux_library__finish_all", "void", ())
def _finish_all() -> None:
    _acquire()
    library = load_ptr(global_addr("pcc_shared_libraries"), 0)
    while not ptr_is_null(library):
        _finish(library)
        library = load_ptr(library, _NEXT)
    _release()


@c_abi_export("pcc_linux_library__open_file")
def _open_file(path: c_ptr, flags: i64) -> c_ptr:
    fd: i64 = open_readonly(path)
    if fd < 0:
        _fail(path, cstr("cannot open the file"), null())
        return null()
    fields = stack_alloc(160)
    if fstat_fields(fd, fields) != 0:
        close(fd)
        _fail(path, cstr("cannot read the file"), null())
        return null()
    first = load_ptr(global_addr("pcc_shared_libraries"), 0)
    library = first
    while not ptr_is_null(library):
        if (load_i64(library, _INODE) == load_i64(fields, 8)
                and load_i64(library, _DEVICE) == load_i64(fields, 16)):
            close(fd)
            store_i64(library, _REFERENCES, load_i64(library, _REFERENCES) + 1)
            if flags & 256:
                store_i64(library, _GLOBAL, 1)
            return library
        library = load_ptr(library, _NEXT)
    if flags & 4:  # RTLD_NOLOAD
        close(fd)
        return null()
    library = calloc(1, _RECORD_SIZE)
    head = calloc(1, _HEAD_SIZE)
    if ptr_is_null(library) or ptr_is_null(head):
        free(library)
        free(head)
        close(fd)
        _fail(path, cstr("out of memory"), null())
        return null()
    size: i64 = 0
    amount: i64 = 1
    while size < _HEAD_SIZE and amount != 0:
        amount = read(fd, ptr_add(head, size), _HEAD_SIZE - size)
        if amount > 0:
            size = size + amount
        elif amount != -4:  # EINTR
            break
    reason = _check_head(head, size)
    if ptr_is_null(reason):
        reason = _map(library, head, fd, load_i64(fields, 48))
    close(fd)
    linked: i64 = 0
    guard = global_addr("__stack_chk_guard")
    if load_i64(guard, 0) == 0:
        # Before any code of a library runs. A zero byte in front stops
        # string functions, as in glibc.
        number: i64 = 278 if load_i8(target_platform_machine(), 0) == 97 else 318  # getrandom
        syscall6(number, ptr_to_int(guard), 8, 0, 0, 0, 0)
        store_i8(guard, 0, 0)
    if ptr_is_null(reason):
        linked = _link(library, head, path, 1 - (flags >> 1 & 1))
    else:
        _fail(path, reason, null())
    free(head)
    if not linked:
        _discard(library)
        return null()
    store_i64(library, _REFERENCES, 1)
    store_i64(library, _INODE, load_i64(fields, 8))
    store_i64(library, _DEVICE, load_i64(fields, 16))
    if flags & 256:
        store_i64(library, _GLOBAL, 1)
    store_ptr(library, _NEXT, first)
    store_ptr(global_addr("pcc_shared_libraries"), 0, library)
    if load_i64(global_addr("pcc_shared_library_exit_hook"), 0) == 0:
        store_i64(global_addr("pcc_shared_library_exit_hook"), 0, 1)
        atexit(function_addr("pcc_linux_library__finish_all"))
    if load_i64(library, _INITIALIZER):
        call_void_ptr0(load_ptr(library, _INITIALIZER))
    index: i64 = 0
    while index < load_i64(library, _INITIALIZER_SIZE):
        call_void_ptr0(load_ptr(load_ptr(library, _INITIALIZERS), index))
        index = index + 8
    return library


@c_abi_export("pcc_linux_library__search")
def _search(directories: c_ptr, name: c_ptr, path: c_ptr) -> i64:
    """Write the first existing file of a colon-separated list to path."""
    position: i64 = 0
    while not ptr_is_null(directories) and load_i8(directories, position) != 0:
        length: i64 = 0
        while load_i8(directories, position) != 0 and load_i8(directories, position) != 58:
            if length < _PATH_SIZE - 2:
                store_i8(path, length, load_i8(directories, position))
                length = length + 1
            position = position + 1
        if load_i8(directories, position) == 58:
            position = position + 1
        if length == 0:
            continue
        store_i8(path, length, 47)
        length = length + 1
        index: i64 = 0
        while load_i8(name, index) != 0 and length < _PATH_SIZE - 1:
            store_i8(path, length, load_i8(name, index))
            length = length + 1
            index = index + 1
        store_i8(path, length, 0)
        fd: i64 = open_readonly(path)
        if fd >= 0:
            close(fd)
            return 1
    return 0


@c_abi_export("pcc_linux_library__has_borrowed_rights")
def _has_borrowed_rights() -> i64:
    """Whether a set-user-ID or set-group-ID file gave the process its rights."""
    first: i64 = 174 if load_i8(target_platform_machine(), 0) == 97 else 102  # getuid
    effective: i64 = 175 if first == 174 else 107
    group: i64 = 176 if first == 174 else 104
    effective_group: i64 = 177 if first == 174 else 108
    if (syscall6(first, 0, 0, 0, 0, 0, 0) != syscall6(effective, 0, 0, 0, 0, 0, 0)
            or syscall6(group, 0, 0, 0, 0, 0, 0) != syscall6(effective_group, 0, 0, 0, 0, 0, 0)):
        return 1
    return 0


@c_abi_export("pcc_linux_library__open")
def _open(name: c_ptr, flags: i64) -> c_ptr:
    index: i64 = 0
    while load_i8(name, index) != 0 and load_i8(name, index) != 47:
        index = index + 1
    if load_i8(name, index) != 0:
        return _open_file(name, flags)
    if _is_c_library(name):
        return global_addr("__pcc_elf_host_exports")
    path = stack_alloc(_PATH_SIZE)
    system = cstr("/lib/x86_64-linux-gnu:/usr/lib/x86_64-linux-gnu:/lib64:/usr/lib64:/lib:/usr/lib")
    if load_i8(target_platform_machine(), 0) == 97:
        system = cstr("/lib/aarch64-linux-gnu:/usr/lib/aarch64-linux-gnu:/lib64:/usr/lib64:/lib:/usr/lib")
    chosen = null()
    if not _has_borrowed_rights():
        chosen = pcc_platform_getenv(cstr("LD_LIBRARY_PATH"))
    if _search(chosen, name, path) or _search(system, name, path):
        return _open_file(path, flags)
    _fail(name, cstr("cannot find the library"), null())
    return null()


@c_abi_export("pcc_linux_library__listed")
def _listed(handle: c_ptr) -> i64:
    library = load_ptr(global_addr("pcc_shared_libraries"), 0)
    while not ptr_is_null(library):
        if ptr_to_int(library) == ptr_to_int(handle):
            return 1
        library = load_ptr(library, _NEXT)
    return 0


@c_abi_typed_export("dlopen", "ptr", ("ptr", "i32"))
def dlopen(path: c_ptr, flags: i64) -> c_ptr:
    if ptr_is_null(path):
        # The program itself: the names that its linker published.
        return global_addr("__pcc_elf_host_exports")
    _acquire()
    library = _open(path, flags)
    _release()
    return library


@c_abi_export("dlsym")
def dlsym(handle: c_ptr, symbol: c_ptr) -> c_ptr:
    address: i64 = -1
    _acquire()
    if ptr_is_null(handle) or ptr_to_int(handle) == ptr_to_int(global_addr("__pcc_elf_host_exports")):
        address = _shared_name(symbol)
    elif _listed(handle):
        definition = _definition(handle, symbol)
        if not ptr_is_null(definition):
            address = _address(handle, definition)
    if address == -1:
        _fail(symbol, cstr("undefined symbol"), null())
        address = 0
    _release()
    return int_to_ptr(address)


@c_abi_typed_export("dlclose", "i32", ("ptr",))
def dlclose(handle: c_ptr) -> i64:
    if ptr_to_int(handle) == ptr_to_int(global_addr("__pcc_elf_host_exports")):
        return 0
    status: i64 = 0
    _acquire()
    if not _listed(handle):
        _fail(cstr("dlclose"), cstr("not an open library"), null())
        status = -1
    else:
        references: i64 = load_i64(handle, _REFERENCES) - 1
        store_i64(handle, _REFERENCES, references)
        if references == 0:
            _finish(handle)
            slot = global_addr("pcc_shared_libraries")
            while ptr_to_int(load_ptr(slot, 0)) != ptr_to_int(handle):
                slot = load_ptr(slot, 0)
            store_ptr(slot, 0, load_ptr(handle, _NEXT))
            _discard(handle)
    _release()
    return status


@c_abi_export("dlerror")
def dlerror() -> c_ptr:
    error = global_addr("pcc_library_error")
    if load_i64(error, 0):
        store_i64(error, 0, 0)
        return ptr_add(error, _ERROR_TEXT)
    return null()
