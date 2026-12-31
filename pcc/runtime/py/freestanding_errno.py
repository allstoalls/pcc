"""Freestanding, target-honest errno storage and message formatting.

Darwin enters the named libSystem ABI for the thread's ``__error`` slot.
Linux keeps a PCC-owned TLS errno. Both targets format messages in the
caller's buffer without a dynamic symbol lookup.

The raw syscall intrinsics continue to return negative errno values.  Wrappers
that promise libc-style errno can publish one through ``pcc_errno_set``; a
successful operation must not clear the prior value.
"""

from pcc import i64
from pcc.extern import c_abi_typed_export, c_ptr
from pcc.unsafe import (
    call_i32_i32_ptr_i64,
    cstr,
    darwin_errno_location,
    define_global_ptr_null,
    define_thread_local_i32,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    load_i32,
    load_i8,
    null,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i8,
    target_sys_platform,
    unsigned_div_i64,
    unsigned_rem_i64,
)

__pcc_freestanding__ = True


define_thread_local_i32("pcc_errno_storage", 0)


@c_abi_typed_export("pcc_errno_location", "ptr", ())
def pcc_errno_location() -> c_ptr:
    host_slot = darwin_errno_location()
    if not ptr_is_null(host_slot):
        return host_slot
    return global_addr("pcc_errno_storage")


@c_abi_typed_export("pcc_errno_get", "i32", ())
def pcc_errno_get() -> i64:
    return load_i32(pcc_errno_location(), 0)


@c_abi_typed_export("pcc_errno_set", "void", ("i32",))
def pcc_errno_set(value: i64) -> None:
    store_i32(pcc_errno_location(), 0, value)


@c_abi_typed_export("pcc_errno_exception_kind", "i64", ("i32",))
def pcc_errno_exception_kind(value: i64) -> i64:
    """Map platform errno to the existing built-in OSError subclass tags.

    ``value`` is a number of the errno module: Linux's on Linux and Darwin's on
    Darwin. Windows has the numbers of Winsock for the errors of a socket.
    No allocation, Python callback or ambient host errno lookup occurs here.
    """
    platform = target_sys_platform()
    darwin: i64 = (load_i8(platform, 0) == 100 or load_i8(platform, 0) == 105)
    if value == 2:
        return 34
    if value == 17:
        return 35
    if value == 13 or value == 1:
        return 36
    if value == 21:
        return 37
    if value == 20:
        return 38
    if value == 3:
        return 39
    if value == 10:
        return 40
    if value == 4:
        return 42
    if value == 32:
        return 45
    if darwin:
        if value == 35 or value == 36 or value == 37:
            return 43
        if value == 60:
            return 41
        if value == 53:
            return 46
        if value == 61:
            return 47
        if value == 54:
            return 48
        if value == 58:
            return 45
    elif load_i8(platform, 0) == 119:
        if value == 11 or value == 10035 or value == 10036 or value == 10037:
            return 43
        if value == 10060:
            return 41
        if value == 10053:
            return 46
        if value == 10061:
            return 47
        if value == 10054:
            return 48
        if value == 10058:
            return 45
    else:
        if value == 11 or value == 114 or value == 115:
            return 43
        if value == 110:
            return 41
        if value == 103:
            return 46
        if value == 111:
            return 47
        if value == 104:
            return 48
        if value == 108:
            return 45
    return 14


