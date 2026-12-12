"""Metal device runtime in freestanding pcc-Python.

The Objective-C runtime and the Metal framework are opened through the
dynamic loader, and every message is a typed C ABI call to ``objc_msgSend``.
There is no Objective-C source, no prebuilt bridge and no external compiler.
Device code is Metal Shading Language text compiled by the operating system
(``newLibraryWithSource:options:error:``).

The language version is always passed explicitly. With no compile options
the default depends on the executable: the simdgroup kernels were accepted from
a clang-built bridge and rejected from a program linked by the owned linker.

C ABI, all exported as ``pcc_metal_device_*``:

  open(context_out) -> status
  close(context) -> status
  set_language_version(context, version) -> status
  set_wait_hooks(context, enter, leave) -> status
  name(context, out, capacity) -> bytes copied
  buffer_create(context, nbytes, buffer_out) -> status
  buffer_wrap(context, pages, nbytes, buffer_out) -> status
  buffer_contents(context, buffer) -> address
  buffer_length(context, buffer) -> bytes
  buffer_release(context, buffer) -> status
  pipeline_create(context, source, function, pipeline_out,
                  diagnostic, diagnostic_capacity) -> status
  pipeline_create_constants(context, source, function, constants,
                            constant_count, pipeline_out,
                            diagnostic, diagnostic_capacity) -> status
  set_math_mode(context, mode) -> status
  pipeline_limits(context, pipeline, limits_out) -> status
  pipeline_release(context, pipeline) -> status
  dispatch_sync(context, pipeline, bindings, binding_count,
                grid, threads) -> status
  copy_sync(context, source, source_offset, target, target_offset,
            nbytes) -> status

``copy_sync`` copies a byte range between two buffers with a blit command on
the default queue and waits for it; the host does not touch the bytes.

A buffer whose lifetime the runtime's external-resource registry owns
(``pcc_gc_external_resource_register``) is released by
``external_release(buffer, context)``, whose address
``external_release_function()`` returns; the registry calls it once the
buffer's fence is complete.

A function that declares function constants must be specialized before Metal
builds a pipeline from it; Metal aborts the process otherwise. ``pipeline_create``
refuses such a function in band (``STATUS_FUNCTION_NEEDS_CONSTANTS``) and
``pipeline_create_constants`` specializes it with ``constant_count`` records of
``CONSTANT_BYTES`` bytes (index, ``DATA_TYPE_*``, value in the low bytes of the
value word; a float as its binary32 bits). Zero records specialize with every
constant undefined. A malformed record is refused before anything is compiled;
a record Metal rejects (an unknown index, a type that does not match) is
``STATUS_CONSTANTS_REJECTED`` with Metal's text in the diagnostic.

``set_math_mode`` selects ``MTLMathMode`` (``MATH_MODE_SAFE``, ``_RELAXED`` or
``_FAST``) for later pipelines; ``MATH_MODE_DEFAULT`` leaves the compile
options' own default, which is fast math.

``bindings`` is ``binding_count`` records of ``BINDING_BYTES`` bytes; ``grid``
and ``threads`` are three i64 words each (x, y, z). ``dispatch_sync`` returns
only after the command buffer completed, so every binding may be released as
soon as it returns.

Asynchronous launches are ordered by shared events (``MTLSharedEvent``), not by
Objective-C completion blocks:

  event_create(context, event_out) -> status
  event_release(context, event) -> status
  event_value(context, event, value_out) -> status
  event_wait(context, event, value, timeout_ms) -> status
  event_signal(context, event, value) -> status
  queue_create(context, queue_out) -> status
  queue_release(context, queue) -> status
  dispatch_async(context, pipeline, bindings, binding_count,
                 grid, threads, fence, command_out) -> status
  dispatch_async_queue(context, queue, pipeline, bindings, binding_count,
                       grid, threads, fence, command_out) -> status
  command_finish(context, command) -> status

A context has one default queue; ``dispatch_async`` commits to it. A caller
that needs independent streams of work creates more queues on the same device
with ``queue_create``, commits to one with ``dispatch_async_queue`` and releases
it with ``queue_release``. Command buffers on one queue execute in commit order,
so work that must not wait behind another command goes to another queue, and
shared events order work across queues. ``dispatch_async_queue`` refuses a
queue of another device and ``queue_release`` refuses the default queue, both
in band.

``fence`` is one ``FENCE_BYTES`` record. Before its dispatch the command buffer
waits on the GPU until the wait event reaches the wait value (no wait when the
wait event is null); after it, the command buffer signals the signal event with
the signal value. ``dispatch_async`` commits and returns at once with a retained
command handle. ``event_wait`` blocks the calling thread until the value is
reached or the timeout passes, which is the in-band ``STATUS_EVENT_TIMEOUT``.
``command_finish`` waits for the handle, reports whether the command buffer
completed without error and releases the handle; a failed command buffer may
never signal, so a caller waits with a timeout and then finishes the handle.
The command buffer does not retain its bindings, its pipeline or its events
(``commandBufferWithUnretainedReferences``): they must stay alive until the
signal value is observed, and a fence, not the command buffer, decides when
they may be released. ``event_signal`` raises an event's value from the host,
which releases GPU work waiting on it.

A wait for the device blocks the calling thread for as long as the GPU takes,
or forever behind an event nobody signals. ``set_wait_hooks`` names two C
functions that make such a wait visible to the caller's runtime:
``enter(frame) -> token`` runs right before each blocking wait of the context
and ``leave(token)`` right after it, with this module's frame, which holds no
managed object. A pcc program passes ``pcc_thread_blocking_enter`` and
``pcc_thread_blocking_leave``, so a stop of the world does not wait for a thread
blocked here. ``event_wait`` (and so ``retire_wait``), ``command_finish`` and
``dispatch_sync`` wait; a value already reached does not. Without hooks a wait
is invisible to the collectors, and a caller must not wait on a carrier thread.

Release driven by a fence goes through a caller-owned retire record:

  retire_init(retire, retire_bytes) -> status
  release_after(context, retire, kind, handle, extent, event, value) -> status
  retire(context, retire, released_out) -> status
  retire_wait(context, retire, timeout_ms, released_out) -> status

``release_after`` moves the ownership of one handle into the record, with the
event value that protects it, and retains the event. A full record refuses the
entry in band and the caller keeps the handle. ``retire`` never blocks: it
releases, in insertion order, every entry whose event has reached its value
and keeps the others in order. ``retire_wait`` releases everything, waiting for
the oldest pending value at a time; each wait is bounded by ``timeout_ms`` and
a timeout returns ``STATUS_EVENT_TIMEOUT`` with the rest still recorded.
A ``RETIRE_KIND_OBJECT`` entry is an Objective-C object (buffer, pipeline,
event); a ``RETIRE_KIND_PAGES`` entry is a page range unmapped with its byte
extent. Record a wrapped buffer before the pages under it, and protect the
pages with the same event and a value no earlier than the buffer's: entries
ready together are released in order, so the buffer is gone before its pages
are unmapped.

``buffer_wrap`` makes a shared buffer over caller pages without copying them
(``newBufferWithBytesNoCopy:length:options:deallocator:`` with no deallocator).
The address and the length must be multiples of the page size; anything else
is refused in band. The pages stay the caller's and must outlive the buffer.

Weights come from a file without a copy:

  file_map(context, path, offset, nbytes, pages_out, mapped_out) -> status
  buffer_max_length(context) -> bytes, the device's largest buffer
  buffer_wrap_chunks(context, pages, mapped, span, overlap,
                     buffers, capacity, count_out) -> status
  chunk_locate(context, mapped, span, overlap,
               offset, length, location_out) -> status

``file_map`` maps ``nbytes`` of the file from a page-aligned ``offset``,
read-only and shared, and closes the descriptor; the mapping is the page cache
itself, so a later write to the file is what the device reads. ``mapped_out``
receives the mapped length, ``nbytes`` rounded up to whole pages; past the end
of the file those bytes read as zero. A range outside the file is refused in
band and an unopenable file is ``STATUS_FILE_UNAVAILABLE``. The pages are
unmapped as a ``RETIRE_KIND_PAGES`` entry with the mapped length.

``buffer_wrap_chunks`` covers ``mapped`` bytes with no-copy buffers of at most
``span`` bytes each (0 means the device's largest buffer, in whole pages),
consecutive chunks sharing ``overlap`` bytes. Chunk ``k`` starts at
``k * (span - overlap)``, so any range of at most ``overlap`` bytes lies whole
in one chunk; ``chunk_locate`` names that chunk and the range's offset in it,
in the two words of ``location_out``, and refuses a range no chunk holds.
``count_out`` receives the number of chunks; when ``capacity`` is smaller,
nothing is wrapped and the status is ``STATUS_BAD_ARGUMENT``. Record the chunks
before their pages in a retire record. Residency is not managed here.

A tensor over a file (E2b) uses a mapping record:

  page_bytes(context) -> bytes per page
  mapping_create(context, fd, nbytes, span, overlap, record_out) -> status
  mapping_locate(context, record, offset, length, location_out) -> status
  mapping_release(context, record) -> status

``mapping_create`` maps the first ``nbytes`` of an open file as ``file_map``
does (the caller keeps and closes the descriptor) and covers them with
``buffer_wrap_chunks``. The record (``MAPPING_*``) owns the pages and the
chunk buffers; ``mapping_locate`` is ``chunk_locate`` with the record's
chunking. ``mapping_release`` releases every chunk buffer, then unmaps the
pages, then frees the record; ``external_release_mapping(record, context)``,
whose address ``external_release_mapping_function()`` returns, is the same
for a record the external-resource registry owns.

A launch is refused before anything is encoded when the packet is malformed or
when the threadgroup is larger than the pipeline allows. Metal does not execute
such a dispatch and reports no error, so accepting it would return stale
output as a result.

A complete launch can also travel as one self-describing byte packet:

  packet_result_bytes(packet, packet_bytes) -> result size, 0 if malformed
  launch_packet(packet, packet_bytes, result, capacity) -> bytes written
  packet_main() -> process status; packet on fd 0, result on fd 1

``packet_main`` is a process entry point, so one object file is also a
complete launcher executable. The packet and result layouts are the
``PACKET_*`` and ``RESULT_*`` constants below.

Storage is shared (CPU-visible). Buffers and pipelines are owned by the caller
and are released explicitly, directly or through a retire record the caller
owns; this module keeps no table of them.
"""

from pcc import i64
from pcc.extern import c_abi_export
from pcc.unsafe import (
    call_c_abi,
    calloc,
    close,
    cstr,
    darwin_libsystem_symbol,
    dynamic_library_close,
    dynamic_library_open,
    dynamic_library_symbol,
    frame_address,
    free,
    function_addr,
    int_to_ptr,
    load_i8,
    load_i64,
    load_ptr,
    logical_shift_left_i64,
    memcpy,
    memset,
    null,
    open_readonly,
    page_free,
    ptr_add,
    ptr_is_null,
    ptr_to_int,
    read,
    realloc,
    seek_file,
    stack_alloc,
    store_i8,
    store_i64,
    store_ptr,
    write,
)


__pcc_freestanding__ = True


