"""os.statx, which only Linux has."""
import os, sys, tempfile

COMMON = """stx_mask stx_blksize stx_attributes stx_attributes_mask stx_rdev_major stx_rdev_minor stx_rdev stx_dev_major
stx_dev_minor stx_dev stx_mode stx_nlink stx_uid stx_gid stx_ino stx_size stx_blocks stx_atime stx_atime_ns stx_btime
stx_btime_ns stx_ctime stx_ctime_ns stx_mtime stx_mtime_ns stx_mnt_id""".split()


# What a reference built with older kernel headers does not ask for.
NEWER = {"stx_mask": 0x30000, "stx_attributes_mask": 0x400000}


def show(*arguments, **options):
    try:
        found = os.statx(*arguments, **options)
        values = [(name, getattr(found, name)) for name in COMMON]
        if arguments[1:] == (-1,):
            print([(name, value and value & ~NEWER.get(name, 0) if name in NEWER else value) for name, value in values])
        else:
            print(values)
            print(repr(found))
    except BaseException as error:
        print(len(arguments), sorted(options), type(error).__name__, error, "|", getattr(error, "filename", "-"))


def main():
    every = os.STATX_BASIC_STATS | os.STATX_BTIME | os.STATX_MNT_ID
    for mask in (0, os.STATX_TYPE, os.STATX_SIZE | os.STATX_MTIME, os.STATX_BASIC_STATS, every, 1 << 20, -1):
        show("/etc/passwd", mask)
    show("/dev/null", every); show(b"/etc", every, flags=os.AT_STATX_FORCE_SYNC | os.AT_NO_AUTOMOUNT)
    descriptor = os.open("/etc", os.O_RDONLY)
    show(descriptor, every); show("passwd", every, dir_fd=descriptor)
    show("/proc/self", os.STATX_TYPE | os.STATX_MODE, follow_symlinks=False)
    show(descriptor, 1, dir_fd=descriptor); show(descriptor, 1, follow_symlinks=False)
    os.close(descriptor)
    show("/nope", 1); show(b"/nope", 1); show("", 1); show(99, 1); show(3.5, 1); show("/etc")
    show("/etc", "x"); show("/etc", 1, 2); show("/etc", 1, flags=256); show("/etc", 1, flags=4096); show("/etc", 1, flags=1 << 30)
    found = os.statx("/etc/passwd", every)
    status = os.stat("/etc/passwd")
    print([getattr(found, "stx_" + name[3:]) == getattr(status, name)
           for name in dir(status) if name.startswith("st_") and name not in ("st_blksize",)])
    print(os.statx_result, os.statx_result.__name__, os.statx_result.__mro__)
    for change in (lambda: os.statx_result(), lambda: setattr(found, "stx_mask", 1), lambda: setattr(found, "other", 1)):
        try:
            print(change())
        except (TypeError, AttributeError) as error:
            print(type(error).__name__)
    print(os.statx.__doc__)


if hasattr(os, "statx"):
    main()
