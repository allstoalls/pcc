"""zlib, gzip and zipfile. The output does not depend on which zlib the system has."""
import gzip
import io
import zipfile
import zlib

TEXT = b"".join(b"line %d of the text, %d\n" % (number, number * number) for number in range(4000))


def outcome(function, *arguments, **options):
    try:
        return function(*arguments, **options)
    except Exception as error:
        return type(error).__name__, str(error)


for level in (-1, 0, 1, 6, 9):
    for wbits in (15, -15, 31, 9):
        packed = zlib.compress(TEXT, level, wbits)
        print(level, wbits, zlib.decompress(packed, wbits) == TEXT, level == 0 or len(packed) < len(TEXT) // 3)
print(zlib.decompress(zlib.compress(b"")), zlib.compress(b"").hex())
print(zlib.crc32(TEXT), zlib.adler32(TEXT), zlib.crc32(b"b", zlib.crc32(b"a")), zlib.adler32(b"b", zlib.adler32(b"a")))
print(zlib.crc32_combine(zlib.crc32(TEXT), zlib.crc32(b"end"), 3) == zlib.crc32(TEXT + b"end"),
      zlib.adler32_combine(zlib.adler32(TEXT), zlib.adler32(b"end"), 3) == zlib.adler32(TEXT + b"end"))

writer = zlib.compressobj(6, zlib.DEFLATED, -15, 8, zlib.Z_DEFAULT_STRATEGY, b"line of the text")
parts = [writer.compress(TEXT[:1000]), writer.flush(zlib.Z_SYNC_FLUSH)]
reader = zlib.decompressobj(-15, b"line of the text")
print(reader.decompress(b"".join(parts)) == TEXT[:1000], reader.eof)
other = writer.copy()
print(reader.copy().decompress(writer.compress(b"one") + writer.flush()), reader.decompress(other.compress(b"two") + other.flush() + b"rest"))
print(reader.eof, reader.unused_data)

reader = zlib.decompressobj()
packed = zlib.compress(TEXT)
print(reader.decompress(packed, 100) == TEXT[:100], len(reader.unconsumed_tail) > 0)
print(reader.flush() == TEXT[100:], reader.eof)
print(outcome(zlib.decompress, packed[:-3]))
print(outcome(zlib.decompress, b"not a stream"))
print(outcome(zlib.decompress, packed[:-1] + bytes([packed[-1] ^ 1])))
print(outcome(zlib.compressobj, 10), outcome(zlib.decompressobj, 3))

print(gzip.decompress(gzip.compress(TEXT)) == TEXT)
stream = io.BytesIO()
with gzip.GzipFile("name", "wb", fileobj=stream, mtime=7) as file:
    file.write(TEXT)
stream.seek(0)
with gzip.GzipFile(fileobj=stream) as file:
    print(file.readline(), file.read() == TEXT[TEXT.index(b"\n") + 1:], file.mtime)

stream = io.BytesIO()
with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.writestr("text", TEXT)
    archive.writestr("folder/empty", b"")
with zipfile.ZipFile(stream) as archive:
    print(archive.testzip(), archive.namelist(), archive.read("text") == TEXT, archive.getinfo("text").compress_size < len(TEXT) // 3)