@c_abi_typed_export("pcc_errno_public", "i64", ("i64",))
def pcc_errno_public(value: i64) -> i64:
    """The number that Python reports for an error number of the runtime.

    They differ on Windows, where the runtime keeps Linux's numbers and the
    errno module has those of the C library and of Winsock.
    """
    if load_i8(target_sys_platform(), 0) != 119:
        return value
    if value >= 88 and value <= 111:  # ENOTSOCK to ECONNREFUSED
        return value + 9950
    if value == 26:  # ETXTBSY
        return 139
    if value >= 35 and value <= 39:  # EDEADLK, ENAMETOOLONG, ENOLCK, ENOSYS, ENOTEMPTY
        if value == 35:
            return 36
        return value + 2
    if value == 40:  # ELOOP
        return 10062
    if value == 42:  # ENOMSG
        return 122
    if value == 43:  # EIDRM
        return 111
    if value == 60:  # ENOSTR
        return 125
    if value == 61:  # ENODATA
        return 120
    if value == 62:  # ETIME
        return 137
    if value == 63:  # ENOSR
        return 124
    if value == 67:  # ENOLINK
        return 121
    if value == 71:  # EPROTO
        return 134
    if value == 74:  # EBADMSG
        return 104
    if value == 75:  # EOVERFLOW
        return 132
    if value == 84:  # EILSEQ
        return 42
    if value == 87:  # EUSERS
        return 10068
    if value == 112 or value == 113:  # EHOSTDOWN, EHOSTUNREACH
        return value + 9952
    if value == 114:  # EALREADY
        return 10037
    if value == 115:  # EINPROGRESS
        return 10036
    if value == 116:  # ESTALE
        return 10070
    if value == 122:  # EDQUOT
        return 10069
    if value == 125:  # ECANCELED
        return 105
    return value


@c_abi_typed_export("pcc_errno_from_windows", "i64", ("i64",))
def pcc_errno_from_windows(code: i64) -> i64:
    """The errno of a Windows error code, as CPython's PC/errmap.h has it."""
    if code >= 10000 and code < 12000:
        if (code == 10004 or code == 10009 or code == 10013 or code == 10014
                or code == 10022 or code == 10024):
            return code - 10000
        return code
    if (code == 2 or code == 3 or code == 15 or code == 18 or code == 53 or code == 67
            or code == 161 or code == 206):
        return 2
    if code == 10:
        return 7
    if code == 11 or (code >= 188 and code <= 202):
        return 8
    if code == 6 or code == 114 or code == 130:
        return 9
    if code == 128 or code == 129:
        return 10
    if code == 89 or code == 164 or code == 215:
        return 11
    if code == 7 or code == 8 or code == 9 or code == 1816:
        return 12
    if (code == 5 or code == 16 or (code >= 19 and code <= 36) or code == 65 or code == 82
            or code == 83 or code == 108 or code == 132 or code == 158 or code == 167):
        return 13
    if code == 80 or code == 183:
        return 17
    if code == 17:
        return 18
    if code == 267:
        return 20
    if code == 4:
        return 24
    if code == 112:
        return 28
    if code == 109 or code == 232:
        return 32
    if code == 145:
        return 41
    if code == 1113:
        return 42
    return 22


# The last failed system call of this thread that had an error code beside its
# errno, as every one has on Windows. What raises the errno reports the code.
define_thread_local_i32("pcc_errno_system_code", 0)
define_thread_local_i32("pcc_errno_system_number", 0)
define_global_ptr_null("pcc_errno_system_text_function")


@c_abi_typed_export("pcc_errno_note_system", "void", ("i64", "i64", "ptr"))
def pcc_errno_note_system(code: i64, number: i64, text_function) -> None:
    store_i32(global_addr("pcc_errno_system_code"), 0, code)
    store_i32(global_addr("pcc_errno_system_number"), 0, number)
    global_store_ptr("pcc_errno_system_text_function", text_function)


@c_abi_typed_export("pcc_errno_take_system", "i64", ("i64",))
def pcc_errno_take_system(number: i64) -> i64:
    """The system's code for the error ``number`` of the runtime, or 0."""
    code: i64 = load_i32(global_addr("pcc_errno_system_code"), 0)
    if code == 0:
        return 0
    store_i32(global_addr("pcc_errno_system_code"), 0, 0)
    if load_i32(global_addr("pcc_errno_system_number"), 0) != number:
        return 0
    return code


@c_abi_typed_export("pcc_errno_system_text", "i64", ("i64", "ptr", "i64"))
def pcc_errno_system_text(code: i64, output, capacity: i64) -> i64:
    """The system's text for one of its codes; -1 when it has none."""
    function = global_load_ptr("pcc_errno_system_text_function")
    if ptr_is_null(function):
        return -1
    return call_i32_i32_ptr_i64(function, code, output, capacity, "win32")


