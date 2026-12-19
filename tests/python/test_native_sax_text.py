"""The XML text operations used by Cython.Compiler.Annotate.

https://docs.python.org/3.15/library/xml.sax.utils.html
"""
import os
import subprocess
import sys
import xml.sax.saxutils as reference

from pcc.stdlib.xml.sax import saxutils


PROGRAM = r"""
from xml.sax.saxutils import escape as html_escape, quoteattr, unescape

entities = {"x": "&extra;", "\n": "custom"}
for value in ("", "<x> & x", 'a"b', "'b'", "a\"b'c", "\t\n\r<&>水", "&amp;lt;"):
    print(html_escape(value))
    print(quoteattr(value, entities))
    print(unescape(html_escape(value, entities), {"&extra;": "x"}))
print(entities["\n"])
"""


def test_entity_order_and_quoting():
    for text in ("", "<tag>", "&amp;gt;", "\r\n", 'a"b', "a'b", "\"'&", "π\t水"):
        for mapping in ({}, {"π": "pi", "p": "P"}, {"\r": "CR", "&": "!", ";": "."}):
            original = mapping.copy()
            for name in ("escape", "unescape", "quoteattr"):
                assert getattr(saxutils, name)(text, mapping) == getattr(reference, name)(text, mapping)
            assert mapping == original


def test_native_xml_text_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "xml_text.py"
    binary = tmp_path / "xml_text"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, "-I", str(source)], cwd=tmp_path,
                              capture_output=True, check=True, timeout=12)
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, timeout=15,
                            env={**os.environ, "PATH": "/nonexistent"})
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.stdout, expected.stderr)
