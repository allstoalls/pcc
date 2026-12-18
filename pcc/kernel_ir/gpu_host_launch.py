"""Generate the host-side launch code for ``@gpu.kernel`` functions.

A program that launches a kernel is ordinary pcc-compiled Python. For each
kernel the compiler emits a small Python wrapper into the host module; the
wrapper packs its arguments and calls one shared helper, which builds a launch
packet in native memory and hands it to the owned Metal device runtime
(``pcc_metal_device_launch_packet``) linked into the same executable.

Everything generated here is plain Python plus ``pcc.extern`` declarations and
``pcc.unsafe`` intrinsics. No Objective-C bridge, metallib or external tool is
involved, and nothing is imported from another module, so the host program
stays a single-file compile.

The packet and result offsets are taken from ``pcc.gpu_runtime.metal_device``
at generation time; that module remains their only definition.

A module that creates device-resident tensors (``gpu.tensor``, ``gpu.zeros``)
also gets the resident runtime: one device context per process, opened on
first use, a pipeline per kernel compiled once, and a launch that binds each
tensor's own device buffer instead of copying it. The runtime's
external-resource registry owns each tensor's buffer: the tensor holds one
reference and every launch or read that uses it holds another while it runs,
so a release frees the buffer only once nothing that uses it is still
running. A launch whose kernel can raise first copies every tensor it writes
on the device and copies it back when a thread raises, so the tensors are left
as they were, as buffers are by the copying launch. ``gpu.map_file`` maps a
file read-only and covers it with no-copy device chunks; the registry owns the
mapping, which the mapping object and each tensor made from it hold, and a
tensor over the file binds its chunk at the tensor's offset in it.
"""

from __future__ import annotations

import ast
import struct
from dataclasses import dataclass
from typing import Sequence

from pcc.gpu_runtime import metal_device as abi
from pcc.kernel_ir import ir as kernel_ir
from pcc.kernel_ir import metal_finalize


class GpuHostLaunchError(ValueError):
    """A kernel cannot be given a host launcher."""


@dataclass(frozen=True)
class GpuLaunchBinding:
    """One kernel parameter as the host launcher sees it."""

    name: str
    kind: str
    dtype: str
    index: int
    written: bool = False
    role: str = "argument"
    """``argument`` for a kernel parameter; ``count`` and ``status`` for the
    thread count and the status word the launch itself supplies."""


@dataclass(frozen=True)
class GpuKernelLaunch:
    """What the host needs to launch one kernel."""

    name: str
    entry: str
    source: str
    bindings: tuple[GpuLaunchBinding, ...]
    threads: int
    group: bool = False
    """A group kernel: launched with ``count`` and ``group`` shapes; every
    thread of every group runs, and the status buffer has one record per
    group."""
    simd: bool = False
    """The group kernel shuffles: its group's thread count is a multiple of
    the SIMD width."""


_ELEMENT_BYTES = {"f32": 4, "i32": 4, "u32": 4, "bf16": 2}
_SCALAR_PACKERS = {
    "f32": "_pcc_gpu_f32_bytes",
    "i32": "_pcc_gpu_i32_bytes",
    "u32": "_pcc_gpu_u32_bytes",
}


# Kept as text: it is emitted into the host program, and the compiler must
# not depend on reading its own source at run time. Tests execute this text
# under CPython against the C conversion.
F32_BITS_SOURCE = '''def _pcc_gpu_f32_bits(bits: int) -> int:
    """Binary32 bits of the binary64 value ``bits``, rounded to nearest even.

    This is the C conversion from ``double`` to ``float``: out-of-range values
    become infinity and tiny ones become a subnormal or zero. Only integer
    operations are used, so the same text runs in a pcc-compiled program.
    """
    bits = bits & 0xFFFFFFFFFFFFFFFF
    sign: int = (bits >> 63) << 31
    exponent: int = (bits >> 52) & 0x7FF
    fraction: int = bits & 0xFFFFFFFFFFFFF
    if exponent == 0x7FF:
        if fraction == 0:
            return sign | 0x7F800000
        return sign | 0x7FC00000 | (fraction >> 29)
    if exponent == 0:
        # Zero, or a binary64 subnormal far below the smallest binary32 value.
        return sign
    mantissa: int = fraction | 0x10000000000000
    power: int = exponent - 1023
    if power > 127:
        return sign | 0x7F800000
    shift: int = 29
    if power < -126:
        shift = 29 + (-126 - power)
        if shift > 53:
            return sign
    quotient: int = mantissa >> shift
    remainder: int = mantissa & ((1 << shift) - 1)
    half: int = 1 << (shift - 1)
    if remainder > half or (remainder == half and (quotient & 1) == 1):
        quotient = quotient + 1
    if power < -126:
        # A subnormal; a carry into bit 23 is exactly the smallest normal.
        return sign | quotient
    if quotient == 0x1000000:
        quotient = 0x800000
        power = power + 1
        if power > 127:
            return sign | 0x7F800000
    return sign | ((power + 127) << 23) | (quotient & 0x7FFFFF)
'''


F32_WIDEN_SOURCE = '''def _pcc_gpu_f64_bits_of_f32(bits: int) -> int:
    """Binary64 bits of the binary32 value with bits ``bits``.

    Binary64 holds every binary32 value exactly, a NaN's payload included.
    Only integer operations are used, so the same text runs in a pcc-compiled
    program.
    """
    sign: int = ((bits >> 31) & 1) << 63
    exponent: int = (bits >> 23) & 255
    fraction: int = bits & 0x7FFFFF
    if exponent == 255:
        return sign | 0x7FF0000000000000 | (fraction << 29)
    if exponent == 0:
        if fraction == 0:
            return sign
        # A subnormal, fraction * 2**-149: normalize the fraction.
        power: int = -126
        while fraction < 0x800000:
            fraction = fraction << 1
            power = power - 1
        return sign | ((power + 1023) << 52) | ((fraction & 0x7FFFFF) << 29)
    return sign | ((exponent + 896) << 52) | (fraction << 29)
'''


_PRELUDE_IMPORTS = '''from pcc.extern import extern, c_int64, c_obj, c_rawptr, c_void
from pcc.unsafe import (
    f64_bits,
    frame_address,
    free,
    load_f64,
    load_i8,
    load_i64,
    malloc,
    memcpy,
    memset,
    ptr_add,
    ptr_is_null,
    store_i64,
)

_pcc_gpu_launch_packet = extern(
    "pcc_metal_device_launch_packet",
    (c_rawptr, c_int64, c_rawptr, c_int64),
    c_int64,
)
_pcc_gpu_packet_result_bytes = extern(
    "pcc_metal_device_packet_result_bytes", (c_rawptr, c_int64), c_int64
)
_pcc_gpu_bytes_new = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)
_pcc_gpu_blocking_enter = extern(
    "pcc_thread_blocking_enter", (c_rawptr,), c_int64
)
_pcc_gpu_blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
'''

