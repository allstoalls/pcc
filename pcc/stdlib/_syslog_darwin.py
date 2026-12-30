"""The system's syslog functions."""
from pcc.extern import c_int, c_obj, c_rawptr, c_void, extern
from pcc.unsafe import free, int_to_ptr, malloc, memcpy, ptr_to_int

_openlog = extern("openlog", (c_rawptr, c_int, c_int), c_void)
_syslog = extern("syslog", (c_int, c_rawptr), c_void)
_closelog = extern("closelog", (), c_void)
_setlogmask = extern("setlogmask", (c_int,), c_int)
_bytes_address = extern("py_bytes_data_ptr", (c_obj,), c_rawptr)

_ident_address = 0  # openlog keeps the pointer


def open_log(ident, options, facility):
    """*ident* is bytes or None."""
    global _ident_address
    address = 0
    if ident is not None:
        ident = ident + b"\0"
        copy = malloc(len(ident))
        memcpy(copy, _bytes_address(ident), len(ident))
        address = ptr_to_int(copy)
    _openlog(int_to_ptr(address), options, facility)
    _forget_ident()
    _ident_address = address


def write_log(priority, data):
    # The text is the format, so that no argument follows it.
    data = data.replace(b"%", b"%%") + b"\0"
    _syslog(priority, _bytes_address(data))


def close_log():
    _closelog()
    _forget_ident()


def set_mask(mask):
    return int(_setlogmask(mask))


def _forget_ident():
    global _ident_address
    if _ident_address:
        free(int_to_ptr(_ident_address))
        _ident_address = 0
