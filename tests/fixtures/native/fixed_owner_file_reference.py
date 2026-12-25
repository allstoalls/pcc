"""Independent CPython oracle for the public semantics of fixed_owner_file.c."""
import errno
import fcntl
import gc
import sys
import weakref

class FixedFilePayload:
    pass


def make_file():
    file = open('owned-file-probe.txt', 'w+')
    tracked_before = gc.is_tracked(file)
    lower = file.buffer
    descriptor = file.fileno()
    assert fcntl.fcntl(descriptor, fcntl.F_GETFD) >= 0
    payload = FixedFilePayload()
    file.note = payload
    attrs = file.__dict__
    assert file.note is payload
    tracked_after = gc.is_tracked(file)
    referents = gc.get_referents(file)
    assert any(v is lower for v in referents)
    assert any(v is attrs for v in referents)
    # CPython may expose additional referents; the actual fixed slot count
    # is PCC's independent layout oracle, not a CPython implementation fact.
    del referents, attrs, lower
    ref = weakref.ref(payload)
    return tracked_before, tracked_after, ref, descriptor


def main():
    mode, = sys.argv[1:]
    assert mode == 'acyclic'
    gc.disable()
    before, after, ref, descriptor = make_file()
    gc.collect()
    try:
        fcntl.fcntl(descriptor, fcntl.F_GETFD)
        closed = False
    except OSError as error:
        assert error.errno == errno.EBADF
        closed = True
    print(f'{mode} tracked_before={int(before)} tracked_after={int(after)} payload_gone={int(ref() is None)} descriptor_closed={int(closed)}')

main()
