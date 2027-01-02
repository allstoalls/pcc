from pathlib import Path
import subprocess
import sys

import pytest

from tests.runtime_make_support import python_make_assignment
from pcc.frontends.python import pipeline
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.driver.project import TranslationUnit
from tests.owned_c_execution import C_SYMBOL_PREFIX, run_assembler


REPO_ROOT = Path(__file__).resolve().parents[2]
MEM_STR_SOURCE = REPO_ROOT / "pcc" / "runtime" / "py" / "freestanding_mem_str.py"
MEM_STR_SYMBOLS = (
    "memcpy",
    "memccpy",
    "mempcpy",
    "memmove",
    "memset",
    "pcc_buffer_move",
    "pcc_buffer_capacity",
    "pcc_buffer_concat",
    "pcc_buffer_join",
    "pcc_buffer_repeat",
    "pcc_buffer_replace",
    "pcc_buffer_fill",
    "pcc_buffer_reverse",
    "pcc_buffer_byteswap",
    "pcc_buffer_copy_strided",
    "pcc_memmove_address",
    "pcc_memset_address",
    "bzero",
    "explicit_bzero",
    "memcmp",
    "memchr",
    "memrchr",
    "strlen",
    "strnlen",
    "strchrnul",
    "strchr",
    "strrchr",
    "strcmp",
    "strncmp",
)


def _compile_mem_str_ir(tmp_path: Path) -> Path:
    out = tmp_path / "freestanding_mem_str.ll"
    pipeline.compile_python(
        str(MEM_STR_SOURCE),
        str(out),
        emit_llvm_only=True,
        python_library=True,
    )
    return out


