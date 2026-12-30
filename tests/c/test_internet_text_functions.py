"""inet_pton, inet_ntop, inet_aton, inet_addr and inet_ntoa against the C library of the platform."""
import ctypes
import random
import socket
import sys

import pytest

from pcc.backend.darwin_c_library import DARWIN_C_LIBRARY
from pcc.backend.darwin_platform_abi import DARWIN_SYSTEM_ABI
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

NAMES = ("inet_addr", "inet_aton", "inet_ntoa", "inet_ntop", "inet_pton")
FOUR = ["0.0.0.0", "127.0.0.1", "255.255.255.255", "256.1.1.1", "1.2.3", "1.2.3.4.5", "1.2.3.", ".1.2.3", "1..2.3", "",
        "01.2.3.4", "1.2.3.004", "0000000001.2.3.4", "00.0.0.0", "1.2.3.4 ", " 1.2.3.4", "1.2.3.4x", "+1.2.3.4", "1.2.3.-4",
        "99999999999999999999.1.1.1"]
SIX = ["::", "::1", "1::", "1::2", ":", ":::", "1:::2", "1::2::3", ":1", "1:", "1:2:3:4:5:6:7:8", "1:2:3:4:5:6:7:8:9",
       "1:2:3:4:5:6:7", "1:2:3:4:5:6:7::", "::2:3:4:5:6:7:8", "1:2:3:4::5:6:7:8", "fe80::ABCD", "12345::", "00001::", "g::",
       "::ffff:1.2.3.4", "::1.2.3.4", "1:2:3:4:5:6:1.2.3.4", "1:2:3:4:5:6:7:1.2.3.4", "::1.2.3.4:5", "::1.2.3", "::01.2.3.4",
       "::0000001.2.3.4", "::1234567.2.3.4", "1.2.3.4::", "::1%lo0", "fe80::1%lo0", "fe80:5::1%lo0", "febf::%nothing", "ff02::1%lo0", "::1%lo0%lo0", "%lo0", "::1.2.3.4%", "1.2.3.4%lo0", "[::1]", "0:0:0:0:0:0:0:0", "00000:0:0:0:0:0:0:0"]
LOOSE = ["1", "0", "0x7f000001", "017700000001", "4294967295", "4294967296", "18446744073709551615", "18446744073709551616",
         "18446744073709551617.1", "1.65536", "1.16777215", "1.16777216", "1.2.65535", "1.2.65536", "0x", "0x.1", "1.0x",
         "0x1.0X2.03.4", "08", "09.1", "0377.1", "0400.1", "1.2.3.4\\t", "1.2.3.4 and more", "1.2.3.4\\v", "1. 2", " 1", "1.2.3.4.",
         "4294967296.1", "1.4294967296", "0xfg", "0xffffffffffffffffff"]
ADDRESSES = ["00" * 16, "00" * 15 + "01", "00" * 14 + "0102", "00" * 12 + "01020304", "00" * 10 + "ffff01020304",
             "00" * 10 + "fffe01020304", "0001" * 8, "0001000000010000000100000001" + "0000", "0000" * 3 + "0001" + "0000" * 4,
             "0001" + "0000" * 3 + "0001" + "0000" * 3, "0000" * 2 + "0a00" + "0000" * 5, "fe80" + "00" * 13 + "10",
             "20010db8000000000000ff0000428329", "0000" * 7 + "ffff", "0001" + "0000" * 7, "0000" + "0001" * 7]


def texts():
    choose = random.Random(20261231)
    result = FOUR + SIX + LOOSE
    numbers = ["0", "1", "9", "10", "99", "127", "255", "256", "00", "07", "010", "0x1f", "0XFF", "65535", "70000"]
    groups = ["0", "0", "1", "a", "FF", "0db8", "ffff", "0000", "00001", "10000", "xyz"]
    for _ in range(300):
        four = ".".join(choose.choices(numbers, weights=[9] * 7 + [1] * 8, k=choose.choice((1, 2, 3, 4, 4, 4, 5))))
        six = choose.choices(groups, weights=[9] * 8 + [1] * 3, k=choose.choice((2, 5, 6, 7, 8, 8, 8, 9)))
        if choose.random() < 0.6:
            six[choose.randrange(len(six))] = choose.choice(("", ":"))
        if choose.random() < 0.3:
            six[-1] = four
        result += [four, ":".join(six)]
    return list(dict.fromkeys(result))


def packed():
    choose = random.Random(12)
    return ADDRESSES + ["".join(choose.choice(("0000", "0000", "%04x" % choose.randrange(65536))) for _ in range(8))
                        for _ in range(200)]


def plain(text):
    return text.replace("\\t", "\t").replace("\\v", "\v").encode()


