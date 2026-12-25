"""Compiler-recognized unsafe intrinsics for pcc runtime code.

This module is intentionally not a normal runtime library. The
pcc-Python frontend consumes imports from ``pcc.unsafe`` at compile
time and lowers each call to raw LLVM/platform operations. Calling
these helpers under CPython is a misuse and raises loudly.
"""
from __future__ import annotations

from typing import Any


def _trap(name: str) -> None:
    raise NotImplementedError(
        f"pcc.unsafe.{name}() must be lowered by the pcc compiler"
    )


def malloc(size: int) -> Any:
    _trap("malloc")


def cstr(value: str) -> Any:
    _trap("cstr")


def global_addr(symbol: str) -> Any:
    _trap("global_addr")


def function_addr(symbol: str) -> Any:
    """Return the raw address of a function defined in the current module."""
    _trap("function_addr")


def global_load_ptr(symbol: str) -> Any:
    _trap("global_load_ptr")


def global_store_ptr(symbol: str, value: Any) -> None:
    _trap("global_store_ptr")


def abi_constant(name: str) -> int:
    """Return one compiler-generated freestanding ABI constant."""
    _trap("abi_constant")


def define_global_ptr_null(symbol: str) -> None:
    _trap("define_global_ptr_null")


def define_global_i8(symbol: str, value: int) -> None:
    _trap("define_global_i8")


def define_global_i32(symbol: str, value: int) -> None:
    _trap("define_global_i32")


def define_global_i64(symbol: str, value: int) -> None:
    _trap("define_global_i64")


def define_thread_local_ptr_null(symbol: str) -> None:
    """Define a zero-initialized pointer with native thread-local storage."""
    _trap("define_thread_local_ptr_null")


def define_thread_local_i32(symbol: str, value: int) -> None:
    """Define an i32 with native thread-local storage."""
    _trap("define_thread_local_i32")


def define_thread_local_i64_block(symbol: str, count: int) -> None:
    """Define ``count`` zeroed i64 words with native thread-local storage.

    One ``global_addr`` finds them all: on Darwin every thread-local symbol
    a function names is a call of the resolver."""
    _trap("define_thread_local_i64_block")


def define_global_i64_array(symbol: str, *values: int) -> None:
    _trap("define_global_i64_array")


def define_global_struct_words(symbol: str, *fields) -> None:
    """Define a linker-visible struct global with a flat 8-byte-word layout.

    Each ``fields`` item is either an ``int`` (an i64 word) or a ``str``
    naming another global whose address is stored in that word slot.  This is
    the raw-layout primitive the C-API type-token globals need: a struct that
    mixes scalar words (refcount/type_tag/flags) with pointer references
    (tp_name) at exact offsets, which ``define_global_i64_array`` cannot
    express because its elements are all constants.
    """
    _trap("define_global_struct_words")


def define_global_ptr_to_global(symbol: str, target: str) -> None:
    _trap("define_global_ptr_to_global")


def calloc(count: int, size: int) -> Any:
    _trap("calloc")


def realloc(ptr: Any, size: int) -> Any:
    _trap("realloc")


def free(ptr: Any) -> None:
    _trap("free")


def ptr_add(ptr: Any, offset: int) -> Any:
    _trap("ptr_add")


def ptr_diff(lhs: Any, rhs: Any) -> int:
    _trap("ptr_diff")


def int_to_ptr(value: int) -> Any:
    """Reinterpret one pointer-width integer as an opaque raw pointer."""
    _trap("int_to_ptr")


def ptr_to_int(value: Any) -> int:
    """Reinterpret an opaque raw pointer as a pointer-width integer."""
    _trap("ptr_to_int")


def wrapping_mul_i64(lhs: int, rhs: int) -> int:
    """Return the low 64 bits of a signed integer multiplication."""
    _trap("wrapping_mul_i64")


def logical_shift_right_i64(value: int, bits: int) -> int:
    """Return a raw i64 logical right shift without Python exceptions."""
    _trap("logical_shift_right_i64")


def logical_shift_left_i64(value: int, bits: int) -> int:
    """Return a raw i64 left shift; caller proves ``0 <= bits < 64``."""
    _trap("logical_shift_left_i64")


def sha256_compress_block(state: Any, block: Any, constants: Any) -> int:
    """Compress one 64-byte block with the target's SHA-256 instructions.

    ``state`` is eight native 32-bit words, updated in place; ``constants`` is
    the 64-word round table. Returns 1 when done. On a target without
    guaranteed instructions it is the constant 0 and touches nothing.
    """
    _trap("sha256_compress_block")


def unsigned_mul_high_i64(lhs: int, rhs: int) -> int:
    """Return the high 64 bits of the product of two unsigned 64-bit words."""
    _trap("unsigned_mul_high_i64")


def unsigned_div_i64(value: int, divisor: int) -> int:
    """Return raw i64 unsigned division; caller proves divisor is nonzero."""
    _trap("unsigned_div_i64")


def unsigned_rem_i64(value: int, divisor: int) -> int:
    """Return raw i64 unsigned remainder; caller proves divisor is nonzero."""
    _trap("unsigned_rem_i64")


def unsigned_greater_i64(lhs: int, rhs: int) -> bool:
    """Compare two raw i64 bit patterns as unsigned integers."""
    _trap("unsigned_greater_i64")


def unsigned_less_i64(lhs: int, rhs: int) -> int:
    """Return 1 when lhs is below rhs as unsigned words, else 0. It never branches: carries are not predictable."""
    _trap("unsigned_less_i64")


def mul_overflow_i64(lhs: int, rhs: int) -> bool:
    """Return whether signed 64-bit multiplication would overflow."""
    _trap("mul_overflow_i64")


def float_to_i64(value: float) -> int:
    """Truncate a proven-in-range finite f64 value to signed i64."""
    _trap("float_to_i64")


def i64_to_float(value: int) -> float:
    """Convert signed i64 to f64."""
    _trap("i64_to_float")


def f64_div(lhs: float, rhs: float) -> float:
    """Perform one raw IEEE-754 binary64 division.

    Unlike Python ``/``, this machine-boundary operation deliberately does
    not translate a zero divisor into ``ZeroDivisionError``.  Freestanding
    libc numeric owners use it where the C ABI requires an infinity/NaN and
    the corresponding floating-point status flag.
    """
    _trap("f64_div")


def f64_sqrt(value: float) -> float:
    """Return the correctly rounded IEEE-754 square root (llvm.sqrt.f64).

    One machine instruction on arm64 and x86_64. A negative argument gives a
    NaN and raises the invalid flag, without errno; callers that implement
    C ``sqrt`` handle that case themselves.
    """
    _trap("f64_sqrt")



def f32_widen(value: float) -> float:
    """Convert a raw binary32 value exactly to binary64."""
    _trap("f32_widen")


def f32_narrow(value: float) -> float:
    """Round a raw binary64 value to the binary32 ABI lane."""
    _trap("f32_narrow")


def store_f32(ptr: Any, value: float) -> None:
    """Store one binary32 value without overwriting adjacent C fields."""
    _trap("store_f32")


def f32_copysign(magnitude: float, sign: float) -> float:
    """Copy a raw binary32 sign bit without converting the payload."""
    _trap("f32_copysign")


def f32_floor(value: float) -> float:
    """Round a raw binary32 down to an integral value."""
    _trap("f32_floor")


def f32_sqrt(value: float) -> float:
    """Compute the raw binary32 hardware square root."""
    _trap("f32_sqrt")


def f80_load(ptr: Any) -> float:
    """Load a raw 10-byte x87 value without reading ABI padding."""
    _trap("f80_load")


def f80_store(ptr: Any, value: float) -> None:
    """Store a raw 10-byte x87 value without writing ABI padding."""
    _trap("f80_store")