STATUS_OK = 0
STATUS_BAD_ARGUMENT = 1
STATUS_OUT_OF_MEMORY = 2
STATUS_OBJC_RUNTIME_UNAVAILABLE = 10
STATUS_METAL_FRAMEWORK_UNAVAILABLE = 11
STATUS_SYMBOL_UNAVAILABLE = 12
STATUS_DEVICE_UNAVAILABLE = 13
STATUS_QUEUE_UNAVAILABLE = 14
STATUS_SOURCE_REJECTED = 20
STATUS_FUNCTION_NOT_FOUND = 21
STATUS_PIPELINE_REJECTED = 22
STATUS_FUNCTION_NEEDS_CONSTANTS = 23
STATUS_CONSTANTS_REJECTED = 24
STATUS_BUFFER_UNAVAILABLE = 30
STATUS_EVENT_UNAVAILABLE = 31
STATUS_RETIRE_FULL = 32
STATUS_RELEASE_FAILED = 33
STATUS_FILE_UNAVAILABLE = 34
STATUS_BAD_BINDING = 40
STATUS_DISPATCH_EXCEEDS_PIPELINE = 41
STATUS_ENCODER_UNAVAILABLE = 42
STATUS_COMMAND_FAILED = 43
STATUS_EVENT_TIMEOUT = 44

# Device context: one calloc'd record owned by open()/close().
CONTEXT_OBJC = 0
CONTEXT_METAL = 8
CONTEXT_SEND = 16
CONTEXT_REGISTER = 24
CONTEXT_POOL_PUSH = 32
CONTEXT_POOL_POP = 40
CONTEXT_STRING_CLASS = 48
CONTEXT_DEVICE = 56
CONTEXT_QUEUE = 64
CONTEXT_OPTIONS_CLASS = 72
CONTEXT_LANGUAGE_VERSION = 80
CONTEXT_PAGE_BYTES = 88
# set_wait_hooks(): both null, or both C function addresses.
CONTEXT_WAIT_ENTER = 96
CONTEXT_WAIT_LEAVE = 104
CONTEXT_CONSTANTS_CLASS = 112
CONTEXT_MATH_MODE = 120
CONTEXT_BYTES = 128

# set_math_mode(): MTLMathMode values, or the compile options' own default.
MATH_MODE_DEFAULT = -1
MATH_MODE_SAFE = 0
MATH_MODE_RELAXED = 1
MATH_MODE_FAST = 2

# One function constant for pipeline_create_constants.
CONSTANT_INDEX = 0
CONSTANT_TYPE = 8
CONSTANT_VALUE = 16
CONSTANT_BYTES = 24
MAX_CONSTANT_INDEX = 65535
# MTLDataType values a constant may have.
DATA_TYPE_FLOAT = 3
DATA_TYPE_INT = 29
DATA_TYPE_UINT = 33
DATA_TYPE_BOOL = 53

# One launch binding. A zeroed record is invalid: both kinds are nonzero.
BINDING_KIND = 0
BINDING_INDEX = 8
BINDING_POINTER = 16
BINDING_EXTENT = 24
BINDING_BYTES = 32
BINDING_KIND_BUFFER = 1
BINDING_KIND_BYTES = 2
# Metal's buffer argument table has 31 entries.
MAX_BINDING_INDEX = 30

# pipeline_limits() output record.
LIMIT_MAX_THREADS = 0
LIMIT_EXECUTION_WIDTH = 8
LIMIT_STATIC_MEMORY = 16
LIMITS_BYTES = 24

# grid / threads records.
EXTENT_X = 0
EXTENT_Y = 8
EXTENT_Z = 16

# Launch packet: a header, ``binding count`` descriptors, the NUL-terminated
# Metal source, the NUL-terminated entry name, then each binding's bytes in
# descriptor order. Every variable-length region is padded to eight bytes.
PACKET_MAGIC = 3553424030952538960
PACKET_MAGIC_AT = 0
PACKET_SOURCE_BYTES = 8
PACKET_FUNCTION_BYTES = 16
PACKET_BINDING_COUNT = 24
PACKET_GRID = 32
PACKET_THREADS = 56
# Zero selects DEFAULT_LANGUAGE_VERSION.
PACKET_LANGUAGE_VERSION = 80
# A MATH_MODE_* value. Zero is MATH_MODE_SAFE: a packet compiles with IEEE
# binary32 arithmetic unless its producer asks for another mode.
PACKET_MATH_MODE = 88
PACKET_HEADER_BYTES = 96
PACKET_BINDING_KIND = 0
PACKET_BINDING_INDEX = 8
PACKET_BINDING_NBYTES = 16
PACKET_BINDING_READBACK = 24
PACKET_BINDING_BYTES = 32
PACKET_MAX_BYTES = 1073741824

# Launch result: a header, a fixed diagnostic text region, then one record per
# read-back buffer: its binding index, its byte count, its bytes padded to
# eight. Records are present only when RESULT_STAGE is STAGE_DONE.
RESULT_MAGIC = 3553986980905960272
RESULT_MAGIC_AT = 0
RESULT_STAGE = 8
RESULT_STATUS = 16
RESULT_MAX_THREADS = 24
RESULT_EXECUTION_WIDTH = 32
RESULT_READBACK_COUNT = 40
RESULT_LANGUAGE_VERSION = 48
RESULT_HEADER_BYTES = 56
RESULT_DIAGNOSTIC_BYTES = 512
RESULT_FIXED_BYTES = 568
RESULT_RECORD_INDEX = 0
RESULT_RECORD_NBYTES = 8
RESULT_RECORD_HEADER_BYTES = 16

# The stage that produced RESULT_STATUS.
STAGE_DONE = 0
STAGE_PACKET = 1
STAGE_OPEN = 2
STAGE_PIPELINE = 3
STAGE_BUFFER = 4
STAGE_DISPATCH = 5

# packet_main() process statuses.
PROCESS_OK = 0
PROCESS_INPUT_FAILED = 2
PROCESS_OUTPUT_FAILED = 3

# MTLLanguageVersion values are (major << 16) + minor. Version 3.0 is the
# default; a caller or a packet may name another one.
LANGUAGE_VERSION_3_0 = 196608
DEFAULT_LANGUAGE_VERSION = 196608

# MTLResourceStorageModeShared with the default CPU cache mode.
STORAGE_MODE_SHARED = 0
# MTLCommandBufferStatusCompleted.
COMMAND_BUFFER_COMPLETED = 4

# mmap(2) and lseek(2) selectors on Darwin.
PROT_READ = 1
MAP_SHARED = 1
SEEK_END = 2

# chunk_locate result: the chunk index and the range's byte offset in it.
LOCATION_CHUNK = 0
LOCATION_OFFSET = 8
LOCATION_BYTES = 16

# A mapping record from mapping_create: the mapped pages and their length, the
# chunking, and then one buffer word per chunk.
MAPPING_PAGES = 0
MAPPING_MAPPED = 8
MAPPING_SPAN = 16
MAPPING_OVERLAP = 24
MAPPING_COUNT = 32
MAPPING_BUFFERS = 40

# Fence record for dispatch_async. Values are unsigned on the device and must
# be positive here; 0 is a new event's value, so waiting for it orders nothing.
FENCE_WAIT_EVENT = 0
FENCE_WAIT_VALUE = 8
FENCE_SIGNAL_EVENT = 16
FENCE_SIGNAL_VALUE = 24
FENCE_BYTES = 32

# Retire record: a header, then ``RETIRE_CAPACITY`` entries of which the first
# ``RETIRE_COUNT`` are pending, oldest first.
RETIRE_CAPACITY = 0
RETIRE_COUNT = 8
RETIRE_HEADER_BYTES = 16
RETIRE_ENTRY_KIND = 0
RETIRE_ENTRY_HANDLE = 8
RETIRE_ENTRY_EXTENT = 16
RETIRE_ENTRY_EVENT = 24
RETIRE_ENTRY_VALUE = 32
RETIRE_ENTRY_BYTES = 40
RETIRE_KIND_OBJECT = 1
RETIRE_KIND_PAGES = 2


@c_abi_export("pcc_metal_device_objc_selector")
def _selector(context, name):
    out = stack_alloc(8)
    call_c_abi(load_ptr(context, CONTEXT_REGISTER), "ptr", ("ptr",), (name,), out)
    return load_ptr(out, 0)


@c_abi_export("pcc_metal_device_objc_send")
def _send(context, target, name):
    out = stack_alloc(8)
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "ptr", ("ptr", "ptr"),
        (target, _selector(context, name)), out,
    )
    return load_ptr(out, 0)


@c_abi_export("pcc_metal_device_objc_send1")
def _send1(context, target, name, arg0):
    out = stack_alloc(8)
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "ptr", ("ptr", "ptr", "ptr"),
        (target, _selector(context, name), arg0), out,
    )
    return load_ptr(out, 0)


@c_abi_export("pcc_metal_device_objc_send2")
def _send2(context, target, name, arg0, arg1):
    out = stack_alloc(8)
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "ptr", ("ptr", "ptr", "ptr", "ptr"),
        (target, _selector(context, name), arg0, arg1), out,
    )
    return load_ptr(out, 0)


@c_abi_export("pcc_metal_device_objc_send3")
def _send3(context, target, name, arg0, arg1, arg2):
    out = stack_alloc(8)
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "ptr",
        ("ptr", "ptr", "ptr", "ptr", "ptr"),
        (target, _selector(context, name), arg0, arg1, arg2), out,
    )
    return load_ptr(out, 0)


@c_abi_export("pcc_metal_device_objc_send_word")
def _send_word(context, target, name) -> i64:
    out = stack_alloc(8)
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "i64", ("ptr", "ptr"),
        (target, _selector(context, name)), out,
    )
    return load_i64(out, 0)


@c_abi_export("pcc_metal_device_objc_send_void")
def _send_void(context, target, name) -> i64:
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "void", ("ptr", "ptr"),
        (target, _selector(context, name)), None,
    )
    return 0


@c_abi_export("pcc_metal_device_objc_send_void1")
def _send_void1(context, target, name, arg0) -> i64:
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "void", ("ptr", "ptr", "ptr"),
        (target, _selector(context, name), arg0), None,
    )
    return 0


@c_abi_export("pcc_metal_device_objc_send_void_word")
def _send_void_word(context, target, name, value: i64) -> i64:
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "void", ("ptr", "ptr", "i64"),
        (target, _selector(context, name), value), None,
    )
    return 0


@c_abi_export("pcc_metal_device_objc_send_word1")
def _send_word1(context, target, name, arg0) -> i64:
    out = stack_alloc(8)
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "i64", ("ptr", "ptr", "ptr"),
        (target, _selector(context, name), arg0), out,
    )
    return load_i64(out, 0)


@c_abi_export("pcc_metal_device_objc_send_void_word2")
def _send_void_word2(context, target, name, first: i64, second: i64) -> i64:
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "void", ("ptr", "ptr", "i64", "i64"),
        (target, _selector(context, name), first, second), None,
    )
    return 0


@c_abi_export("pcc_metal_device_objc_send_void_ptr_word")
def _send_void_ptr_word(context, target, name, pointer, value: i64) -> i64:
    """``encodeSignalEvent:value:`` and ``encodeWaitForEvent:value:`` shape."""
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "void", ("ptr", "ptr", "ptr", "i64"),
        (target, _selector(context, name), pointer, value), None,
    )
    return 0


@c_abi_export("pcc_metal_device_objc_send_bind")
def _send_bind(context, encoder, name, pointer, extent: i64, slot: i64) -> i64:
    """``setBuffer:offset:atIndex:``, ``setBytes:length:atIndex:`` and
    ``setConstantValue:type:atIndex:`` shape."""
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "void",
        ("ptr", "ptr", "ptr", "i64", "i64"),
        (encoder, _selector(context, name), pointer, extent, slot), None,
    )
    return 0


@c_abi_export("pcc_metal_device_objc_pool_push")
def _pool_push(context):
    out = stack_alloc(8)
    call_c_abi(load_ptr(context, CONTEXT_POOL_PUSH), "ptr", (), (), out)
    return load_ptr(out, 0)


