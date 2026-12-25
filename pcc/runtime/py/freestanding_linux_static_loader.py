"""The dynamic loader of the owned static Linux runtime.

``dlopen`` maps an ELF shared library (ET_DYN) itself. A library's imports
come from the table of names that the program's linker publishes, then from
libraries that were opened with RTLD_GLOBAL. A library that needs another
library, thread-local storage or an indirect function is refused through
``dlerror``, and no external loader is consulted. Files are opened by path;
a name without a slash is not searched for.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_int64, c_ptr, extern
from pcc.unsafe import (
    atomic_cas_i64, atomic_store_i64, calloc, call_void_ptr0, close, cstr, define_global_i64,
    define_global_ptr_null, define_thread_local_i64_block, free, fstat_fields, function_addr,
    global_addr, int_to_ptr, load_i32, load_i64, load_i8, load_ptr, memset, null, open_readonly,
    ptr_add, ptr_is_null, ptr_to_int, read, stack_alloc, store_i64, store_i8, store_ptr,
    syscall6, target_platform_machine,
)

__pcc_freestanding__ = True

mmap = extern("mmap", (c_int64, c_int64, c_int32, c_int32, c_int32, c_int64), c_int64)
munmap = extern("munmap", (c_int64, c_int64), c_int32)
mprotect = extern("mprotect", (c_int64, c_int64, c_int32), c_int32)
atexit = extern("atexit", (c_ptr,), c_int32)

# Whether a message waits for dlerror, then its text.
define_thread_local_i64_block("pcc_library_error", 32)
_ERROR_TEXT = 8
_ERROR_BYTES = 256

# The libraries that are open, newest first, and the thread that works on them.
define_global_ptr_null("pcc_shared_libraries")
define_global_i64("pcc_shared_library_owner", 0)
define_global_i64("pcc_shared_library_depth", 0)
define_global_i64("pcc_shared_library_exit_hook", 0)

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
_HASH = 88
_INITIALIZER = 96
_INITIALIZERS = 104
_INITIALIZER_SIZE = 112
_FINALIZER = 120
_FINALIZERS = 128
_FINALIZER_SIZE = 136
_FINISHED = 144
_RECORD_SIZE = 152

_PAGE = 4096
_HEAD_SIZE = 4096   # the ELF header and the program headers must fit in it
_PROGRAM_HEADER = 56
_RELOCATION = 24
_SYMBOL = 24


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


@c_abi_export("pcc_linux_library__definition")
def _definition(library: c_ptr, name: c_ptr) -> c_ptr:
    """The symbol by which the library defines a name, or NULL."""
    value: i64 = 0
    index: i64 = 0
    while load_i8(name, index) != 0:
        value = (value << 4) + (load_i8(name, index) & 255)
        top: i64 = value & 4026531840
        value = (value ^ (top >> 24)) & (4294967295 - top)
        index = index + 1
    table = load_ptr(library, _HASH)
    buckets: i64 = _u32(table, 0)
    count: i64 = _u32(table, 4)
    current: i64 = _u32(table, 8 + value % buckets * 4)
    left: i64 = count
    while current != 0 and current < count and left > 0:
        symbol = ptr_add(load_ptr(library, _SYMBOLS), current * _SYMBOL)
        text: i64 = _u32(symbol, 0)
        kind: i64 = load_i8(symbol, 4) & 15
        binding: i64 = load_i8(symbol, 4) >> 4 & 15
        if (_u16(symbol, 6) != 0 and (binding == 1 or binding == 2) and kind < 4
                and text < load_i64(library, _STRING_SIZE)
                and _same(ptr_add(load_ptr(library, _STRINGS), text), name)):
            return symbol
        current = _u32(table, 8 + (buckets + current) * 4)
        left = left - 1
    return null()


@c_abi_export("pcc_linux_library__address")
def _address(library: c_ptr, symbol: c_ptr) -> i64:
    if _u16(symbol, 6) == 65521:  # SHN_ABS
        return load_i64(symbol, 8)
    return load_i64(library, _BASE) + load_i64(symbol, 8)


@c_abi_export("pcc_linux_library__shared_name")
def _shared_name(name: c_ptr) -> i64:
    """The address the program or an RTLD_GLOBAL library gives a name, or -1."""
    table = global_addr("__pcc_elf_host_exports")
    index: i64 = 0
    while index < load_i64(table, 8):
        if _same(load_ptr(table, 16 + index * 16), name):
            return load_i64(table, 24 + index * 16)
        index = index + 1
    library = load_ptr(global_addr("pcc_shared_libraries"), 0)
    while not ptr_is_null(library):
        if load_i64(library, _GLOBAL):
            symbol = _definition(library, name)
            if not ptr_is_null(symbol):
                return _address(library, symbol)
        library = load_ptr(library, _NEXT)
    return -1


@c_abi_export("pcc_linux_library__relocate")
def _relocate(library: c_ptr, head: c_ptr, path: c_ptr, table: i64, size: i64) -> i64:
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
            if (index == 0 or index >= _u32(load_ptr(library, _HASH), 4)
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
                    if load_i8(symbol, 4) >> 4 & 15 != 2:
                        return _fail(path, cstr("undefined symbol"), name)
                    target = 0
            value = value + target
        else:
            return _fail(path, cstr("unsupported relocation"), null())
        store_i64(int_to_ptr(base + place), 0, value)
    return 1


@c_abi_export("pcc_linux_library__link")
def _link(library: c_ptr, head: c_ptr, path: c_ptr) -> i64:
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
    relocations: i64 = 0
    relocation_size: i64 = 0
    slots: i64 = 0
    slot_size: i64 = 0
    needed: i64 = -1
    position: i64 = base + dynamic
    while position <= base + dynamic + dynamic_size - 16:
        tag: i64 = load_i64(int_to_ptr(position), 0)
        value: i64 = load_i64(int_to_ptr(position), 8)
        position = position + 16
        if tag == 0:
            break
        if tag == 1:
            needed = value
        elif tag == 2:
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
        elif tag == 17 or tag == 22 or tag == 36:
            # DT_REL, DT_TEXTREL, DT_RELR
            return _fail(path, cstr("unsupported relocation table"), null())
    if string_size <= 0 or not _covers(head, strings, string_size, 4):
        return _fail(path, cstr("invalid string table"), null())
    if load_i8(int_to_ptr(base + strings), string_size - 1) != 0:
        return _fail(path, cstr("invalid string table"), null())
    store_i64(library, _STRINGS, base + strings)
    store_i64(library, _STRING_SIZE, string_size)
    if needed >= 0:
        if needed >= string_size:
            return _fail(path, cstr("invalid string table"), null())
        return _fail(path, cstr("needs another library, which this runtime does not load"),
                     int_to_ptr(base + strings + needed))
    if names == 0 or not _covers(head, names, 8, 4):
        return _fail(path, cstr("no DT_HASH symbol table"), null())
    buckets: i64 = _u32(int_to_ptr(base + names), 0)
    count: i64 = _u32(int_to_ptr(base + names), 4)
    if (buckets == 0 or not _covers(head, names, 8 + (buckets + count) * 4, 4)
            or not _covers(head, symbols, count * _SYMBOL, 4)):
        return _fail(path, cstr("invalid symbol table"), null())
    store_i64(library, _HASH, base + names)
    store_i64(library, _SYMBOLS, base + symbols)
    index = _INITIALIZERS
    while index <= _FINALIZERS:
        value = load_i64(library, index)
        size: i64 = load_i64(library, index + 8)
        if size % 8 != 0 or size and not _covers(head, value, size, 4):
            return _fail(path, cstr("invalid constructor table"), null())
        store_i64(library, index, base + value)
        index = index + _FINALIZERS - _INITIALIZERS
    if not _relocate(library, head, path, relocations, relocation_size):
        return 0
    if not _relocate(library, head, path, slots, slot_size):
        return 0
    sealed = sealed // _PAGE * _PAGE
    sealed_end = sealed_end // _PAGE * _PAGE
    if sealed_end > sealed:
        if mprotect(base + sealed, sealed_end - sealed, 1) != 0:
            return _fail(path, cstr("cannot protect its data"), null())
    return 1


@c_abi_export("pcc_linux_library__discard")
def _discard(library: c_ptr) -> None:
    if load_i64(library, _MAPPING_SIZE):
        munmap(load_i64(library, _MAPPING), load_i64(library, _MAPPING_SIZE))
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


@c_abi_export("pcc_linux_library__open")
def _open(path: c_ptr, flags: i64) -> c_ptr:
    index: i64 = 0
    while load_i8(path, index) != 0 and load_i8(path, index) != 47:
        index = index + 1
    if load_i8(path, index) == 0:
        _fail(path, cstr("library names are not searched for; open it by its path"), null())
        return null()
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
    if ptr_is_null(reason):
        linked = _link(library, head, path)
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
    index = 0
    while index < load_i64(library, _INITIALIZER_SIZE):
        call_void_ptr0(load_ptr(load_ptr(library, _INITIALIZERS), index))
        index = index + 8
    return library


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