# ``@NAME@`` placeholders are replaced with offsets from the device runtime.
# Raw addresses stay local integers; every managed value is copied into the
# packet before the device call, so the call itself touches native memory only
# and runs in the runtime's blocked state.
_LAUNCH_HELPER = '''
def _pcc_gpu_word_bytes(value: int) -> bytes:
    return bytes([
        value & 255, (value >> 8) & 255, (value >> 16) & 255, (value >> 24) & 255,
    ])


def _pcc_gpu_u32_bytes(value) -> bytes:
    number: int = int(value)
    if number < 0 or number > 4294967295:
        raise ValueError("gpu.launch: u32 argument is out of range")
    return _pcc_gpu_word_bytes(number)


def _pcc_gpu_i32_bytes(value) -> bytes:
    number: int = int(value)
    if number < -2147483648 or number > 2147483647:
        raise ValueError("gpu.launch: i32 argument is out of range")
    return _pcc_gpu_word_bytes(number & 4294967295)


def _pcc_gpu_f32_bytes(value) -> bytes:
    return _pcc_gpu_word_bytes(_pcc_gpu_f32_bits(f64_bits(float(value))))


def _pcc_gpu_buffer_bytes(value, element_bytes: int, name: str) -> bytes:
    if not isinstance(value, bytes) and not isinstance(value, bytearray):
        raise TypeError(
            "gpu.launch: buffer '" + name + "' must be bytes or bytearray"
        )
    data = bytes(value)
    size: int = len(data)
    if size == 0:
        raise ValueError("gpu.launch: buffer '" + name + "' is empty")
    if size % element_bytes != 0:
        raise ValueError(
            "gpu.launch: buffer '" + name + "' is not a whole number of elements"
        )
    return data


def _pcc_gpu_count(count) -> int:
    number: int = int(count)
    if number < 1:
        raise ValueError("gpu.launch: count must be at least 1")
    if number > @COUNT_LIMIT@:
        raise ValueError("gpu.launch: count must be at most @COUNT_LIMIT@")
    return number


def _pcc_gpu_word(data, at: int) -> int:
    return data[at] | (data[at + 1] << 8) | (data[at + 2] << 16) | (data[at + 3] << 24)


def _pcc_gpu_f32_value(bits: int) -> float:
    """The binary32 value with bits ``bits`` as a Python float."""
    wide: int = _pcc_gpu_f64_bits_of_f32(bits)
    if wide >= 0x8000000000000000:
        wide = wide - 0x10000000000000000
    cell = malloc(8)
    if ptr_is_null(cell):
        raise MemoryError("gpu.launch: allocation failed")
    store_i64(cell, 0, wide)
    value: float = load_f64(cell, 0)
    free(cell)
    return value


def _pcc_gpu_check_status(data) -> None:
    """Raise the exception the first failing thread recorded, if any.

    The status buffer's first word is the fault key, the second the operand
    of a fault whose message names it.
    """
    word: int = data[0] | (data[1] << 8) | (data[2] << 16) | (data[3] << 24)
    if word == @NO_FAULT@:
        return
    code: int = word & 15
    if code == @FAULT_ZERO_DIVISION@:
        raise ZeroDivisionError("division by zero")
    if code == @FAULT_INT_NAN@:
        raise ValueError("cannot convert float NaN to integer")
    if code == @FAULT_INT_INFINITY@:
        raise OverflowError("cannot convert float infinity to integer")
    if code == @FAULT_INT_RANGE@:
        raise OverflowError("int() result does not fit gpu.i32")
    if code == @FAULT_I32_RANGE@:
        raise OverflowError("integer result does not fit gpu.i32")
    if code == @FAULT_U32_RANGE@:
        raise OverflowError("integer result does not fit gpu.u32")
    if code == @FAULT_LOAD_INDEX@:
        raise IndexError("array index out of range")
    if code == @FAULT_STORE_INDEX@:
        raise IndexError("array assignment index out of range")
    if code == @FAULT_STORE_NEGATIVE@:
        raise OverflowError("can't convert negative value to unsigned int")
    if code == @FAULT_STORE_I32_RANGE@:
        raise OverflowError("signed integer is greater than maximum")
    if code == @FAULT_SQRT_DOMAIN@:
        raise ValueError(
            "expected a nonnegative input, got "
            + repr(_pcc_gpu_f32_value(_pcc_gpu_word(data, 4)))
        )
    if code == @FAULT_MATH_RANGE@:
        raise OverflowError("math range error")
    if code == @FAULT_SHUFFLE_LANE@:
        raise ValueError("gpu shuffle: the lane offset must be in range(@SIMD_WIDTH@)")
    if code == @FAULT_SIMD_LAYOUT@:
        raise RuntimeError(
            "pcc gpu: the device's SIMD-groups are not @SIMD_WIDTH@ consecutive "
            "threads of a group"
        )
    if code == @FAULT_PHASE_LIMIT@:
        raise RuntimeError(
            "pcc gpu: a group ran @GROUP_PHASE_LIMIT@ barriers and shuffles, "
            "more than a fault can be ordered by"
        )
    raise RuntimeError("pcc gpu: unknown fault code " + str(code))


def _pcc_gpu_dims(value, what: str):
    """``value``, an int or a tuple of one to three ints, as three sizes."""
    dims = []
    if isinstance(value, tuple):
        if len(value) < 1 or len(value) > 3:
            raise ValueError("gpu.launch: " + what + " must have one to three dimensions")
        for size in value:
            dims.append(int(size))
    else:
        dims.append(int(value))
    while len(dims) < 3:
        dims.append(1)
    for size in dims:
        if size < 1:
            raise ValueError("gpu.launch: each dimension of " + what + " must be at least 1")
    return dims


def _pcc_gpu_group_shape(count, group, simd: bool):
    """The grid in groups, then the group's shape: six sizes, x first."""
    grid = _pcc_gpu_dims(count, "count")
    shape = _pcc_gpu_dims(group, "group")
    threads: int = shape[0] * shape[1] * shape[2]
    if threads > @GROUP_THREADS_LIMIT@:
        raise ValueError("gpu.launch: a group has at most @GROUP_THREADS_LIMIT@ threads")
    if simd and threads % @SIMD_WIDTH@ != 0:
        raise ValueError(
            "gpu.launch: the kernel shuffles, so its group's thread count must be "
            "a multiple of @SIMD_WIDTH@"
        )
    out = []
    groups: int = 1
    for axis in range(3):
        if grid[axis] % shape[axis] != 0:
            raise ValueError("gpu.launch: count must be a multiple of group in each dimension")
        out.append(grid[axis] // shape[axis])
        groups = groups * (grid[axis] // shape[axis])
    if groups > @GROUP_LIMIT@:
        raise ValueError("gpu.launch: a launch has at most @GROUP_LIMIT@ groups")
    for size in shape:
        out.append(size)
    return out


def _pcc_gpu_group_status(shape):
    """A group kernel's status buffer: the first group that raised, none yet,
    then a record per group of its first fault key and that fault's operand."""
    return @STATUS_BYTES@ + bytes(8 * shape[0] * shape[1] * shape[2])


def _pcc_gpu_group_record(data):
    """The record of the first group that raised, or the word saying none did."""
    group: int = _pcc_gpu_word(data, 0)
    if group == @NO_FAULT@:
        return data[0:8]
    at: int = 8 + 8 * group
    if at + 8 > len(data):
        raise RuntimeError("pcc gpu: group " + str(group) + " has no status record")
    return data[at:at + 8]


def _pcc_gpu_launch(
    source, entry, kinds, indexes, payloads, readbacks, threads: int, count: int
):
    if count < 1:
        raise ValueError("gpu.launch: count must be at least 1")
    return _pcc_gpu_launch_shaped(
        source, entry, kinds, indexes, payloads, readbacks,
        [(count + threads - 1) // threads, 1, 1, threads, 1, 1],
    )


def _pcc_gpu_launch_shaped(source, entry, kinds, indexes, payloads, readbacks, shape):
    """Launch a grid of ``shape[0:3]`` groups of ``shape[3:6]`` threads."""
    bindings: int = len(payloads)
    source_len: int = len(source)
    entry_len: int = len(entry)
    source_at: int = @PACKET_HEADER_BYTES@ + bindings * @PACKET_BINDING_BYTES@
    entry_at: int = source_at + (source_len + 7) // 8 * 8
    data_at: int = entry_at + (entry_len + 7) // 8 * 8
    total: int = data_at
    index: int = 0
    while index < bindings:
        total = total + (len(payloads[index]) + 7) // 8 * 8
        index = index + 1
    packet = malloc(total)
    if ptr_is_null(packet):
        raise MemoryError("gpu.launch: launch packet allocation failed")
    memset(packet, 0, total)
    store_i64(packet, @PACKET_MAGIC_AT@, @PACKET_MAGIC@)
    store_i64(packet, @PACKET_SOURCE_BYTES@, source_len)
    store_i64(packet, @PACKET_FUNCTION_BYTES@, entry_len)
    store_i64(packet, @PACKET_BINDING_COUNT@, bindings)
    store_i64(packet, @PACKET_GRID@, shape[0])
    store_i64(packet, @PACKET_GRID@ + 8, shape[1])
    store_i64(packet, @PACKET_GRID@ + 16, shape[2])
    store_i64(packet, @PACKET_THREADS@, shape[3])
    store_i64(packet, @PACKET_THREADS@ + 8, shape[4])
    store_i64(packet, @PACKET_THREADS@ + 16, shape[5])
    memcpy(ptr_add(packet, source_at), ptr_add(source, 24), source_len)
    memcpy(ptr_add(packet, entry_at), ptr_add(entry, 24), entry_len)
    cursor: int = data_at
    index = 0
    while index < bindings:
        payload = payloads[index]
        size: int = len(payload)
        record: int = @PACKET_HEADER_BYTES@ + index * @PACKET_BINDING_BYTES@
        store_i64(packet, record + @PACKET_BINDING_KIND@, kinds[index])
        store_i64(packet, record + @PACKET_BINDING_INDEX@, indexes[index])
        store_i64(packet, record + @PACKET_BINDING_NBYTES@, size)
        store_i64(packet, record + @PACKET_BINDING_READBACK@, readbacks[index])
        memcpy(ptr_add(packet, cursor), ptr_add(payload, 24), size)
        cursor = cursor + (size + 7) // 8 * 8
        index = index + 1
    capacity: int = _pcc_gpu_packet_result_bytes(packet, total)
    if capacity == 0:
        free(packet)
        raise RuntimeError("pcc gpu: the launch packet was rejected as malformed")
    result = malloc(capacity)
    if ptr_is_null(result):
        free(packet)
        raise MemoryError("gpu.launch: launch result allocation failed")
    # The launch compiles, dispatches and waits for the GPU on native memory
    # only, so it runs in the blocked state: a collection on another thread
    # walks this stack instead of waiting for the device.
    entered: int = _pcc_gpu_blocking_enter(frame_address())
    written: int = _pcc_gpu_launch_packet(packet, total, result, capacity)
    _pcc_gpu_blocking_leave(entered)
    free(packet)
    stage: int = load_i64(result, @RESULT_STAGE@)
    status: int = load_i64(result, @RESULT_STATUS@)
    if written == 0 or stage != @STAGE_DONE@:
        length: int = 0
        while length < @DIAGNOSTIC_LIMIT@ and load_i8(result, @RESULT_HEADER_BYTES@ + length) != 0:
            length = length + 1
        detail = _pcc_gpu_bytes_new(ptr_add(result, @RESULT_HEADER_BYTES@), length)
        free(result)
        if stage == @STAGE_OPEN@:
            raise RuntimeError(
                "pcc gpu: Metal device unavailable (status " + str(status) + ")"
            )
        raise RuntimeError(
            "pcc gpu: Metal launch failed at stage " + str(stage)
            + " with status " + str(status) + ": "
            + detail.decode("utf-8", "replace")
        )
    outputs = []
    records: int = load_i64(result, @RESULT_READBACK_COUNT@)
    cursor = @RESULT_FIXED_BYTES@
    index = 0
    while index < records:
        size = load_i64(result, cursor + @RESULT_RECORD_NBYTES@)
        outputs.append(
            _pcc_gpu_bytes_new(
                ptr_add(result, cursor + @RESULT_RECORD_HEADER_BYTES@), size
            )
        )
        cursor = cursor + @RESULT_RECORD_HEADER_BYTES@ + (size + 7) // 8 * 8
        index = index + 1
    free(result)
    return outputs


def _pcc_gpu_status(outputs, status_at: int) -> int:
    if len(outputs) <= status_at:
        raise RuntimeError("pcc gpu: the launch result has the wrong number of buffers")
    return _pcc_gpu_word(outputs[status_at], 0)


def _pcc_gpu_run(
    source, entry, kinds, indexes, payloads, readbacks, threads: int, count: int,
    count_at: int, status_at: int,
):
    """Launch, then raise the exception of the first thread that raised.

    When its message names an operand, the launch is repeated with that thread
    as the last one. The kernel's threads before it did not raise, so it is
    then the only thread that raises, and the operand it stores is its own.
    The buffers start from the caller's data again, as each launch copies
    them.
    """
    outputs = _pcc_gpu_launch(
        source, entry, kinds, indexes, payloads, readbacks, threads, count
    )
    word: int = _pcc_gpu_status(outputs, status_at)
    while (
        word != @NO_FAULT@
        and (word & 15) in @OPERAND_FAULTS@
        and (word >> 4) + 1 < count
    ):
        count = (word >> 4) + 1
        payloads[count_at] = _pcc_gpu_u32_bytes(count)
        outputs = _pcc_gpu_launch(
            source, entry, kinds, indexes, payloads, readbacks, threads, count
        )
        word = _pcc_gpu_status(outputs, status_at)
        if word == @NO_FAULT@:
            raise RuntimeError(
                "pcc gpu: thread " + str(count - 1)
                + " did not raise again when the launch was repeated up to it"
            )
    _pcc_gpu_check_status(outputs[status_at])
    return outputs


def _pcc_gpu_group_run(
    source, entry, kinds, indexes, payloads, readbacks, shape, status_at: int
):
    """Launch a group kernel, then raise the exception of the first thread,
    in Python's order, that raised. Every thread ran to the end, so the
    status records alone say which: no launch is repeated."""
    outputs = _pcc_gpu_launch_shaped(
        source, entry, kinds, indexes, payloads, readbacks, shape
    )
    if len(outputs) <= status_at:
        raise RuntimeError("pcc gpu: the launch result has the wrong number of buffers")
    _pcc_gpu_check_status(_pcc_gpu_group_record(outputs[status_at]))
    return outputs
'''


