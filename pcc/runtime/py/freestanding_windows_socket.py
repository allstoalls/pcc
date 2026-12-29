"""Winsock adapter preserving pcc's POSIX-shaped socket primitive contract."""

from pcc import i64
from pcc.extern import c_abi_export, c_int, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    null, ptr_is_null, ptr_to_int, int_to_ptr, ptr_add, stack_alloc,
    frame_address, load_i8, load_i32, load_i64, store_i8, store_i32, store_i64, define_global_i32,
    global_addr, atomic_load_i32, atomic_store_i32, atomic_cas_i32, malloc, free,
)

__pcc_freestanding__ = True

blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
WSAStartup = extern("WSAStartup", (c_int, c_ptr), c_int)
WSAGetLastError = extern("WSAGetLastError", (), c_int)
socket = extern("socket", (c_int, c_int, c_int), c_int64)
connect = extern("connect", (c_int64, c_ptr, c_int), c_int)
bind = extern("bind", (c_int64, c_ptr, c_int), c_int)
listen = extern("listen", (c_int64, c_int), c_int)
accept = extern("accept", (c_int64, c_ptr, c_ptr), c_int64)
shutdown = extern("shutdown", (c_int64, c_int), c_int)
send = extern("send", (c_int64, c_ptr, c_int, c_int), c_int)
recv = extern("recv", (c_int64, c_ptr, c_int, c_int), c_int)
sendto = extern("sendto", (c_int64, c_ptr, c_int, c_int, c_ptr, c_int), c_int)
recvfrom = extern("recvfrom", (c_int64, c_ptr, c_int, c_int, c_ptr, c_ptr), c_int)
setsockopt = extern("setsockopt", (c_int64, c_int, c_int, c_ptr, c_int), c_int)
getsockopt = extern("getsockopt", (c_int64, c_int, c_int, c_ptr, c_ptr), c_int)
getsockname = extern("getsockname", (c_int64, c_ptr, c_ptr), c_int)
getpeername = extern("getpeername", (c_int64, c_ptr, c_ptr), c_int)
getaddrinfo = extern("getaddrinfo", (c_ptr, c_ptr, c_ptr, c_ptr), c_int32)
ioctlsocket = extern("ioctlsocket", (c_int64, c_int, c_ptr), c_int)
WSAPoll = extern("WSAPoll", (c_ptr, c_int, c_int), c_int)
handle = extern("pcc_win_fd_handle", (c_int64,), c_ptr)
note_error = extern("pcc_win_error_note", (c_int64, c_int64), c_void)
close_descriptor = extern("pcc_win_close", (c_int64,), c_int64)
control_descriptor = extern("pcc_win_fd_control", (c_int64, c_int64, c_int64), c_int64)
register = extern("pcc_win_socket_register", (c_int64,), c_int64)

define_global_i32("pcc_win_winsock_state", 0)


@c_abi_export("pcc_windows_socket_ensure")
def ensure() -> i64:
    state: i64 = atomic_load_i32(global_addr("pcc_win_winsock_state"), 0, "acquire")
    if state == 2:
        return 0
    previous: i64 = atomic_cas_i32(global_addr("pcc_win_winsock_state"), 0, 0, 1, "acq_rel", "acquire")
    if previous == 0:
        storage = stack_alloc(512)
        status: i64 = WSAStartup(514, storage)
        atomic_store_i32(global_addr("pcc_win_winsock_state"), 0, 2 if status == 0 else -1, "release")
        if status == 0:
            return 0
        return -5
    while atomic_load_i32(global_addr("pcc_win_winsock_state"), 0, "acquire") == 1:
        pass
    if atomic_load_i32(global_addr("pcc_win_winsock_state"), 0, "acquire") == 2:
        return 0
    return -5


@c_abi_export("pcc_windows_socket_number")
def number_of(code: i64) -> i64:
    # The runtime keeps the numbers of Linux.
    if code == 10035:
        return -11
    if code == 10036:
        return -115
    if code == 10037:
        return -114
    if code == 10062:
        return -40
    if code == 10063:
        return -36
    if code == 10064:
        return -112
    if code == 10065:
        return -113
    # Winsock numbers its errors in the order of errno: from ENOTSOCK to
    # ECONNREFUSED, and the older ones from 10000 on.
    if code >= 10038 and code <= 10061:
        return 9950 - code
    if code > 10000 and code < 10035:
        return 10000 - code
    return -22


