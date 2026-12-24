# HTML support

`html`, `html.entities` and `html.parser` are CPython 3.15.3's own files, and
so is `_markupbase`, which `html.parser` builds on. Their sizes and hashes are
in [`unchanged_modules.README.md`](../unchanged_modules.README.md). They keep
the Python license in `LICENSE.txt`.

The programs `library_html.py` and `library_html_parser.py` in
`tests/fixtures/native` run natively and under CPython, and
`tests/python/test_native_library_ports.py` compares their output.
`tests/python/test_recursive_stdlib_import_codegen.py` checks how subclasses of
`HTMLParser` are compiled.