@c_abi_export("pcc_metal_device_objc_pool_pop")
def _pool_pop(context, pool) -> i64:
    call_c_abi(load_ptr(context, CONTEXT_POOL_POP), "void", ("ptr",), (pool,), None)
    return 0


@c_abi_export("pcc_metal_device_objc_string")
def _string(context, text):
    """An autoreleased NSString for NUL-terminated UTF-8 ``text``."""
    return _send1(
        context, load_ptr(context, CONTEXT_STRING_CLASS),
        cstr("stringWithUTF8String:"), text,
    )


@c_abi_export("pcc_metal_device_copy_text")
def _copy_text(text, out, capacity: i64) -> i64:
    """Copy a C string, truncating to ``capacity`` and always terminating it."""
    if ptr_is_null(out) or capacity <= 0:
        return 0
    count: i64 = 0
    if not ptr_is_null(text):
        done: i64 = 0
        while done == 0 and count < capacity - 1:
            byte: i64 = load_i8(text, count)
            if byte == 0:
                done = 1
            else:
                store_i8(out, count, byte)
                count = count + 1
    store_i8(out, count, 0)
    return count


@c_abi_export("pcc_metal_device_describe_error")
def _describe_error(context, error, out, capacity: i64) -> i64:
    if ptr_is_null(error):
        return _copy_text(null(), out, capacity)
    description = _send(context, error, cstr("localizedDescription"))
    if ptr_is_null(description):
        return _copy_text(null(), out, capacity)
    return _copy_text(
        _send(context, description, cstr("UTF8String")), out, capacity
    )


@c_abi_export("pcc_metal_device_dispose")
def _dispose(context) -> i64:
    queue = load_ptr(context, CONTEXT_QUEUE)
    if not ptr_is_null(queue):
        _send_void(context, queue, cstr("release"))
    device = load_ptr(context, CONTEXT_DEVICE)
    if not ptr_is_null(device):
        _send_void(context, device, cstr("release"))
    dynamic_library_close(load_ptr(context, CONTEXT_METAL))
    dynamic_library_close(load_ptr(context, CONTEXT_OBJC))
    free(context)
    return STATUS_OK


@c_abi_export("pcc_metal_device_open")
def pcc_metal_device_open(context_out) -> i64:
    if ptr_is_null(context_out):
        return STATUS_BAD_ARGUMENT
    store_ptr(context_out, 0, null())
    objc = dynamic_library_open(cstr("/usr/lib/libobjc.A.dylib"))
    if ptr_is_null(objc):
        return STATUS_OBJC_RUNTIME_UNAVAILABLE
    metal = dynamic_library_open(
        cstr("/System/Library/Frameworks/Metal.framework/Metal")
    )
    if ptr_is_null(metal):
        dynamic_library_close(objc)
        return STATUS_METAL_FRAMEWORK_UNAVAILABLE
    send = dynamic_library_symbol(objc, cstr("objc_msgSend"))
    register = dynamic_library_symbol(objc, cstr("sel_registerName"))
    get_class = dynamic_library_symbol(objc, cstr("objc_getClass"))
    pool_push = dynamic_library_symbol(objc, cstr("objc_autoreleasePoolPush"))
    pool_pop = dynamic_library_symbol(objc, cstr("objc_autoreleasePoolPop"))
    create_device = dynamic_library_symbol(
        metal, cstr("MTLCreateSystemDefaultDevice")
    )
    if (
        ptr_is_null(send)
        or ptr_is_null(register)
        or ptr_is_null(get_class)
        or ptr_is_null(pool_push)
        or ptr_is_null(pool_pop)
        or ptr_is_null(create_device)
    ):
        dynamic_library_close(metal)
        dynamic_library_close(objc)
        return STATUS_SYMBOL_UNAVAILABLE
    context = calloc(1, CONTEXT_BYTES)
    if ptr_is_null(context):
        dynamic_library_close(metal)
        dynamic_library_close(objc)
        return STATUS_OUT_OF_MEMORY
    store_ptr(context, CONTEXT_OBJC, objc)
    store_ptr(context, CONTEXT_METAL, metal)
    store_ptr(context, CONTEXT_SEND, send)
    store_ptr(context, CONTEXT_REGISTER, register)
    store_ptr(context, CONTEXT_POOL_PUSH, pool_push)
    store_ptr(context, CONTEXT_POOL_POP, pool_pop)

    slot = stack_alloc(8)
    call_c_abi(get_class, "ptr", ("ptr",), (cstr("NSString"),), slot)
    if ptr_is_null(load_ptr(slot, 0)):
        _dispose(context)
        return STATUS_SYMBOL_UNAVAILABLE
    store_ptr(context, CONTEXT_STRING_CLASS, load_ptr(slot, 0))
    call_c_abi(get_class, "ptr", ("ptr",), (cstr("MTLCompileOptions"),), slot)
    if ptr_is_null(load_ptr(slot, 0)):
        _dispose(context)
        return STATUS_SYMBOL_UNAVAILABLE
    store_ptr(context, CONTEXT_OPTIONS_CLASS, load_ptr(slot, 0))
    store_i64(context, CONTEXT_LANGUAGE_VERSION, DEFAULT_LANGUAGE_VERSION)
    call_c_abi(
        get_class, "ptr", ("ptr",), (cstr("MTLFunctionConstantValues"),), slot
    )
    if ptr_is_null(load_ptr(slot, 0)):
        _dispose(context)
        return STATUS_SYMBOL_UNAVAILABLE
    store_ptr(context, CONTEXT_CONSTANTS_CLASS, load_ptr(slot, 0))
    store_i64(context, CONTEXT_MATH_MODE, MATH_MODE_DEFAULT)

    page_size = darwin_libsystem_symbol(cstr("getpagesize"))
    if ptr_is_null(page_size):
        _dispose(context)
        return STATUS_SYMBOL_UNAVAILABLE
    call_c_abi(page_size, "i32", (), (), slot)
    page_bytes: i64 = load_i64(slot, 0) & 4294967295
    if page_bytes <= 0:
        _dispose(context)
        return STATUS_SYMBOL_UNAVAILABLE
    store_i64(context, CONTEXT_PAGE_BYTES, page_bytes)

    call_c_abi(create_device, "ptr", (), (), slot)
    if ptr_is_null(load_ptr(slot, 0)):
        _dispose(context)
        return STATUS_DEVICE_UNAVAILABLE
    store_ptr(context, CONTEXT_DEVICE, load_ptr(slot, 0))

    queue = _send(
        context, load_ptr(context, CONTEXT_DEVICE), cstr("newCommandQueue")
    )
    if ptr_is_null(queue):
        _dispose(context)
        return STATUS_QUEUE_UNAVAILABLE
    store_ptr(context, CONTEXT_QUEUE, queue)
    store_ptr(context_out, 0, context)
    return STATUS_OK


@c_abi_export("pcc_metal_device_close")
def pcc_metal_device_close(context) -> i64:
    if ptr_is_null(context):
        return STATUS_BAD_ARGUMENT
    return _dispose(context)


@c_abi_export("pcc_metal_device_set_language_version")
def pcc_metal_device_set_language_version(context, version: i64) -> i64:
    """Select the Metal language version for later pipeline_create calls."""
    if ptr_is_null(context) or version <= 0:
        return STATUS_BAD_ARGUMENT
    store_i64(context, CONTEXT_LANGUAGE_VERSION, version)
    return STATUS_OK


@c_abi_export("pcc_metal_device_set_math_mode")
def pcc_metal_device_set_math_mode(context, mode: i64) -> i64:
    """Select the math mode for later pipelines."""
    if ptr_is_null(context):
        return STATUS_BAD_ARGUMENT
    if mode < MATH_MODE_DEFAULT or mode > MATH_MODE_FAST:
        return STATUS_BAD_ARGUMENT
    store_i64(context, CONTEXT_MATH_MODE, mode)
    return STATUS_OK


@c_abi_export("pcc_metal_device_set_wait_hooks")
def pcc_metal_device_set_wait_hooks(context, enter, leave) -> i64:
    """Run ``enter``/``leave`` around every blocking wait; null clears both."""
    if ptr_is_null(context) or ptr_is_null(enter) != ptr_is_null(leave):
        return STATUS_BAD_ARGUMENT
    store_ptr(context, CONTEXT_WAIT_ENTER, enter)
    store_ptr(context, CONTEXT_WAIT_LEAVE, leave)
    return STATUS_OK


@c_abi_export("pcc_metal_device_wait_enter")
def _wait_enter(context, frame) -> i64:
    """The enter hook's token for ``frame``, or 0 without hooks."""
    enter = load_ptr(context, CONTEXT_WAIT_ENTER)
    if ptr_is_null(enter):
        return 0
    out = stack_alloc(8)
    call_c_abi(enter, "i64", ("ptr",), (frame,), out)
    return load_i64(out, 0)


@c_abi_export("pcc_metal_device_wait_leave")
def _wait_leave(context, token: i64) -> i64:
    leave = load_ptr(context, CONTEXT_WAIT_LEAVE)
    if not ptr_is_null(leave):
        call_c_abi(leave, "void", ("i64",), (token,), None)
    return 0


@c_abi_export("pcc_metal_device_name")
def pcc_metal_device_name(context, out, capacity: i64) -> i64:
    if ptr_is_null(context):
        return _copy_text(null(), out, capacity)
    pool = _pool_push(context)
    name = _send(context, load_ptr(context, CONTEXT_DEVICE), cstr("name"))
    count: i64 = 0
    if ptr_is_null(name):
        count = _copy_text(null(), out, capacity)
    else:
        count = _copy_text(
            _send(context, name, cstr("UTF8String")), out, capacity
        )
    _pool_pop(context, pool)
    return count


@c_abi_export("pcc_metal_device_buffer_create")
def pcc_metal_device_buffer_create(context, nbytes: i64, buffer_out) -> i64:
    if ptr_is_null(context) or ptr_is_null(buffer_out):
        return STATUS_BAD_ARGUMENT
    store_ptr(buffer_out, 0, null())
    if nbytes <= 0:
        return STATUS_BAD_ARGUMENT
    slot = stack_alloc(8)
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "ptr", ("ptr", "ptr", "i64", "i64"),
        (
            load_ptr(context, CONTEXT_DEVICE),
            _selector(context, cstr("newBufferWithLength:options:")),
            nbytes,
            STORAGE_MODE_SHARED,
        ),
        slot,
    )
    if ptr_is_null(load_ptr(slot, 0)):
        return STATUS_BUFFER_UNAVAILABLE
    store_ptr(buffer_out, 0, load_ptr(slot, 0))
    return STATUS_OK


@c_abi_export("pcc_metal_device_buffer_wrap")
def pcc_metal_device_buffer_wrap(context, pages, nbytes: i64, buffer_out) -> i64:
    """A shared buffer over caller pages; the pages are not copied or owned."""
    if ptr_is_null(context) or ptr_is_null(buffer_out):
        return STATUS_BAD_ARGUMENT
    store_ptr(buffer_out, 0, null())
    if ptr_is_null(pages) or nbytes <= 0:
        return STATUS_BAD_ARGUMENT
    page_bytes: i64 = load_i64(context, CONTEXT_PAGE_BYTES)
    if ptr_to_int(pages) % page_bytes != 0 or nbytes % page_bytes != 0:
        return STATUS_BAD_ARGUMENT
    slot = stack_alloc(8)
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "ptr",
        ("ptr", "ptr", "ptr", "i64", "i64", "ptr"),
        (
            load_ptr(context, CONTEXT_DEVICE),
            _selector(
                context, cstr("newBufferWithBytesNoCopy:length:options:deallocator:")
            ),
            pages,
            nbytes,
            STORAGE_MODE_SHARED,
            null(),
        ),
        slot,
    )
    if ptr_is_null(load_ptr(slot, 0)):
        return STATUS_BUFFER_UNAVAILABLE
    store_ptr(buffer_out, 0, load_ptr(slot, 0))
    return STATUS_OK