def f80_acosh_near(value: float) -> float:
    _trap("f80_acosh_near")


def f80_acosh_mid(value: float) -> float:
    _trap("f80_acosh_mid")


def f80_acosh_large(value: float) -> float:
    _trap("f80_acosh_large")


def f80_asin(value: float) -> float:
    _trap("f80_asin")


def f80_atan(value: float) -> float:
    _trap("f80_atan")


def f80_log(value: float) -> float:
    _trap("f80_log")


def f80_log2(value: float) -> float:
    _trap("f80_log2")


def f80_rint(value: float) -> float:
    _trap("f80_rint")


def f80_acos(value: float) -> float:
    """Form the angle of a finite, in-domain x87 value without narrowing."""
    _trap("f80_acos")


def f80_atan2(y: float, x: float) -> float:
    """Compute the x87 quadrant angle from raw extended operands."""
    _trap("f80_atan2")


def f80_fmod(value: float, divisor: float) -> float:
    """Return the raw x87 truncating remainder."""
    _trap("f80_fmod")


def f80_sqrt(value: float) -> float:
    """Compute the raw x87 hardware square root."""
    _trap("f80_sqrt")


def raw_float_is_negative(value: float) -> bool:
    """Check whether a binary32 or x87 float is ordered below zero."""
    _trap("raw_float_is_negative")



def x86_fenv_round() -> int:
    """Return the active x87 rounding direction encoding."""
    _trap("x86_fenv_round")


def x86_fenv_hold() -> int:
    """Return MXCSR and make SSE round to nearest with every exception masked."""
    _trap("x86_fenv_hold")


def x86_fenv_restore(state: int) -> int:
    """Put back the MXCSR that ``x86_fenv_hold`` returned, flags included."""
    _trap("x86_fenv_restore")


def x86_fenv_test(mask: int) -> int:
    """Read selected Linux x86-64 floating-point exception flags."""
    _trap("x86_fenv_test")


def x86_fenv_clear(mask: int) -> int:
    """Clear selected Linux x86-64 floating-point exception flags."""
    _trap("x86_fenv_clear")


def x86_fenv_raise(mask: int) -> int:
    """Raise selected Linux x86-64 floating-point exceptions."""
    _trap("x86_fenv_raise")


def f64_signbit(value: float) -> int:
    """Return the IEEE-754 sign bit, including for negative zero/NaN."""
    _trap("f64_signbit")


def f64_bits(value: float) -> int:
    """Return the raw IEEE-754 binary64 bit pattern as an i64 lane."""
    _trap("f64_bits")


def c_abi_sizeof(type_name: str) -> int:
    """Target C storage size of a literal typed-ABI scalar/struct (not void).

    This is an integer expression, not an AST size literal for stack_alloc.
    Check a literal reservation against this size, or use a dynamic allocator.
    """
    _trap("c_abi_sizeof")


def c_abi_alignof(type_name: str) -> int:
    """Target C natural alignment of a literal typed-ABI scalar/struct."""
    _trap("c_abi_alignof")


def call_c_abi(fn: Any, restype: str, argtypes: tuple[str, ...], values: tuple, result: Any) -> None:
    """Call an address using a literal, non-variadic C ABI signature.

    Types use the ``c_abi_typed_export`` grammar. ``values`` is a tuple
    literal; structural arguments are recursively nested tuple literals.
    Integer leaves are explicit machine lanes (narrow widths truncate),
    floating leaves convert to the declared width, and ``ptr`` is a raw
    address. No Python tuple is allocated for these syntax-only operands.

    ``result`` is None for void, otherwise writable caller-owned storage
    with the declared type's target C size and alignment. Scalars and
    aggregates are written in that layout, including pointer results. This
    function always returns None. The caller owns storage, pointer validity,
    exact callee-signature agreement, and the lifetime/pinning of pointees
    behind raw or interior addresses across any callback or safepoint.
    Managed values used directly as operands are retained through the call;
    raw result storage is not a managed-object root or ownership transfer.
    A stack_alloc reservation must be a literal and include any padding:
    use c_abi_sizeof/c_abi_alignof to check it, and ptr_add with ptr_to_int
    to align the start when the allocation's alignment is not guaranteed.
    """
    _trap("call_c_abi")


def f64_pair_make(first: float, second: float) -> complex:
    """Build the compiler-owned ``{f64,f64}`` machine aggregate."""
    _trap("f64_pair_make")


def f32_pair_load(ptr: Any) -> complex:
    """Load the ``{f32,f32}`` machine aggregate at ``ptr``, bits unchanged."""
    _trap("f32_pair_load")


def f80_pair_load(ptr: Any) -> complex:
    """Load the raw SysV complex x87 C ABI value at ``ptr``, bits unchanged."""
    _trap("f80_pair_load")


def f80_pair_first(value: complex) -> float:
    """Extract the real component of a raw SysV complex x87 C ABI value."""
    _trap("f80_pair_first")


def f80_pair_second(value: complex) -> float:
    """Extract the imaginary component of a raw SysV complex x87 C ABI value."""
    _trap("f80_pair_second")


def f80_copysign(magnitude: float, sign: float) -> float:
    """Copy the sign bit between raw x87 scalars without narrowing."""
    _trap("f80_copysign")


def f32_pair_first(value: complex) -> float:
    """Extract lane zero from a compiler-owned ``{f32,f32}`` aggregate."""
    _trap("f32_pair_first")


def f32_pair_second(value: complex) -> float:
    """Extract lane one from a compiler-owned ``{f32,f32}`` aggregate."""
    _trap("f32_pair_second")


def f64_pair_first(value: complex) -> float:
    """Extract lane zero from a compiler-owned ``{f64,f64}`` aggregate."""
    _trap("f64_pair_first")


def f64_pair_second(value: complex) -> float:
    """Extract lane one from a compiler-owned ``{f64,f64}`` aggregate."""
    _trap("f64_pair_second")


def null() -> Any:
    _trap("null")


def frame_address() -> Any:
    """The calling function's frame pointer (x29 on AArch64, rbp on x86-64).

    Its first word is the caller's frame pointer and the next one the return
    address; the precise stack-map walk follows that chain.
    """
    _trap("frame_address")


def capture_gc_registers(buffer: Any) -> Any:
    """Save callee-preserved machine roots into 16 pointer-sized words.

    The buffer must be writable, eight-byte aligned and at least 128 bytes.
    Return the current stack pointer. All 16 words are initialized; callers
    scan them conservatively together with the live stack. This owned-backend
    operation neither calls a runtime helper nor reaches a safepoint.
    """
    _trap("capture_gc_registers")


def ptr_eq(lhs: Any, rhs: Any) -> bool:
    _trap("ptr_eq")


def ptr_is_null(ptr: Any) -> bool:
    _trap("ptr_is_null")


def is_tagged_int(ptr: Any) -> bool:
    _trap("is_tagged_int")


def tag_int(value: int) -> Any:
    _trap("tag_int")


def untag_int(ptr: Any) -> int:
    _trap("untag_int")


def load_i64(ptr: Any, offset: int) -> int:
    _trap("load_i64")


def load_i64x4(ptr: Any, offset: int) -> Any:
    """Load four adjacent raw i64 lanes as one compiler-owned value."""
    _trap("load_i64x4")


def load_i64x4_strided(ptr: Any, offset: int, stride: int) -> Any:
    """Load four raw i64 lanes separated by a byte stride."""
    _trap("load_i64x4_strided")


def load_i32(ptr: Any, offset: int) -> int:
    _trap("load_i32")


def load_i8(ptr: Any, offset: int) -> int:
    _trap("load_i8")


def load_ptr(ptr: Any, offset: int) -> Any:
    _trap("load_ptr")


def load_f64(ptr: Any, offset: int) -> float:
    _trap("load_f64")


def store_i64(ptr: Any, offset: int, value: int) -> None:
    _trap("store_i64")


