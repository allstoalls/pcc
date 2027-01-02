"""Columns of texts in a terminal, against the tables of the running interpreter."""
import unicodedata

from tests.python.freestanding_library import NATIVE, library, word

pytestmark = NATIVE


def expected(code):
    if 0x1F3FB <= code <= 0x1F3FF:  # A skin tone changes the character before it.
        return 0
    character = chr(code)
    if unicodedata.east_asian_width(character) in "FW":
        return 2
    return 0 if code != 0xAD and unicodedata.category(character) in ("Cc", "Cf", "Me", "Mn") else 1


def test_columns_of_every_character_and_of_texts(tmp_path):
    loaded = library("freestanding_text_columns", tmp_path)
    one, whole = word(loaded, "pcc_character_columns"), word(loaded, "pcc_units_columns")
    # The newest characters are in the table of Unicode 17 only.
    same = unicodedata.unidata_version == "17.0.0"
    differ = [code for code in range(0x110000) if one(code) != expected(code) and (same or unicodedata.category(chr(code)) != "Cn")]
    assert differ == []
    for sample, count in (("", 0), ("plain", 5), ("e\u0301", 1), ("\u4e2d\u6587", 4), ("a\U0001f600b", 4), ("\ud800", 1), ("\udc00x", 2)):
        data = sample.encode("utf-16-be", "surrogatepass")
        assert whole(data, len(data) // 2) == count, ascii(sample)