@c_abi_export("pcc_metal_device_buffer_contents")
def pcc_metal_device_buffer_contents(context, buffer):
    if ptr_is_null(context) or ptr_is_null(buffer):
        return null()
    return _send(context, buffer, cstr("contents"))


@c_abi_export("pcc_metal_device_buffer_length")
def pcc_metal_device_buffer_length(context, buffer) -> i64:
    if ptr_is_null(context) or ptr_is_null(buffer):
        return 0
    return _send_word(context, buffer, cstr("length"))


@c_abi_export("pcc_metal_device_buffer_release")
def pcc_metal_device_buffer_release(context, buffer) -> i64:
    if ptr_is_null(context) or ptr_is_null(buffer):
        return STATUS_BAD_ARGUMENT
    _send_void(context, buffer, cstr("release"))
    return STATUS_OK


@c_abi_export("pcc_metal_device_check_constants")
def _check_constants(constants, constant_count: i64) -> i64:
    """Validate every constant record before anything is compiled."""
    if constant_count < 0:
        return STATUS_BAD_ARGUMENT
    if constant_count > 0 and ptr_is_null(constants):
        return STATUS_BAD_ARGUMENT
    index: i64 = 0
    while index < constant_count:
        record = ptr_add(constants, index * CONSTANT_BYTES)
        slot: i64 = load_i64(record, CONSTANT_INDEX)
        kind: i64 = load_i64(record, CONSTANT_TYPE)
        value: i64 = load_i64(record, CONSTANT_VALUE)
        if slot < 0 or slot > MAX_CONSTANT_INDEX:
            return STATUS_BAD_ARGUMENT
        if kind == DATA_TYPE_BOOL:
            if value != 0 and value != 1:
                return STATUS_BAD_ARGUMENT
        elif kind == DATA_TYPE_INT:
            if value < -2147483648 or value > 2147483647:
                return STATUS_BAD_ARGUMENT
        elif kind == DATA_TYPE_UINT or kind == DATA_TYPE_FLOAT:
            if value < 0 or value > 4294967295:
                return STATUS_BAD_ARGUMENT
        else:
            return STATUS_BAD_ARGUMENT
        earlier: i64 = 0
        while earlier < index:
            if load_i64(
                ptr_add(constants, earlier * CONSTANT_BYTES), CONSTANT_INDEX
            ) == slot:
                return STATUS_BAD_ARGUMENT
            earlier = earlier + 1
        index = index + 1
    return STATUS_OK


@c_abi_export("pcc_metal_device_apply_math_mode")
def _apply_math_mode(context, options) -> i64:
    mode: i64 = load_i64(context, CONTEXT_MATH_MODE)
    if mode == MATH_MODE_DEFAULT:
        return STATUS_OK
    responds: i64 = _send_word1(
        context, options, cstr("respondsToSelector:"),
        _selector(context, cstr("setMathMode:")),
    )
    if responds & 255 != 0:
        _send_void_word(context, options, cstr("setMathMode:"), mode)
        return STATUS_OK
    # Before MTLMathMode there is only fast math on or off.
    if mode == MATH_MODE_RELAXED:
        return STATUS_SOURCE_REJECTED
    fast: i64 = 0
    if mode == MATH_MODE_FAST:
        fast = 1
    _send_void_word(context, options, cstr("setFastMathEnabled:"), fast)
    return STATUS_OK


@c_abi_export("pcc_metal_device_specialize")
def _specialize(context, constants, constant_count: i64):
    """New ``MTLFunctionConstantValues`` holding the records, or null."""
    values = _send(
        context,
        _send(context, load_ptr(context, CONTEXT_CONSTANTS_CLASS), cstr("alloc")),
        cstr("init"),
    )
    if ptr_is_null(values):
        return null()
    index: i64 = 0
    while index < constant_count:
        record = ptr_add(constants, index * CONSTANT_BYTES)
        # The value word's low bytes are the constant, little-endian.
        _send_bind(
            context, values, cstr("setConstantValue:type:atIndex:"),
            ptr_add(record, CONSTANT_VALUE),
            load_i64(record, CONSTANT_TYPE),
            load_i64(record, CONSTANT_INDEX),
        )
        index = index + 1
    return values


@c_abi_export("pcc_metal_device_pipeline_build")
def _pipeline_build(
    context,
    source,
    function_name,
    constants,
    constant_count: i64,
    specialize: i64,
    pipeline_out,
    diagnostic,
    diagnostic_capacity: i64,
) -> i64:
    _copy_text(null(), diagnostic, diagnostic_capacity)
    if ptr_is_null(pipeline_out):
        return STATUS_BAD_ARGUMENT
    store_ptr(pipeline_out, 0, null())
    if ptr_is_null(context) or ptr_is_null(source) or ptr_is_null(function_name):
        return STATUS_BAD_ARGUMENT
    if specialize != 0 and _check_constants(constants, constant_count) != STATUS_OK:
        return STATUS_BAD_ARGUMENT
    device = load_ptr(context, CONTEXT_DEVICE)
    pool = _pool_push(context)
    options = _send(
        context,
        _send(context, load_ptr(context, CONTEXT_OPTIONS_CLASS), cstr("alloc")),
        cstr("init"),
    )
    if ptr_is_null(options):
        _pool_pop(context, pool)
        return STATUS_OUT_OF_MEMORY
    _send_void_word(
        context, options, cstr("setLanguageVersion:"),
        load_i64(context, CONTEXT_LANGUAGE_VERSION),
    )
    if _apply_math_mode(context, options) != STATUS_OK:
        _copy_text(
            cstr("this system has no relaxed math mode"),
            diagnostic, diagnostic_capacity,
        )
        _send_void(context, options, cstr("release"))
        _pool_pop(context, pool)
        return STATUS_SOURCE_REJECTED
    error_slot = stack_alloc(8)
    store_ptr(error_slot, 0, null())
    library = _send3(
        context, device, cstr("newLibraryWithSource:options:error:"),
        _string(context, source), options, error_slot,
    )
    _send_void(context, options, cstr("release"))
    if ptr_is_null(library):
        _describe_error(
            context, load_ptr(error_slot, 0), diagnostic, diagnostic_capacity
        )
        _pool_pop(context, pool)
        return STATUS_SOURCE_REJECTED
    function = _send1(
        context, library, cstr("newFunctionWithName:"),
        _string(context, function_name),
    )
    if ptr_is_null(function):
        _send_void(context, library, cstr("release"))
        _pool_pop(context, pool)
        return STATUS_FUNCTION_NOT_FOUND
    if specialize == 0:
        declared = _send(context, function, cstr("functionConstantsDictionary"))
        if not ptr_is_null(declared) and _send_word(
            context, declared, cstr("count")
        ) > 0:
            _copy_text(
                cstr("the function declares function constants; "
                     "specialize it with pipeline_create_constants"),
                diagnostic, diagnostic_capacity,
            )
            _send_void(context, function, cstr("release"))
            _send_void(context, library, cstr("release"))
            _pool_pop(context, pool)
            return STATUS_FUNCTION_NEEDS_CONSTANTS
    else:
        _send_void(context, function, cstr("release"))
        values = _specialize(context, constants, constant_count)
        if ptr_is_null(values):
            _send_void(context, library, cstr("release"))
            _pool_pop(context, pool)
            return STATUS_OUT_OF_MEMORY
        store_ptr(error_slot, 0, null())
        function = _send3(
            context, library, cstr("newFunctionWithName:constantValues:error:"),
            _string(context, function_name), values, error_slot,
        )
        _send_void(context, values, cstr("release"))
        if ptr_is_null(function):
            _describe_error(
                context, load_ptr(error_slot, 0), diagnostic, diagnostic_capacity
            )
            _send_void(context, library, cstr("release"))
            _pool_pop(context, pool)
            return STATUS_CONSTANTS_REJECTED
    store_ptr(error_slot, 0, null())
    pipeline = _send2(
        context, device, cstr("newComputePipelineStateWithFunction:error:"),
        function, error_slot,
    )
    status: i64 = STATUS_OK
    if ptr_is_null(pipeline):
        _describe_error(
            context, load_ptr(error_slot, 0), diagnostic, diagnostic_capacity
        )
        status = STATUS_PIPELINE_REJECTED
    else:
        store_ptr(pipeline_out, 0, pipeline)
    _send_void(context, function, cstr("release"))
    _send_void(context, library, cstr("release"))
    _pool_pop(context, pool)
    return status


@c_abi_export("pcc_metal_device_pipeline_create")
def pcc_metal_device_pipeline_create(
    context,
    source,
    function_name,
    pipeline_out,
    diagnostic,
    diagnostic_capacity: i64,
) -> i64:
    return _pipeline_build(
        context, source, function_name, null(), 0, 0,
        pipeline_out, diagnostic, diagnostic_capacity,
    )


@c_abi_export("pcc_metal_device_pipeline_create_constants")
def pcc_metal_device_pipeline_create_constants(
    context,
    source,
    function_name,
    constants,
    constant_count: i64,
    pipeline_out,
    diagnostic,
    diagnostic_capacity: i64,
) -> i64:
    """A pipeline for ``function_name`` specialized with constant records."""
    return _pipeline_build(
        context, source, function_name, constants, constant_count, 1,
        pipeline_out, diagnostic, diagnostic_capacity,
    )


@c_abi_export("pcc_metal_device_pipeline_limits")
def pcc_metal_device_pipeline_limits(context, pipeline, limits_out) -> i64:
    if ptr_is_null(context) or ptr_is_null(pipeline) or ptr_is_null(limits_out):
        return STATUS_BAD_ARGUMENT
    store_i64(
        limits_out, LIMIT_MAX_THREADS,
        _send_word(context, pipeline, cstr("maxTotalThreadsPerThreadgroup")),
    )
    store_i64(
        limits_out, LIMIT_EXECUTION_WIDTH,
        _send_word(context, pipeline, cstr("threadExecutionWidth")),
    )
    store_i64(
        limits_out, LIMIT_STATIC_MEMORY,
        _send_word(context, pipeline, cstr("staticThreadgroupMemoryLength")),
    )
    return STATUS_OK


@c_abi_export("pcc_metal_device_pipeline_release")
def pcc_metal_device_pipeline_release(context, pipeline) -> i64:
    if ptr_is_null(context) or ptr_is_null(pipeline):
        return STATUS_BAD_ARGUMENT
    _send_void(context, pipeline, cstr("release"))
    return STATUS_OK


@c_abi_export("pcc_metal_device_check_bindings")
def _check_bindings(context, bindings, binding_count: i64) -> i64:
    """Validate every binding record before anything is encoded."""
    if binding_count < 0:
        return STATUS_BAD_ARGUMENT
    if binding_count > 0 and ptr_is_null(bindings):
        return STATUS_BAD_ARGUMENT
    seen: i64 = 0
    index: i64 = 0
    while index < binding_count:
        record = ptr_add(bindings, index * BINDING_BYTES)
        kind: i64 = load_i64(record, BINDING_KIND)
        slot: i64 = load_i64(record, BINDING_INDEX)
        pointer = load_ptr(record, BINDING_POINTER)
        extent: i64 = load_i64(record, BINDING_EXTENT)
        if slot < 0 or slot > MAX_BINDING_INDEX:
            return STATUS_BAD_BINDING
        if ptr_is_null(pointer):
            return STATUS_BAD_BINDING
        bit: i64 = logical_shift_left_i64(1, slot)
        if seen & bit != 0:
            return STATUS_BAD_BINDING
        seen = seen | bit
        if kind == BINDING_KIND_BUFFER:
            if extent < 0:
                return STATUS_BAD_BINDING
            if extent >= _send_word(context, pointer, cstr("length")):
                return STATUS_BAD_BINDING
        elif kind == BINDING_KIND_BYTES:
            if extent <= 0:
                return STATUS_BAD_BINDING
        else:
            return STATUS_BAD_BINDING
        index = index + 1
    return STATUS_OK