@c_abi_typed_export("pcc_errno_windows_message", "ptr", ("i64",))
def _windows_message(value: i64) -> c_ptr:
    # The C library of Windows gives every other number this text.
    if value == 0:
        return cstr("No error")
    if value == 1:
        return cstr("Operation not permitted")
    if value == 2:
        return cstr("No such file or directory")
    if value == 3:
        return cstr("No such process")
    if value == 4:
        return cstr("Interrupted function call")
    if value == 5:
        return cstr("Input/output error")
    if value == 6:
        return cstr("No such device or address")
    if value == 7:
        return cstr("Arg list too long")
    if value == 8:
        return cstr("Exec format error")
    if value == 9:
        return cstr("Bad file descriptor")
    if value == 10:
        return cstr("No child processes")
    if value == 11:
        return cstr("Resource temporarily unavailable")
    if value == 12:
        return cstr("Not enough space")
    if value == 13:
        return cstr("Permission denied")
    if value == 14:
        return cstr("Bad address")
    if value == 16:
        return cstr("Resource device")
    if value == 17:
        return cstr("File exists")
    if value == 18:
        return cstr("Improper link")
    if value == 19:
        return cstr("No such device")
    if value == 20:
        return cstr("Not a directory")
    if value == 21:
        return cstr("Is a directory")
    if value == 22:
        return cstr("Invalid argument")
    if value == 23:
        return cstr("Too many open files in system")
    if value == 24:
        return cstr("Too many open files")
    if value == 25:
        return cstr("Inappropriate I/O control operation")
    if value == 27:
        return cstr("File too large")
    if value == 28:
        return cstr("No space left on device")
    if value == 29:
        return cstr("Invalid seek")
    if value == 30:
        return cstr("Read-only file system")
    if value == 31:
        return cstr("Too many links")
    if value == 32:
        return cstr("Broken pipe")
    if value == 33:
        return cstr("Domain error")
    if value == 34:
        return cstr("Result too large")
    if value == 36:
        return cstr("Resource deadlock avoided")
    if value == 38:
        return cstr("Filename too long")
    if value == 39:
        return cstr("No locks available")
    if value == 40:
        return cstr("Function not implemented")
    if value == 41:
        return cstr("Directory not empty")
    if value == 42:
        return cstr("Illegal byte sequence")
    if value == 100:
        return cstr("address in use")
    if value == 101:
        return cstr("address not available")
    if value == 102:
        return cstr("address family not supported")
    if value == 103:
        return cstr("connection already in progress")
    if value == 104:
        return cstr("bad message")
    if value == 105:
        return cstr("operation canceled")
    if value == 106:
        return cstr("connection aborted")
    if value == 107:
        return cstr("connection refused")
    if value == 108:
        return cstr("connection reset")
    if value == 109:
        return cstr("destination address required")
    if value == 110:
        return cstr("host unreachable")
    if value == 111:
        return cstr("identifier removed")
    if value == 112:
        return cstr("operation in progress")
    if value == 113:
        return cstr("already connected")
    if value == 114:
        return cstr("too many symbolic link levels")
    if value == 115:
        return cstr("message size")
    if value == 116:
        return cstr("network down")
    if value == 117:
        return cstr("network reset")
    if value == 118:
        return cstr("network unreachable")
    if value == 119:
        return cstr("no buffer space")
    if value == 120:
        return cstr("no message available")
    if value == 121:
        return cstr("no link")
    if value == 122:
        return cstr("no message")
    if value == 123:
        return cstr("no protocol option")
    if value == 124:
        return cstr("no stream resources")
    if value == 125:
        return cstr("not a stream")
    if value == 126:
        return cstr("not connected")
    if value == 127:
        return cstr("state not recoverable")
    if value == 128:
        return cstr("not a socket")
    if value == 129:
        return cstr("not supported")
    if value == 130:
        return cstr("operation not supported")
    if value == 132:
        return cstr("value too large")
    if value == 133:
        return cstr("owner dead")
    if value == 134:
        return cstr("protocol error")
    if value == 135:
        return cstr("protocol not supported")
    if value == 136:
        return cstr("wrong protocol type")
    if value == 137:
        return cstr("stream timeout")
    if value == 138:
        return cstr("timed out")
    if value == 139:
        return cstr("text file busy")
    if value == 140:
        return cstr("operation would block")
    return cstr("Unknown error")