_RESIDENT_IMPORTS = """from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i64,
    atomic_rmw_i64,
    atomic_store_i64,
    calloc,
    int_to_ptr,
    load_ptr,
    ptr_to_int,
    thread_safepoint,
)

_pcc_gpu_open = extern("pcc_metal_device_open", (c_rawptr,), c_int64)
_pcc_gpu_set_math_mode = extern(
    "pcc_metal_device_set_math_mode", (c_rawptr, c_int64), c_int64
)
_pcc_gpu_buffer_create = extern(
    "pcc_metal_device_buffer_create", (c_rawptr, c_int64, c_rawptr), c_int64
)
_pcc_gpu_buffer_contents = extern(
    "pcc_metal_device_buffer_contents", (c_rawptr, c_rawptr), c_rawptr
)
_pcc_gpu_buffer_release = extern(
    "pcc_metal_device_buffer_release", (c_rawptr, c_rawptr), c_int64
)
_pcc_gpu_pipeline_create = extern(
    "pcc_metal_device_pipeline_create",
    (c_rawptr, c_rawptr, c_rawptr, c_rawptr, c_rawptr, c_int64),
    c_int64,
)
_pcc_gpu_dispatch_sync = extern(
    "pcc_metal_device_dispatch_sync",
    (c_rawptr, c_rawptr, c_rawptr, c_int64, c_rawptr, c_rawptr),
    c_int64,
)
_pcc_gpu_copy_sync = extern(
    "pcc_metal_device_copy_sync",
    (c_rawptr, c_rawptr, c_int64, c_rawptr, c_int64, c_int64),
    c_int64,
)
_pcc_gpu_release_function = extern(
    "pcc_metal_device_external_release_function", (), c_rawptr
)
_pcc_gpu_page_bytes = extern("pcc_metal_device_page_bytes", (c_rawptr,), c_int64)
_pcc_gpu_buffer_max_length = extern(
    "pcc_metal_device_buffer_max_length", (c_rawptr,), c_int64
)
_pcc_gpu_mapping_create = extern(
    "pcc_metal_device_mapping_create",
    (c_rawptr, c_int64, c_int64, c_int64, c_int64, c_rawptr),
    c_int64,
)
_pcc_gpu_mapping_locate = extern(
    "pcc_metal_device_mapping_locate",
    (c_rawptr, c_rawptr, c_int64, c_int64, c_rawptr),
    c_int64,
)
_pcc_gpu_mapping_record_release = extern(
    "pcc_metal_device_mapping_release", (c_rawptr, c_rawptr), c_int64
)
_pcc_gpu_mapping_release_function = extern(
    "pcc_metal_device_external_release_mapping_function", (), c_rawptr
)
_pcc_gpu_resource_register = extern(
    "pcc_gc_external_resource_register",
    (c_int64, c_int64, c_rawptr, c_rawptr, c_rawptr),
    c_int64,
)
_pcc_gpu_resource_retain = extern(
    "pcc_gc_external_resource_retain", (c_int64,), c_int64
)
_pcc_gpu_resource_release = extern(
    "pcc_gc_external_resource_release_after_fence", (c_int64,), c_int64
)
_pcc_gpu_resource_fence_done = extern(
    "pcc_gc_external_resource_mark_fence_complete", (c_int64,), c_int64
)
_pcc_gpu_resource_poll = extern("pcc_gc_external_resource_poll", (), c_int64)
"""