@c_abi_export("pcc_metal_device_check_launch")
def _check_launch(
    context,
    pipeline,
    bindings,
    binding_count: i64,
    grid,
    threads,
) -> i64:
    """Validate a whole launch before any command buffer exists."""
    if ptr_is_null(context) or ptr_is_null(pipeline):
        return STATUS_BAD_ARGUMENT
    if ptr_is_null(grid) or ptr_is_null(threads):
        return STATUS_BAD_ARGUMENT
    grid_x: i64 = load_i64(grid, EXTENT_X)
    grid_y: i64 = load_i64(grid, EXTENT_Y)
    grid_z: i64 = load_i64(grid, EXTENT_Z)
    threads_x: i64 = load_i64(threads, EXTENT_X)
    threads_y: i64 = load_i64(threads, EXTENT_Y)
    threads_z: i64 = load_i64(threads, EXTENT_Z)
    if grid_x < 1 or grid_y < 1 or grid_z < 1:
        return STATUS_BAD_ARGUMENT
    if threads_x < 1 or threads_y < 1 or threads_z < 1:
        return STATUS_BAD_ARGUMENT

    # Each factor is bounded by the limit before it is multiplied, so the
    # products below cannot overflow.
    max_threads: i64 = _send_word(
        context, pipeline, cstr("maxTotalThreadsPerThreadgroup")
    )
    if threads_x > max_threads or threads_y > max_threads:
        return STATUS_DISPATCH_EXCEEDS_PIPELINE
    if threads_z > max_threads or threads_x * threads_y > max_threads:
        return STATUS_DISPATCH_EXCEEDS_PIPELINE
    if threads_x * threads_y * threads_z > max_threads:
        return STATUS_DISPATCH_EXCEEDS_PIPELINE

    return _check_bindings(context, bindings, binding_count)


@c_abi_export("pcc_metal_device_encode_dispatch")
def _encode_dispatch(
    context,
    command_buffer,
    pipeline,
    bindings,
    binding_count: i64,
    grid,
    threads,
) -> i64:
    """Encode one checked dispatch into ``command_buffer``; nothing commits."""
    encoder = _send(context, command_buffer, cstr("computeCommandEncoder"))
    if ptr_is_null(encoder):
        return STATUS_ENCODER_UNAVAILABLE
    _send_void1(context, encoder, cstr("setComputePipelineState:"), pipeline)
    index: i64 = 0
    while index < binding_count:
        record = ptr_add(bindings, index * BINDING_BYTES)
        if load_i64(record, BINDING_KIND) == BINDING_KIND_BUFFER:
            _send_bind(
                context, encoder, cstr("setBuffer:offset:atIndex:"),
                load_ptr(record, BINDING_POINTER),
                load_i64(record, BINDING_EXTENT),
                load_i64(record, BINDING_INDEX),
            )
        else:
            _send_bind(
                context, encoder, cstr("setBytes:length:atIndex:"),
                load_ptr(record, BINDING_POINTER),
                load_i64(record, BINDING_EXTENT),
                load_i64(record, BINDING_INDEX),
            )
        index = index + 1
    grid_x: i64 = load_i64(grid, EXTENT_X)
    grid_y: i64 = load_i64(grid, EXTENT_Y)
    grid_z: i64 = load_i64(grid, EXTENT_Z)
    threads_x: i64 = load_i64(threads, EXTENT_X)
    threads_y: i64 = load_i64(threads, EXTENT_Y)
    threads_z: i64 = load_i64(threads, EXTENT_Z)
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "void",
        ("ptr", "ptr", "{i64,i64,i64}", "{i64,i64,i64}"),
        (
            encoder,
            _selector(
                context, cstr("dispatchThreadgroups:threadsPerThreadgroup:")
            ),
            (grid_x, grid_y, grid_z),
            (threads_x, threads_y, threads_z),
        ),
        None,
    )
    _send_void(context, encoder, cstr("endEncoding"))
    return STATUS_OK


@c_abi_export("pcc_metal_device_dispatch_sync")
def pcc_metal_device_dispatch_sync(
    context,
    pipeline,
    bindings,
    binding_count: i64,
    grid,
    threads,
) -> i64:
    checked: i64 = _check_launch(
        context, pipeline, bindings, binding_count, grid, threads
    )
    if checked != STATUS_OK:
        return checked
    pool = _pool_push(context)
    command_buffer = _send(
        context, load_ptr(context, CONTEXT_QUEUE), cstr("commandBuffer")
    )
    if ptr_is_null(command_buffer):
        _pool_pop(context, pool)
        return STATUS_ENCODER_UNAVAILABLE
    encoded: i64 = _encode_dispatch(
        context, command_buffer, pipeline, bindings, binding_count, grid, threads
    )
    if encoded != STATUS_OK:
        _pool_pop(context, pool)
        return encoded
    _send_void(context, command_buffer, cstr("commit"))
    token: i64 = _wait_enter(context, frame_address())
    _send_void(context, command_buffer, cstr("waitUntilCompleted"))
    _wait_leave(context, token)
    state: i64 = _send_word(context, command_buffer, cstr("status"))
    _pool_pop(context, pool)
    if state != COMMAND_BUFFER_COMPLETED:
        return STATUS_COMMAND_FAILED
    return STATUS_OK


@c_abi_export("pcc_metal_device_copy_sync")
def pcc_metal_device_copy_sync(
    context,
    source,
    source_offset: i64,
    target,
    target_offset: i64,
    nbytes: i64,
) -> i64:
    """Copy ``nbytes`` from ``source`` at ``source_offset`` to ``target`` at
    ``target_offset`` on the device and wait for the copy.

    Both ranges must lie inside their buffers. The blit command goes to the
    default queue, so it runs after every command committed there before it.
    """
    if ptr_is_null(context) or ptr_is_null(source) or ptr_is_null(target):
        return STATUS_BAD_ARGUMENT
    if nbytes <= 0 or source_offset < 0 or target_offset < 0:
        return STATUS_BAD_ARGUMENT
    source_bytes: i64 = _send_word(context, source, cstr("length"))
    target_bytes: i64 = _send_word(context, target, cstr("length"))
    if nbytes > source_bytes or source_offset > source_bytes - nbytes:
        return STATUS_BAD_ARGUMENT
    if nbytes > target_bytes or target_offset > target_bytes - nbytes:
        return STATUS_BAD_ARGUMENT
    pool = _pool_push(context)
    command_buffer = _send(
        context, load_ptr(context, CONTEXT_QUEUE), cstr("commandBuffer")
    )
    if ptr_is_null(command_buffer):
        _pool_pop(context, pool)
        return STATUS_ENCODER_UNAVAILABLE
    encoder = _send(context, command_buffer, cstr("blitCommandEncoder"))
    if ptr_is_null(encoder):
        _pool_pop(context, pool)
        return STATUS_ENCODER_UNAVAILABLE
    call_c_abi(
        load_ptr(context, CONTEXT_SEND), "void",
        ("ptr", "ptr", "ptr", "i64", "ptr", "i64", "i64"),
        (
            encoder,
            _selector(
                context,
                cstr("copyFromBuffer:sourceOffset:toBuffer:destinationOffset:size:"),
            ),
            source, source_offset, target, target_offset, nbytes,
        ),
        None,
    )
    _send_void(context, encoder, cstr("endEncoding"))
    _send_void(context, command_buffer, cstr("commit"))
    token: i64 = _wait_enter(context, frame_address())
    _send_void(context, command_buffer, cstr("waitUntilCompleted"))
    _wait_leave(context, token)
    state: i64 = _send_word(context, command_buffer, cstr("status"))
    _pool_pop(context, pool)
    if state != COMMAND_BUFFER_COMPLETED:
        return STATUS_COMMAND_FAILED
    return STATUS_OK


@c_abi_export("pcc_metal_device_external_release")
def pcc_metal_device_external_release(buffer: i64, context) -> i64:
    """Release a buffer the external-resource registry owns.

    ``pcc_gc_external_resource_poll`` calls this with the registered handle
    and context once the buffer's fence is complete.
    """
    if buffer == 0:
        return STATUS_BAD_ARGUMENT
    return pcc_metal_device_buffer_release(context, int_to_ptr(buffer))


@c_abi_export("pcc_metal_device_external_release_function")
def pcc_metal_device_external_release_function():
    return function_addr("pcc_metal_device_external_release")


@c_abi_export("pcc_metal_device_event_create")
def pcc_metal_device_event_create(context, event_out) -> i64:
    if ptr_is_null(context) or ptr_is_null(event_out):
        return STATUS_BAD_ARGUMENT
    store_ptr(event_out, 0, null())
    event = _send(context, load_ptr(context, CONTEXT_DEVICE), cstr("newSharedEvent"))
    if ptr_is_null(event):
        return STATUS_EVENT_UNAVAILABLE
    store_ptr(event_out, 0, event)
    return STATUS_OK


@c_abi_export("pcc_metal_device_event_release")
def pcc_metal_device_event_release(context, event) -> i64:
    if ptr_is_null(context) or ptr_is_null(event):
        return STATUS_BAD_ARGUMENT
    _send_void(context, event, cstr("release"))
    return STATUS_OK


@c_abi_export("pcc_metal_device_event_value")
def pcc_metal_device_event_value(context, event, value_out) -> i64:
    """Read the signaled value without blocking."""
    if ptr_is_null(context) or ptr_is_null(event) or ptr_is_null(value_out):
        return STATUS_BAD_ARGUMENT
    store_i64(value_out, 0, _send_word(context, event, cstr("signaledValue")))
    return STATUS_OK


@c_abi_export("pcc_metal_device_event_wait")
def pcc_metal_device_event_wait(
    context, event, value: i64, timeout_ms: i64
) -> i64:
    if ptr_is_null(context) or ptr_is_null(event):
        return STATUS_BAD_ARGUMENT
    if value < 0 or timeout_ms < 0:
        return STATUS_BAD_ARGUMENT
    if _send_word(context, event, cstr("signaledValue")) >= value:
        return STATUS_OK
    wait = _selector(context, cstr("waitUntilSignaledValue:timeoutMS:"))
    # respondsToSelector: returns a BOOL; only its low byte is defined.
    responds: i64 = _send_word1(
        context, event, cstr("respondsToSelector:"), wait
    )
    if responds & 255 == 0:
        return STATUS_EVENT_UNAVAILABLE
    # The BOOL result is not read: the signaled value below is the answer.
    token: i64 = _wait_enter(context, frame_address())
    _send_void_word2(
        context, event, cstr("waitUntilSignaledValue:timeoutMS:"),
        value, timeout_ms,
    )
    _wait_leave(context, token)
    if _send_word(context, event, cstr("signaledValue")) >= value:
        return STATUS_OK
    return STATUS_EVENT_TIMEOUT


@c_abi_export("pcc_metal_device_event_signal")
def pcc_metal_device_event_signal(context, event, value: i64) -> i64:
    """Raise the event to ``value`` from the host; values only increase."""
    if ptr_is_null(context) or ptr_is_null(event) or value < 1:
        return STATUS_BAD_ARGUMENT
    if _send_word(context, event, cstr("signaledValue")) >= value:
        return STATUS_BAD_ARGUMENT
    _send_void_word(context, event, cstr("setSignaledValue:"), value)
    return STATUS_OK


