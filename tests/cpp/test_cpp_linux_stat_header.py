"""The owned Linux <sys/stat.h>: the kernel's record, whose fields each architecture orders."""
import re

import pytest

from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator


# struct stat of the kernel's asm/stat.h, up to its three timestamps.
RECORDS = (
    # st_dev, st_ino, st_nlink, st_mode, st_uid, st_gid, pad, st_rdev, st_size, st_blksize, st_blocks
    ("x86_64-unknown-linux-gnu", 144, "i64, i64, i64, i32, i32, i32, i32, i64, i64, i64, i64, "),
    # st_dev, st_ino, st_mode, st_nlink, st_uid, st_gid, st_rdev, pad, st_size, st_blksize, pad, st_blocks
    ("aarch64-unknown-linux-gnu", 128, "i64, i64, i32, i32, i32, i32, i64, i64, i64, i32, i32, i64, "),
)


def _compile(source, target):
    return CEvaluator(backend="self", target_triple=target).compile_translation_units(
        [TranslationUnit("status.cpp", None, source)], use_compile_cache=False, use_system_cpp=False)[0][1]


@pytest.mark.parametrize("target,size,fields", RECORDS)
def test_status_record_has_the_kernel_layout(target, size, fields):
    ir = _compile("#include <sys/stat.h>\nusing record = struct stat;\n"
                  f"static_assert(sizeof(record) == {size});\n"
                  "long blocks(record* status) { return status->st_blocks; }\n", target)
    body = re.search(r"^%\S*stat\S* = type \{ (.*) \}$", ir, re.MULTILINE)
    assert body is not None, ir
    assert body[1].startswith(fields)


@pytest.mark.parametrize("target", [target for target, *_ in RECORDS])
def test_status_calls_keep_their_c_names(target):
    ir = _compile("""
        #include <sys/stat.h>
        int length(const char* path) {
            struct stat status;
            if (lstat(path, &status) != 0 || !S_ISREG(status.st_mode)) return -1;
            return static_cast<int>(status.st_size + status.st_mtime * 0);
        }
        int make(const char* path) { return mkdir(path, S_IRWXU); }
    """, target)
    assert "@lstat(" in ir
    assert "@mkdir(" in ir
