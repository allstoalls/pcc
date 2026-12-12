"""pcc-owned :mod:`encodings` package.

CPython's package registers a search function that imports a codec module
per encoding name.  pcc has no codec registry: str.encode and bytes.decode
serve the codecs natively.  The package holds only the codec modules that
programs import by name (protobuf's text_format imports unicode_escape and
raw_unicode_escape so a frozen build keeps them).
"""