def reference():
    library = ctypes.CDLL(None)
    library.inet_ntop.restype = ctypes.c_char_p
    library.inet_ntoa.restype = ctypes.c_char_p
    library.inet_ntoa.argtypes = (ctypes.c_uint32,)
    library.inet_addr.restype = ctypes.c_uint32
    lines = []
    for text in texts():
        text = plain(text)
        row = []
        for family in (socket.AF_INET, socket.AF_INET6):
            out = ctypes.create_string_buffer(b"\x55" * 16, 16)
            row.append("%d %s" % (library.inet_pton(int(family), text, out), out.raw.hex()))
        out = ctypes.create_string_buffer(b"\x55" * 4, 4)
        row.append("%d %s" % (library.inet_aton(text, out), out.raw.hex()))
        row.append("%08x" % library.inet_addr(text))
        lines.append(" ".join(row))
    for text in packed():
        raw = bytes.fromhex(text)
        out = ctypes.create_string_buffer(64)
        lines.append(" ".join((
            library.inet_ntop(int(socket.AF_INET6), raw, out, 64).decode(),
            library.inet_ntop(int(socket.AF_INET), raw[12:], out, 64).decode(),
            library.inet_ntoa(int.from_bytes(raw[12:], sys.byteorder)).decode())))
    return lines


PROGRAM = """
#include <arpa/inet.h>
#include <sys/socket.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
static const char *texts[] = {%s, 0};
static const char *packed[] = {%s, 0};
static void bytes(FILE *stream, const unsigned char *data, int size) {
    for (int i = 0; i < size; i++) fprintf(stream, "%%02x", data[i]);
}
static int digit(char c) { return c <= '9' ? c - '0' : c - 'a' + 10; }
int main(void) {
    FILE *stream = fopen("%s", "w");
    if (!stream) return 1;
    for (int i = 0; texts[i]; i++) {
        unsigned char out[16];
        for (int six = 0; six < 2; six++) {
            memset(out, 0x55, 16);
            fprintf(stream, "%%d ", inet_pton(six ? AF_INET6 : AF_INET, texts[i], out));
            bytes(stream, out, 16);
            fprintf(stream, " ");
        }
        memset(out, 0x55, 16);
        fprintf(stream, "%%d ", inet_aton(texts[i], (struct in_addr *)out));
        bytes(stream, out, 4);
        fprintf(stream, " %%08x\\n", inet_addr(texts[i]));
    }
    for (int i = 0; packed[i]; i++) {
        unsigned char raw[16];
        struct in_addr four;
        char six[64], text[64];
        for (int k = 0; k < 16; k++) raw[k] = digit(packed[i][2 * k]) * 16 + digit(packed[i][2 * k + 1]);
        memcpy(&four, raw + 12, 4);
        if (inet_ntop(AF_INET6, raw, six, sizeof six) != six || inet_ntop(AF_INET, raw + 12, text, sizeof text) != text) return 2;
        fprintf(stream, "%%s %%s %%s\\n", six, text, inet_ntoa(four));
    }
    if (fclose(stream)) return 3;
    char small[8];
    unsigned char one[4] = {1, 2, 3, 4};
    errno = 0;
    if (inet_ntop(AF_INET, one, small, 7) || errno != ENOSPC) return 4;
    if (!inet_ntop(AF_INET, one, small, 8) || strcmp(small, "1.2.3.4")) return 5;
    errno = 0;
    if (inet_ntop(1234, one, small, 8) || errno != EAFNOSUPPORT) return 6;
    errno = 0;
    if (inet_pton(1234, "1.2.3.4", one) != -1 || errno != EAFNOSUPPORT) return 7;
    return inet_aton("1.2.3.4", 0) == 1 ? 42 : 8;
}
"""


@pytest.mark.skipif(sys.platform == "win32", reason="Winsock has these functions on Windows")
def test_texts_and_addresses_match_the_platform(tmp_path):
    output = tmp_path / "out.txt"
    quoted = ",\n".join('"%s"' % text for text in texts())
    program = PROGRAM % (quoted, ",\n".join('"%s"' % text for text in packed()), output.as_posix())
    assert CEvaluator().evaluate(program, optimize=False) == 42
    mine = output.read_text().splitlines()
    wanted = reference()
    assert len(mine) == len(wanted)
    inputs = texts() + packed()
    assert [row for row in zip(inputs, mine, wanted) if row[1] != row[2]] == []


def test_the_functions_come_from_the_runtime_on_macos():
    for name in (*NAMES, "in6addr_any", "in6addr_loopback"):
        assert "_" + name in DARWIN_C_LIBRARY
        assert "_" + name not in DARWIN_SYSTEM_ABI