# The process's device state, outside the managed heap: the context, a lock
# word, the bytes copied between host and device for tensor and buffer data,
# then one compiled pipeline per kernel. Its address is kept as an integer.
_RESIDENT_HELPER = """
_pcc_gpu_cell: int = ptr_to_int(calloc(1, @CELL_BYTES@))


class _PccGpuTensor:
    \"\"\"``count`` elements of ``dtype`` at byte ``offset`` of a device buffer.

    The buffer belongs to the runtime's external-resource registry: a
    tensor's own, or a chunk of a file mapping. The tensor holds one
    reference to that resource until ``release()`` or collection. A tensor
    over a file mapping is not writable.
    \"\"\"

    def __init__(
        self, dtype: str, count: int, buffer: int, resource: int,
        offset: int, writable: bool,
    ):
        self.dtype = dtype
        self._count = count
        self._buffer = buffer
        self._resource = resource
        self._offset = offset
        self._writable = writable
        self._released = False

    def __len__(self) -> int:
        return self._count

    def read(self) -> bytes:
        return _pcc_gpu_tensor_read(self)

    def release(self) -> None:
        _pcc_gpu_tensor_release(self)

    def __del__(self) -> None:
        _pcc_gpu_tensor_release(self)


def _pcc_gpu_state():
    if _pcc_gpu_cell == 0:
        raise MemoryError("pcc gpu: the device state could not be allocated")
    return int_to_ptr(_pcc_gpu_cell)


def _pcc_gpu_lock() -> None:
    while atomic_cas_i64(_pcc_gpu_state(), @CELL_LOCK@, 0, 1, "acquire", "relaxed") != 0:
        thread_safepoint()


def _pcc_gpu_unlock() -> None:
    atomic_store_i64(_pcc_gpu_state(), @CELL_LOCK@, 0, "release")


def _pcc_gpu_context() -> int:
    \"\"\"The process's device context, opened on first use with safe math.\"\"\"
    context: int = atomic_load_i64(_pcc_gpu_state(), @CELL_CONTEXT@, "acquire")
    if context != 0:
        return context
    _pcc_gpu_lock()
    context = atomic_load_i64(_pcc_gpu_state(), @CELL_CONTEXT@, "acquire")
    status: int = 0
    if context == 0:
        slot = malloc(8)
        if ptr_is_null(slot):
            _pcc_gpu_unlock()
            raise MemoryError("pcc gpu: allocation failed")
        store_i64(slot, 0, 0)
        status = _pcc_gpu_open(slot)
        if status == 0:
            context = ptr_to_int(load_ptr(slot, 0))
            _pcc_gpu_set_math_mode(int_to_ptr(context), @MATH_MODE_SAFE@)
            atomic_store_i64(_pcc_gpu_state(), @CELL_CONTEXT@, context, "release")
        free(slot)
    _pcc_gpu_unlock()
    if context == 0:
        raise RuntimeError(
            "pcc gpu: Metal device unavailable (status " + str(status) + ")"
        )
    return context


def _pcc_gpu_copied(nbytes: int) -> None:
    atomic_rmw_i64("add", _pcc_gpu_state(), @CELL_COPIED@, nbytes, "relaxed")


def _pcc_gpu_host_copy_bytes() -> int:
    \"\"\"Bytes of tensor and buffer data copied between host and device.\"\"\"
    return atomic_load_i64(_pcc_gpu_state(), @CELL_COPIED@, "relaxed")


def _pcc_gpu_element_type(dtype, what: str) -> None:
    if dtype != "f32" and dtype != "i32" and dtype != "u32" and dtype != "bf16":
        raise TypeError(
            what + ": the element type must be gpu.f32, gpu.i32, gpu.u32 or gpu.bf16"
        )


def _pcc_gpu_element_bytes(dtype) -> int:
    if dtype == "bf16":
        return 2
    return 4


def _pcc_gpu_temp_buffer(context: int, nbytes: int) -> int:
    slot = malloc(8)
    if ptr_is_null(slot):
        raise MemoryError("pcc gpu: allocation failed")
    store_i64(slot, 0, 0)
    status: int = _pcc_gpu_buffer_create(int_to_ptr(context), nbytes, slot)
    buffer: int = ptr_to_int(load_ptr(slot, 0))
    free(slot)
    if status != 0 or buffer == 0:
        raise MemoryError(
            "pcc gpu: the device could not allocate " + str(nbytes) + " bytes"
        )
    return buffer


def _pcc_gpu_contents(context: int, buffer: int):
    return _pcc_gpu_buffer_contents(int_to_ptr(context), int_to_ptr(buffer))


def _pcc_gpu_new_tensor(dtype, count: int):
    context: int = _pcc_gpu_context()
    buffer: int = _pcc_gpu_temp_buffer(context, count * _pcc_gpu_element_bytes(dtype))
    resource: int = _pcc_gpu_resource_register(
        @RESOURCE_KIND_BUFFER@, buffer, _pcc_gpu_release_function(),
        int_to_ptr(context), int_to_ptr(0),
    )
    if resource == 0:
        _pcc_gpu_buffer_release(int_to_ptr(context), int_to_ptr(buffer))
        raise MemoryError("pcc gpu: the tensor's buffer could not be registered")
    return _PccGpuTensor(dtype, count, buffer, resource, 0, True)


def _pcc_gpu_tensor(dtype, data):
    _pcc_gpu_element_type(dtype, "gpu.tensor")
    if not isinstance(data, bytes) and not isinstance(data, bytearray):
        raise TypeError("gpu.tensor: data must be bytes or bytearray")
    copy = bytes(data)
    size: int = len(copy)
    element: int = _pcc_gpu_element_bytes(dtype)
    if size == 0:
        raise ValueError("gpu.tensor: data is empty")
    if size % element != 0:
        raise ValueError("gpu.tensor: data is not a whole number of elements")
    if size // element > 4294967295:
        raise ValueError("gpu.tensor: a tensor has at most 4294967295 elements")
    tensor = _pcc_gpu_new_tensor(dtype, size // element)
    memcpy(_pcc_gpu_contents(_pcc_gpu_context(), tensor._buffer), ptr_add(copy, 24), size)
    _pcc_gpu_copied(size)
    return tensor


def _pcc_gpu_zeros(dtype, count):
    _pcc_gpu_element_type(dtype, "gpu.zeros")
    if not isinstance(count, int):
        raise TypeError("gpu.zeros: count must be an integer")
    number: int = count
    if number < 1:
        raise ValueError("gpu.zeros: count must be at least 1")
    if number > 4294967295:
        raise ValueError("gpu.zeros: a tensor has at most 4294967295 elements")
    tensor = _pcc_gpu_new_tensor(dtype, number)
    memset(
        _pcc_gpu_contents(_pcc_gpu_context(), tensor._buffer), 0,
        number * _pcc_gpu_element_bytes(dtype),
    )
    return tensor


def _pcc_gpu_hold(tensor, message: str) -> None:
    \"\"\"Take a reference for a launch or read, which drops it when done.\"\"\"
    if tensor._released or _pcc_gpu_resource_retain(tensor._resource) < 0:
        raise ValueError(message)


def _pcc_gpu_drop(resource: int) -> None:
    if _pcc_gpu_resource_release(resource) == 0:
        # Nothing refers to the buffer and no launch that used it is still
        # running, so its fence is complete and the registry may free it.
        _pcc_gpu_resource_fence_done(resource)
        _pcc_gpu_resource_poll()


def _pcc_gpu_tensor_release(tensor) -> None:
    if tensor._released:
        return
    tensor._released = True
    _pcc_gpu_drop(tensor._resource)


def _pcc_gpu_tensor_read(tensor):
    _pcc_gpu_hold(tensor, "gpu tensor is released")
    nbytes: int = tensor._count * _pcc_gpu_element_bytes(tensor.dtype)
    data = _pcc_gpu_bytes_new(
        ptr_add(_pcc_gpu_contents(_pcc_gpu_context(), tensor._buffer), tensor._offset),
        nbytes,
    )
    _pcc_gpu_copied(nbytes)
    _pcc_gpu_drop(tensor._resource)
    return data


class _PccGpuMapping:
    \"\"\"A file mapped read-only and shared, covered by no-copy device chunks.

    The mapping belongs to the runtime's external-resource registry; the
    object and every tensor made from it hold one reference each.
    \"\"\"

    def __init__(self, size: int, record: int, resource: int):
        self._size = size
        self._record = record
        self._resource = resource
        self._released = False

    def __len__(self) -> int:
        return self._size

    def tensor(self, dtype, offset, count):
        return _pcc_gpu_mapping_tensor(self, dtype, offset, count)

    def release(self) -> None:
        _pcc_gpu_mapping_release(self)

    def __del__(self) -> None:
        _pcc_gpu_mapping_release(self)


def _pcc_gpu_map_file(path, chunk_bytes=None):
    \"\"\"Map a whole file; ``chunk_bytes`` is the largest chunk buffer.\"\"\"
    context: int = _pcc_gpu_context()
    page: int = _pcc_gpu_page_bytes(int_to_ptr(context))
    limit: int = _pcc_gpu_buffer_max_length(int_to_ptr(context))
    limit = limit - limit % page
    span: int = limit
    if chunk_bytes is not None:
        if not isinstance(chunk_bytes, int):
            raise TypeError("gpu.map_file: chunk_bytes must be an integer")
        if chunk_bytes < page or chunk_bytes % page != 0 or chunk_bytes > limit:
            raise ValueError(
                "gpu.map_file: chunk_bytes must be a multiple of the page size "
                + str(page) + " from " + str(page) + " to " + str(limit)
            )
        span = chunk_bytes
    # A range of at most half a chunk, in whole pages, lies in one chunk.
    overlap: int = span // 2 - (span // 2) % page
    # open() gives the path Python's meaning and exceptions; the mapping is
    # made from the open descriptor, so it is of the file that was opened.
    with open(path, "rb") as handle:
        size: int = handle.seek(0, 2)
        if size == 0:
            raise ValueError("gpu.map_file: the file is empty")
        slot = malloc(8)
        if ptr_is_null(slot):
            raise MemoryError("pcc gpu: allocation failed")
        store_i64(slot, 0, 0)
        status: int = _pcc_gpu_mapping_create(
            int_to_ptr(context), handle.fileno(), size, span, overlap, slot,
        )
        record: int = ptr_to_int(load_ptr(slot, 0))
        free(slot)
    if status != 0 or record == 0:
        raise OSError(
            "gpu.map_file: the file could not be mapped (status " + str(status) + ")"
        )
    resource: int = _pcc_gpu_resource_register(
        @RESOURCE_KIND_BUFFER@, record, _pcc_gpu_mapping_release_function(),
        int_to_ptr(context), int_to_ptr(0),
    )
    if resource == 0:
        _pcc_gpu_mapping_record_release(int_to_ptr(context), int_to_ptr(record))
        raise MemoryError("pcc gpu: the mapping could not be registered")
    return _PccGpuMapping(size, record, resource)


def _pcc_gpu_mapping_tensor(mapping, dtype, offset, count):
    _pcc_gpu_element_type(dtype, "gpu.map_file tensor")
    if not isinstance(offset, int) or not isinstance(count, int):
        raise TypeError("gpu.map_file tensor: offset and count must be integers")
    element: int = _pcc_gpu_element_bytes(dtype)
    if offset < 0 or offset % element != 0:
        raise ValueError(
            "gpu.map_file tensor: the offset must be a nonnegative multiple of "
            + str(element)
        )
    if count < 1:
        raise ValueError("gpu.map_file tensor: count must be at least 1")
    nbytes: int = count * element
    if offset + nbytes > mapping._size:
        raise ValueError(
            "gpu.map_file tensor: " + str(nbytes) + " bytes at offset " + str(offset)
            + " end past the file's " + str(mapping._size) + " bytes"
        )
    if mapping._released:
        raise ValueError("gpu mapping is released")
    context: int = _pcc_gpu_context()
    location = malloc(@LOCATION_BYTES@)
    if ptr_is_null(location):
        raise MemoryError("pcc gpu: allocation failed")
    status: int = _pcc_gpu_mapping_locate(
        int_to_ptr(context), int_to_ptr(mapping._record), offset, nbytes, location,
    )
    chunk: int = load_i64(location, @LOCATION_CHUNK@)
    inner: int = load_i64(location, @LOCATION_OFFSET@)
    free(location)
    if status != 0:
        span: int = load_i64(int_to_ptr(mapping._record), @MAPPING_SPAN@)
        raise ValueError(
            "gpu.map_file tensor: " + str(nbytes) + " bytes at offset " + str(offset)
            + " do not lie in one chunk of " + str(span) + " bytes; map the file"
            + " with a larger chunk_bytes"
        )
    if _pcc_gpu_resource_retain(mapping._resource) < 0:
        raise ValueError("gpu mapping is released")
    buffer: int = ptr_to_int(
        load_ptr(int_to_ptr(mapping._record), @MAPPING_BUFFERS@ + chunk * 8)
    )
    return _PccGpuTensor(dtype, count, buffer, mapping._resource, inner, False)


def _pcc_gpu_mapping_release(mapping) -> None:
    if mapping._released:
        return
    mapping._released = True
    _pcc_gpu_drop(mapping._resource)


def _pcc_gpu_buffer_value(value, dtype: str, name: str, kernel: str, written: int):
    \"\"\"A buffer argument: a tensor as it is, or bytes-like data as bytes.\"\"\"
    if isinstance(value, _PccGpuTensor):
        if value.dtype != dtype:
            raise TypeError(
                "gpu.launch: buffer '" + name + "' takes gpu." + dtype
                + " elements, not gpu." + value.dtype
            )
        if value._released:
            raise ValueError("gpu.launch: tensor argument '" + name + "' is released")
        if written == 1 and not value._writable:
            raise TypeError(
                "gpu.launch: kernel '" + kernel + "' writes buffer '" + name
                + "'; a tensor mapped from a file is read-only"
            )
        return value
    if written == 1 and not isinstance(value, bytearray):
        raise TypeError(
            "gpu.launch: kernel '" + kernel + "' writes buffer '" + name
            + "'; pass a bytearray or a gpu tensor"
        )
    if not isinstance(value, bytes) and not isinstance(value, bytearray):
        raise TypeError(
            "gpu.launch: buffer '" + name + "' must be bytes, bytearray or a gpu tensor"
        )
    return _pcc_gpu_buffer_bytes(value, _pcc_gpu_element_bytes(dtype), name)


def _pcc_gpu_length(value, element: int) -> int:
    if isinstance(value, _PccGpuTensor):
        return len(value)
    return len(value) // element


def _pcc_gpu_any_tensor(values) -> bool:
    for value in values:
        if isinstance(value, _PccGpuTensor):
            return True
    return False


def _pcc_gpu_pipeline(context: int, slot: int, source, entry) -> int:
    \"\"\"The kernel's pipeline, compiled on the first launch of the process.\"\"\"
    at: int = @CELL_PIPELINES@ + slot * 8
    pipeline: int = atomic_load_i64(_pcc_gpu_state(), at, "acquire")
    if pipeline != 0:
        return pipeline
    source_len: int = len(source)
    entry_len: int = len(entry)
    text = malloc(source_len + entry_len + 8 + @DIAGNOSTIC_BYTES@)
    if ptr_is_null(text):
        raise MemoryError("pcc gpu: allocation failed")
    memset(text, 0, source_len + entry_len + 8 + @DIAGNOSTIC_BYTES@)
    memcpy(text, ptr_add(source, 24), source_len)
    memcpy(ptr_add(text, source_len), ptr_add(entry, 24), entry_len)
    out = ptr_add(text, source_len + entry_len)
    diagnostic = ptr_add(text, source_len + entry_len + 8)
    status: int = 0
    _pcc_gpu_lock()
    pipeline = atomic_load_i64(_pcc_gpu_state(), at, "acquire")
    if pipeline == 0:
        # Compiling uses native memory only, so it runs in the blocked state.
        entered: int = _pcc_gpu_blocking_enter(frame_address())
        status = _pcc_gpu_pipeline_create(
            int_to_ptr(context), text, ptr_add(text, source_len), out,
            diagnostic, @DIAGNOSTIC_BYTES@,
        )
        _pcc_gpu_blocking_leave(entered)
        if status == 0:
            pipeline = ptr_to_int(load_ptr(out, 0))
            atomic_store_i64(_pcc_gpu_state(), at, pipeline, "release")
    _pcc_gpu_unlock()
    if status != 0:
        length: int = 0
        while length < @DIAGNOSTIC_LIMIT@ and load_i8(diagnostic, length) != 0:
            length = length + 1
        detail = _pcc_gpu_bytes_new(diagnostic, length)
        free(text)
        raise RuntimeError(
            "pcc gpu: Metal launch failed at stage @STAGE_PIPELINE@ with status "
            + str(status) + ": " + detail.decode("utf-8", "replace")
        )
    free(text)
    return pipeline


def _pcc_gpu_copy(context: int, source: int, target: int, nbytes: int) -> None:
    entered: int = _pcc_gpu_blocking_enter(frame_address())
    status: int = _pcc_gpu_copy_sync(
        int_to_ptr(context), int_to_ptr(source), 0, int_to_ptr(target), 0, nbytes
    )
    _pcc_gpu_blocking_leave(entered)
    if status != 0:
        raise RuntimeError(
            "pcc gpu: a device copy failed with status " + str(status)
        )


def _pcc_gpu_dispatch(
    context: int, pipeline: int, records: int, bindings: int, shape: int
) -> int:
    entered: int = _pcc_gpu_blocking_enter(frame_address())
    status: int = _pcc_gpu_dispatch_sync(
        int_to_ptr(context), int_to_ptr(pipeline), int_to_ptr(records), bindings,
        int_to_ptr(shape), ptr_add(int_to_ptr(shape), 24),
    )
    _pcc_gpu_blocking_leave(entered)
    return status


def _pcc_gpu_status_word(context: int, buffer: int):
    return _pcc_gpu_bytes_new(_pcc_gpu_contents(context, buffer), 8)


def _pcc_gpu_resident_group_record(context: int, buffer: int, groups: int):
    \"\"\"A group kernel's status record, read in place: see _pcc_gpu_group_record.\"\"\"
    contents = _pcc_gpu_contents(context, buffer)
    first = _pcc_gpu_bytes_new(contents, 8)
    group: int = _pcc_gpu_word(first, 0)
    if group == @NO_FAULT@:
        return first
    if group >= groups:
        raise RuntimeError("pcc gpu: group " + str(group) + " has no status record")
    return _pcc_gpu_bytes_new(ptr_add(contents, 8 + 8 * group), 8)


def _pcc_gpu_resident(
    slot: int, source, entry, kinds, indexes, values, written, originals,
    threads: int, count: int, count_at: int, status_at: int, shape,
) -> None:
    \"\"\"Launch with every tensor bound in place; raise as the copying launch does.\"\"\"
    context: int = _pcc_gpu_context()
    pipeline: int = _pcc_gpu_pipeline(context, slot, source, entry)
    tensors = []
    try:
        for value in values:
            if isinstance(value, _PccGpuTensor):
                held: bool = False
                for other in tensors:
                    if other is value:
                        held = True
                if not held:
                    _pcc_gpu_hold(value, "gpu.launch: a tensor argument is released")
                    tensors.append(value)
        _pcc_gpu_resident_run(
            context, pipeline, kinds, indexes, values, written, originals,
            threads, count, count_at, status_at, shape,
        )
    finally:
        for tensor in tensors:
            _pcc_gpu_drop(tensor._resource)


def _pcc_gpu_resident_run(
    context: int, pipeline: int, kinds, indexes, values, written, originals,
    threads: int, count: int, count_at: int, status_at: int, shape,
) -> None:
    \"\"\"``shape`` is a group kernel's grid and group (see
    _pcc_gpu_group_shape), or empty for a kernel launched with a count.\"\"\"
    bindings: int = len(values)
    records: int = ptr_to_int(calloc(bindings + 2, @BINDING_BYTES@))
    if records == 0:
        raise MemoryError("pcc gpu: allocation failed")
    # Two trailing records hold the grid and the threadgroup shape.
    extents: int = records + bindings * @BINDING_BYTES@
    temps = []
    natives = []
    saved_from = []
    saved_to = []
    saved_bytes = []
    # The device copies of the bytearrays the kernel writes, and their data.
    refill_to = []
    refill_from = []
    status_buffer: int = 0
    try:
        index: int = 0
        while index < bindings:
            value = values[index]
            record = ptr_add(int_to_ptr(records), index * @BINDING_BYTES@)
            store_i64(record, @BINDING_INDEX@, indexes[index])
            if isinstance(value, _PccGpuTensor):
                store_i64(record, @BINDING_KIND@, @BINDING_KIND_BUFFER@)
                store_i64(record, @BINDING_POINTER@, value._buffer)
                # A buffer binding's extent is its offset in the buffer.
                store_i64(record, @BINDING_EXTENT@, value._offset)
            elif kinds[index] == @BINDING_KIND_BUFFER@:
                size: int = len(value)
                buffer: int = _pcc_gpu_temp_buffer(context, size)
                temps.append(buffer)
                memcpy(_pcc_gpu_contents(context, buffer), ptr_add(value, 24), size)
                if index == status_at:
                    status_buffer = buffer
                else:
                    _pcc_gpu_copied(size)
                    if written[index] == 1:
                        refill_to.append(buffer)
                        refill_from.append(value)
                store_i64(record, @BINDING_KIND@, @BINDING_KIND_BUFFER@)
                store_i64(record, @BINDING_POINTER@, buffer)
            else:
                size = len(value)
                native = malloc(size)
                if ptr_is_null(native):
                    raise MemoryError("pcc gpu: allocation failed")
                natives.append(ptr_to_int(native))
                memcpy(native, ptr_add(value, 24), size)
                store_i64(record, @BINDING_KIND@, @BINDING_KIND_BYTES@)
                store_i64(record, @BINDING_POINTER@, ptr_to_int(native))
                store_i64(record, @BINDING_EXTENT@, size)
            index = index + 1
        if status_at >= 0:
            # The kernel can raise: keep a device copy of every tensor it
            # writes, to put back if a thread raises.
            index = 0
            while index < bindings:
                value = values[index]
                if written[index] == 1 and isinstance(value, _PccGpuTensor):
                    known: bool = False
                    for buffer in saved_from:
                        if buffer == value._buffer:
                            known = True
                    if not known:
                        backup_bytes: int = len(value) * _pcc_gpu_element_bytes(value.dtype)
                        backup: int = _pcc_gpu_temp_buffer(context, backup_bytes)
                        temps.append(backup)
                        _pcc_gpu_copy(context, value._buffer, backup, backup_bytes)
                        saved_from.append(value._buffer)
                        saved_to.append(backup)
                        saved_bytes.append(backup_bytes)
                index = index + 1
        grid = int_to_ptr(extents)
        grouped: bool = len(shape) == 6
        if grouped:
            axis: int = 0
            while axis < 6:
                store_i64(grid, axis * 8, shape[axis])
                axis = axis + 1
        else:
            store_i64(grid, 0, (count + threads - 1) // threads)
            store_i64(grid, 8, 1)
            store_i64(grid, 16, 1)
            store_i64(grid, 24, threads)
            store_i64(grid, 32, 1)
            store_i64(grid, 40, 1)
        status: int = _pcc_gpu_dispatch(context, pipeline, records, bindings, extents)
        if status != 0:
            _pcc_gpu_restore(context, saved_from, saved_to, saved_bytes)
            raise RuntimeError(
                "pcc gpu: Metal launch failed at stage @STAGE_DISPATCH@ with status "
                + str(status) + ": "
            )
        if status_at >= 0:
            if grouped:
                data = _pcc_gpu_resident_group_record(
                    context, status_buffer, shape[0] * shape[1] * shape[2]
                )
            else:
                data = _pcc_gpu_status_word(context, status_buffer)
            word: int = _pcc_gpu_word(data, 0)
            while (
                not grouped
                and word != @NO_FAULT@
                and (word & 15) in @OPERAND_FAULTS@
                and (word >> 4) + 1 < count
            ):
                # As the copying launch does: repeat up to the lowest failing
                # thread, from the tensors and the written bytearrays as they
                # were, so the operand the status word holds is that thread's
                # own.
                count = (word >> 4) + 1
                _pcc_gpu_restore(context, saved_from, saved_to, saved_bytes)
                _pcc_gpu_refill(context, refill_to, refill_from)
                initial = values[status_at]
                memcpy(_pcc_gpu_contents(context, status_buffer), ptr_add(initial, 24), 8)
                counted = _pcc_gpu_u32_bytes(count)
                memcpy(
                    load_ptr(ptr_add(int_to_ptr(records), count_at * @BINDING_BYTES@), @BINDING_POINTER@),
                    ptr_add(counted, 24), 4,
                )
                store_i64(grid, 0, (count + threads - 1) // threads)
                status = _pcc_gpu_dispatch(context, pipeline, records, bindings, extents)
                if status != 0:
                    _pcc_gpu_restore(context, saved_from, saved_to, saved_bytes)
                    raise RuntimeError(
                        "pcc gpu: Metal launch failed at stage @STAGE_DISPATCH@ with status "
                        + str(status) + ": "
                    )
                data = _pcc_gpu_status_word(context, status_buffer)
                word = _pcc_gpu_word(data, 0)
                if word == @NO_FAULT@:
                    _pcc_gpu_restore(context, saved_from, saved_to, saved_bytes)
                    raise RuntimeError(
                        "pcc gpu: thread " + str(count - 1)
                        + " did not raise again when the launch was repeated up to it"
                    )
            if word != @NO_FAULT@:
                _pcc_gpu_restore(context, saved_from, saved_to, saved_bytes)
                _pcc_gpu_check_status(data)
        # No thread raised: write back each bytearray the kernel wrote.
        index = 0
        position: int = 0
        while index < bindings:
            value = values[index]
            if kinds[index] == @BINDING_KIND_BUFFER@ and not isinstance(value, _PccGpuTensor):
                if index != status_at and written[index] == 1:
                    size = len(value)
                    out = _pcc_gpu_bytes_new(_pcc_gpu_contents(context, temps[position]), size)
                    _pcc_gpu_copied(size)
                    target = originals[index]
                    target[0:size] = out
                position = position + 1
            index = index + 1
    finally:
        for buffer in temps:
            _pcc_gpu_buffer_release(int_to_ptr(context), int_to_ptr(buffer))
        for native in natives:
            free(int_to_ptr(native))
        free(int_to_ptr(records))


def _pcc_gpu_refill(context: int, buffers, sources) -> None:
    \"\"\"Copy each bytearray's data to its device copy again.\"\"\"
    index: int = 0
    while index < len(buffers):
        source = sources[index]
        size: int = len(source)
        memcpy(_pcc_gpu_contents(context, buffers[index]), ptr_add(source, 24), size)
        _pcc_gpu_copied(size)
        index = index + 1


def _pcc_gpu_restore(context: int, saved_from, saved_to, saved_bytes) -> None:
    index: int = 0
    while index < len(saved_from):
        _pcc_gpu_copy(context, saved_to[index], saved_from[index], saved_bytes[index])
        index = index + 1
"""


