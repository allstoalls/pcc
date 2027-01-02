"""The digests of the common runtime against CPython's hashlib and hmac."""
import ctypes
import hashlib
import hmac
import random

import pytest

from tests.python.freestanding_library import NATIVE, library, word

pytestmark = NATIVE
KINDS = ("md5", "sha1", "sha224", "sha256", "sha384", "sha512")


@pytest.fixture(scope="module")
def own(tmp_path_factory):
    loaded = library("freestanding_digest", tmp_path_factory.mktemp("digest"))
    return lambda name, *arguments: word(loaded, name)(*arguments)


@pytest.mark.parametrize("name", KINDS)
def test_digests_and_hmacs_of_data_in_parts(own, name):
    kind = KINDS.index(name) + 1
    draw = random.Random(kind)
    context, out = ctypes.create_string_buffer(432), ctypes.create_string_buffer(65)

    def feed(data):
        at = 0
        while at < len(data):
            part = data[at:at + draw.choice((1, 7, 63, 64, 65, 128, 200))]
            own("pcc_digest_update", context, part, len(part))
            at += len(part)

    assert own("pcc_digest_size", kind) == hashlib.new(name).digest_size
    for size in (*range(140), 239, 240, 255, 256, 5000):
        data, key = draw.randbytes(size), draw.randbytes(draw.choice((0, 5, 64, 65, 128, 129, 200)))
        own("pcc_digest_init", context, kind)
        feed(data)
        size = own("pcc_digest_final", context, out)
        assert out.raw[:size] == hashlib.new(name, data).digest()
        own("pcc_hmac_init", context, kind, key, len(key))
        feed(data)
        size = own("pcc_hmac_final", context, out)
        assert out.raw[:size] == hmac.new(key, data, name).digest()
    assert own("pcc_digest_size", 0) == own("pcc_digest_size", 7) == 0
