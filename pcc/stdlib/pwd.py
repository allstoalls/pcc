"""This module provides access to the Unix password database.
It is available on all Unix versions.

Password database entries are reported as 7-tuples containing the following
items from the password database (see `<pwd.h>'), in order:
pw_name, pw_passwd, pw_uid, pw_gid, pw_gecos, pw_dir, pw_shell.
The uid and gid items are integers, all others are strings. An
exception is raised if the entry asked for cannot be found.
"""
import sys as _sys

import _posixcall as _k
from pcc.stdlib import _structseq

# CPython has these functions in C.
__pcc_builtin_functions__ = True

if _sys.platform in ("darwin", "ios"):
    import _users_darwin as _users
else:
    import _users_linux as _users

_FIELDS = ("pw_name", "pw_passwd", "pw_uid", "pw_gid", "pw_gecos", "pw_dir", "pw_shell")


class struct_passwd(tuple):
    """pwd.struct_passwd: Results from getpw*() routines.

    This object may be accessed either as a tuple of
      (pw_name,pw_passwd,pw_uid,pw_gid,pw_gecos,pw_dir,pw_shell)
    or via the object attributes as named in the above tuple.
    """
    __slots__ = ()
    __pcc_struct_sequence__ = True
    __match_args__ = _FIELDS
    n_fields = 7
    n_sequence_fields = 7
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _FIELDS, 7, "pwd.struct_passwd")

    pw_name = _structseq.named(0)
    pw_passwd = _structseq.named(1)
    pw_uid = _structseq.named(2)
    pw_gid = _structseq.named(3)
    pw_gecos = _structseq.named(4)
    pw_dir = _structseq.named(5)
    pw_shell = _structseq.named(6)

    def __repr__(self):
        return _structseq.described(self, "pwd.struct_passwd", _FIELDS)

    def __reduce__(self):
        return type(self), (tuple(self), {})


def getpwuid(uidobj, /):
    """Return the password database entry for the given numeric user ID.

    See `help(pwd)` for more on password database entries.
    """
    try:
        number = _k.identifier(uidobj, "uid")
    except OverflowError:
        raise KeyError("getpwuid(): uid not found") from None
    entry = _users.user_by_id(number)
    if entry is None:
        raise KeyError("getpwuid(): uid not found: " + str(number))
    return struct_passwd(entry)


def getpwnam(name, /):
    """Return the password database entry for the given user name.

    See `help(pwd)` for more on password database entries.
    """
    if not isinstance(name, str):
        raise TypeError("getpwnam() argument must be str, not " + _k.type_name(name))
    entry = _users.user_by_name(_k.converted(name))
    if entry is None:
        raise KeyError("getpwnam(): name not found: " + repr(name))
    return struct_passwd(entry)


def getpwall():
    """Return a list of all available password database entries, in arbitrary order.

    See help(pwd) for more on password database entries.
    """
    return [struct_passwd(entry) for entry in _users.users()]