@c_abi_typed_export("pcc_errno_linux_c_locale_message", "ptr", ("i32",))
def _linux_c_locale_message(value: i64) -> c_ptr:
    # glibc Linux C-locale strerror messages for asm-generic errno 0..133.
    # 41 and 58 are intentional holes and use the numeric fallback below.
    if value == 0:
        return cstr("Success")
    if value == 1:
        return cstr("Operation not permitted")
    if value == 2:
        return cstr("No such file or directory")
    if value == 3:
        return cstr("No such process")
    if value == 4:
        return cstr("Interrupted system call")
    if value == 5:
        return cstr("Input/output error")
    if value == 6:
        return cstr("No such device or address")
    if value == 7:
        return cstr("Argument list too long")
    if value == 8:
        return cstr("Exec format error")
    if value == 9:
        return cstr("Bad file descriptor")
    if value == 10:
        return cstr("No child processes")
    if value == 11:
        return cstr("Resource temporarily unavailable")
    if value == 12:
        return cstr("Cannot allocate memory")
    if value == 13:
        return cstr("Permission denied")
    if value == 14:
        return cstr("Bad address")
    if value == 15:
        return cstr("Block device required")
    if value == 16:
        return cstr("Device or resource busy")
    if value == 17:
        return cstr("File exists")
    if value == 18:
        return cstr("Invalid cross-device link")
    if value == 19:
        return cstr("No such device")
    if value == 20:
        return cstr("Not a directory")
    if value == 21:
        return cstr("Is a directory")
    if value == 22:
        return cstr("Invalid argument")
    if value == 23:
        return cstr("Too many open files in system")
    if value == 24:
        return cstr("Too many open files")
    if value == 25:
        return cstr("Inappropriate ioctl for device")
    if value == 26:
        return cstr("Text file busy")
    if value == 27:
        return cstr("File too large")
    if value == 28:
        return cstr("No space left on device")
    if value == 29:
        return cstr("Illegal seek")
    if value == 30:
        return cstr("Read-only file system")
    if value == 31:
        return cstr("Too many links")
    if value == 32:
        return cstr("Broken pipe")
    if value == 33:
        return cstr("Numerical argument out of domain")
    if value == 34:
        return cstr("Numerical result out of range")
    if value == 35:
        return cstr("Resource deadlock avoided")
    if value == 36:
        return cstr("File name too long")
    if value == 37:
        return cstr("No locks available")
    if value == 38:
        return cstr("Function not implemented")
    if value == 39:
        return cstr("Directory not empty")
    if value == 40:
        return cstr("Too many levels of symbolic links")
    if value == 42:
        return cstr("No message of desired type")
    if value == 43:
        return cstr("Identifier removed")
    if value == 44:
        return cstr("Channel number out of range")
    if value == 45:
        return cstr("Level 2 not synchronized")
    if value == 46:
        return cstr("Level 3 halted")
    if value == 47:
        return cstr("Level 3 reset")
    if value == 48:
        return cstr("Link number out of range")
    if value == 49:
        return cstr("Protocol driver not attached")
    if value == 50:
        return cstr("No CSI structure available")
    if value == 51:
        return cstr("Level 2 halted")
    if value == 52:
        return cstr("Invalid exchange")
    if value == 53:
        return cstr("Invalid request descriptor")
    if value == 54:
        return cstr("Exchange full")
    if value == 55:
        return cstr("No anode")
    if value == 56:
        return cstr("Invalid request code")
    if value == 57:
        return cstr("Invalid slot")
    if value == 59:
        return cstr("Bad font file format")
    if value == 60:
        return cstr("Device not a stream")
    if value == 61:
        return cstr("No data available")
    if value == 62:
        return cstr("Timer expired")
    if value == 63:
        return cstr("Out of streams resources")
    if value == 64:
        return cstr("Machine is not on the network")
    if value == 65:
        return cstr("Package not installed")
    if value == 66:
        return cstr("Object is remote")
    if value == 67:
        return cstr("Link has been severed")
    if value == 68:
        return cstr("Advertise error")
    if value == 69:
        return cstr("Srmount error")
    if value == 70:
        return cstr("Communication error on send")
    if value == 71:
        return cstr("Protocol error")
    if value == 72:
        return cstr("Multihop attempted")
    if value == 73:
        return cstr("RFS specific error")
    if value == 74:
        return cstr("Bad message")
    if value == 75:
        return cstr("Value too large for defined data type")
    if value == 76:
        return cstr("Name not unique on network")
    if value == 77:
        return cstr("File descriptor in bad state")
    if value == 78:
        return cstr("Remote address changed")
    if value == 79:
        return cstr("Can not access a needed shared library")
    if value == 80:
        return cstr("Accessing a corrupted shared library")
    if value == 81:
        return cstr(".lib section in a.out corrupted")
    if value == 82:
        return cstr("Attempting to link in too many shared libraries")
    if value == 83:
        return cstr("Cannot exec a shared library directly")
    if value == 84:
        return cstr("Invalid or incomplete multibyte or wide character")
    if value == 85:
        return cstr("Interrupted system call should be restarted")
    if value == 86:
        return cstr("Streams pipe error")
    if value == 87:
        return cstr("Too many users")
    if value == 88:
        return cstr("Socket operation on non-socket")
    if value == 89:
        return cstr("Destination address required")
    if value == 90:
        return cstr("Message too long")
    if value == 91:
        return cstr("Protocol wrong type for socket")
    if value == 92:
        return cstr("Protocol not available")
    if value == 93:
        return cstr("Protocol not supported")
    if value == 94:
        return cstr("Socket type not supported")
    if value == 95:
        return cstr("Operation not supported")
    if value == 96:
        return cstr("Protocol family not supported")
    if value == 97:
        return cstr("Address family not supported by protocol")
    if value == 98:
        return cstr("Address already in use")
    if value == 99:
        return cstr("Cannot assign requested address")
    if value == 100:
        return cstr("Network is down")
    if value == 101:
        return cstr("Network is unreachable")
    if value == 102:
        return cstr("Network dropped connection on reset")
    if value == 103:
        return cstr("Software caused connection abort")
    if value == 104:
        return cstr("Connection reset by peer")
    if value == 105:
        return cstr("No buffer space available")
    if value == 106:
        return cstr("Transport endpoint is already connected")
    if value == 107:
        return cstr("Transport endpoint is not connected")
    if value == 108:
        return cstr("Cannot send after transport endpoint shutdown")
    if value == 109:
        return cstr("Too many references: cannot splice")
    if value == 110:
        return cstr("Connection timed out")
    if value == 111:
        return cstr("Connection refused")
    if value == 112:
        return cstr("Host is down")
    if value == 113:
        return cstr("No route to host")
    if value == 114:
        return cstr("Operation already in progress")
    if value == 115:
        return cstr("Operation now in progress")
    if value == 116:
        return cstr("Stale file handle")
    if value == 117:
        return cstr("Structure needs cleaning")
    if value == 118:
        return cstr("Not a XENIX named type file")
    if value == 119:
        return cstr("No XENIX semaphores available")
    if value == 120:
        return cstr("Is a named type file")
    if value == 121:
        return cstr("Remote I/O error")
    if value == 122:
        return cstr("Disk quota exceeded")
    if value == 123:
        return cstr("No medium found")
    if value == 124:
        return cstr("Wrong medium type")
    if value == 125:
        return cstr("Operation canceled")
    if value == 126:
        return cstr("Required key not available")
    if value == 127:
        return cstr("Key has expired")
    if value == 128:
        return cstr("Key has been revoked")
    if value == 129:
        return cstr("Key was rejected by service")
    if value == 130:
        return cstr("Owner died")
    if value == 131:
        return cstr("State not recoverable")
    if value == 132:
        return cstr("Operation not possible due to RF-kill")
    if value == 133:
        return cstr("Memory page has hardware error")
    return null()