def store_i32(ptr: Any, offset: int, value: int) -> None:
    _trap("store_i32")


def store_i8(ptr: Any, offset: int, value: int) -> None:
    _trap("store_i8")


def store_ptr(ptr: Any, offset: int, value: Any) -> None:
    _trap("store_ptr")


def store_f64(ptr: Any, offset: int, value: float) -> None:
    _trap("store_f64")


def memset(ptr: Any, value: int, size: int) -> Any:
    _trap("memset")


def memcpy(dst: Any, src: Any, size: int) -> Any:
    _trap("memcpy")


def memmove(dst: Any, src: Any, size: int) -> Any:
    _trap("memmove")


def write(fd: int, ptr: Any, size: int) -> int:
    _trap("write")


def read(fd: int, ptr: Any, size: int) -> int:
    _trap("read")


def close(fd: int) -> int:
    _trap("close")


def seek_file(fd: int, offset: int, whence: int) -> int:
    """Seek an open file descriptor and return its new offset.

    Linux returns the raw negative errno from the syscall boundary; Darwin
    follows libSystem's ``lseek`` contract and returns ``-1`` on failure.
    """
    _trap("seek_file")


def pwrite_file(fd: int, ptr: Any, size: int, offset: int) -> int:
    """Write at an absolute offset; return a short count or negative errno.

    The caller owns the descriptor and must keep the payload address stable
    throughout the operation. Unsupported targets return -ENOSYS.
    """
    _trap("pwrite_file")


def truncate_file(fd: int, length: int) -> int:
    """Resize an owned descriptor without seeking or closing it.

    Return zero or negative errno. Unsupported targets return -ENOSYS.
    """
    _trap("truncate_file")


def open_readonly(path: Any) -> int:
    """Open a path read-only and return fd or a negative errno."""
    _trap("open_readonly")


def darwin_current_rss_bytes() -> int:
    """Read the current RSS through Darwin's Mach task-info ABI.

    Non-Darwin lowering returns ``-1`` without importing Darwin symbols.
    """
    _trap("darwin_current_rss_bytes")


def darwin_peak_rss_bytes() -> int:
    """Read peak RSS through Darwin's getrusage ABI.

    Non-Darwin lowering returns ``-1`` without importing Darwin symbols.
    """
    _trap("darwin_peak_rss_bytes")


def open_file(path: Any, access_mode: int, disposition: int) -> int:
    """Open a file using target-neutral access/disposition selectors.

    access_mode is 0=read, 1=write, 2=read/write. disposition is
    0=existing, 1=create/truncate, 2=create/append, 3=create/exclusive.
    """
    _trap("open_file")


def open_file_flags(path: Any, flags: int, permissions: int, dir_fd: int) -> int:
    """Open relative to a descriptor with target-native POSIX flags and mode.

    Returns the new descriptor or a negative errno. The caller supplies the
    target's AT_FDCWD for a working-directory-relative path. Linux and Darwin
    implement this primitive; other platforms report unsupported (-ENOSYS).
    """
    _trap("open_file_flags")


def mkdir_at(path: Any, mode: int, dir_fd: int) -> int:
    """Create a directory relative to dir_fd, returning zero or negative errno.

    The caller supplies the target's AT_FDCWD for the current directory.
    Linux and Darwin implement this primitive; other targets return -ENOSYS.
    """
    _trap("mkdir_at")


def rename_file(source: Any, destination: Any) -> int:
    """Atomically rename a path, replacing the destination when permitted."""
    _trap("rename_file")


def rename_new_file(source: Any, destination: Any) -> int:
    """Rename a path on Windows unless the destination exists.

    Returns zero or a negative errno; -38 on the other systems.
    """
    _trap("rename_new_file")


def chmod_file(path: Any, mode: int) -> int:
    """Set POSIX permission bits on a path."""
    _trap("chmod_file")


def utime_file(path: Any, times: Any) -> int:
    """Apply two signed-i64 Unix seconds from a non-null LP64 time buffer.

    Returns zero on success, -1 on failure. Windows may return 1 when the
    timestamps were applied but handle cleanup failed. This owned boundary
    is distinct from the standard C utime ABI; it is not public os.utime.
    The caller must reject embedded NUL before exposing its path as a C string.
    """
    _trap("utime_file")


def symlink_file(target: Any, link: Any, directory: int) -> int:
    """Create ``link`` as a symbolic link whose contents are ``target``.

    Returns zero or a negative errno. A nonzero ``directory`` makes a
    directory link where the platform distinguishes them (Windows, as
    ``os.symlink``'s ``target_is_directory``); POSIX ignores it.
    """
    _trap("symlink_file")


def utimens_file(path: Any, times: Any, nofollow: int) -> int:
    """Set access and modification times with nanosecond precision.

    ``times`` is NULL (the current time) or four signed i64 words: access
    seconds, access nanoseconds, modification seconds, modification
    nanoseconds. A nonzero ``nofollow`` changes a symbolic link itself.
    Returns zero or a negative errno.
    """
    _trap("utimens_file")


def sync_file(fd: int) -> int:
    """Synchronize one open file descriptor's data and metadata."""
    _trap("sync_file")


def open_pipe(descriptors: Any) -> int:
    """Store the read and write ends of a new pipe as two i32 at DESCRIPTORS.

    On Linux both are close-on-exec from the start; on Darwin the caller sets
    that. Returns zero or a negative errno.
    """
    _trap("open_pipe")


def change_directory(path: Any) -> int:
    """Make the NUL-terminated PATH the current directory.

    Returns zero or a negative errno.
    """
    _trap("change_directory")


def fstat_fields(fd: int, fields: Any) -> int:
    """Fill signed i64 slots at FIELDS (room for 20) from fstat(fd).

    The slots, in order: st_mode, st_ino, st_dev, st_nlink, st_uid, st_gid,
    st_size, the access, modification and change times as (seconds,
    nanoseconds) pairs, st_blksize, st_blocks and st_rdev; Darwin also fills
    st_flags, st_gen and the birth time (seconds, nanoseconds). Windows has no
    st_blksize, st_blocks, st_rdev, st_flags or st_gen. It puts the high half
    of st_ino in the first of these slots and st_file_attributes and
    st_reparse_tag in the last two, and fills the birth time. Narrow fields
    are sign- or zero-extended as their C type is signed or unsigned; 64-bit
    fields keep their bits. Returns zero, or a negative errno with FIELDS
    untouched.
    """
    _trap("fstat_fields")


def stat_fields(path: Any, fields: Any) -> int:
    """Fill the same normalized record as fstat_fields, following symlinks."""
    _trap("stat_fields")


def lstat_fields(path: Any, fields: Any) -> int:
    """Fill the same normalized record without following the final symlink."""
    _trap("lstat_fields")


def socket_open(family: int, socket_type: int, protocol: int) -> int:
    _trap("socket_open")


def socket_connect(fd: int, address: Any, address_len: int) -> int:
    _trap("socket_connect")


def socket_bind(fd: int, address: Any, address_len: int) -> int:
    _trap("socket_bind")


def socket_listen(fd: int, backlog: int) -> int:
    _trap("socket_listen")


def socket_setsockopt(
    fd: int, level: int, option: int, value: Any, value_len: int
) -> int:
    _trap("socket_setsockopt")


def socket_getsockopt(
    fd: int, level: int, option: int, value: Any, value_capacity: int
) -> int:
    """Read a socket option and return its byte length or a negative errno."""
    _trap("socket_getsockopt")


def fd_control(fd: int, command: int, value: int) -> int:
    _trap("fd_control")


def terminal_window_size(fd: int, buffer: Any) -> int:
    """Store the terminal's ``struct winsize`` in an 8-byte buffer.

    The four u16 fields are rows, columns and two pixel sizes. Returns 0 or a
    negative errno.
    """
    _trap("terminal_window_size")