def _substituted(template: str, extra: dict | None = None) -> str:
    values = {
        name: getattr(abi, name)
        for name in (
            "PACKET_MAGIC", "PACKET_MAGIC_AT", "PACKET_SOURCE_BYTES",
            "PACKET_FUNCTION_BYTES", "PACKET_BINDING_COUNT", "PACKET_GRID",
            "PACKET_THREADS", "PACKET_HEADER_BYTES", "PACKET_BINDING_KIND",
            "PACKET_BINDING_INDEX", "PACKET_BINDING_NBYTES",
            "PACKET_BINDING_READBACK", "PACKET_BINDING_BYTES", "RESULT_STAGE",
            "RESULT_STATUS", "RESULT_READBACK_COUNT", "RESULT_HEADER_BYTES",
            "RESULT_FIXED_BYTES", "RESULT_RECORD_NBYTES",
            "RESULT_RECORD_HEADER_BYTES", "STAGE_DONE", "STAGE_OPEN",
        )
    }
    values["DIAGNOSTIC_LIMIT"] = abi.RESULT_DIAGNOSTIC_BYTES - 1
    values["DIAGNOSTIC_BYTES"] = abi.RESULT_DIAGNOSTIC_BYTES
    values["COUNT_LIMIT"] = COUNT_LIMIT
    for name in (
        "BINDING_BYTES", "BINDING_KIND", "BINDING_INDEX", "BINDING_POINTER",
        "BINDING_EXTENT", "BINDING_KIND_BUFFER", "BINDING_KIND_BYTES",
        "MATH_MODE_SAFE", "STAGE_PIPELINE", "STAGE_DISPATCH",
    ):
        values[name] = getattr(abi, name)
    values["CELL_CONTEXT"] = CELL_CONTEXT
    values["CELL_LOCK"] = CELL_LOCK
    values["CELL_COPIED"] = CELL_COPIED
    values["CELL_PIPELINES"] = CELL_PIPELINES
    values["RESOURCE_KIND_BUFFER"] = RESOURCE_KIND_BUFFER
    for name in (
        "LOCATION_BYTES", "LOCATION_CHUNK", "LOCATION_OFFSET",
        "MAPPING_SPAN", "MAPPING_BUFFERS",
    ):
        values[name] = getattr(abi, name)
    values.update(extra or {})
    for name in (
        "NO_FAULT", "FAULT_ZERO_DIVISION", "FAULT_INT_NAN",
        "FAULT_INT_INFINITY", "FAULT_INT_RANGE", "FAULT_I32_RANGE",
        "FAULT_U32_RANGE", "FAULT_LOAD_INDEX", "FAULT_STORE_INDEX",
        "FAULT_STORE_NEGATIVE", "FAULT_STORE_I32_RANGE", "FAULT_SQRT_DOMAIN",
        "FAULT_MATH_RANGE", "FAULT_SHUFFLE_LANE", "FAULT_SIMD_LAYOUT",
        "FAULT_PHASE_LIMIT", "SIMD_WIDTH", "GROUP_PHASE_LIMIT",
    ):
        values[name] = getattr(metal_finalize, name)
    values["GROUP_THREADS_LIMIT"] = GROUP_THREADS_LIMIT
    values["GROUP_LIMIT"] = GROUP_LIMIT
    values["STATUS_BYTES"] = repr(_STATUS_BYTES)
    values["OPERAND_FAULTS"] = "(" + "".join(
        f"{code}, " for code in sorted(metal_finalize.OPERAND_FAULTS)
    ).rstrip() + ")"
    for name in sorted(values, key=len, reverse=True):
        template = template.replace("@" + name + "@", str(values[name]))
    if "@" in template:
        raise AssertionError("unreplaced placeholder in the GPU launch helper")
    return template


