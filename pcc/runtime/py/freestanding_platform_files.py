"""What the system says about a file, in one layout for every target.

`out` receives twenty numbers of 64 bits: mode, inode, device, links, user,
group, size, then the seconds and nanoseconds of the last access, change of
the content and change of the status, then the size of a block, the number of
blocks of 512 bytes and the device that a special file stands for. On Darwin
flags, generation and the seconds and nanoseconds of the creation follow.

The functions return 0 or the negative number of an error.
"""
from pcc import i64
from pcc.extern import c_abi_typed_export, c_ptr
from pcc.unsafe import fstat_fields, lstat_fields, stat_fields

__pcc_freestanding__ = True


@c_abi_typed_export("pcc_platform_path_status", "i64", ("ptr", "i64", "ptr"))
def path_status(path: c_ptr, follow: i64, out: c_ptr) -> i64:
    """The path ends with a zero byte. Without `follow` a symbolic link stands for itself."""
    if follow:
        return stat_fields(path, out)
    return lstat_fields(path, out)


@c_abi_typed_export("pcc_platform_file_status", "i64", ("i64", "ptr"))
def file_status(descriptor: i64, out: c_ptr) -> i64:
    return fstat_fields(descriptor, out)