def eventfd_create(initial_value: int, flags: int) -> int:
    """Create a Linux eventfd, returning its fd or a negative errno.

    This is a compiler-owned raw-syscall boundary. Unsupported targets return
    ``-ENOSYS`` so a caller cannot mistake a host fallback for a live eventfd.
    """
    _trap("eventfd_create")


def socket_send(fd: int, buffer: Any, size: int, flags: int) -> int:
    _trap("socket_send")


def socket_recv(fd: int, buffer: Any, size: int, flags: int) -> int:
    _trap("socket_recv")


def socket_sendto(
    fd: int, buffer: Any, size: int, flags: int, address: Any, address_len: int
) -> int:
    """Send one datagram to ADDRESS, returning its size or a negative errno."""
    _trap("socket_sendto")


def socket_recvfrom(
    fd: int, buffer: Any, size: int, flags: int, address: Any, address_len: Any
) -> int:
    """Receive one datagram and its sender's address.

    ADDRESS_LEN points to an i32 with the room at ADDRESS; the length of the
    address replaces it. Returns the datagram's size or a negative errno.
    """
    _trap("socket_recvfrom")


def write_no_sigpipe(fd: int, buffer: Any, size: int) -> int:
    """write(2) that reports a pipe without readers only as an error.

    On Linux the SIGPIPE of this write is discarded. On Darwin the caller sets
    F_SETNOSIGPIPE on the descriptor. Returns a count or a negative errno.
    """
    _trap("write_no_sigpipe")


def pidfd_open(pid: int, flags: int) -> int:
    """Return a Linux descriptor that is readable once process PID has ended,
    or a negative errno. Other targets return ``-ENOSYS``."""
    _trap("pidfd_open")


def socket_accept(fd: int) -> int:
    """Accept one connection, returning its fd or a negative errno."""
    _trap("socket_accept")


def socket_shutdown(fd: int, how: int) -> int:
    """Shut down one or both directions, returning zero or a negative errno."""
    _trap("socket_shutdown")


def socket_sockname(fd: int, address: Any, capacity: int) -> int:
    """Write the local sockaddr and return its byte length or a negative errno."""
    _trap("socket_sockname")


def socket_peername(fd: int, address: Any, capacity: int) -> int:
    """Write the peer sockaddr and return its byte length or a negative errno."""
    _trap("socket_peername")


def poll_fd(fd: int, events: int, timeout_ms: int) -> int:
    """Return poll(2) revents for one descriptor, zero, or a negative errno."""
    _trap("poll_fd")


def poll_readable_pair(fd0: int, fd1: int, timeout_ms: int) -> int:
    """Poll two descriptors for reads; return readiness bits or negative errno."""
    _trap("poll_readable_pair")


def file_flock(fd: int, operation: int) -> int:
    """POSIX flock; returns zero or negative errno (EWOULDBLOCK maps to -11)."""
    _trap("file_flock")


def file_lock_region(fd: int, operation: int, offset: int, length: int) -> int:
    """One Windows region-lock attempt: operation 0 unlocks, 1 locks exclusive.

    Returns zero or negative errno; locks are nonblocking and owned by the
    opened handle. Other platforms return -ENOSYS.
    """
    _trap("file_lock_region")


def getpid() -> int:
    _trap("getpid")


def getcwd(buffer: Any, size: int) -> Any:
    _trap("getcwd")


def readlink(path: Any, buffer: Any, size: int) -> int:
    _trap("readlink")


def mkdir(path: Any, mode: int) -> int:
    _trap("mkdir")


def unlinkat(path: Any, remove_directory: int) -> int:
    """Remove a path relative to AT_FDCWD; nonzero selects directory mode."""
    _trap("unlinkat")


def uname(buffer: Any) -> int:
    _trap("uname")


def uname_field(buffer: Any, index: int) -> Any:
    _trap("uname_field")


def cpu_query(buffer: Any, size: int) -> int:
    """Return a platform CPU query encoding consumed by the system port."""
    _trap("cpu_query")


def clock_gettime(kind: int, buffer: Any) -> int:
    """Read a clock into two i64 fields, seconds and nanoseconds.

    kind is 0=wall, 1=monotonic, 2=the process's CPU time and 3=the calling
    thread's CPU time.
    """
    _trap("clock_gettime")


def nanosleep(request: Any, remaining: Any) -> int:
    _trap("nanosleep")


def waitpid(pid: int, status: Any, options: int) -> int:
    """Wait for a child and return either its pid or a negative errno."""
    _trap("waitpid")


def kill(pid: int, signal_number: int) -> int:
    """Send one signal and return zero or a negative errno."""
    _trap("kill")


def process_exit(status: int) -> None:
    """Terminate the complete process without running host-libc teardown."""
    _trap("process_exit")


def spawn_process(
    path: Any, argv: Any, envp: Any, capture_output: int
) -> int:
    """Spawn one resolved executable in its own process group.

    Returns the child pid or a negative platform error.  PATH resolution is
    deliberately outside this machine-boundary intrinsic.
    """
    _trap("spawn_process")


def spawn_process_pipe(
    path: Any,
    argv: Any,
    envp: Any,
    parent_reads: int,
    fd_out: Any,
) -> int:
    """Spawn with one parent/child pipe; return pid and store parent fd."""
    _trap("spawn_process_pipe")


def spawn_process_redirect(
    path: Any,
    argv: Any,
    envp: Any,
    cwd: Any,
    stdin_fd: int,
    stdout_fd: int,
    stderr_fd: int,
    flags: int,
    error_fd: int,
) -> int:
    """Spawn with the child's standard streams on the given descriptors.

    A negative descriptor leaves that stream inherited; descriptors other
    than inherited ones must be above 2. ``cwd`` (a C string, or NULL for
    the parent's directory) is the child's working directory. The child
    stays in the parent's process group, and the parent keeps its
    descriptors. Bit 0 of ``flags`` starts a new session. With bit 1 the
    child gets no descriptor besides its standard streams. Returns the child
    pid or a negative platform error. Windows-only bit 2 selects a fully
    qualified application and a raw UTF-8 command line: argv must be
    [application, command_line, NULL] and no other flag bit may be set.
    The Windows owner does not apply CRT argv quoting in that mode.

    A Linux child whose program cannot start writes the negative errno to
    ``error_fd``, unless that is negative, as eight bytes and exits with 127.
    A close-on-exec descriptor there tells the parent of success, too.
    """
    _trap("spawn_process_redirect")


def stack_alloc(size: int) -> Any:
    _trap("stack_alloc")


def strlen(ptr: Any) -> int:
    _trap("strlen")


def getenv(name: Any) -> Any:
    _trap("getenv")


def setenv(name: Any, value: Any, overwrite: int) -> int:
    _trap("setenv")


def unsetenv(name: Any) -> int:
    _trap("unsetenv")


def initial_environ() -> Any:
    _trap("initial_environ")


def publish_environ(entries: Any) -> None:
    """Make ``entries``, a NULL-terminated ``char**``, the environment that the
    platform's C library reads. Only Darwin's is outside the runtime."""
    _trap("publish_environ")


def access(path: Any, mode: int) -> int:
    _trap("access")


def stat_kind(path: Any) -> int:
    _trap("stat_kind")


def lstat_kind(path: Any) -> int:
    """Snapshot a path without following it: error=0, other=1, dir=2, link=3."""
    _trap("lstat_kind")


def stat_mtime(path: Any) -> float:
    _trap("stat_mtime")

def stat_size(path: Any) -> int:
    """Return followed-path file size without reading data, or negative errno."""
    _trap("stat_size")


def is_symlink(path: Any) -> int:
    """Return one for a symlink itself (including dangling links), else zero."""
    _trap("is_symlink")