@c_abi_export("pcc_metal_device_queue_create")
def pcc_metal_device_queue_create(context, queue_out) -> i64:
    """A further command queue on the context's device, owned by the caller."""
    if ptr_is_null(context) or ptr_is_null(queue_out):
        return STATUS_BAD_ARGUMENT
    store_ptr(queue_out, 0, null())
    queue = _send(
        context, load_ptr(context, CONTEXT_DEVICE), cstr("newCommandQueue")
    )
    if ptr_is_null(queue):
        return STATUS_QUEUE_UNAVAILABLE
    store_ptr(queue_out, 0, queue)
    return STATUS_OK


@c_abi_export("pcc_metal_device_own_queue")
def _own_queue(context, queue) -> i64:
    """1 when ``queue`` is the context's default queue."""
    if ptr_to_int(queue) == ptr_to_int(load_ptr(context, CONTEXT_QUEUE)):
        return 1
    return 0


@c_abi_export("pcc_metal_device_queue_release")
def pcc_metal_device_queue_release(context, queue) -> i64:
    """Release a queue from queue_create; close() releases the default one."""
    if ptr_is_null(context) or ptr_is_null(queue):
        return STATUS_BAD_ARGUMENT
    if _own_queue(context, queue) == 1:
        return STATUS_BAD_ARGUMENT
    _send_void(context, queue, cstr("release"))
    return STATUS_OK


@c_abi_export("pcc_metal_device_dispatch_async")
def pcc_metal_device_dispatch_async(
    context,
    pipeline,
    bindings,
    binding_count: i64,
    grid,
    threads,
    fence,
    command_out,
) -> i64:
    """dispatch_async_queue on the context's default queue."""
    queue = null()
    if not ptr_is_null(context):
        queue = load_ptr(context, CONTEXT_QUEUE)
    return pcc_metal_device_dispatch_async_queue(
        context, queue, pipeline, bindings, binding_count, grid, threads,
        fence, command_out,
    )


@c_abi_export("pcc_metal_device_dispatch_async_queue")
def pcc_metal_device_dispatch_async_queue(
    context,
    queue,
    pipeline,
    bindings,
    binding_count: i64,
    grid,
    threads,
    fence,
    command_out,
) -> i64:
    if ptr_is_null(command_out):
        return STATUS_BAD_ARGUMENT
    store_ptr(command_out, 0, null())
    if ptr_is_null(fence) or ptr_is_null(context) or ptr_is_null(queue):
        return STATUS_BAD_ARGUMENT
    wait_event = load_ptr(fence, FENCE_WAIT_EVENT)
    wait_value: i64 = load_i64(fence, FENCE_WAIT_VALUE)
    signal_event = load_ptr(fence, FENCE_SIGNAL_EVENT)
    signal_value: i64 = load_i64(fence, FENCE_SIGNAL_VALUE)
    if ptr_is_null(signal_event) or signal_value < 1:
        return STATUS_BAD_ARGUMENT
    if not ptr_is_null(wait_event) and wait_value < 1:
        return STATUS_BAD_ARGUMENT
    checked: i64 = _check_launch(
        context, pipeline, bindings, binding_count, grid, threads
    )
    if checked != STATUS_OK:
        return checked
    pool = _pool_push(context)
    if _own_queue(context, queue) == 0:
        owner = _send(context, queue, cstr("device"))
        if ptr_to_int(owner) != ptr_to_int(load_ptr(context, CONTEXT_DEVICE)):
            _pool_pop(context, pool)
            return STATUS_BAD_ARGUMENT
    # Unretained: the fence, not the command buffer, owns binding lifetimes.
    command_buffer = _send(
        context, queue, cstr("commandBufferWithUnretainedReferences"),
    )
    if ptr_is_null(command_buffer):
        _pool_pop(context, pool)
        return STATUS_ENCODER_UNAVAILABLE
    if not ptr_is_null(wait_event):
        _send_void_ptr_word(
            context, command_buffer, cstr("encodeWaitForEvent:value:"),
            wait_event, wait_value,
        )
    encoded: i64 = _encode_dispatch(
        context, command_buffer, pipeline, bindings, binding_count, grid, threads
    )
    if encoded != STATUS_OK:
        _pool_pop(context, pool)
        return encoded
    _send_void_ptr_word(
        context, command_buffer, cstr("encodeSignalEvent:value:"),
        signal_event, signal_value,
    )
    # The handle outlives this pool; command_finish releases it.
    _send(context, command_buffer, cstr("retain"))
    _send_void(context, command_buffer, cstr("commit"))
    _pool_pop(context, pool)
    store_ptr(command_out, 0, command_buffer)
    return STATUS_OK


@c_abi_export("pcc_metal_device_command_finish")
def pcc_metal_device_command_finish(context, command) -> i64:
    if ptr_is_null(context) or ptr_is_null(command):
        return STATUS_BAD_ARGUMENT
    token: i64 = _wait_enter(context, frame_address())
    _send_void(context, command, cstr("waitUntilCompleted"))
    _wait_leave(context, token)
    state: i64 = _send_word(context, command, cstr("status"))
    _send_void(context, command, cstr("release"))
    if state != COMMAND_BUFFER_COMPLETED:
        return STATUS_COMMAND_FAILED
    return STATUS_OK


@c_abi_export("pcc_metal_device_retire_init")
def pcc_metal_device_retire_init(retire, retire_bytes: i64) -> i64:
    """Prepare ``retire_bytes`` caller bytes as an empty retire record."""
    if ptr_is_null(retire):
        return STATUS_BAD_ARGUMENT
    capacity: i64 = (retire_bytes - RETIRE_HEADER_BYTES) // RETIRE_ENTRY_BYTES
    if retire_bytes < RETIRE_HEADER_BYTES or capacity < 1:
        return STATUS_BAD_ARGUMENT
    store_i64(retire, RETIRE_CAPACITY, capacity)
    store_i64(retire, RETIRE_COUNT, 0)
    return STATUS_OK


@c_abi_export("pcc_metal_device_release_after")
def pcc_metal_device_release_after(
    context, retire, kind: i64, handle, extent: i64, event, value: i64
) -> i64:
    """Record ``handle`` for release once ``event`` reaches ``value``."""
    if ptr_is_null(context) or ptr_is_null(retire) or ptr_is_null(handle):
        return STATUS_BAD_ARGUMENT
    if ptr_is_null(event) or value < 1:
        return STATUS_BAD_ARGUMENT
    if kind == RETIRE_KIND_OBJECT:
        if extent != 0:
            return STATUS_BAD_ARGUMENT
    elif kind == RETIRE_KIND_PAGES:
        page_bytes: i64 = load_i64(context, CONTEXT_PAGE_BYTES)
        if extent <= 0 or extent % page_bytes != 0:
            return STATUS_BAD_ARGUMENT
        if ptr_to_int(handle) % page_bytes != 0:
            return STATUS_BAD_ARGUMENT
    else:
        return STATUS_BAD_ARGUMENT
    count: i64 = load_i64(retire, RETIRE_COUNT)
    capacity: i64 = load_i64(retire, RETIRE_CAPACITY)
    if count < 0 or count > capacity:
        return STATUS_BAD_ARGUMENT
    if count == capacity:
        return STATUS_RETIRE_FULL
    entry = ptr_add(retire, RETIRE_HEADER_BYTES + count * RETIRE_ENTRY_BYTES)
    store_i64(entry, RETIRE_ENTRY_KIND, kind)
    store_ptr(entry, RETIRE_ENTRY_HANDLE, handle)
    store_i64(entry, RETIRE_ENTRY_EXTENT, extent)
    # The record keeps its own reference, so the caller may drop the event.
    _send(context, event, cstr("retain"))
    store_ptr(entry, RETIRE_ENTRY_EVENT, event)
    store_i64(entry, RETIRE_ENTRY_VALUE, value)
    store_i64(retire, RETIRE_COUNT, count + 1)
    return STATUS_OK


@c_abi_export("pcc_metal_device_retire_entry")
def _retire_entry(context, entry) -> i64:
    """Release one ready entry and the record's reference to its event."""
    status: i64 = STATUS_OK
    handle = load_ptr(entry, RETIRE_ENTRY_HANDLE)
    if load_i64(entry, RETIRE_ENTRY_KIND) == RETIRE_KIND_OBJECT:
        _send_void(context, handle, cstr("release"))
    elif page_free(handle, load_i64(entry, RETIRE_ENTRY_EXTENT)) != 0:
        status = STATUS_RELEASE_FAILED
    _send_void(context, load_ptr(entry, RETIRE_ENTRY_EVENT), cstr("release"))
    return status


@c_abi_export("pcc_metal_device_retire")
def pcc_metal_device_retire(context, retire, released_out) -> i64:
    """Release every entry whose event reached its value; never blocks."""
    if ptr_is_null(context) or ptr_is_null(retire) or ptr_is_null(released_out):
        return STATUS_BAD_ARGUMENT
    store_i64(released_out, 0, 0)
    count: i64 = load_i64(retire, RETIRE_COUNT)
    if count < 0 or count > load_i64(retire, RETIRE_CAPACITY):
        return STATUS_BAD_ARGUMENT
    status: i64 = STATUS_OK
    kept: i64 = 0
    index: i64 = 0
    while index < count:
        entry = ptr_add(retire, RETIRE_HEADER_BYTES + index * RETIRE_ENTRY_BYTES)
        reached: i64 = _send_word(
            context, load_ptr(entry, RETIRE_ENTRY_EVENT), cstr("signaledValue")
        )
        if reached >= load_i64(entry, RETIRE_ENTRY_VALUE):
            if _retire_entry(context, entry) != STATUS_OK:
                status = STATUS_RELEASE_FAILED
        else:
            if kept != index:
                memcpy(
                    ptr_add(retire, RETIRE_HEADER_BYTES + kept * RETIRE_ENTRY_BYTES),
                    entry,
                    RETIRE_ENTRY_BYTES,
                )
            kept = kept + 1
        index = index + 1
    store_i64(retire, RETIRE_COUNT, kept)
    store_i64(released_out, 0, count - kept)
    return status


@c_abi_export("pcc_metal_device_retire_wait")
def pcc_metal_device_retire_wait(
    context, retire, timeout_ms: i64, released_out
) -> i64:
    """Release every entry, waiting for the oldest pending value each time."""
    if ptr_is_null(context) or ptr_is_null(retire) or ptr_is_null(released_out):
        return STATUS_BAD_ARGUMENT
    store_i64(released_out, 0, 0)
    if timeout_ms < 0:
        return STATUS_BAD_ARGUMENT
    released = stack_alloc(8)
    total: i64 = 0
    status: i64 = STATUS_OK
    done: i64 = 0
    while done == 0:
        swept: i64 = pcc_metal_device_retire(context, retire, released)
        total = total + load_i64(released, 0)
        if swept == STATUS_BAD_ARGUMENT:
            status = swept
            done = 1
        else:
            if swept != STATUS_OK:
                status = swept
            if load_i64(retire, RETIRE_COUNT) == 0:
                done = 1
            else:
                oldest = ptr_add(retire, RETIRE_HEADER_BYTES)
                waited: i64 = pcc_metal_device_event_wait(
                    context,
                    load_ptr(oldest, RETIRE_ENTRY_EVENT),
                    load_i64(oldest, RETIRE_ENTRY_VALUE),
                    timeout_ms,
                )
                if waited != STATUS_OK:
                    status = waited
                    done = 1
    store_i64(released_out, 0, total)
    return status


