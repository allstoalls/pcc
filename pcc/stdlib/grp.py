"""Access to the Unix group database.

Group entries are reported as 4-tuples containing the following fields
from the group database, in order:

  name   - name of the group
  passwd - group password (encrypted); often empty
  gid    - numeric ID of the group
  mem    - list of members

The gid is an integer, name and password are strings.  (Note that most
users are not explicitly listed as members of the groups they are in
according to the password database.  Check both databases to get
complete membership information.)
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

_FIELDS = ("gr_name", "gr_passwd", "gr_gid", "gr_mem")


class struct_group(tuple):
    """grp.struct_group: Results from getgr*() routines.

    This object may be accessed either as a tuple of
      (gr_name,gr_passwd,gr_gid,gr_mem)
    or via the object attributes as named in the above tuple.
    """
    __slots__ = ()
    __pcc_struct_sequence__ = True
    __match_args__ = _FIELDS
    n_fields = 4
    n_sequence_fields = 4
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _FIELDS, 4, "grp.struct_group")

    gr_name = _structseq.named(0)
    gr_passwd = _structseq.named(1)
    gr_gid = _structseq.named(2)
    gr_mem = _structseq.named(3)

    def __repr__(self):
        return _structseq.described(self, "grp.struct_group", _FIELDS)

    def __reduce__(self):
        return type(self), (tuple(self), {})


def getgrgid(id):
    """Return the group database entry for the given numeric group ID.

    If id is not valid, raise KeyError.
    """
    number = _k.identifier(id, "gid")
    entry = _users.group_by_id(number)
    if entry is None:
        raise KeyError("getgrgid(): gid not found: " + str(number))
    return struct_group(entry)


def getgrnam(name):
    """Return the group database entry for the given group name.

    If name is not valid, raise KeyError.
    """
    if not isinstance(name, str):
        raise TypeError("getgrnam() argument 'name' must be str, not " + _k.type_name(name))
    entry = _users.group_by_name(_k.converted(name))
    if entry is None:
        raise KeyError("getgrnam(): name not found: " + repr(name))
    return struct_group(entry)


def getgrall():
    """Return a list of all available group entries, in arbitrary order.

    An entry whose name starts with '+' or '-' represents an instruction
    to use YP/NIS and may not be accessible via getgrnam or getgrgid.
    """
    return [struct_group(entry) for entry in _users.groups()]
