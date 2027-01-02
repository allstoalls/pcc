"""The header compression of HTTP/2 against the examples of RFC 7541 and a reader that is written apart from it."""
import ctypes
import random

import pytest

from tests.python.freestanding_library import NATIVE, library, word

pytestmark = NATIVE
ROOM = 70000


@pytest.fixture(scope="module")
def loaded(tmp_path_factory):
    return library("freestanding_hpack", tmp_path_factory.mktemp("hpack"))


class Side:
    """One direction of a connection."""

    def __init__(self, loaded, capacity=4096):
        self.loaded, self.size = loaded, 64 + 2 * capacity
        self.context, self.out = ctypes.create_string_buffer(self.size), ctypes.create_string_buffer(ROOM)
        assert self.call("init", self.context, self.size, capacity) == 0

    def call(self, name, *arguments):
        return word(self.loaded, "pcc_hpack_" + name)(*arguments)

    def numbers(self):
        """The size of the table, its limit and how many fields it holds."""
        values = [int.from_bytes(self.context.raw[at:at + 8], "little") for at in (0, 8, 40)]
        return tuple(values)

    def decode(self, block, room=ROOM):
        fields, at = [], 0
        while at < len(block):
            at = self.call("decode", self.context, block, len(block), at, self.out, room)
            if at < 0:
                return at
            name, value, kind = (int.from_bytes(self.out.raw[i:i + 4], "little") for i in (0, 4, 8))
            if kind != 2:
                texts = self.out.raw[12:12 + name + value]
                fields.append((texts[:name], texts[name:]) + (("secret",) if kind else ()))
        return fields

    def encode(self, fields):
        block = b""
        for name, value, *secret in fields:
            size = self.call("encode", self.context, name, len(name), value, len(value), len(secret), self.out, ROOM)
            assert size > 0
            block += self.out.raw[:size]
        return block


REQUESTS = [  # C.3 and C.4: the plain and the packed form, the fields, and the size of the table afterwards.
    ("828684410f7777772e6578616d706c652e636f6d", "828684418cf1e3c2e5f23a6ba0ab90f4ff",
     [(b":method", b"GET"), (b":scheme", b"http"), (b":path", b"/"), (b":authority", b"www.example.com")], 57),
    ("828684be58086e6f2d6361636865", "828684be5886a8eb10649cbf",
     [(b":method", b"GET"), (b":scheme", b"http"), (b":path", b"/"), (b":authority", b"www.example.com"),
      (b"cache-control", b"no-cache")], 110),
    ("828785bf400a637573746f6d2d6b65790c637573746f6d2d76616c7565", "828785bf408825a849e95ba97d7f8925a849e95bb8e8b4bf",
     [(b":method", b"GET"), (b":scheme", b"https"), (b":path", b"/index.html"), (b":authority", b"www.example.com"),
      (b"custom-key", b"custom-value")], 164),
]
DATE, LATER = b"Mon, 21 Oct 2013 20:13:21 GMT", b"Mon, 21 Oct 2013 20:13:22 GMT"
RESPONSES = [  # C.5 and C.6, with a table of 256 bytes that drops its oldest fields.
    ("4803333032580770726976617465611d4d6f6e2c203231204f637420323031332032303a31333a323120474d546e1768747470733a2f2f"
     "7777772e6578616d706c652e636f6d",
     "488264025885aec3771a4b6196d07abe941054d444a8200595040b8166e082a62d1bff6e919d29ad171863c78f0b97c8e9ae82ae43d3",
     [(b":status", b"302"), (b"cache-control", b"private"), (b"date", DATE), (b"location", b"https://www.example.com")],
     222),
    ("4803333037c1c0bf", "4883640effc1c0bf",
     [(b":status", b"307"), (b"cache-control", b"private"), (b"date", DATE), (b"location", b"https://www.example.com")],
     222),
    ("88c1611d4d6f6e2c203231204f637420323031332032303a31333a323220474d54c05a04677a69707738666f6f3d4153444a4b48514b425a"
     "584f5157454f50495541585157454f49553b206d61782d6167653d333630303b2076657273696f6e3d31",
     "88c16196d07abe941054d444a8200595040b8166e084a62d1bffc05a839bd9ab77ad94e7821dd7f2e6c7b335dfdfcd5b3960d5af27087f36"
     "72c1ab270fb5291f9587316065c003ed4ee5b1063d5007",
     [(b":status", b"200"), (b"cache-control", b"private"), (b"date", LATER), (b"location", b"https://www.example.com"),
      (b"content-encoding", b"gzip"), (b"set-cookie", b"foo=ASDJKHQKBZXOQWEOPIUAXQWEOIU; max-age=3600; version=1")],
     215),
]


def test_the_examples_of_the_standard(loaded):
    for examples, capacity in ((REQUESTS, 4096), (RESPONSES, 256)):
        for form in (0, 1):
            side = Side(loaded, capacity)
            for example in examples:
                assert side.decode(bytes.fromhex(example[form])) == example[2]
                assert side.numbers()[0] == example[3]
    side = Side(loaded)  # C.2: a literal field with each way of remembering it.
    assert side.decode(bytes.fromhex("400a637573746f6d2d6b65790d637573746f6d2d686561646572")) == [
        (b"custom-key", b"custom-header")] and side.numbers() == (55, 4096, 1)
    assert side.decode(bytes.fromhex("040c2f73616d706c652f70617468")) == [(b":path", b"/sample/path")]
    assert side.decode(bytes.fromhex("100870617373776f726406736563726574")) == [(b"password", b"secret", "secret")]
    assert side.numbers() == (55, 4096, 1)
    writer = Side(loaded)
    assert [writer.encode(fields).hex() for _, _, fields, _ in REQUESTS] == [packed for _, packed, _, _ in REQUESTS]