# A fault key carries the thread id above four code bits.
COUNT_LIMIT = kernel_ir.FAULT_SITE_LIMIT
# A group kernel's fault key carries the thread's index in its group in ten
# bits; its status buffer has eight bytes per group.
GROUP_THREADS_LIMIT = 1024
GROUP_LIMIT = 1 << 20
# The resident runtime's native state (see _RESIDENT_HELPER).
CELL_CONTEXT = 0
CELL_LOCK = 8
CELL_COPIED = 16
CELL_PIPELINES = 24
# pcc_gc_external_resource_register's kind of a GPU buffer.
RESOURCE_KIND_BUFFER = 1
# Host calls of the resident tensor API, rewritten to these helpers.
TENSOR_CALLS = {
    "tensor": "_pcc_gpu_tensor",
    "zeros": "_pcc_gpu_zeros",
    "map_file": "_pcc_gpu_map_file",
}
# The status buffer: the fault key, no fault yet, and a fault's operand.
_STATUS_BYTES = (0xFFFFFFFF).to_bytes(4, "little") + bytes(4)


def launcher_name(kernel: str) -> str:
    return "_pcc_gpu_launch_" + kernel


def _bytes_literal(text: str) -> str:
    return repr(text.encode("utf-8") + b"\0")


def _kernel_launcher_source(
    kernel: GpuKernelLaunch, *, resident: bool = False, slot: int = 0
) -> str:
    if kernel.threads < 1:
        raise GpuHostLaunchError(f"{kernel.name}: threads must be positive")
    if len(kernel.bindings) > abi.MAX_BINDING_INDEX + 1:
        raise GpuHostLaunchError(
            f"{kernel.name}: at most {abi.MAX_BINDING_INDEX + 1} parameters "
            "fit a Metal launch"
        )
    arguments = [b for b in kernel.bindings if b.role == "argument"]
    names_by_binding = {
        binding.name: f"__pcc_a{position}" for position, binding in enumerate(arguments)
    }
    names = [names_by_binding[binding.name] for binding in arguments]
    by_name = {binding.name: binding for binding in arguments}
    if kernel.group:
        lines = [
            "",
            f"def {launcher_name(kernel.name)}({', '.join(names + ['count', 'group'])}) -> None:",
            f"    __pcc_shape = _pcc_gpu_group_shape(count, group, {kernel.simd})",
        ]
    else:
        lines = [
            "",
            f"def {launcher_name(kernel.name)}({', '.join(names + ['count'])}) -> None:",
            "    __pcc_count: int = _pcc_gpu_count(count)",
        ]
    kinds: list[str] = []
    indexes: list[str] = []
    payloads: list[str] = []
    readbacks: list[str] = []
    written: list[str] = []
    status_output: int | None = None
    count_payload: int | None = None
    for binding in kernel.bindings:
        indexes.append(str(binding.index))
        if binding.role == "count":
            if kernel.group:
                raise GpuHostLaunchError(f"{kernel.name}: a group kernel has no thread count")
            if (binding.kind, binding.dtype) != ("scalar", "u32"):
                raise GpuHostLaunchError(f"{kernel.name}: the thread count must be a u32 scalar")
            count_payload = len(payloads)
            payloads.append("_pcc_gpu_u32_bytes(__pcc_count)")
            kinds.append(str(abi.BINDING_KIND_BYTES))
            readbacks.append("0")
            continue
        if binding.role == "status":
            if (binding.kind, binding.dtype) != ("buffer", "u32") or not binding.written:
                raise GpuHostLaunchError(f"{kernel.name}: the status must be a written u32 buffer")
            payloads.append(
                "_pcc_gpu_group_status(__pcc_shape)" if kernel.group else repr(_STATUS_BYTES)
            )
            kinds.append(str(abi.BINDING_KIND_BUFFER))
            readbacks.append("1")
            status_output = len(written)
            written.append("")
            continue
        if binding.role.startswith("length:"):
            # The element count of the buffer argument the role names; its
            # own payload, earlier in the list, has validated it.
            buffer_binding = by_name.get(binding.role[len("length:"):])
            if (binding.kind, binding.dtype) != ("scalar", "u32") or (
                buffer_binding is None or buffer_binding.kind != "buffer"
            ):
                raise GpuHostLaunchError(
                    f"{kernel.name}: length {binding.name!r} must be a u32 scalar "
                    "naming a buffer parameter"
                )
            element = _ELEMENT_BYTES[buffer_binding.dtype]
            if resident:
                payloads.append(
                    "_pcc_gpu_u32_bytes(_pcc_gpu_length("
                    f"{names_by_binding[buffer_binding.name]}, {element}))"
                )
            else:
                payloads.append(
                    f"_pcc_gpu_u32_bytes(len({names_by_binding[buffer_binding.name]}) "
                    f"// {element})"
                )
            kinds.append(str(abi.BINDING_KIND_BYTES))
            readbacks.append("0")
            continue
        if binding.role != "argument":
            raise GpuHostLaunchError(
                f"{kernel.name}: binding {binding.name!r} has unknown role {binding.role!r}"
            )
        argument = names_by_binding[binding.name]
        if binding.kind == "buffer":
            element = _ELEMENT_BYTES.get(binding.dtype)
            if element is None:
                raise GpuHostLaunchError(
                    f"{kernel.name}: buffer {binding.name!r} has unsupported "
                    f"element type {binding.dtype!r}"
                )
            if binding.written:
                if not resident:
                    lines += [
                        f"    if not isinstance({argument}, bytearray):",
                        "        raise TypeError("
                        + repr(
                            f"gpu.launch: kernel '{kernel.name}' writes buffer "
                            f"'{binding.name}'; pass a bytearray"
                        )
                        + ")",
                    ]
                written.append(argument)
            if resident:
                # A tensor stays a tensor; bytes-like data is checked as below.
                payloads.append(
                    f"_pcc_gpu_buffer_value({argument}, {binding.dtype!r}, "
                    f"{binding.name!r}, {kernel.name!r}, {int(binding.written)})"
                )
            else:
                payloads.append(
                    f"_pcc_gpu_buffer_bytes({argument}, {element}, {binding.name!r})"
                )
            kinds.append(str(abi.BINDING_KIND_BUFFER))
            readbacks.append("1" if binding.written else "0")
        elif binding.kind == "scalar":
            packer = _SCALAR_PACKERS.get(binding.dtype)
            if packer is None:
                raise GpuHostLaunchError(
                    f"{kernel.name}: scalar {binding.name!r} has unsupported "
                    f"type {binding.dtype!r}"
                )
            if binding.written:
                raise GpuHostLaunchError(
                    f"{kernel.name}: scalar {binding.name!r} cannot be written"
                )
            payloads.append(f"{packer}({argument})")
            kinds.append(str(abi.BINDING_KIND_BYTES))
            readbacks.append("0")
        else:
            raise GpuHostLaunchError(
                f"{kernel.name}: parameter {binding.name!r} has unsupported "
                f"kind {binding.kind!r}"
            )
    # The packet owns a separate copy per binding, not a shared-buffer table.
    # Preserving a writable alias needs that table; never silently break the
    # kernel's pointer identity by giving the same host buffer two copies.
    for left, first in enumerate(arguments):
        if first.kind != "buffer":
            continue
        for right in range(left + 1, len(arguments)):
            second = arguments[right]
            if second.kind != "buffer" or not (first.written or second.written):
                continue
            condition = f"{names[left]} is {names[right]}"
            if resident:
                # A tensor bound twice is one device buffer, so the kernel
                # sees the alias; bytes-like data is copied per binding.
                condition += f" and not isinstance({names[left]}, _PccGpuTensor)"
            lines += [
                f"    if {condition}:",
                "        raise ValueError("
                + repr(
                    f"gpu.launch: aliased buffers '{first.name}' and "
                    f"'{second.name}' are not supported when either is written"
                )
                + ")",
            ]
    if count_payload is None and not kernel.group:
        raise GpuHostLaunchError(f"{kernel.name}: the launch has no thread count")
    if kernel.group and status_output is None:
        raise GpuHostLaunchError(f"{kernel.name}: a group kernel needs its status buffer")
    # A kernel that can raise runs through _pcc_gpu_run, which raises before
    # any copy-back, so a launch that raises leaves the caller's buffers
    # unchanged; a group kernel always can, and runs through
    # _pcc_gpu_group_run.
    if kernel.group:
        helper = "_pcc_gpu_group_run"
    elif status_output is None:
        helper = "_pcc_gpu_launch"
    else:
        helper = "_pcc_gpu_run"
    source_literal = _bytes_literal(kernel.source)
    entry_literal = _bytes_literal(kernel.entry)
    payload_list = f"[{', '.join(payloads)}]"
    if resident:
        # A launch with any tensor argument binds the tensors in place; one
        # with none copies its buffers as before.
        written_flags = []
        originals = []
        status_value_at = -1
        for position, binding in enumerate(kernel.bindings):
            if binding.role == "status":
                status_value_at = position
            is_buffer_argument = binding.role == "argument" and binding.kind == "buffer"
            written_flags.append(
                "1" if binding.role == "status" or (is_buffer_argument and binding.written)
                else "0"
            )
            originals.append(names_by_binding[binding.name] if is_buffer_argument else "None")
        lines += [
            f"    __pcc_source = {source_literal}",
            f"    __pcc_entry = {entry_literal}",
            f"    __pcc_values = {payload_list}",
            "    if _pcc_gpu_any_tensor(__pcc_values):",
            "        _pcc_gpu_resident(",
            f"            {slot}, __pcc_source, __pcc_entry,",
            f"            [{', '.join(kinds)}], [{', '.join(indexes)}], __pcc_values,",
            f"            [{', '.join(written_flags)}], [{', '.join(originals)}],",
            (
                f"            1, 1, -1, {status_value_at}, __pcc_shape,"
                if kernel.group else
                f"            {kernel.threads}, __pcc_count, {count_payload}, {status_value_at}, [],"
            ),
            "        )",
            "        return",
        ]
        source_literal = "__pcc_source"
        entry_literal = "__pcc_entry"
        payload_list = "__pcc_values"
    lines += [
        f"    __pcc_outputs = {helper}(",
        f"        {source_literal},",
        f"        {entry_literal},",
        f"        [{', '.join(kinds)}],",
        f"        [{', '.join(indexes)}],",
        f"        {payload_list},",
        f"        [{', '.join(readbacks)}],",
    ]
    if kernel.group:
        lines += ["        __pcc_shape,", f"        {status_output},"]
    else:
        lines += [f"        {kernel.threads},", "        __pcc_count,"]
        if status_output is not None:
            lines += [f"        {count_payload},", f"        {status_output},"]
    lines += [
        "    )",
        f"    if len(__pcc_outputs) != {len(written)}:",
        "        raise RuntimeError("
        "\"pcc gpu: the launch result has the wrong number of buffers\")",
    ]
    for position, argument in enumerate(written):
        if not argument:
            continue
        lines += [
            f"    __pcc_data{position} = __pcc_outputs[{position}]",
            f"    {argument}[0:len(__pcc_data{position})] = __pcc_data{position}",
        ]
    return "\n".join(lines) + "\n"


