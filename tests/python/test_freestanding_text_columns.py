"""Columns of texts in a terminal, against the tables of the running interpreter."""
import ctypes
import subprocess
import unicodedata

from tests.python.test_freestanding_text_units import RUNTIME, TARGET, pytestmark, units  # noqa: F401


def expected(code):
    if 0x1F3FB <= code <= 0x1F3FF:  # A skin tone changes the character before it.
        return 0
    character = chr(code)
    if unicodedata.east_asian_width(character) in "FW":
        return 2
    return 0 if code != 0xAD and unicodedata.category(character) in ("Cc", "Cf", "Me", "Mn") else 1


def test_columns_of_every_character_and_of_texts(tmp_path):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python import pipeline

    text, program, path = tmp_path / "columns.ll", tmp_path / "columns.o", tmp_path / "columns.dylib"
    pipeline.compile_python(str(RUNTIME / "freestanding_text_columns.py"), str(text), emit_llvm_only=True,
                            python_library=True, target_triple=TARGET)
    program.write_bytes(emit_owned_object(text.read_text("utf-8"), TARGET))
    subprocess.run(["cc", "-dynamiclib", "-o", path, program], check=True)
    library = ctypes.CDLL(str(path))
    one, whole = library.pcc_character_columns, library.pcc_units_columns
    one.restype = whole.restype = ctypes.c_int64
    one.argtypes, whole.argtypes = [ctypes.c_int64], [ctypes.c_char_p, ctypes.c_int64]
    # The newest characters are in the table of Unicode 17 only.
    same = unicodedata.unidata_version == "17.0.0"
    differ = [code for code in range(0x110000) if one(code) != expected(code) and (same or unicodedata.category(chr(code)) != "Cn")]
    assert differ == []
    for sample, count in (("", 0), ("plain", 5), ("e\u0301", 1), ("\u4e2d\u6587", 4), ("a\U0001f600b", 4), ("\ud800", 1), ("\udc00x", 2)):
        data = units(sample)
        assert whole(data, len(data) // 2) == count, ascii(sample)