def _build_mem_str_object(tmp_path: Path) -> Path:
    llvm_ir = _compile_mem_str_ir(tmp_path)
    obj = tmp_path / "freestanding_mem_str.o"
    build = run_assembler(
        ["clang", "-c", str(llvm_ir), "-o", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    return obj


def _build_mem_str_self_object(tmp_path: Path) -> Path:
    from pcc.backend.self_backend_dispatch import emit_self_asm

    llvm_ir = _compile_mem_str_ir(tmp_path)
    asm = tmp_path / "freestanding_mem_str.s"
    obj = tmp_path / "freestanding_mem_str_self.o"
    asm.write_text(emit_self_asm(llvm_ir.read_text(encoding="utf-8")), encoding="utf-8")
    build = run_assembler(
        ["clang", "-c", str(asm), "-o", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    return obj


def _compile_and_run_c(tmp_path: Path, name: str, source: str, *objects: Path) -> str:
    harness = tmp_path / (name + ".c")
    executable = tmp_path / name
    harness.write_text(source, encoding="utf-8")
    build = subprocess.run(
        [
            "clang",
            "-fno-builtin",
            str(harness),
            *(str(obj) for obj in objects),
            "-o",
            str(executable),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run(
        [str(executable)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout


def _compile_and_run_c_through_freestanding_route(
    tmp_path: Path, name: str, source: str
) -> str:
    unit = TranslationUnit(
        name=name + ".c",
        path=str(tmp_path / (name + ".c")),
        source=source,
    )
    result = CEvaluator(
        backend="self",
        allow_unimplemented_backend=True,
    ).run_translation_units_with_system_cc(
        [unit],
        optimize=0,
        base_dir=str(tmp_path),
        use_system_cpp=True,
        freestanding_libc=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_freestanding_mem_str_compiles_to_closed_c_abi_object(tmp_path):
    obj = _build_mem_str_object(tmp_path)

    symbols = subprocess.run(
        ["nm", "-g", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert symbols.returncode == 0, symbols.stdout + symbols.stderr
    for symbol in MEM_STR_SYMBOLS:
        assert C_SYMBOL_PREFIX + symbol in symbols.stdout

    undefined = subprocess.run(
        ["nm", "-u", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert undefined.returncode == 0, undefined.stdout + undefined.stderr
    assert undefined.stdout.strip() == ""


# The Windows C runtime defines these names itself, so the harness cannot link.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_freestanding_mem_str_matches_host_libc_for_portable_c_surface(tmp_path):
    source = r"""
#include <stddef.h>
#include <stdio.h>
#include <string.h>

static int signum(int value) {
    return (value > 0) - (value < 0);
}

int main(void) {
    unsigned char bytes[12] = {0, 1, 127, 128, 200, 255, 3, 4, 5, 6, 7, 8};
    unsigned char copy[12];
    memset(copy, 0x5a, sizeof(copy));
    memcpy(copy + 2, bytes + 1, 7);
    printf("copy:%u,%u,%u,%u\n", copy[0], copy[2], copy[5], copy[8]);
    printf("cmp:%d,%d,%d\n",
           signum(memcmp(bytes, copy + 1, 0)),
           signum(memcmp(bytes + 1, copy + 2, 7)),
           signum(memcmp(bytes + 3, bytes + 4, 1)));
    printf("memchr:%td,%td,%d\n",
           (unsigned char *)memchr(bytes, 200, sizeof(bytes)) - bytes,
           (unsigned char *)memchr(bytes, 0, sizeof(bytes)) - bytes,
           memchr(bytes, 99, sizeof(bytes)) == NULL);

    char right[20] = "abcdefgh";
    memmove(right + 2, right, 7);
    printf("right:%s\n", right);
    char left[20] = "abcdefgh";
    memmove(left, left + 2, 7);
    printf("left:%s\n", left);

    const char *text = "abca";
    printf("str:%zu,%td,%td,%td,%td\n",
           strlen(text),
           strchr(text, 'a') - text,
           strrchr(text, 'a') - text,
           strchr(text, '\0') - text,
           strrchr(text, '\0') - text);
    printf("strcmp:%d,%d,%d,%d\n",
           signum(strcmp("abc", "abc")),
           signum(strcmp("abc", "abd")),
           signum(strncmp("abz", "aba", 2)),
           signum(strncmp("abz", "aba", 3)));
    return 0;
}
"""
    host = _compile_and_run_c(tmp_path, "host_oracle", source)
    freestanding = _compile_and_run_c(
        tmp_path,
        "freestanding_candidate",
        source,
        _build_mem_str_object(tmp_path),
    )
    assert freestanding == host
    routed = _compile_and_run_c_through_freestanding_route(
        tmp_path,
        "c_frontend_freestanding_candidate",
        source,
    )
    assert routed == host


# The Windows C runtime defines these names itself, so the harness cannot link.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_freestanding_mem_str_extended_surface_and_zero_length_edges(tmp_path):
    source = r"""
#include <stddef.h>
#include <stdio.h>

void bzero(void *, size_t);
void explicit_bzero(void *, size_t);
void *memcpy(void *, const void *, size_t);
void *memmove(void *, const void *, size_t);
void *memset(void *, int, size_t);
void *memrchr(const void *, int, size_t);
size_t strnlen(const char *, size_t);
char *strchrnul(const char *, int);
void *mempcpy(void *, const void *, size_t);

int main(void) {
    unsigned char bytes[8] = {9, 2, 9, 4, 9, 0, 7, 9};
    printf("memrchr:%td,%td,%d,%d\n",
           (unsigned char *)memrchr(bytes, 9, sizeof(bytes)) - bytes,
           (unsigned char *)memrchr(bytes, 9, 5) - bytes,
           memrchr(bytes, 3, sizeof(bytes)) == NULL,
           memrchr(bytes, 9, 0) == NULL);

    const char *text = "abc";
    printf("bounded:%zu,%zu,%zu\n",
           strnlen(text, 0), strnlen(text, 2), strnlen(text, 20));
    printf("nul:%td,%td,%td\n",
           strchrnul(text, 'b') - text,
           strchrnul(text, 'z') - text,
           strchrnul(text, '\0') - text);

    unsigned char cleared[6] = {1, 2, 3, 4, 5, 6};
    bzero(cleared + 1, 3);
    explicit_bzero(cleared + 4, 2);
    printf("clear:%u,%u,%u,%u,%u,%u\n",
           cleared[0], cleared[1], cleared[2],
           cleared[3], cleared[4], cleared[5]);

    unsigned char dst[4] = {0, 0, 0, 0};
    unsigned char src[4] = {8, 7, 6, 5};
    printf("returns:%d,%d,%d\n",
           memcpy(dst, src, 0) == dst,
           memmove(dst, src, 0) == dst,
           memset(dst, 0, 0) == dst);
    unsigned char *end = mempcpy(dst, src, 3);
    printf("mempcpy:%td,%u,%u\n", end - dst, dst[2], dst[3]);
    return 0;
}
"""
    output = _compile_and_run_c(
        tmp_path,
        "freestanding_extended",
        source,
        _build_mem_str_object(tmp_path),
    )
    assert output == (
        "memrchr:7,4,1,1\n"
        "bounded:0,2,3\n"
        "nul:1,3,3\n"
        "clear:1,0,0,0,0,0\n"
        "returns:1,1,1\n"
        "mempcpy:3,6,0\n"
    )


# The Windows C runtime defines these names itself, so the harness cannot link.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_self_backend_mem_str_object_is_closed_and_c_callable(tmp_path):
    obj = _build_mem_str_self_object(tmp_path)
    undefined = subprocess.run(
        ["nm", "-u", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert undefined.returncode == 0, undefined.stdout + undefined.stderr
    assert undefined.stdout.strip() == ""

    source = r"""
#include <stddef.h>
#include <stdio.h>
#include <string.h>

extern void *pcc_memmove_address(void);
extern void *pcc_memset_address(void);

int main(void) {
    char value[16] = "abcdef";
    void *(*move)(void *, const void *, size_t) = pcc_memmove_address();
    void *(*fill)(void *, int, size_t) = pcc_memset_address();
    if (move != memmove || fill != memset) return 1;
    if (fill(value + 6, 0, 10) != value + 6) return 2;
    if (move(value + 1, value, 6) != value + 1) return 3;
    printf("%s:%zu:%d:%d\n",
           value,
           strlen(value),
           memcmp(value, "aabcdef", 8),
           strcmp(value, "aabcdef"));
    return 0;
}
"""
    output = _compile_and_run_c(tmp_path, "self_backend_consumer", source, obj)
    assert output == "aabcdef:7:0:0\n"


# The Windows C runtime defines these names itself, so the harness cannot link.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_pcc_c_frontend_object_resolves_mem_str_to_pcc_python_object(tmp_path):
    source = (
        "typedef unsigned long size_t;\n"
        "void *memcpy(void *, const void *, size_t);\n"
        "void *memmove(void *, const void *, size_t);\n"
        "int memcmp(const void *, const void *, size_t);\n"
        "size_t strlen(const char *);\n"
        "int main(void) {\n"
        "  char src[8] = {97,98,99,100,101,102,0,0};\n"
        "  char dst[8] = {0};\n"
        "  if (memcpy(dst, src, 7) != dst) return 10;\n"
        "  memmove(dst + 1, dst, 6);\n"
        "  if (strlen(dst) != 7) return 11;\n"
        "  return memcmp(dst, \"aabcdef\", 8) != 0;\n"
        "}\n"
    )
    unit = TranslationUnit(
        name="consumer.c",
        path=str(tmp_path / "consumer.c"),
        source=source,
    )
    evaluator = CEvaluator(backend="self", allow_unimplemented_backend=True)
    compiled = evaluator.compile_translation_units(
        [unit],
        use_system_cpp=False,
        frontend_opt_level=0,
    )
    consumer_obj = tmp_path / "pcc_c_consumer.o"
    evaluator.emit_compiled_units(compiled, emit_obj=str(consumer_obj), optimize=0)

    unresolved = subprocess.run(
        ["nm", "-u", str(consumer_obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert unresolved.returncode == 0, unresolved.stdout + unresolved.stderr
    assert C_SYMBOL_PREFIX + "memcpy" in unresolved.stdout
    assert C_SYMBOL_PREFIX + "memmove" in unresolved.stdout
    assert C_SYMBOL_PREFIX + "memcmp" in unresolved.stdout
    assert C_SYMBOL_PREFIX + "strlen" in unresolved.stdout

    executable = tmp_path / "pcc_c_with_pcc_python_mem_str"
    link = subprocess.run(
        [
            "clang",
            str(consumer_obj),
            str(_build_mem_str_self_object(tmp_path)),
            "-o",
            str(executable),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert link.returncode == 0, link.stdout + link.stderr
    run = subprocess.run(
        [str(executable)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert run.returncode == 0, run.stdout + run.stderr

    linked_symbols = subprocess.run(
        ["nm", "-g", str(executable)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert linked_symbols.returncode == 0, linked_symbols.stdout + linked_symbols.stderr
    for symbol in ("memcpy", "memmove", "memcmp", "strlen"):
        assert " T " + C_SYMBOL_PREFIX + symbol in linked_symbols.stdout


# The Windows C runtime defines these names itself, so the harness cannot link.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_freestanding_mem_str_matches_host_across_size_alignment_overlap_matrix(
    tmp_path,
):
    source = r"""
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

static uint64_t digest = UINT64_C(1469598103934665603);

static void mix_u64(uint64_t value) {
    digest ^= value;
    digest *= UINT64_C(1099511628211);
}

static void mix_bytes(const unsigned char *data, size_t size) {
    size_t i;
    for (i = 0; i < size; ++i) mix_u64(data[i]);
}

static int signum(int value) {
    return (value > 0) - (value < 0);
}

int main(void) {
    unsigned char src[384];
    unsigned char dst[384];
    unsigned char work[384];
    size_t i, n, src_off, dst_off;
    int shift;

    for (i = 0; i < sizeof(src); ++i) src[i] = (unsigned char)(i * 37u + 11u);
    /* Past 64 bytes the copies run in blocks, and memcmp past 32. */
    for (n = 0; n <= 210; ++n) {
        for (src_off = 0; src_off < 8; ++src_off) {
            for (dst_off = 0; dst_off < 8; ++dst_off) {
                for (i = 0; i < sizeof(dst); ++i) dst[i] = (unsigned char)(i ^ 0xa5u);
                mix_u64(memcpy(dst + dst_off, src + src_off, n) == dst + dst_off);
                mix_bytes(dst, sizeof(dst));
                mix_u64((uint64_t)(signum(memcmp(dst + dst_off, src + src_off, n)) + 1));
            }
        }
    }

    for (n = 0; n <= 80; ++n) {
        for (src_off = 0; src_off < 8; ++src_off) {
            size_t at;
            memcpy(dst + 3, src + src_off, n);
            for (at = 0; at < n; ++at) {
                unsigned char kept = dst[3 + at];
                dst[3 + at] = (unsigned char)(kept + 128u);
                if (at + 9 < n) dst[3 + at + 9] ^= 0x55u;
                mix_u64((uint64_t)(signum(memcmp(dst + 3, src + src_off, n)) + 1));
                mix_u64((uint64_t)(signum(memcmp(src + src_off, dst + 3, n)) + 1));
                mix_u64((uint64_t)(signum(memcmp(dst + 3, src + src_off, at)) + 1));
                if (at + 9 < n) dst[3 + at + 9] ^= 0x55u;
                dst[3 + at] = kept;
            }
        }
    }

    for (n = 0; n <= 210; ++n) {
        for (shift = -90; shift <= 80; ++shift) {
            size_t from = 92;
            size_t to = (size_t)((int)from + shift);
            for (i = 0; i < sizeof(work); ++i) work[i] = (unsigned char)(i * 13u + n);
            mix_u64(memmove(work + to, work + from, n) == work + to);
            mix_bytes(work, sizeof(work));
        }
    }

    for (n = 0; n <= 210; ++n) {
        for (dst_off = 0; dst_off < 8; ++dst_off) {
            int value = (int)n * 19 - 700 + (int)dst_off;
            for (i = 0; i < sizeof(dst); ++i) dst[i] = (unsigned char)(255u - i);
            mix_u64(memset(dst + dst_off, value, n) == dst + dst_off);
            mix_bytes(dst, sizeof(dst));
            mix_u64(memchr(dst + dst_off, value, n) == dst + dst_off);
            mix_u64(memchr(dst + dst_off, value + 1, n) == NULL);
            mix_u64(memset(dst + dst_off, 0, n) == dst + dst_off);
            mix_bytes(dst, sizeof(dst));
        }
    }

    for (n = 0; n <= 96; ++n) {
        char text[128];
        for (i = 0; i < n; ++i) text[i] = (char)('a' + (i % 23));
        text[n] = '\0';
        mix_u64(strlen(text));
        mix_u64(strnlen(text, n / 2));
        mix_u64(strnlen(text, n + 9));
        mix_u64((uint64_t)(strchr(text, 'm') ? strchr(text, 'm') - text + 1 : 0));
        mix_u64((uint64_t)(strrchr(text, 'm') ? strrchr(text, 'm') - text + 1 : 0));
        mix_u64((uint64_t)(signum(strcmp(text, text)) + 1));
        mix_u64((uint64_t)(signum(strncmp(text, "abcdefghijklmnopqrstuvw", n)) + 1));
    }

    for (n = 0; n <= 40; ++n) {
        for (src_off = 0; src_off < 8; ++src_off) {
            size_t at;
            for (at = 0; at <= n; ++at) {
                for (i = 0; i < sizeof(work); ++i) work[i] = (unsigned char)(i % 7u + 1u);
                if (at < n) work[src_off + at] = 0xee;
                work[src_off + n] = 0xee;
                mix_u64((uint64_t)(memchr(work + src_off, 0xee, n)
                                   ? (unsigned char *)memchr(work + src_off, 0xee, n) - work + 1
                                   : 0));
                mix_u64((uint64_t)(memchr(work + src_off, 0x1ee, n) != NULL));
            }
        }
    }

    for (src_off = 0; src_off < 8; ++src_off) {
        for (n = 0; n <= 40; ++n) {
            char text[64];
            for (i = 0; i < sizeof(text); ++i) text[i] = (char)('a' + (i % 23));
            text[src_off + n] = '\0';
            mix_u64(strlen(text + src_off));
        }
    }

    printf("%016llx\n", (unsigned long long)digest);
    return 0;
}
"""
    host = _compile_and_run_c(tmp_path, "matrix_host", source)
    freestanding = _compile_and_run_c(
        tmp_path,
        "matrix_freestanding",
        source,
        _build_mem_str_object(tmp_path),
    )
    assert freestanding == host
    # The same functions as the self backend emits them for the runtime.
    self_backend = _compile_and_run_c(
        tmp_path,
        "matrix_self_backend",
        source,
        _build_mem_str_self_object(tmp_path),
    )
    assert self_backend == host


def test_explicit_bzero_remains_an_explicit_store_body(tmp_path):
    ir_text = _compile_mem_str_ir(tmp_path).read_text(encoding="utf-8")
    body = ir_text.split("@explicit_bzero", 1)[1].split("}\n", 1)[0]
    assert "store i8" in body
    assert "call ptr @memset" not in body
    assert "call void @bzero" not in body


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_typed_windows_preserve_sentinels_and_strides(tmp_path):
    source = r"""
#include <stdint.h>
#include <string.h>
int64_t pcc_buffer_move(void *, int64_t, const void *, int64_t);
void pcc_buffer_fill(void *, int64_t, int64_t);
void pcc_buffer_reverse(void *, int64_t, int64_t);
void pcc_buffer_byteswap(void *, int64_t, int64_t);
void pcc_buffer_copy_strided(void *, int64_t, const void *, int64_t, int64_t, int64_t);

int main(void) {
    char buf[] = ".abcdefgh!";
    char out[] = ".--------!";
    if (pcc_buffer_move(0, 0, 0, 4) != 0) return 1;
    if (pcc_buffer_move(buf + 2, 5, buf + 1, 8) != 5) return 2;
    if (strcmp(buf, ".aabcdegh!")) return 3;
    if (pcc_buffer_move(buf + 1, 8, buf + 2, 5) != 5) return 4;
    pcc_buffer_fill(buf + 5, 2, 0x178);
    if (strcmp(buf, ".abcdxxgh!")) return 5;
    pcc_buffer_reverse(buf + 1, 4, 2);
    if (strcmp(buf, ".ghxxcdab!")) return 6;
    pcc_buffer_byteswap(buf + 1, 4, 2);
    if (strcmp(buf, ".hgxxdcba!")) return 7;
    pcc_buffer_copy_strided(out + 1, 2, buf + 7, -2, 4, 2);
    if (strcmp(out, ".badcxxhg!")) return 8;
    pcc_buffer_copy_strided(buf + 8, -2, out + 1, 2, 4, 1);
    if (strcmp(buf, ".hhxxddbb!")) return 9;
    return 0;
}
"""
    assert _compile_and_run_c(tmp_path, "windows", source, _build_mem_str_self_object(tmp_path)) == ""


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_growth_and_replacement_check_capacity_and_units(tmp_path):
    source = r"""
#include <stdint.h>
#include <string.h>
int64_t pcc_buffer_capacity(int64_t, int64_t, int64_t, int64_t);
int64_t pcc_buffer_concat(void *, int64_t, const void *, int64_t, const void *, int64_t);
int64_t pcc_buffer_join(void *, int64_t, const void *, int64_t, const void *, int64_t);
int64_t pcc_buffer_repeat(void *, int64_t, const void *, int64_t, int64_t);
int64_t pcc_buffer_replace(void *, int64_t, const void *, int64_t, const void *, int64_t,
                           const void *, int64_t, int64_t, int64_t);
int main(void) {
    char out[] = ".............";
    if (pcc_buffer_capacity(0, 7, 0, 100) != 7) return 1;
    if (pcc_buffer_capacity(10, 9, 2, 100) != 10) return 2;
    if (pcc_buffer_capacity(10, 11, 2, 100) != 22) return 3;
    if (pcc_buffer_capacity(10, 11, 2, 10) != -1) return 4;
    if (pcc_buffer_capacity(INT64_MAX - 1, INT64_MAX, 2, INT64_MAX) != INT64_MAX) return 5;
    if (pcc_buffer_concat(out, 2, "a", 1, "bc", 2) != -1 || out[0] != '.') return 6;
    if (pcc_buffer_concat(out, 3, "a", 1, "bc", 2) != 3 || memcmp(out, "abc.", 4)) return 7;
    if (pcc_buffer_replace(0, 12, "aaaaa", 5, "aa", 2, "XYZ", 3, 3, 1) != 7) return 8;
    if (pcc_buffer_replace(out, 7, "aaaaa", 5, "aa", 2, "XYZ", 3, 3, 1) != 7) return 9;
    if (memcmp(out, "XYZXYZa.", 8)) return 10;
    if (pcc_buffer_replace(out, 4, "abc", 3, "", 0, "_", 1, 5, 1) != -1 || out[4] != 'Y') return 11;
    if (pcc_buffer_replace(out, 10, "abcd", 4, "", 0, "00", 2, 10, 2) != 10) return 12;
    if (memcmp(out, "00ab00cd00.", 11)) return 13;
    if (pcc_buffer_replace(out, 4, "abcd", 4, "bc", 2, "00", 2, 2, 2) != 4) return 14;
    if (memcmp(out, "abcd", 4)) return 15;
    if (pcc_buffer_replace(0, INT64_MAX, "x", 1, "", 0, 0, INT64_MAX, 2, 1) != -1) return 16;
    if (pcc_buffer_replace(out, 5, "ab", 2, "a", 1, "00", 2, 1, 2) != -1) return 17;
    struct span { const char *data; int64_t n; } parts[] = {{"A", 1}, {0, 0}, {"b\0c", 3}};
    if (pcc_buffer_join(0, 8, parts, 3, "::", 2) != 8) return 18;
    if (pcc_buffer_join(out, 7, parts, 3, "::", 2) != -1 || out[7] != 'd') return 19;
    if (pcc_buffer_join(out, 8, parts, 3, "::", 2) != 8 || memcmp(out, "A::::b\0c0", 9)) return 20;
    if (pcc_buffer_repeat(0, INT64_MAX, "ab", 2, INT64_MAX) != -1) return 21;
    if (pcc_buffer_repeat(out, 6, "xy", 2, -1) != -1 || out[0] != 'A') return 22;
    if (pcc_buffer_repeat(out, 6, "xy", 2, 3) != 6 || memcmp(out, "xyxyxy\0c", 8)) return 23;
    return 0;
}
"""
    assert _compile_and_run_c(tmp_path, "growth", source, _build_mem_str_self_object(tmp_path)) == ""


def test_pcc_python_runtime_archive_plan_selects_python_mem_str_object():
    runtime_dir = REPO_ROOT / "pcc" / "runtime"
    plan = subprocess.run(
        ["make", "-B", "-n", python_make_assignment(), "libpy_runtime_pcc_py.a"],
        cwd=runtime_dir,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert plan.returncode == 0, plan.stdout + plan.stderr
    archive_lines = [
        line for line in plan.stdout.splitlines()
        if "ar rcs libpy_runtime_pcc_py.a.tmp" in line
    ]
    assert len(archive_lines) == 1
    archive_line = archive_lines[0]
    assert "build_py/freestanding_mem_str.o" in archive_line
    for symbol in MEM_STR_SYMBOLS:
        assert "build_pcc/vendor_" + symbol + ".o" not in archive_line
