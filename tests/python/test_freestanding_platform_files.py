"""The status of files against CPython's os.stat."""
import ctypes
import os
import stat

from tests.python.freestanding_library import NATIVE, library, word

pytestmark = NATIVE


def test_the_status_of_files_links_and_descriptors(tmp_path):
    loaded = library("freestanding_platform_files", tmp_path)

    def status(name, *arguments):
        out = (ctypes.c_int64 * 20)()
        result = word(loaded, name)(*arguments, out)
        return list(out) if result == 0 else result

    def expected(found):
        return [found.st_mode, found.st_ino, found.st_dev, found.st_nlink, found.st_uid, found.st_gid, found.st_size,
                *divmod(found.st_atime_ns, 10**9), *divmod(found.st_mtime_ns, 10**9), *divmod(found.st_ctime_ns, 10**9),
                found.st_blksize, found.st_blocks]
    path, link = tmp_path / "file", tmp_path / "link"
    path.write_bytes(b"x" * 5000)
    os.utime(path, ns=(1_600_000_000_123456789, 1_500_000_000_987654321))
    link.symlink_to(path)
    for name in (path, link, tmp_path):
        encoded = os.fsencode(name) + b"\0"
        assert status("pcc_platform_path_status", encoded, 1)[:15] == expected(os.stat(name))
        assert status("pcc_platform_path_status", encoded, 0)[:15] == expected(os.lstat(name))
    assert stat.S_ISLNK(status("pcc_platform_path_status", os.fsencode(link) + b"\0", 0)[0])
    assert status("pcc_platform_path_status", b"/no such file\0", 1) == -2
    with open(path) as stream:
        assert status("pcc_platform_file_status", stream.fileno())[:15] == expected(os.stat(path))
    assert status("pcc_platform_file_status", 9999) == -9