def target_sys_platform() -> Any:
    _trap("target_sys_platform")


def target_platform_machine() -> Any:
    _trap("target_platform_machine")


def atomic_load_i32(ptr: Any, offset: int, order: str) -> int:
    _trap("atomic_load_i32")


def atomic_load_i64(ptr: Any, offset: int, order: str) -> int:
    _trap("atomic_load_i64")


def atomic_store_i32(ptr: Any, offset: int, value: int, order: str) -> None:
    _trap("atomic_store_i32")


def atomic_store_i64(ptr: Any, offset: int, value: int, order: str) -> None:
    _trap("atomic_store_i64")


def atomic_rmw_i32(op: str, ptr: Any, offset: int, value: int, order: str) -> int:
    """Atomic read-modify-write; returns the OLD value (LLVM atomicrmw)."""
    _trap("atomic_rmw_i32")


def atomic_rmw_i64(op: str, ptr: Any, offset: int, value: int, order: str) -> int:
    """Atomic read-modify-write; returns the OLD value (LLVM atomicrmw)."""
    _trap("atomic_rmw_i64")


def atomic_cas_i32(
    ptr: Any,
    offset: int,
    expected: int,
    desired: int,
    order: str,
    fail_order: str,
) -> int:
    """Strong compare-and-swap; returns the OLD value (== expected on success)."""
    _trap("atomic_cas_i32")


def atomic_cas_i64(
    ptr: Any,
    offset: int,
    expected: int,
    desired: int,
    order: str,
    fail_order: str,
) -> int:
    """Strong compare-and-swap; returns the OLD value (== expected on success)."""
    _trap("atomic_cas_i64")


def atomic_fence(order: str) -> None:
    _trap("atomic_fence")


def atomic_test_and_set(ptr: Any, offset: int, order: str) -> int:
    """Atomically set the i8 flag byte to 1; returns 1 if it was already set."""
    _trap("atomic_test_and_set")


def atomic_clear(ptr: Any, offset: int, order: str) -> None:
    """Atomically clear the i8 flag byte (store 0; release-class orderings)."""
    _trap("atomic_clear")


def windows_full_path(path: Any, output: Any, capacity: int) -> Any:
    """Windows absolute-path ABI; returns null on other platforms."""
    _trap("windows_full_path")


def poll_many(records: Any, count: int, timeout_ms: int) -> int:
    """poll(2): how many of ``count`` struct pollfd records are ready, or -errno.

    A record is 8 bytes on every platform, fd@0 (i32), events@4 and revents@6
    (i16), with the poll(2) bits of Linux. A negative fd is skipped.
    """
    _trap("poll_many")


def windows_real_path(path: Any, output: Any, capacity: int) -> Any:
    """Windows final-path ABI; returns null on other platforms."""
    _trap("windows_real_path")


def windows_socket_poll_many(records: Any, count: int, timeout_ms: int) -> int:
    """Replace (fd, events) int64 pairs with (SOCKET, revents) in one wait."""
    _trap("windows_socket_poll_many")


def directory_open(path: Any) -> Any:
    """Open an owned directory stream; null denotes failure."""
    _trap("directory_open")


def directory_next(stream: Any) -> Any:
    """Borrow a UTF-8 entry name until the next stream operation."""
    _trap("directory_next")


def directory_entry_type(stream: Any, entry: Any) -> int:
    """Classify the current directory record: unknown=0, other=1, dir=2, link=3.

    The entry must be the name most recently returned by directory_next on
    this live stream. The classification reads cached entry metadata and
    performs no filesystem query, allocation or callback.
    """
    _trap("directory_entry_type")


def directory_error(stream: Any) -> int:
    """Return zero at EOF, or the stream's negative errno."""
    _trap("directory_error")


def directory_close(stream: Any) -> int:
    _trap("directory_close")


def syscall6(nr: int, a1: Any, a2: Any, a3: Any, a4: Any, a5: Any, a6: Any) -> int:
    """Raw Linux x86_64 syscall (musl syscall_arch.h ABI); returns raw i64.

    Linux x86_64 only. Darwin raw syscalls are unsupported by policy —
    macOS code keeps using named libSystem externs.
    """
    _trap("syscall6")


def linux_set_thread_pointer(pointer: Any) -> int:
    """Install the current thread TLS base using the selected Linux ABI."""
    _trap("linux_set_thread_pointer")


def volatile_load_i8(ptr: Any, offset: int) -> int:
    """Read a device register once at exactly this width; sign-extended.

    The volatile family never removes, merges, splits or reorders accesses
    relative to other volatile accesses. It does not order other memory:
    use ``aarch64_barrier`` for that. The address must be naturally aligned.
    """
    _trap("volatile_load_i8")


def volatile_load_i16(ptr: Any, offset: int) -> int:
    _trap("volatile_load_i16")


def volatile_load_i32(ptr: Any, offset: int) -> int:
    _trap("volatile_load_i32")


def volatile_load_i64(ptr: Any, offset: int) -> int:
    _trap("volatile_load_i64")


def volatile_store_i8(ptr: Any, offset: int, value: int) -> None:
    """Write the low bits of value once at exactly this width."""
    _trap("volatile_store_i8")


def volatile_store_i16(ptr: Any, offset: int, value: int) -> None:
    _trap("volatile_store_i16")


def volatile_store_i32(ptr: Any, offset: int, value: int) -> None:
    _trap("volatile_store_i32")


def volatile_store_i64(ptr: Any, offset: int, value: int) -> None:
    _trap("volatile_store_i64")


def aarch64_sysreg_read(name: str) -> int:
    """Read one listed system register, named by a string literal.

    The ``aarch64_*`` intrinsics exist only in a kernel image
    (``pcc kernel-image``). See docs/kernel-images.md for the names.
    """
    _trap("aarch64_sysreg_read")


def aarch64_sysreg_write(name: str, value: int) -> None:
    """Write one listed system register, then synchronize the context (ISB)."""
    _trap("aarch64_sysreg_write")


def aarch64_barrier(kind: str) -> None:
    """Execute ``isb``, ``dsb_sy``, ``dsb_ish``, ``dsb_ishst`` or ``dmb_ish``."""
    _trap("aarch64_barrier")


def aarch64_wait_for_interrupt() -> None:
    """Complete outstanding accesses, then sleep until an interrupt is pending."""
    _trap("aarch64_wait_for_interrupt")


def aarch64_hypervisor_call(function: int, a1: int, a2: int, a3: int) -> int:
    """HVC with the SMC Calling Convention; returns x0."""
    _trap("aarch64_hypervisor_call")


def aarch64_secure_monitor_call(function: int, a1: int, a2: int, a3: int) -> int:
    """SMC with the SMC Calling Convention; returns x0."""
    _trap("aarch64_secure_monitor_call")


def aarch64_tlb_invalidate_all() -> None:
    """Publish page-table writes and drop every EL1 and EL0 translation."""
    _trap("aarch64_tlb_invalidate_all")


def aarch64_tlb_invalidate_page(address: int) -> None:
    """Publish page-table writes and drop translations of one virtual address."""
    _trap("aarch64_tlb_invalidate_page")


def aarch64_resume_frame(frame: Any) -> None:
    """Restore a trap frame and return from the exception; does not come back.

    The kernel stack becomes the address just after the frame.
    """
    _trap("aarch64_resume_frame")


def page_alloc(size: int) -> Any:
    """Map one read/write page range; return null on platform failure."""
    _trap("page_alloc")


def page_free(ptr: Any, size: int) -> int:
    """Unmap one range returned by page_alloc; return the platform status."""
    _trap("page_free")


def page_discard(ptr: Any, size: int) -> int:
    """Give the physical pages of a mapped range back to the system and
    keep the mapping; return the platform status. The range stays readable
    and writable, and holds unspecified bytes until it is written again."""
    _trap("page_discard")