@c_abi_export("pcc_metal_device_map_descriptor")
def _map_descriptor(context, fd: i64, offset: i64, nbytes: i64, pages_out, mapped_out) -> i64:
    """Map ``nbytes`` of the open file ``fd`` from ``offset``, read-only."""
    page_bytes: i64 = load_i64(context, CONTEXT_PAGE_BYTES)
    if offset < 0 or nbytes <= 0 or offset % page_bytes != 0:
        return STATUS_BAD_ARGUMENT
    mmap = darwin_libsystem_symbol(cstr("mmap"))
    if ptr_is_null(mmap):
        return STATUS_SYMBOL_UNAVAILABLE
    size: i64 = seek_file(fd, 0, SEEK_END)
    if size < 0:
        return STATUS_FILE_UNAVAILABLE
    if nbytes > size - offset:
        return STATUS_BAD_ARGUMENT
    mapped: i64 = nbytes + page_bytes - 1
    mapped = mapped - mapped % page_bytes
    slot = stack_alloc(8)
    call_c_abi(
        mmap, "ptr", ("ptr", "i64", "i32", "i32", "i32", "i64"),
        (null(), mapped, PROT_READ, MAP_SHARED, fd, offset),
        slot,
    )
    pages = load_ptr(slot, 0)
    if ptr_is_null(pages) or ptr_to_int(pages) == -1:
        return STATUS_FILE_UNAVAILABLE
    store_ptr(pages_out, 0, pages)
    store_i64(mapped_out, 0, mapped)
    return STATUS_OK


@c_abi_export("pcc_metal_device_file_map")
def pcc_metal_device_file_map(
    context, path, offset: i64, nbytes: i64, pages_out, mapped_out
) -> i64:
    """Map ``nbytes`` of a file from page-aligned ``offset``, read-only."""
    if ptr_is_null(context) or ptr_is_null(path):
        return STATUS_BAD_ARGUMENT
    if ptr_is_null(pages_out) or ptr_is_null(mapped_out):
        return STATUS_BAD_ARGUMENT
    store_ptr(pages_out, 0, null())
    store_i64(mapped_out, 0, 0)
    page_bytes: i64 = load_i64(context, CONTEXT_PAGE_BYTES)
    if offset < 0 or nbytes <= 0 or offset % page_bytes != 0:
        return STATUS_BAD_ARGUMENT
    fd: i64 = open_readonly(path)
    if fd < 0:
        return STATUS_FILE_UNAVAILABLE
    status: i64 = _map_descriptor(context, fd, offset, nbytes, pages_out, mapped_out)
    # The mapping keeps the file; the descriptor is not needed any more.
    close(fd)
    return status


@c_abi_export("pcc_metal_device_buffer_max_length")
def pcc_metal_device_buffer_max_length(context) -> i64:
    """The device's largest buffer in bytes, or 0 without a context."""
    if ptr_is_null(context):
        return 0
    return _send_word(
        context, load_ptr(context, CONTEXT_DEVICE), cstr("maxBufferLength")
    )


@c_abi_export("pcc_metal_device_chunk_span")
def _chunk_span(context, mapped: i64, span: i64, overlap: i64) -> i64:
    """The chunk span ``span`` selects, or 0 when the chunking is invalid."""
    page_bytes: i64 = load_i64(context, CONTEXT_PAGE_BYTES)
    limit: i64 = pcc_metal_device_buffer_max_length(context)
    limit = limit - limit % page_bytes
    chunk: i64 = span
    if chunk == 0:
        chunk = limit
    if mapped <= 0 or mapped % page_bytes != 0:
        return 0
    if chunk <= 0 or chunk % page_bytes != 0 or chunk > limit:
        return 0
    if overlap < 0 or overlap % page_bytes != 0 or overlap >= chunk:
        return 0
    return chunk


@c_abi_export("pcc_metal_device_chunk_count")
def _chunk_count(mapped: i64, chunk: i64, overlap: i64) -> i64:
    if mapped <= chunk:
        return 1
    stride: i64 = chunk - overlap
    return 1 + (mapped - chunk + stride - 1) // stride


@c_abi_export("pcc_metal_device_buffer_wrap_chunks")
def pcc_metal_device_buffer_wrap_chunks(
    context, pages, mapped: i64, span: i64, overlap: i64,
    buffers, capacity: i64, count_out,
) -> i64:
    """Cover ``mapped`` page bytes with overlapping no-copy buffers."""
    if ptr_is_null(context) or ptr_is_null(pages):
        return STATUS_BAD_ARGUMENT
    if ptr_is_null(buffers) or ptr_is_null(count_out):
        return STATUS_BAD_ARGUMENT
    store_i64(count_out, 0, 0)
    chunk: i64 = _chunk_span(context, mapped, span, overlap)
    if chunk == 0:
        return STATUS_BAD_ARGUMENT
    count: i64 = _chunk_count(mapped, chunk, overlap)
    store_i64(count_out, 0, count)
    if capacity < count:
        return STATUS_BAD_ARGUMENT
    stride: i64 = chunk - overlap
    status: i64 = STATUS_OK
    made: i64 = 0
    while made < count and status == STATUS_OK:
        start: i64 = made * stride
        length: i64 = mapped - start
        if length > chunk:
            length = chunk
        status = pcc_metal_device_buffer_wrap(
            context, ptr_add(pages, start), length, ptr_add(buffers, made * 8)
        )
        if status == STATUS_OK:
            made = made + 1
    if status != STATUS_OK:
        index: i64 = 0
        while index < made:
            _send_void(context, load_ptr(buffers, index * 8), cstr("release"))
            store_ptr(buffers, index * 8, null())
            index = index + 1
        store_i64(count_out, 0, 0)
    return status


@c_abi_export("pcc_metal_device_chunk_locate")
def pcc_metal_device_chunk_locate(
    context, mapped: i64, span: i64, overlap: i64,
    offset: i64, length: i64, location_out,
) -> i64:
    """The chunk holding ``length`` bytes at ``offset``, and the offset in it."""
    if ptr_is_null(context) or ptr_is_null(location_out):
        return STATUS_BAD_ARGUMENT
    store_i64(location_out, LOCATION_CHUNK, 0)
    store_i64(location_out, LOCATION_OFFSET, 0)
    chunk: i64 = _chunk_span(context, mapped, span, overlap)
    if chunk == 0:
        return STATUS_BAD_ARGUMENT
    if offset < 0 or length <= 0 or length > mapped - offset:
        return STATUS_BAD_ARGUMENT
    stride: i64 = chunk - overlap
    index: i64 = offset // stride
    last: i64 = _chunk_count(mapped, chunk, overlap) - 1
    if index > last:
        index = last
    start: i64 = index * stride
    end: i64 = start + chunk
    if end > mapped:
        end = mapped
    if offset + length > end:
        return STATUS_BAD_ARGUMENT
    store_i64(location_out, LOCATION_CHUNK, index)
    store_i64(location_out, LOCATION_OFFSET, offset - start)
    return STATUS_OK


@c_abi_export("pcc_metal_device_page_bytes")
def pcc_metal_device_page_bytes(context) -> i64:
    """The page size mappings and wrapped buffers use, or 0 without a context."""
    if ptr_is_null(context):
        return 0
    return load_i64(context, CONTEXT_PAGE_BYTES)


@c_abi_export("pcc_metal_device_mapping_create")
def pcc_metal_device_mapping_create(
    context, fd: i64, nbytes: i64, span: i64, overlap: i64, record_out
) -> i64:
    """Map the first ``nbytes`` of the open file ``fd`` and cover them with
    no-copy chunks; the record owns the pages and the chunk buffers."""
    if ptr_is_null(context) or ptr_is_null(record_out) or fd < 0:
        return STATUS_BAD_ARGUMENT
    store_ptr(record_out, 0, null())
    pages_slot = stack_alloc(8)
    mapped_slot = stack_alloc(8)
    store_ptr(pages_slot, 0, null())
    store_i64(mapped_slot, 0, 0)
    status: i64 = _map_descriptor(context, fd, 0, nbytes, pages_slot, mapped_slot)
    if status != STATUS_OK:
        return status
    pages = load_ptr(pages_slot, 0)
    mapped: i64 = load_i64(mapped_slot, 0)
    chunk: i64 = _chunk_span(context, mapped, span, overlap)
    if chunk == 0:
        page_free(pages, mapped)
        return STATUS_BAD_ARGUMENT
    count: i64 = _chunk_count(mapped, chunk, overlap)
    record = calloc(1, MAPPING_BUFFERS + count * 8)
    if ptr_is_null(record):
        page_free(pages, mapped)
        return STATUS_OUT_OF_MEMORY
    made = stack_alloc(8)
    status = pcc_metal_device_buffer_wrap_chunks(
        context, pages, mapped, chunk, overlap,
        ptr_add(record, MAPPING_BUFFERS), count, made,
    )
    if status != STATUS_OK:
        free(record)
        page_free(pages, mapped)
        return status
    store_ptr(record, MAPPING_PAGES, pages)
    store_i64(record, MAPPING_MAPPED, mapped)
    store_i64(record, MAPPING_SPAN, chunk)
    store_i64(record, MAPPING_OVERLAP, overlap)
    store_i64(record, MAPPING_COUNT, count)
    store_ptr(record_out, 0, record)
    return STATUS_OK


@c_abi_export("pcc_metal_device_mapping_locate")
def pcc_metal_device_mapping_locate(
    context, record, offset: i64, length: i64, location_out
) -> i64:
    """The chunk of a mapping record holding ``length`` bytes at ``offset``."""
    if ptr_is_null(record):
        return STATUS_BAD_ARGUMENT
    return pcc_metal_device_chunk_locate(
        context, load_i64(record, MAPPING_MAPPED), load_i64(record, MAPPING_SPAN),
        load_i64(record, MAPPING_OVERLAP), offset, length, location_out,
    )


@c_abi_export("pcc_metal_device_mapping_release")
def pcc_metal_device_mapping_release(context, record) -> i64:
    """Release a mapping record's chunk buffers, then unmap its pages, then
    free the record."""
    if ptr_is_null(context) or ptr_is_null(record):
        return STATUS_BAD_ARGUMENT
    status: i64 = STATUS_OK
    count: i64 = load_i64(record, MAPPING_COUNT)
    index: i64 = 0
    while index < count:
        buffer = load_ptr(record, MAPPING_BUFFERS + index * 8)
        if ptr_is_null(buffer) == 0:
            if pcc_metal_device_buffer_release(context, buffer) != STATUS_OK:
                status = STATUS_RELEASE_FAILED
        index = index + 1
    pages = load_ptr(record, MAPPING_PAGES)
    if ptr_is_null(pages) == 0:
        if page_free(pages, load_i64(record, MAPPING_MAPPED)) != 0:
            status = STATUS_RELEASE_FAILED
    free(record)
    return status


@c_abi_export("pcc_metal_device_external_release_mapping")
def pcc_metal_device_external_release_mapping(record: i64, context) -> i64:
    """Release a mapping record the external-resource registry owns."""
    if record == 0:
        return STATUS_BAD_ARGUMENT
    return pcc_metal_device_mapping_release(context, int_to_ptr(record))


@c_abi_export("pcc_metal_device_external_release_mapping_function")
def pcc_metal_device_external_release_mapping_function():
    return function_addr("pcc_metal_device_external_release_mapping")


@c_abi_export("pcc_metal_device_align8")
def _align8(size: i64) -> i64:
    return size + 7 - (size + 7) % 8