def _add_demo_source(kernel: GpuKernelLaunch) -> str:
    shape = [
        (binding.kind, binding.dtype, binding.written)
        for binding in kernel.bindings if binding.role == "argument"
    ]
    expected_shape = [
        ("buffer", "f32", False), ("buffer", "f32", False), ("buffer", "f32", True),
    ]
    if (
        len(shape) != 4
        or shape[:3] != expected_shape
        or shape[3][0] != "scalar"
        or shape[3][1] not in ("u32", "i32")
    ):
        raise GpuHostLaunchError(
            "gpu.run_add_f32_demo() needs a kernel named 'add' that reads two "
            "ptr_f32 buffers, writes a third and takes one integer count"
        )
    left = (1.0, 2.0, 3.0, 4.0)
    right = (10.0, 20.0, 30.0, 40.0)
    total = tuple(a + b for a, b in zip(left, right))
    return "\n".join([
        "",
        "def _pcc_gpu_run_add_f32_demo() -> int:",
        "    __pcc_out = bytearray(16)",
        f"    {launcher_name(kernel.name)}(",
        f"        {struct.pack('<4f', *left)!r},",
        f"        {struct.pack('<4f', *right)!r},",
        "        __pcc_out, 4, 4,",
        "    )",
        f"    if bytes(__pcc_out) == {struct.pack('<4f', *total)!r}:",
        "        print(\"OK Metal add kernel via owned device runtime\")",
        "        return 0",
        "    print(\"FAIL Metal add kernel via owned device runtime\")",
        "    return 9",
        "",
    ])


