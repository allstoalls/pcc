"""The user and group databases of Linux as plain tuples, for pwd and grp.

The runtime has no C library and no name service switch: these are the entries
of /etc/passwd and /etc/group, the "files" service. A line that starts with
"+" or "-" names another service and is left out.
"""
import _posixcall as _k


def _lines(path):
    descriptor = _k.call(257, _k.AT_FDCWD, _k.bytes_address(path), 524288, 0, 0, 0)
    if descriptor < 0:
        return []
    parts = []
    buffer = bytearray(65536)
    views = _k.Buffers([buffer], True)
    try:
        while True:
            count = _k.call(0, descriptor, views.data(), 65536, 0, 0, 0)
            if count <= 0:
                break
            parts.append(_k.new_bytes(views.data(), count))
    finally:
        views.release()
        _k.call(3, descriptor, 0, 0, 0, 0, 0)
    return b"".join(parts).decode("utf-8", "surrogateescape").split("\n")


def _records(path, count):
    records = []
    for line in _lines(path):
        fields = line.lstrip(" \t").split(":")
        if len(fields) < count or fields[0][:1] in ("", "#", "+", "-"):
            continue
        # The last field of a user is the rest of the line.
        fields[count - 1:] = [":".join(fields[count - 1:])]
        if fields[2].isdecimal() and (count == 4 or fields[3].isdecimal()):
            records.append(fields)
    return records


def users():
    return [(name, password, _k.identifier_value(int(user)), _k.identifier_value(int(group)),
             gecos, directory, shell)
            for name, password, user, group, gecos, directory, shell
            in _records(b"/etc/passwd", 7)]


def groups():
    return [(name, password, _k.identifier_value(int(group)),
             [member.strip() for member in members.split(",") if member.strip()])
            for name, password, group, members in _records(b"/etc/group", 4)]


def _entry(entries, position, key):
    for entry in entries:
        if entry[position] == key:
            return entry
    return None


def user_by_id(number):
    return _entry(users(), 2, number)


def user_by_name(name):
    return _entry(users(), 0, name.decode("utf-8", "surrogateescape"))


def group_by_id(number):
    return _entry(groups(), 2, number)


def group_by_name(name):
    return _entry(groups(), 0, name.decode("utf-8", "surrogateescape"))