def test_what_is_written_can_be_read(loaded):
    chance = random.Random(11)
    names = [b"x-%d" % i for i in range(40)] + [b"content-type", b"set-cookie", b":path", b"accept", b"grpc-timeout"]
    for capacity in (0, 31, 100, 4096):
        writer, reader = Side(loaded, capacity), Side(loaded, capacity)
        for turn in range(150):
            fields = [(chance.choice(names), chance.randbytes(chance.choice((0, 1, 9, 300))) if chance.random() < .3
                       else b"v%d" % chance.randrange(9), *(("secret",) if chance.random() < .1 else ()))
                      for _ in range(chance.randrange(9))]
            if turn % 20 == 19:
                for size in chance.choice(((0, 4096), (64,), (4096,), (50, 90))):
                    assert writer.call("resize", writer.context, size) == 0
            assert reader.decode(writer.encode(fields)) == fields
            if fields:
                assert reader.numbers() == writer.numbers()
            assert reader.numbers()[0] <= reader.numbers()[1] <= capacity


def test_texts_in_the_code_of_the_standard(loaded):
    side = Side(loaded)
    packed, back = ctypes.create_string_buffer(ROOM), ctypes.create_string_buffer(ROOM)
    for text in [bytes([i]) * n for i in range(256) for n in (1, 7)] + [bytes(range(256)) * 20, b""]:
        size = side.call("huffman_encode", text, len(text), packed, ROOM)
        assert size == side.call("huffman_size", text, len(text))
        assert side.call("huffman_decode", packed, size, back, len(text)) == len(text)
        assert back.raw[:len(text)] == text
    assert side.call("huffman_encode", b"aaaa", 4, packed, 2) == -2
    assert side.call("huffman_decode", bytes.fromhex("f1e3c2e5f23a6ba0ab90f4ff"), 12, back, 14) == -2
    for bad in ("ffffffff", "1fff", "f1e3c2e5f23a6ba0ab90f400", "fffffffc"):  # The end, a whole byte of filling, zeros.
        data = bytes.fromhex(bad)
        assert side.call("huffman_decode", data, len(data), back, ROOM) == -1


def test_bad_blocks(loaded):
    for bad in ("80", "be", "ff", "ffffffffffff0f", "40", "4005", "400a6375", "00", "3fe21f", "8220", "04"):
        assert Side(loaded).decode(bytes.fromhex(bad)) == -1, bad
    side = Side(loaded)
    assert side.decode(bytes.fromhex("203fe11f82")) == [(b":method", b"GET")]
    assert side.decode(bytes.fromhex("20")) == [] and side.numbers() == (0, 0, 0)
    side = Side(loaded)
    before = side.context.raw
    assert side.decode(bytes.fromhex(REQUESTS[0][0][6:]), 30) == -2 and side.context.raw == before
    assert side.call("encode", side.context, b"a", 1, b"b", 1, 0, side.out, 41) == -2


def test_whole_blocks(loaded):
    writer, single, reader = Side(loaded), Side(loaded), Side(loaded)
    sizes = (ctypes.c_int32 * 300)()
    for _ in range(3):
        fields = [(b":path", b"/a"), (b"authorization", b"secret", "secret"), (b"x-empty", b"")]
        fields += [(b"x-%d" % i, b"value %d" % i) for i in range(40)]
        texts = b"".join(name + value for name, value, *_ in fields)
        given = b"".join(size.to_bytes(4, "little") for name, value, *secret in fields
                         for size in (len(name), len(value), len(secret)))
        size = writer.call("encode_block", writer.context, texts, len(texts), given, len(given), writer.out, ROOM)
        block = writer.out.raw[:size]
        assert block == single.encode(fields)
        before = writer.context.raw
        few = len(texts) + 40 * len(fields) - 1
        assert writer.call("encode_block", writer.context, texts, len(texts), given, len(given), writer.out, few) == -2
        assert writer.call("encode_block", writer.context, texts, 9, given, len(given), writer.out, ROOM) == -1
        assert writer.context.raw == before
        found = reader.call("decode_block", reader.context, block, size, reader.out, ROOM, sizes, 1200)
        assert found == len(fields) and bytes(sizes)[:len(given)] == given and reader.out.raw[:len(texts)] == texts
        assert reader.numbers() == writer.numbers()
    for room, most in ((ROOM, 36), (60, 1200)):  # Too many for the place, but the next block can be read.
        assert reader.call("decode_block", reader.context, block, size, reader.out, room, sizes, most) == -3
        assert reader.numbers() == writer.numbers()
    assert reader.call("decode_block", reader.context, block, size, reader.out, 4, sizes, 1200) == -2
    assert reader.call("decode_block", reader.context, b"\x80", 1, reader.out, ROOM, sizes, 1200) == -1