# The module of a multi-module program that holds its GPU host state: the
# device context, the tensor and mapping types and one pipeline slot per
# kernel of the program.
HOST_MODULE = "_pcc_gpu_host"


@dataclass(frozen=True)
class SharedHost:
    """How a kernel module of a multi-module program reaches the program's
    GPU host module: its name, the pipeline slot of the module's first
    kernel, and whether the program has resident tensors, in which case
    every launcher accepts them."""

    module: str
    first_slot: int
    resident: bool


def render_host_module(slot_count: int, *, resident: bool) -> str:
    """The source of the program's GPU host module: the launch helper and,
    with ``resident``, the resident runtime with ``slot_count`` pipeline
    slots. Every kernel module imports from it, so a tensor or mapping one
    module makes is the same type, on the same device context, in every
    other module's launches."""
    parts = [
        "# --- generated by pcc: the program's GPU host state and helpers ---\n",
        _PRELUDE_IMPORTS,
        "\n",
        F32_BITS_SOURCE,
        "\n\n",
        F32_WIDEN_SOURCE,
        _substituted(_LAUNCH_HELPER),
    ]
    if resident:
        parts += [
            "\n",
            _RESIDENT_IMPORTS,
            _substituted(
                _RESIDENT_HELPER, {"CELL_BYTES": CELL_PIPELINES + 8 * max(slot_count, 1)},
            ),
        ]
    parts.append("# --- end of the generated GPU host module ---\n")
    return "".join(parts)


def _top_level_names(source: str) -> set[str]:
    names: set[str] = set()
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
    return names


def render_module_launchers(
    kernels: Sequence[GpuKernelLaunch], host: SharedHost, body: str, *,
    add_demo: bool = False,
) -> str:
    """A kernel module's launchers for a multi-module program, after the
    import of the host module names that they and ``body``, the module's
    rewritten source, use. The kernels take the pipeline slots from
    ``host.first_slot`` on."""
    names = [kernel.name for kernel in kernels]
    if len(set(names)) != len(names):
        raise GpuHostLaunchError("GPU kernel names must be unique in a module")
    launchers = [
        _kernel_launcher_source(kernel, resident=host.resident, slot=host.first_slot + index)
        for index, kernel in enumerate(kernels)
    ]
    if add_demo:
        by_name = {kernel.name: kernel for kernel in kernels}
        if "add" not in by_name:
            raise GpuHostLaunchError(
                "gpu.run_add_f32_demo() needs a kernel named 'add' in this module"
            )
        launchers.append(_add_demo_source(by_name["add"]))
    provided = _top_level_names(render_host_module(1, resident=host.resident))
    used = sorted({
        node.id
        for node in ast.walk(ast.parse("".join(launchers) + "\n" + body))
        if isinstance(node, ast.Name) and node.id in provided
    })
    parts = ["# --- generated by pcc: host launch for @gpu.kernel functions ---\n"]
    if used:
        parts.append(
            f"from {host.module} import (\n"
            + "".join(f"    {name},\n" for name in used)
            + ")\n"
        )
    parts += launchers
    parts.append("# --- end of generated GPU host launch ---\n")
    return "".join(parts)


def render_launch_prelude(
    kernels: Sequence[GpuKernelLaunch], *, add_demo: bool = False,
    resident: bool = False,
) -> str:
    """Python source defining the shared helper and one launcher per kernel.

    ``add_demo`` also defines ``_pcc_gpu_run_add_f32_demo`` over the kernel
    named ``add``. ``resident`` adds the resident tensor runtime and makes
    every launcher accept tensors.
    """
    names = [kernel.name for kernel in kernels]
    if len(set(names)) != len(names):
        raise GpuHostLaunchError("GPU kernel names must be unique in a module")
    parts = [
        "# --- generated by pcc: host launch for @gpu.kernel functions ---\n",
        _PRELUDE_IMPORTS,
        "\n",
        F32_BITS_SOURCE,
        "\n\n",
        F32_WIDEN_SOURCE,
        _substituted(_LAUNCH_HELPER),
    ]
    if resident:
        parts += [
            "\n",
            _RESIDENT_IMPORTS,
            _substituted(
                _RESIDENT_HELPER,
                {"CELL_BYTES": CELL_PIPELINES + 8 * len(kernels)},
            ),
        ]
    parts += [
        _kernel_launcher_source(kernel, resident=resident, slot=slot)
        for slot, kernel in enumerate(kernels)
    ]
    if add_demo:
        by_name = {kernel.name: kernel for kernel in kernels}
        if "add" not in by_name:
            raise GpuHostLaunchError(
                "gpu.run_add_f32_demo() needs a kernel named 'add' in this module"
            )
        parts.append(_add_demo_source(by_name["add"]))
    parts.append("# --- end of generated GPU host launch ---\n")
    return "".join(parts)