def va_start() -> Any:
    """Create a cursor over the current variadic C-ABI arguments."""
    _trap("va_start")


def va_arg_i64(cursor: Any) -> int:
    """Consume one ABI-promoted integer/pointer-width argument."""
    _trap("va_arg_i64")


def va_arg_i32(cursor: Any) -> int:
    """Consume one default-promoted signed ``int`` argument."""
    _trap("va_arg_i32")


def va_arg_u32(cursor: Any) -> int:
    """Consume one default-promoted unsigned ``int`` argument."""
    _trap("va_arg_u32")


def va_arg_ptr(cursor: Any) -> Any:
    """Consume one pointer argument."""
    _trap("va_arg_ptr")


def va_arg_f64(cursor: Any) -> float:
    """Consume one default-promoted floating-point argument."""
    _trap("va_arg_f64")


def va_cursor(ap: Any) -> Any:
    """Adapt a fixed C ``va_list`` parameter for ``va_arg_*``."""
    _trap("va_cursor")


def va_end(cursor: Any) -> None:
    """Finish a cursor created by :func:`va_start`."""
    _trap("va_end")


def call_ptr1(fn: Any, arg0: Any) -> Any:
    _trap("call_ptr1")


def call_ptr0(fn: Any) -> Any:
    """Call ``void *(*)(void)``."""
    _trap("call_ptr0")


def call_void_i32(fn: Any, argument: int) -> None:
    """Call a raw void(int32) platform callback."""
    _trap("call_void_i32")


def call_void_ptr0(fn: Any) -> None:
    _trap("call_void_ptr0")


def call_void_ptr1(fn: Any, arg0: Any) -> None:
    _trap("call_void_ptr1")


def call_void_ptr2(fn: Any, arg0: Any, arg1: Any) -> None:
    """Call ``void (*)(void *, void *)`` through a raw pointer."""
    _trap("call_void_ptr2")


def call_void_ptr_i64_ptr(fn: Any, arg0: Any, arg1: int, arg2: Any) -> None:
    """Call ``void (*)(void *, int64_t, void *)`` through a raw pointer."""
    _trap("call_void_ptr_i64_ptr")


def call_ptr2(fn: Any, arg0: Any, arg1: Any) -> Any:
    _trap("call_ptr2")


def call_ptr_ptr_i64(fn: Any, arg0: Any, arg1: int) -> Any:
    """Call ``void *(*)(void *, int64_t)`` through a raw pointer."""
    _trap("call_ptr_ptr_i64")


def call_ptr_ptr_ptr_i32(fn: Any, arg0: Any, arg1: Any, arg2: int) -> Any:
    """Call ``void *(*)(void *, void *, int32_t)`` through a raw pointer."""
    _trap("call_ptr_ptr_ptr_i32")


def call_ptr_ptr_ptr_i64_ptr(fn: Any, arg0: Any, arg1: Any, arg2: int, arg3: Any) -> Any:
    """Call ``void *(*)(void *, void *, int64_t, void *)`` (vectorcall shape)."""
    _trap("call_ptr_ptr_ptr_i64_ptr")


def call_ptr3(fn: Any, arg0: Any, arg1: Any, arg2: Any) -> Any:
    """Call ``void *(*)(void *, void *, void *)`` through a raw pointer."""
    _trap("call_ptr3")


def call_ptr4(fn: Any, arg0: Any, arg1: Any, arg2: Any, arg3: Any) -> Any:
    """Call ``void *(*)(void *, void *, void *, void *)`` through a raw pointer."""
    _trap("call_ptr4")


def call_i64_i64_ptr(fn: Any, arg0: int, arg1: Any) -> int:
    """Call ``int64_t (*)(uint64_t, void *)`` through a raw pointer."""
    _trap("call_i64_i64_ptr")


def call_i32_ptr1(fn: Any, arg0: Any) -> int:
    """Call ``int32_t (*)(void *)`` and sign-extend its result."""
    _trap("call_i32_ptr1")


def call_i32_ptr_i64(fn: Any, arg0: Any, arg1: int) -> int:
    """Call ``int32_t (*)(void *, uint64_t)`` exactly."""
    _trap("call_i32_ptr_i64")


def call_i32_ptr_i32(fn: Any, arg0: Any, arg1: int) -> int:
    """Call ``int32_t (*)(void *, int32_t)`` and sign-extend its result."""
    _trap("call_i32_ptr_i32")


def call_i32_ptr_i32_i32(fn: Any, arg0: Any, arg1: int, arg2: int) -> int:
    """Call ``int32_t (*)(void *, int32_t, int32_t)`` exactly."""
    _trap("call_i32_ptr_i32_i32")


def call_i32_ptr_i32_i32_i32(
    fn: Any, arg0: Any, arg1: int, arg2: int, arg3: int
) -> int:
    """Call ``int32_t (*)(void *, int32_t, int32_t, int32_t)``."""
    _trap("call_i32_ptr_i32_i32_i32")


def call_i32_ptr_i32_i32_i32_i32_i32_ptr_i32(
    fn: Any,
    arg0: Any,
    arg1: int,
    arg2: int,
    arg3: int,
    arg4: int,
    arg5: int,
    arg6: Any,
    arg7: int,
) -> int:
    """Call zlib's exact ``deflateInit2_`` ABI through a raw pointer."""
    _trap("call_i32_ptr_i32_i32_i32_i32_i32_ptr_i32")


def call_i32_i32_ptr_i64(
    fn: Any, arg0: int, arg1: Any, arg2: int, target_platform: str = ""
) -> int:
    """Call ``int32_t (*)(int32_t, void *, uint64_t)`` exactly.

    An optional supported literal target restricts this foreign callback
    to that platform. A compile-time mismatch returns -1 without evaluating
    or emitting the callback or its operands. An unguarded call is unchanged.
    """
    _trap("call_i32_i32_ptr_i64")


def call_i32_i64_i64_ptr(fn: Any, arg0: int, arg1: int, arg2: Any) -> int:
    """Call ``int32_t (*)(int64_t, int64_t, int64_t *)`` exactly."""
    _trap("call_i32_i64_i64_ptr")


def call_i32_i64_i32_i64(fn: Any, arg0: int, arg1: int, arg2: int) -> int:
    """Call ``int32_t (*)(uint64_t, uint32_t, int64_t)`` exactly."""
    _trap("call_i32_i64_i32_i64")


def call_i64_i64(fn: Any, arg0: int) -> int:
    """Call ``int64_t (*)(int64_t)`` through a raw pointer."""
    _trap("call_i64_i64")


def call_i64_ptr1(fn: Any, arg0: Any) -> int:
    """Call ``int64_t (*)(void *)`` through a raw pointer."""
    _trap("call_i64_ptr1")


def call_i64_ptr_i64(fn: Any, arg0: Any, arg1: int) -> int:
    """Call ``int64_t (*)(void *, int64_t)`` through a raw pointer."""
    _trap("call_i64_ptr_i64")


def call_i64_ptr_ptr_ptr_i64(fn: Any, arg0: Any, arg1: Any, arg2: Any, arg3: int) -> int:
    """Call ``int64_t (*)(void *, void *, void *, int64_t)`` through a raw pointer."""
    _trap("call_i64_ptr_ptr_ptr_i64")


def call_i64_ptr2(fn: Any, arg0: Any, arg1: Any) -> int:
    """Call ``int64_t (*)(void *, void *)`` through a raw pointer."""
    _trap("call_i64_ptr2")


def call_i64_ptr3(fn: Any, arg0: Any, arg1: Any, arg2: Any) -> int:
    """Call ``int64_t (*)(void *, void *, void *)`` through a raw pointer."""
    _trap("call_i64_ptr3")