@c_abi_typed_export("pcc_errno_darwin_c_locale_message", "ptr", ("i32",))
def _darwin_c_locale_message(value: i64) -> c_ptr:
    # Darwin errno numbers and C-locale messages checked against macOS 27.2.1.
    if value == 0:
        return cstr("Undefined error: 0")
    if value == 1:
        return cstr("Operation not permitted")
    if value == 2:
        return cstr("No such file or directory")
    if value == 3:
        return cstr("No such process")
    if value == 4:
        return cstr("Interrupted system call")
    if value == 5:
        return cstr("Input/output error")
    if value == 6:
        return cstr("Device not configured")
    if value == 7:
        return cstr("Argument list too long")
    if value == 8:
        return cstr("Exec format error")
    if value == 9:
        return cstr("Bad file descriptor")
    if value == 10:
        return cstr("No child processes")
    if value == 11:
        return cstr("Resource deadlock avoided")
    if value == 12:
        return cstr("Cannot allocate memory")
    if value == 13:
        return cstr("Permission denied")
    if value == 14:
        return cstr("Bad address")
    if value == 15:
        return cstr("Block device required")
    if value == 16:
        return cstr("Resource busy")
    if value == 17:
        return cstr("File exists")
    if value == 18:
        return cstr("Cross-device link")
    if value == 19:
        return cstr("Operation not supported by device")
    if value == 20:
        return cstr("Not a directory")
    if value == 21:
        return cstr("Is a directory")
    if value == 22:
        return cstr("Invalid argument")
    if value == 23:
        return cstr("Too many open files in system")
    if value == 24:
        return cstr("Too many open files")
    if value == 25:
        return cstr("Inappropriate ioctl for device")
    if value == 26:
        return cstr("Text file busy")
    if value == 27:
        return cstr("File too large")
    if value == 28:
        return cstr("No space left on device")
    if value == 29:
        return cstr("Illegal seek")
    if value == 30:
        return cstr("Read-only file system")
    if value == 31:
        return cstr("Too many links")
    if value == 32:
        return cstr("Broken pipe")
    if value == 33:
        return cstr("Numerical argument out of domain")
    if value == 34:
        return cstr("Result too large")
    if value == 35:
        return cstr("Resource temporarily unavailable")
    if value == 36:
        return cstr("Operation now in progress")
    if value == 37:
        return cstr("Operation already in progress")
    if value == 38:
        return cstr("Socket operation on non-socket")
    if value == 39:
        return cstr("Destination address required")
    if value == 40:
        return cstr("Message too long")
    if value == 41:
        return cstr("Protocol wrong type for socket")
    if value == 42:
        return cstr("Protocol not available")
    if value == 43:
        return cstr("Protocol not supported")
    if value == 44:
        return cstr("Socket type not supported")
    if value == 45:
        return cstr("Operation not supported")
    if value == 46:
        return cstr("Protocol family not supported")
    if value == 47:
        return cstr("Address family not supported by protocol family")
    if value == 48:
        return cstr("Address already in use")
    if value == 49:
        return cstr("Can't assign requested address")
    if value == 50:
        return cstr("Network is down")
    if value == 51:
        return cstr("Network is unreachable")
    if value == 52:
        return cstr("Network dropped connection on reset")
    if value == 53:
        return cstr("Software caused connection abort")
    if value == 54:
        return cstr("Connection reset by peer")
    if value == 55:
        return cstr("No buffer space available")
    if value == 56:
        return cstr("Socket is already connected")
    if value == 57:
        return cstr("Socket is not connected")
    if value == 58:
        return cstr("Can't send after socket shutdown")
    if value == 59:
        return cstr("Too many references: can't splice")
    if value == 60:
        return cstr("Operation timed out")
    if value == 61:
        return cstr("Connection refused")
    if value == 62:
        return cstr("Too many levels of symbolic links")
    if value == 63:
        return cstr("File name too long")
    if value == 64:
        return cstr("Host is down")
    if value == 65:
        return cstr("No route to host")
    if value == 66:
        return cstr("Directory not empty")
    if value == 67:
        return cstr("Too many processes")
    if value == 68:
        return cstr("Too many users")
    if value == 69:
        return cstr("Disc quota exceeded")
    if value == 70:
        return cstr("Stale NFS file handle")
    if value == 71:
        return cstr("Too many levels of remote in path")
    if value == 72:
        return cstr("RPC struct is bad")
    if value == 73:
        return cstr("RPC version wrong")
    if value == 74:
        return cstr("RPC prog. not avail")
    if value == 75:
        return cstr("Program version wrong")
    if value == 76:
        return cstr("Bad procedure for program")
    if value == 77:
        return cstr("No locks available")
    if value == 78:
        return cstr("Function not implemented")
    if value == 79:
        return cstr("Inappropriate file type or format")
    if value == 80:
        return cstr("Authentication error")
    if value == 81:
        return cstr("Need authenticator")
    if value == 82:
        return cstr("Device power is off")
    if value == 83:
        return cstr("Device error")
    if value == 84:
        return cstr("Value too large to be stored in data type")
    if value == 85:
        return cstr("Bad executable (or shared library)")
    if value == 86:
        return cstr("Bad CPU type in executable")
    if value == 87:
        return cstr("Shared library version mismatch")
    if value == 88:
        return cstr("Malformed Mach-o file")
    if value == 89:
        return cstr("Operation canceled")
    if value == 90:
        return cstr("Identifier removed")
    if value == 91:
        return cstr("No message of desired type")
    if value == 92:
        return cstr("Illegal byte sequence")
    if value == 93:
        return cstr("Attribute not found")
    if value == 94:
        return cstr("Bad message")
    if value == 95:
        return cstr("EMULTIHOP (Reserved)")
    if value == 96:
        return cstr("No message available on STREAM")
    if value == 97:
        return cstr("ENOLINK (Reserved)")
    if value == 98:
        return cstr("No STREAM resources")
    if value == 99:
        return cstr("Not a STREAM")
    if value == 100:
        return cstr("Protocol error")
    if value == 101:
        return cstr("STREAM ioctl timeout")
    if value == 102:
        return cstr("Operation not supported on socket")
    if value == 103:
        return cstr("Policy not found")
    if value == 104:
        return cstr("State not recoverable")
    if value == 105:
        return cstr("Previous owner died")
    if value == 106:
        return cstr("Interface output queue is full")
    if value == 107:
        return cstr("Capabilities insufficient")
    return null()


