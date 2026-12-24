"""The East Asian codecs: all of them by name, and their streams."""
import codecs
import encodings.hz  # "hz" alone is an ordinary word to the link scan.
import io

NAMES = ("big5", "big5hkscs", "cp932", "cp949", "cp950", "euc_jis_2004", "euc_jisx0213", "euc_jp", "euc_kr", "gb18030",
         "gb2312", "gbk", "hz", "iso2022_jp", "iso2022_jp_1", "iso2022_jp_2", "iso2022_jp_2004", "iso2022_jp_3",
         "iso2022_jp_ext", "iso2022_kr", "johab", "shift_jis", "shift_jis_2004", "shift_jisx0213")
TEXTS = ("plain ASCII\n", "中文漢字", "日本語ﾃｽﾄか゚", "한국어 갂똠", "é€\U00020021\U0001f600", "\x1b~\\")
for name in NAMES:
    for text in TEXTS:
        for errors in ("strict", "replace", "backslashreplace"):
            try:
                data = text.encode(name, errors)
            except UnicodeEncodeError as error:
                print(name, errors, error.encoding, error.start, error.end, error.reason)
                continue
            print(name, errors, data, data.decode(name) == text)
    for data in (b"\xb0\xa1\x81", b"\xff\x80a", b"\x1b$B0!\x1b(B!", b"~{VPND~}x", b"\x8e\xa1\x8f\xa2\xaf"):
        for errors in ("strict", "ignore", "replace"):
            try:
                print(name, errors, ascii(data.decode(name, errors)))
            except UnicodeDecodeError as error:
                print(name, errors, error.start, error.end, error.reason)
print("中".encode("chinese"), "中".encode("936"), "한".encode("korean"), "日".encode("sjis"), "中".encode("EUC-CN"))
for name in ("gb18030", "iso2022_jp", "hz", "euc_jisx0213"):
    info = codecs.lookup(name)
    encoder = info.incrementalencoder("replace")
    decoder = info.incrementaldecoder()
    pieces = [encoder.encode(ch) for ch in "a日本か゚b"] + [encoder.encode("", True)]
    print(info.name, pieces)
    data = b"".join(pieces)
    print([decoder.decode(data[i:i + 1]) for i in range(len(data))], decoder.decode(b"", True), decoder.getstate())
    reader = codecs.getreader(name)(io.BytesIO(data * 3 + b"\n" + data))
    print(reader.read(2), reader.readline(), reader.read())
    stream = io.BytesIO()
    writer = codecs.getwriter(name)(stream)
    writer.write("日本")
    writer.writelines(["a", "中"])
    writer.reset()
    print(stream.getvalue())