@c_abi_export("pcc_windows_socket_failure")
def failure() -> i64:
    code: i64 = WSAGetLastError()
    number: i64 = number_of(code)
    note_error(code, 0 - number)
    return number


@c_abi_export("pcc_windows_socket_raw")
def raw(fd: i64) -> i64:
    return ptr_to_int(handle(fd))


@c_abi_export("pcc_windows_socket_option_number")
def option_number(level: i64, option: i64) -> i64:
    if level != 1:
        if level == 41 and option == 26:
            return 27
        return option
    if option == 2:
        return 4
    if option == 3:
        return 4104
    if option == 4:
        return 4103
    if option == 7:
        return 4097
    if option == 8:
        return 4098
    if option == 9:
        return 8
    return -1


@c_abi_export("pcc_win_socket_open")
def socket_open(family: i64, kind: i64, protocol: i64) -> i64:
    if ensure() != 0:
        return -5
    value: i64 = socket(23 if family == 10 else family, kind, protocol)
    if value == -1:
        return failure()
    return register(value)


@c_abi_export("pcc_windows_socket_address_call")
def address_call(fd: i64, address: c_ptr, size: i64, bind_mode: i64) -> i64:
    if size < 2 or size > 128:
        return -22
    copied = stack_alloc(128)
    index: i64 = 0
    while index < size:
        store_i8(copied, index, load_i8(address, index))
        index = index + 1
    if load_i8(copied, 0) == 10 and load_i8(copied, 1) == 0:
        store_i8(copied, 0, 23)
    status: i64 = bind(raw(fd), copied, size) if bind_mode else connect(raw(fd), copied, size)
    if status == -1:
        return failure()
    return status


@c_abi_export("pcc_win_socket_connect")
def socket_connect(fd: i64, address: c_ptr, size: i64) -> i64:
    return address_call(fd, address, size, 0)


@c_abi_export("pcc_win_socket_bind")
def socket_bind(fd: i64, address: c_ptr, size: i64) -> i64:
    return address_call(fd, address, size, 1)


@c_abi_export("pcc_win_socket_listen")
def socket_listen(fd: i64, backlog: i64) -> i64:
    status: i64 = listen(raw(fd), backlog)
    if status == -1:
        return failure()
    return status


@c_abi_export("pcc_win_socket_accept")
def socket_accept(fd: i64) -> i64:
    value: i64 = accept(raw(fd), null(), null())
    if value == -1:
        return failure()
    return register(value)


@c_abi_export("pcc_win_socket_shutdown")
def socket_shutdown(fd: i64, how: i64) -> i64:
    status: i64 = shutdown(raw(fd), how)
    if status == -1:
        return failure()
    return status


@c_abi_export("pcc_win_socket_send")
def socket_send(fd: i64, buffer: c_ptr, size: i64, flags: i64) -> i64:
    if size < 0:
        return -22
    if size > 2147483647:
        size = 2147483647
    result: i64 = send(raw(fd), buffer, size, flags & -16385)
    if result == -1:
        return failure()
    return result


@c_abi_export("pcc_win_socket_recv")
def socket_recv(fd: i64, buffer: c_ptr, size: i64, flags: i64) -> i64:
    if size < 0:
        return -22
    if size > 2147483647:
        size = 2147483647
    result: i64 = recv(raw(fd), buffer, size, flags)
    if result == -1:
        return failure()
    return result


@c_abi_export("pcc_win_socket_sendto")
def socket_sendto(fd: i64, buffer: c_ptr, size: i64, flags: i64, address: c_ptr, length: i64) -> i64:
    if size < 0 or size > 2147483647 or length < 2 or length > 128:
        return -22
    copied = stack_alloc(128)
    index: i64 = 0
    while index < length:
        store_i8(copied, index, load_i8(address, index))
        index = index + 1
    if load_i8(copied, 0) == 10 and load_i8(copied, 1) == 0:
        store_i8(copied, 0, 23)
    result: i64 = sendto(raw(fd), buffer, size, flags & -16385, copied, length)
    if result == -1:
        return failure()
    return result