@c_abi_typed_export("pcc_errno_copy_message", "i32", ("ptr", "i64", "ptr"))
def _copy_message(output, capacity: i64, message) -> i64:
    if ptr_is_null(output) or capacity <= 0:
        return -1
    index: i64 = 0
    while index + 1 < capacity:
        byte: i64 = load_i8(message, index)
        store_i8(output, index, byte)
        if byte == 0:
            return 0
        index += 1
    store_i8(output, capacity - 1, 0)
    return -1


@c_abi_typed_export("pcc_errno_write_unknown_error", "i32", ("ptr", "i64", "i32"))
def _write_unknown_error(output, capacity: i64, value: i64) -> i64:
    if ptr_is_null(output) or capacity <= 0:
        return -1
    prefix = cstr("Unknown error ")
    if (load_i8(target_sys_platform(), 0) == 100 or load_i8(target_sys_platform(), 0) == 105):
        prefix = cstr("Unknown error: ")
    index: i64 = 0
    while load_i8(prefix, index) != 0 and index + 1 < capacity:
        store_i8(output, index, load_i8(prefix, index))
        index += 1

    number: i64 = value
    if number < 0:
        if index + 1 >= capacity:
            store_i8(output, capacity - 1, 0)
            return -1
        store_i8(output, index, 45)
        index += 1
        number = -number

    digits = stack_alloc(24)
    count: i64 = 0
    if number == 0:
        store_i8(digits, 0, 48)
        count: i64 = 1
    else:
        while number > 0 and count < 24:
            store_i8(digits, count, 48 + unsigned_rem_i64(number, 10))
            number = unsigned_div_i64(number, 10)
            count += 1
    while count > 0 and index + 1 < capacity:
        count -= 1
        store_i8(output, index, load_i8(digits, count))
        index += 1
    store_i8(output, index, 0)
    if count != 0:
        return -1
    return 0


@c_abi_typed_export("pcc_errno_message_into", "i32", ("i32", "ptr", "i64"))
def pcc_errno_message_into(value: i64, output, capacity: i64) -> i64:
    if ptr_is_null(output) or capacity <= 0:
        return -1

    if (load_i8(target_sys_platform(), 0) == 100 or load_i8(target_sys_platform(), 0) == 105):
        message = _darwin_c_locale_message(value)
    else:
        message = _linux_c_locale_message(value)
    if load_i8(target_sys_platform(), 0) == 119:
        message = _windows_message(value)
    if ptr_is_null(message):
        return _write_unknown_error(output, capacity, value)
    return _copy_message(output, capacity, message)