def call_i64_ptr3_i64_i64_i64(fn: Any, arg0: Any, arg1: Any, arg2: Any, arg3: int, arg4: int, arg5: int) -> int:
    """Call ``int64_t (*)(void *, void *, void *, int64_t, int64_t, int64_t)``."""
    _trap("call_i64_ptr3_i64_i64_i64")


def call_i64_ptr4_i64_i64(fn: Any, arg0: Any, arg1: Any, arg2: Any, arg3: Any, arg4: int, arg5: int) -> int:
    """Call ``int64_t (*)(void *, void *, void *, void *, int64_t, int64_t)``."""
    _trap("call_i64_ptr4_i64_i64")


def call_ptr_i64_i64(fn: Any, arg0: Any, arg1: int, arg2: int) -> Any:
    """Call ``void *(*)(void *, int64_t, int64_t)`` through a raw pointer."""
    _trap("call_ptr_i64_i64")


def call_i64_i64_i64_ptr(fn: Any, arg0: int, arg1: int, arg2: Any) -> int:
    """Call ``int64_t (*)(int64_t, int64_t, void *)`` through a raw pointer."""
    _trap("call_i64_i64_i64_ptr")


def call_i64_ptr_i64_ptr(fn: Any, arg0: Any, arg1: int, arg2: Any) -> int:
    """Call ``int64_t (*)(void *, int64_t, void *)``."""
    _trap("call_i64_ptr_i64_ptr")


def call_i64_ptr_i64_i64(fn: Any, arg0: Any, arg1: int, arg2: int) -> int:
    """Call ``int64_t (*)(void *, int64_t, int64_t)``."""
    _trap("call_i64_ptr_i64_i64")


def darwin_errno_location() -> Any:
    """Return Darwin's current-thread ``errno`` slot, or NULL off Darwin.

    This is a compiler-owned named host-ABI boundary.  It deliberately calls
    ``__error`` directly so callers can snapshot errno before any lazy symbol
    lookup or allocation has a chance to overwrite it.
    """
    _trap("darwin_errno_location")


def call_variadic_i64_ptr_i64_ptr(fn: Any, arg0: Any, arg1: int, arg2: Any) -> int:
    """Call ``int64_t (*)(void *, int64_t, ...)`` passing one pointer.

    Use this only when the callee's fixed argument and return really are
    64-bit.  ``curl_easy_setopt`` uses the exact i32 variants below because
    its return and option types are C enums.
    """
    _trap("call_variadic_i64_ptr_i64_ptr")


def call_variadic_i64_ptr_i64_i64(fn: Any, arg0: Any, arg1: int, arg2: int) -> int:
    """Call ``int64_t (*)(void *, int64_t, ...)`` passing one integer."""
    _trap("call_variadic_i64_ptr_i64_i64")


def call_variadic_i32_ptr_i32_ptr(fn: Any, arg0: Any, arg1: int, arg2: Any) -> int:
    """Call ``int32_t (*)(void *, int32_t, ...)`` passing one pointer.

    This is the exact ABI shape of ``curl_easy_setopt`` for pointer-valued
    options: ``CURLcode`` and ``CURLoption`` are C enums (32-bit on the
    supported targets), while the option value is an unnamed argument.
    """
    _trap("call_variadic_i32_ptr_i32_ptr")


def call_variadic_i32_ptr_i32_i64(fn: Any, arg0: Any, arg1: int, arg2: int) -> int:
    """Call ``int32_t (*)(void *, int32_t, ...)`` passing one C ``long``."""
    _trap("call_variadic_i32_ptr_i32_i64")


def call_i64_ptr_i64_ptr_i64(
    fn: Any, arg0: Any, arg1: int, arg2: Any, arg3: int
) -> int:
    """Call ``int64_t (*)(void *, uint64_t, void *, uint64_t)``."""
    _trap("call_i64_ptr_i64_ptr_i64")


def call_i64_ptr_i64_i64_ptr(
    fn: Any, arg0: Any, arg1: int, arg2: int, arg3: Any
) -> int:
    """Call ``uint64_t (*)(void *, uint64_t, uint64_t, void *)``."""
    _trap("call_i64_ptr_i64_i64_ptr")


def call_i64_ptr_i64_ptr_ptr_ptr_ptr_bool(
    fn: Any,
    arg0: Any,
    arg1: int,
    arg2: Any,
    arg3: Any,
    arg4: Any,
    arg5: Any,
    arg6: int,
) -> int:
    """Call the fixed source-bridge ABI used by native accelerator shims."""
    _trap("call_i64_ptr_i64_ptr_ptr_ptr_ptr_bool")


def call_i64_ptr_ptr_ptr_ptr_ptr_bool(
    fn: Any,
    arg0: Any,
    arg1: Any,
    arg2: Any,
    arg3: Any,
    arg4: Any,
    arg5: int,
) -> int:
    """Call the fixed prebuilt-library bridge ABI."""
    _trap("call_i64_ptr_ptr_ptr_ptr_ptr_bool")


def dynamic_library_open(path: Any, target_platform: str = "") -> Any:
    """Open a local-binding library, optionally only on one target platform.

    A compile-time target mismatch returns NULL without a loader dependency.
    """
    _trap("dynamic_library_open")


def dynamic_library_open_global(path: Any) -> Any:
    """Open one platform dynamic library with immediate, global binding."""
    _trap("dynamic_library_open_global")


def darwin_library_open_first(path: Any) -> Any:
    """Open a local Darwin handle restricted to the image's own exports."""
    _trap("darwin_library_open_first")


def dynamic_library_symbol(
    handle: Any, name: Any, target_platform: str = ""
) -> Any:
    """Resolve a symbol, optionally only on one target platform.

    A compile-time target mismatch returns NULL without a loader dependency.
    """
    _trap("dynamic_library_symbol")


def darwin_libsystem_symbol(name: Any) -> Any:
    """Resolve a symbol from Darwin's named libSystem owner.

    The compiler emits no dynamic-loader dependency on non-Darwin targets and
    returns NULL there.  A lock-free once cache owns one libSystem handle;
    racing initializers close their duplicate handle.  This is for host-ABI
    objects (for example ``FILE *``) that must not accidentally bind to a
    same-named freestanding pcc symbol.
    """
    _trap("darwin_libsystem_symbol")


def dynamic_library_close(handle: Any, target_platform: str = "") -> int:
    """Close a handle, optionally only on one target platform.

    A compile-time target mismatch is a successful no-op.
    """
    _trap("dynamic_library_close")


def kqueue_create() -> int:
    """Create a Darwin/BSD kqueue, returning a fd or negative errno."""
    _trap("kqueue_create")


def kevent_call(
    kq: int,
    changes: Any,
    nchanges: int,
    events: Any,
    nevents: int,
    timeout: Any,
) -> int:
    """Call Darwin/BSD kevent, returning a count or negative errno."""
    _trap("kevent_call")


def epoll_create1(flags: int) -> int:
    """Create a Linux epoll descriptor, returning its fd or negative errno."""
    _trap("epoll_create1")


def epoll_ctl(
    epoll_fd: int,
    operation: int,
    fd: int,
    events: int,
    token: int,
) -> int:
    """Apply one epoll registration with a compiler-owned 64-bit token."""
    _trap("epoll_ctl")


def epoll_wait(
    epoll_fd: int,
    events: Any,
    max_events: int,
    timeout_ms: int,
) -> int:
    """Fill packed Linux epoll_event records and return their count/errno."""
    _trap("epoll_wait")


def thread_safepoint() -> None:
    """Cooperate with the pcc runtime stop-the-world protocol."""
    _trap("thread_safepoint")


def gc_backend_current() -> int:
    """Return the initialized pcc GC backend kind (0 through 4)."""
    _trap("gc_backend_current")