@c_abi_export("pcc_win_socket_recvfrom")
def socket_recvfrom(fd: i64, buffer: c_ptr, size: i64, flags: i64, address: c_ptr, length: c_ptr) -> i64:
    if size < 0:
        return -22
    if size > 2147483647:
        size = 2147483647
    result: i64 = recvfrom(raw(fd), buffer, size, flags, address, length)
    if result == -1:
        return failure()
    if load_i8(address, 0) == 23:
        store_i8(address, 0, 10)
    return result


@c_abi_export("pcc_win_socket_setsockopt")
def socket_setsockopt(fd: i64, level: i64, option: i64, value: c_ptr, size: i64) -> i64:
    number: i64 = option_number(level, option)
    if number < 0:
        return -92
    result: i64 = setsockopt(raw(fd), 65535 if level == 1 else level, number, value, size)
    if result == -1:
        return failure()
    return 0


@c_abi_export("pcc_win_socket_getsockopt")
def socket_getsockopt(fd: i64, level: i64, option: i64, value: c_ptr, capacity: i64) -> i64:
    number: i64 = option_number(level, option)
    if number < 0:
        return -92
    size = stack_alloc(4)
    store_i32(size, 0, capacity)
    result: i64 = getsockopt(raw(fd), 65535 if level == 1 else level, number, value, size)
    if result == -1:
        return failure()
    return load_i32(size, 0)


@c_abi_export("pcc_windows_socket_name_call")
def name_call(fd: i64, address: c_ptr, capacity: i64, peer: i64) -> i64:
    size = stack_alloc(4)
    store_i32(size, 0, capacity)
    status: i64 = getpeername(raw(fd), address, size) if peer else getsockname(raw(fd), address, size)
    if status == -1:
        return failure()
    if load_i8(address, 0) == 23:
        store_i8(address, 0, 10)
    return load_i32(size, 0)


@c_abi_export("pcc_win_socket_sockname")
def socket_sockname(fd: i64, address: c_ptr, capacity: i64) -> i64:
    return name_call(fd, address, capacity, 0)


@c_abi_export("pcc_win_socket_peername")
def socket_peername(fd: i64, address: c_ptr, capacity: i64) -> i64:
    return name_call(fd, address, capacity, 1)


@c_abi_export("pcc_win_socket_nonblocking")
def nonblocking(fd: i64, enabled: i64) -> i64:
    value = stack_alloc(4)
    store_i32(value, 0, enabled)
    if ioctlsocket(raw(fd), 2147772030, value) == -1:
        return failure()
    return 0


@c_abi_export("pcc_win_socket_poll")
def socket_poll(fd: i64, events: i64, timeout: i64) -> i64:
    record = stack_alloc(16)
    store_i64(record, 0, fd)
    store_i64(record, 8, events)
    result = socket_poll_many(record, 1, timeout)
    if result < 0:
        return result
    return load_i64(record, 8)


@c_abi_export("pcc_windows_socket_poll_interest")
def _poll_interest(events: i64) -> i64:
    requested: i64 = 0
    if events & 1:
        requested = requested | 256
    if events & 2:
        requested = requested | 512
    if events & 4:
        requested = requested | 16
    return requested


@c_abi_export("pcc_windows_socket_poll_ready")
def _poll_ready(revents: i64) -> i64:
    result: i64 = 0
    if revents & 256:
        result = result | 1
    if revents & 512:
        result = result | 2
    if revents & 16:
        result = result | 4
    if revents & 1:
        result = result | 8
    if revents & 2:
        result = result | 16
    if revents & 4:
        result = result | 32
    return result


