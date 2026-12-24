# The modules of single-byte codecs, which a program may import for their tables.
import codecs, io
import encodings.mac_greek
from encodings import cp1252, cp437, koi8_r, iso8859_15

for module, text in ((cp1252, "€uro ‚x‘ é"), (cp437, "ÇüéΩ∩ ■"), (koi8_r, "Привет"), (iso8859_15, "€ Šž"), (encodings.mac_greek, "Αθήνα €")):
    entry = module.getregentry()
    data = entry.encode(text)[0]
    print(module.__name__, entry.name, data, entry.decode(data), len(module.decoding_table), hash(module.decoding_table) != 0)
    print(module.Codec().encode(text, "replace"), module.IncrementalEncoder("ignore").encode(text), module.IncrementalDecoder().decode(data, True))
    print(module.StreamReader(io.BytesIO(data)).read(), codecs.lookup(entry.name).encode(text)[0] == data)
    try:
        module.Codec().encode("\ud800x")
    except UnicodeEncodeError as error:
        print(error)
print(cp1252.decoding_table[0x80:0x90].encode("unicode_escape"), type(cp1252.encoding_table).__name__, len(cp437.decoding_map), cp437.encoding_map[0xc7])