@c_abi_export("pcc_metal_device_packet_result_bytes")
def pcc_metal_device_packet_result_bytes(packet, packet_bytes: i64) -> i64:
    """Result size for a well-formed packet, or 0 when it is malformed.

    Every length is bounded by ``packet_bytes`` before it is added, and the
    regions must end exactly at the end of the packet.
    """
    if ptr_is_null(packet) or packet_bytes < PACKET_HEADER_BYTES:
        return 0
    if packet_bytes > PACKET_MAX_BYTES:
        return 0
    if load_i64(packet, PACKET_MAGIC_AT) != PACKET_MAGIC:
        return 0
    source_bytes: i64 = load_i64(packet, PACKET_SOURCE_BYTES)
    function_bytes: i64 = load_i64(packet, PACKET_FUNCTION_BYTES)
    count: i64 = load_i64(packet, PACKET_BINDING_COUNT)
    if source_bytes < 2 or source_bytes > packet_bytes:
        return 0
    if function_bytes < 2 or function_bytes > packet_bytes:
        return 0
    if count < 0 or count > MAX_BINDING_INDEX + 1:
        return 0
    if load_i64(packet, PACKET_LANGUAGE_VERSION) < 0:
        return 0
    if load_i64(packet, PACKET_MATH_MODE) < MATH_MODE_DEFAULT:
        return 0
    if load_i64(packet, PACKET_MATH_MODE) > MATH_MODE_FAST:
        return 0
    source_at: i64 = PACKET_HEADER_BYTES + count * PACKET_BINDING_BYTES
    function_at: i64 = source_at + _align8(source_bytes)
    offset: i64 = function_at + _align8(function_bytes)
    if offset > packet_bytes:
        return 0
    if load_i8(packet, source_at + source_bytes - 1) != 0:
        return 0
    if load_i8(packet, function_at + function_bytes - 1) != 0:
        return 0
    result: i64 = RESULT_FIXED_BYTES
    index: i64 = 0
    while index < count:
        record = ptr_add(
            packet, PACKET_HEADER_BYTES + index * PACKET_BINDING_BYTES
        )
        kind: i64 = load_i64(record, PACKET_BINDING_KIND)
        nbytes: i64 = load_i64(record, PACKET_BINDING_NBYTES)
        readback: i64 = load_i64(record, PACKET_BINDING_READBACK)
        if kind != BINDING_KIND_BUFFER and kind != BINDING_KIND_BYTES:
            return 0
        if nbytes <= 0 or nbytes > packet_bytes:
            return 0
        if readback != 0 and readback != 1:
            return 0
        if readback == 1 and kind != BINDING_KIND_BUFFER:
            return 0
        offset = offset + _align8(nbytes)
        if offset > packet_bytes:
            return 0
        if readback == 1:
            result = result + RESULT_RECORD_HEADER_BYTES + _align8(nbytes)
        index = index + 1
    if offset != packet_bytes:
        return 0
    return result


@c_abi_export("pcc_metal_device_packet_fail")
def _packet_fail(result, stage: i64, status: i64) -> i64:
    store_i64(result, RESULT_STAGE, stage)
    store_i64(result, RESULT_STATUS, status)
    return RESULT_FIXED_BYTES


@c_abi_export("pcc_metal_device_packet_release_buffers")
def _packet_release_buffers(context, bindings, binding_count: i64) -> i64:
    index: i64 = 0
    while index < binding_count:
        record = ptr_add(bindings, index * BINDING_BYTES)
        if load_i64(record, BINDING_KIND) == BINDING_KIND_BUFFER:
            if not ptr_is_null(load_ptr(record, BINDING_POINTER)):
                pcc_metal_device_buffer_release(
                    context, load_ptr(record, BINDING_POINTER)
                )
        index = index + 1
    return STATUS_OK


@c_abi_export("pcc_metal_device_launch_packet")
def pcc_metal_device_launch_packet(
    packet,
    packet_bytes: i64,
    result,
    result_capacity: i64,
) -> i64:
    """Run one launch packet and return the number of result bytes written.

    Zero means that no result could be written at all. Otherwise the result
    names the stage and status; read-back records follow only for STAGE_DONE.
    """
    if ptr_is_null(result) or result_capacity < RESULT_FIXED_BYTES:
        return 0
    memset(result, 0, RESULT_FIXED_BYTES)
    store_i64(result, RESULT_MAGIC_AT, RESULT_MAGIC)
    needed: i64 = pcc_metal_device_packet_result_bytes(packet, packet_bytes)
    if needed == 0 or result_capacity < needed:
        return _packet_fail(result, STAGE_PACKET, STATUS_BAD_ARGUMENT)
    count: i64 = load_i64(packet, PACKET_BINDING_COUNT)
    source_at: i64 = PACKET_HEADER_BYTES + count * PACKET_BINDING_BYTES
    function_at: i64 = source_at + _align8(load_i64(packet, PACKET_SOURCE_BYTES))
    data_at: i64 = function_at + _align8(load_i64(packet, PACKET_FUNCTION_BYTES))

    context_slot = stack_alloc(8)
    status: i64 = pcc_metal_device_open(context_slot)
    if status != STATUS_OK:
        return _packet_fail(result, STAGE_OPEN, status)
    context = load_ptr(context_slot, 0)
    if load_i64(packet, PACKET_LANGUAGE_VERSION) != 0:
        pcc_metal_device_set_language_version(
            context, load_i64(packet, PACKET_LANGUAGE_VERSION)
        )
    store_i64(
        result, RESULT_LANGUAGE_VERSION,
        load_i64(context, CONTEXT_LANGUAGE_VERSION),
    )
    pcc_metal_device_set_math_mode(context, load_i64(packet, PACKET_MATH_MODE))

    pipeline_slot = stack_alloc(8)
    status = pcc_metal_device_pipeline_create(
        context, ptr_add(packet, source_at), ptr_add(packet, function_at),
        pipeline_slot, ptr_add(result, RESULT_HEADER_BYTES),
        RESULT_DIAGNOSTIC_BYTES,
    )
    if status != STATUS_OK:
        pcc_metal_device_close(context)
        return _packet_fail(result, STAGE_PIPELINE, status)
    pipeline = load_ptr(pipeline_slot, 0)
    limits = stack_alloc(24)
    pcc_metal_device_pipeline_limits(context, pipeline, limits)
    store_i64(result, RESULT_MAX_THREADS, load_i64(limits, LIMIT_MAX_THREADS))
    store_i64(
        result, RESULT_EXECUTION_WIDTH, load_i64(limits, LIMIT_EXECUTION_WIDTH)
    )

    bindings = calloc(count + 1, BINDING_BYTES)
    if ptr_is_null(bindings):
        pcc_metal_device_pipeline_release(context, pipeline)
        pcc_metal_device_close(context)
        return _packet_fail(result, STAGE_BUFFER, STATUS_OUT_OF_MEMORY)
    buffer_slot = stack_alloc(8)
    cursor: i64 = data_at
    index: i64 = 0
    while index < count and status == STATUS_OK:
        descriptor = ptr_add(
            packet, PACKET_HEADER_BYTES + index * PACKET_BINDING_BYTES
        )
        record = ptr_add(bindings, index * BINDING_BYTES)
        nbytes: i64 = load_i64(descriptor, PACKET_BINDING_NBYTES)
        store_i64(record, BINDING_INDEX, load_i64(descriptor, PACKET_BINDING_INDEX))
        if load_i64(descriptor, PACKET_BINDING_KIND) == BINDING_KIND_BUFFER:
            store_i64(record, BINDING_KIND, BINDING_KIND_BUFFER)
            status = pcc_metal_device_buffer_create(context, nbytes, buffer_slot)
            if status == STATUS_OK:
                store_ptr(record, BINDING_POINTER, load_ptr(buffer_slot, 0))
                store_i64(record, BINDING_EXTENT, 0)
                memcpy(
                    pcc_metal_device_buffer_contents(
                        context, load_ptr(buffer_slot, 0)
                    ),
                    ptr_add(packet, cursor),
                    nbytes,
                )
        else:
            store_i64(record, BINDING_KIND, BINDING_KIND_BYTES)
            store_ptr(record, BINDING_POINTER, ptr_add(packet, cursor))
            store_i64(record, BINDING_EXTENT, nbytes)
        cursor = cursor + _align8(nbytes)
        index = index + 1

    written: i64 = RESULT_FIXED_BYTES
    if status != STATUS_OK:
        _packet_fail(result, STAGE_BUFFER, status)
    else:
        status = pcc_metal_device_dispatch_sync(
            context, pipeline, bindings, count,
            ptr_add(packet, PACKET_GRID), ptr_add(packet, PACKET_THREADS),
        )
        if status != STATUS_OK:
            _packet_fail(result, STAGE_DISPATCH, status)
        else:
            records: i64 = 0
            index = 0
            while index < count:
                descriptor = ptr_add(
                    packet, PACKET_HEADER_BYTES + index * PACKET_BINDING_BYTES
                )
                if load_i64(descriptor, PACKET_BINDING_READBACK) == 1:
                    nbytes = load_i64(descriptor, PACKET_BINDING_NBYTES)
                    out = ptr_add(result, written)
                    memset(out, 0, RESULT_RECORD_HEADER_BYTES + _align8(nbytes))
                    store_i64(
                        out, RESULT_RECORD_INDEX,
                        load_i64(descriptor, PACKET_BINDING_INDEX),
                    )
                    store_i64(out, RESULT_RECORD_NBYTES, nbytes)
                    memcpy(
                        ptr_add(out, RESULT_RECORD_HEADER_BYTES),
                        pcc_metal_device_buffer_contents(
                            context,
                            load_ptr(
                                ptr_add(bindings, index * BINDING_BYTES),
                                BINDING_POINTER,
                            ),
                        ),
                        nbytes,
                    )
                    written = (
                        written + RESULT_RECORD_HEADER_BYTES + _align8(nbytes)
                    )
                    records = records + 1
                index = index + 1
            store_i64(result, RESULT_READBACK_COUNT, records)
            store_i64(result, RESULT_STAGE, STAGE_DONE)
            store_i64(result, RESULT_STATUS, STATUS_OK)

    _packet_release_buffers(context, bindings, count)
    free(bindings)
    pcc_metal_device_pipeline_release(context, pipeline)
    pcc_metal_device_close(context)
    return written


@c_abi_export("pcc_metal_device_packet_main")
def pcc_metal_device_packet_main() -> i64:
    """Process entry: read one launch packet from fd 0, write its result to fd 1."""
    capacity: i64 = 65536
    packet = calloc(1, capacity)
    if ptr_is_null(packet):
        return PROCESS_INPUT_FAILED
    size: i64 = 0
    done: i64 = 0
    while done == 0:
        if size == capacity:
            if capacity >= PACKET_MAX_BYTES:
                free(packet)
                return PROCESS_INPUT_FAILED
            capacity = capacity * 2
            grown = realloc(packet, capacity)
            if ptr_is_null(grown):
                free(packet)
                return PROCESS_INPUT_FAILED
            packet = grown
        got: i64 = read(0, ptr_add(packet, size), capacity - size)
        if got < 0:
            free(packet)
            return PROCESS_INPUT_FAILED
        if got == 0:
            done = 1
        else:
            size = size + got

    result_capacity: i64 = pcc_metal_device_packet_result_bytes(packet, size)
    if result_capacity < RESULT_FIXED_BYTES:
        result_capacity = RESULT_FIXED_BYTES
    result = calloc(1, result_capacity)
    if ptr_is_null(result):
        free(packet)
        return PROCESS_OUTPUT_FAILED
    written: i64 = pcc_metal_device_launch_packet(
        packet, size, result, result_capacity
    )
    status: i64 = PROCESS_OK
    if written == 0:
        status = PROCESS_OUTPUT_FAILED
    offset: i64 = 0
    while offset < written and status == PROCESS_OK:
        sent: i64 = write(1, ptr_add(result, offset), written - offset)
        if sent <= 0:
            status = PROCESS_OUTPUT_FAILED
        else:
            offset = offset + sent
    free(result)
    free(packet)
    return status