@c_abi_export("pcc_win_socket_poll_many")
def socket_poll_many(records: c_ptr, count: i64, timeout: i64) -> i64:
    """Convert owned descriptor pairs to 16-byte Win64 WSAPOLLFDs in place."""
    if count < 1 or count > 2147483647 or ptr_is_null(records) != 0:
        return -22
    index: i64 = 0
    while index < count:
        record = ptr_add(records, index * 16)
        # The caller maps results by array position, never by raw HANDLE.
        store_i64(record, 0, raw(load_i64(record, 0)))
        store_i64(record, 8, _poll_interest(load_i64(record, 8)))
        index = index + 1
    entered: i64 = 0
    if timeout != 0:
        entered = blocking_enter(frame_address())
    status: i64 = WSAPoll(records, count, timeout)
    if status == -1:
        status = failure()
    if timeout != 0:
        blocking_leave(entered)
    if status < 0:
        return status
    index = 0
    while index < count:
        record = ptr_add(records, index * 16)
        revents: i64 = (load_i32(record, 8) >> 16) & 65535
        store_i64(record, 8, _poll_ready(revents))
        index = index + 1
    return status


@c_abi_export("pcc_windows_socket_poll_records")
def poll_records(records: c_ptr, count: i64, timeout: i64) -> i64:
    """poll() for an array of struct pollfd."""
    if count < 1 or count > 1048576:
        return -22
    pairs = malloc(count * 16)
    if ptr_is_null(pairs):
        return -12
    index: i64 = 0
    while index < count:
        store_i64(pairs, index * 16, load_i32(records, index * 8))
        store_i64(pairs, index * 16 + 8, load_i32(records, index * 8 + 4) & 65535)
        index = index + 1
    status: i64 = socket_poll_many(pairs, count, timeout)
    index = 0
    while status > 0 and index < count:
        events: i64 = load_i32(records, index * 8 + 4) & 65535
        store_i32(records, index * 8 + 4, events | load_i64(pairs, index * 16 + 8) << 16)
        index = index + 1
    free(pairs)
    return status


@c_abi_export("pcc_windows_socket_data_call")
def data_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    if c < 0:
        return -22
    if c > 2147483647:
        c = 2147483647
    if number == 44:
        return sendto(raw(a), int_to_ptr(b), c, d, int_to_ptr(e), f)
    return recvfrom(raw(a), int_to_ptr(b), c, d, int_to_ptr(e), int_to_ptr(f))


@c_abi_export("pcc_posix_call")
def pcc_posix_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    """The operations of _posixcall that sockets need, with the constants and
    the addresses of Winsock. Errors are the negative numbers of errno."""
    result: i64 = 0
    if number == 3:
        return close_descriptor(a)
    if number == 7:
        return poll_records(int_to_ptr(a), b, c)
    if number == 1061:
        return control_descriptor(a, 2, 0 if b else 1)
    if number == 1078:
        return ensure()
    if number == 1073:
        return getaddrinfo(int_to_ptr(a), int_to_ptr(b), int_to_ptr(c), int_to_ptr(d))
    if number == 41 or number == 43:
        if number == 41:
            result = socket(a, b, c)
        else:
            result = accept(raw(a), int_to_ptr(b), int_to_ptr(c))
        if result == -1:
            return failure()
        return register(result)
    if number == 16:
        result = ioctlsocket(raw(a), b, int_to_ptr(c))
    elif number == 42:
        result = connect(raw(a), int_to_ptr(b), c)
    elif number == 44 or number == 45:
        result = data_call(number, a, b, c, d, e, f)
    elif number == 48:
        result = shutdown(raw(a), b)
    elif number == 49:
        result = bind(raw(a), int_to_ptr(b), c)
    elif number == 50:
        result = listen(raw(a), b)
    elif number == 51:
        result = getsockname(raw(a), int_to_ptr(b), int_to_ptr(c))
    elif number == 52:
        result = getpeername(raw(a), int_to_ptr(b), int_to_ptr(c))
    elif number == 54:
        result = setsockopt(raw(a), b, c, int_to_ptr(d), e)
    elif number == 55:
        result = getsockopt(raw(a), b, c, int_to_ptr(d), int_to_ptr(e))
    else:
        return -38
    if result == -1:
        return failure()
    return result


@c_abi_export("pcc_posix_call_blocking")
def pcc_posix_call_blocking(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    if number == 7:
        return pcc_posix_call(number, a, b, c, d, e, f)  # it waits like this itself
    entered: i64 = blocking_enter(frame_address())
    result: i64 = pcc_posix_call(number, a, b, c, d, e, f)
    blocking_leave(entered)
    return result