__all__ = [
    "malloc",
    "cstr",
    "global_addr",
    "function_addr",
    "global_load_ptr",
    "global_store_ptr",
    "abi_constant",
    "define_global_ptr_null",
    "define_global_i64",
    "define_thread_local_ptr_null",
    "define_thread_local_i32",
    "define_thread_local_i64_block",
    "define_global_i64_array",
    "define_global_struct_words",
    "define_global_ptr_to_global",
    "calloc",
    "realloc",
    "free",
    "ptr_add",
    "ptr_diff",
    "int_to_ptr",
    "ptr_to_int",
    "wrapping_mul_i64",
    "logical_shift_right_i64",
    "logical_shift_left_i64",
    "sha256_compress_block",
    "unsigned_mul_high_i64",
    "unsigned_div_i64",
    "unsigned_rem_i64",
    "unsigned_greater_i64",
    "unsigned_less_i64",
    "mul_overflow_i64",
    "float_to_i64",
    "i64_to_float",
    "f64_div",
    "f64_sqrt",
    "f32_widen",
    "f32_narrow",
    "store_f32",
    "f32_copysign",
    "f32_floor",
    "f32_sqrt",
    "f80_sqrt",
    "f80_load",
    "f80_store",
    "f80_fmod",
    "f80_acos",
    "f80_asin",
    "f80_atan",
    "f80_log",
    "f80_log2",
    "f80_rint",
    "f80_acosh_near",
    "f80_acosh_mid",
    "f80_acosh_large",
    "f80_atan2",
    "x86_fenv_test",
    "x86_fenv_round",
    "x86_fenv_hold",
    "x86_fenv_restore",
    "x86_fenv_clear",
    "x86_fenv_raise",
    "raw_float_is_negative",
    "f64_signbit",
    "f64_bits",
    "call_c_abi",
    "c_abi_sizeof",
    "c_abi_alignof",
    "f64_pair_make",
    "f32_pair_load",
    "f80_pair_load",
    "f80_pair_first",
    "f80_pair_second",
    "f80_copysign",
    "f32_pair_first",
    "f32_pair_second",
    "f64_pair_first",
    "f64_pair_second",
    "null",
    "frame_address",
    "capture_gc_registers",
    "ptr_eq",
    "ptr_is_null",
    "is_tagged_int",
    "tag_int",
    "untag_int",
    "load_i64",
    "load_i32",
    "load_i8",
    "load_ptr",
    "load_f64",
    "store_i64",
    "store_i32",
    "store_i8",
    "store_ptr",
    "store_f64",
    "memset",
    "memcpy",
    "memmove",
    "write",
    "read",
    "close",
    "seek_file",
    "pwrite_file",
    "truncate_file",
    "open_readonly",
    "darwin_current_rss_bytes",
    "darwin_peak_rss_bytes",
    "open_file",
    "open_file_flags",
    "mkdir_at",
    "rename_file",
    "rename_new_file",
    "chmod_file",
    "utime_file",
    "symlink_file",
    "utimens_file",
    "sync_file",
    "open_pipe",
    "change_directory",
    "fstat_fields",
    "stat_fields",
    "lstat_fields",
    "socket_open",
    "socket_connect",
    "socket_bind",
    "socket_listen",
    "socket_setsockopt",
    "socket_getsockopt",
    "fd_control",
    "terminal_window_size",
    "file_flock",
    "file_lock_region",
    "eventfd_create",
    "socket_send",
    "socket_recv",
    "socket_sendto",
    "socket_recvfrom",
    "write_no_sigpipe",
    "pidfd_open",
    "socket_accept",
    "socket_shutdown",
    "socket_sockname",
    "socket_peername",
    "poll_fd",
    "poll_readable_pair",
    "poll_many",
    "getpid",
    "getcwd",
    "readlink",
    "mkdir",
    "unlinkat",
    "uname",
    "uname_field",
    "cpu_query",
    "clock_gettime",
    "nanosleep",
    "waitpid",
    "kill",
    "process_exit",
    "spawn_process",
    "spawn_process_pipe",
    "spawn_process_redirect",
    "stack_alloc",
    "strlen",
    "getenv",
    "setenv",
    "unsetenv",
    "initial_environ",
    "publish_environ",
    "access",
    "stat_kind",
    "lstat_kind",
    "stat_mtime",
    "stat_size",
    "is_symlink",
    "target_sys_platform",
    "target_platform_machine",
    "atomic_load_i32",
    "atomic_load_i64",
    "atomic_store_i32",
    "atomic_store_i64",
    "atomic_rmw_i32",
    "atomic_rmw_i64",
    "atomic_cas_i32",
    "atomic_cas_i64",
    "atomic_fence",
    "atomic_test_and_set",
    "atomic_clear",
    "windows_full_path", "windows_real_path",
    "windows_socket_poll_many",
    "directory_open", "directory_next", "directory_entry_type", "directory_error", "directory_close",
    "syscall6",
    "linux_set_thread_pointer",
    "volatile_load_i8",
    "volatile_load_i16",
    "volatile_load_i32",
    "volatile_load_i64",
    "volatile_store_i8",
    "volatile_store_i16",
    "volatile_store_i32",
    "volatile_store_i64",
    "aarch64_sysreg_read",
    "aarch64_sysreg_write",
    "aarch64_barrier",
    "aarch64_wait_for_interrupt",
    "aarch64_hypervisor_call",
    "aarch64_secure_monitor_call",
    "aarch64_tlb_invalidate_all",
    "aarch64_tlb_invalidate_page",
    "aarch64_resume_frame",
    "page_alloc",
    "page_free",
    "page_discard",
    "va_start",
    "va_arg_i64",
    "va_arg_i32",
    "va_arg_u32",
    "va_arg_ptr",
    "va_arg_f64",
    "va_cursor",
    "va_end",
    "call_ptr1",
    "call_ptr0",
    "call_void_i32",
    "call_void_ptr0",
    "call_void_ptr1",
    "call_void_ptr2",
    "call_void_ptr_i64_ptr",
    "call_ptr2",
    "call_ptr_ptr_i64",
    "call_ptr_ptr_ptr_i64_ptr",
    "call_ptr_ptr_ptr_i32",
    "call_ptr3",
    "call_ptr4",
    "call_i64_i64",
    "call_i64_i64_ptr",
    "call_i32_ptr1",
    "call_i32_ptr_i64",
    "call_i32_ptr_i32",
    "call_i32_ptr_i32_i32",
    "call_i32_ptr_i32_i32_i32",
    "call_i32_ptr_i32_i32_i32_i32_i32_ptr_i32",
    "call_i32_i32_ptr_i64",
    "call_i32_i64_i64_ptr",
    "call_i32_i64_i32_i64",
    "call_i64_ptr1",
    "call_i64_ptr_i64",
    "call_i64_ptr_ptr_ptr_i64",
    "call_i64_ptr2",
    "call_i64_ptr3",
    "call_i64_i64_i64_ptr",
    "call_i64_ptr_i64_ptr",
    "call_i64_ptr_i64_i64",
    "call_variadic_i64_ptr_i64_ptr",
    "call_variadic_i64_ptr_i64_i64",
    "call_variadic_i32_ptr_i32_ptr",
    "call_variadic_i32_ptr_i32_i64",
    "darwin_errno_location",
    "call_i64_ptr_i64_ptr_i64",
    "call_i64_ptr_i64_i64_ptr",
    "call_i64_ptr_i64_ptr_ptr_ptr_ptr_bool",
    "call_i64_ptr_ptr_ptr_ptr_ptr_bool",
    "dynamic_library_open",
    "dynamic_library_open_global",
    "darwin_library_open_first",
    "dynamic_library_symbol",
    "darwin_libsystem_symbol",
    "dynamic_library_close",
    "kqueue_create",
    "kevent_call",
    "epoll_create1",
    "epoll_ctl",
    "epoll_wait",
    "thread_safepoint",
    "gc_backend_current",
]
