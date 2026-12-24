"""unicodedata: every property, names, normalization, grapheme clusters and 3.2.0."""
import unicodedata as u

SAMPLE = "a1½٣²ⅷ中é\u0301\ud7a3\u1100\u200d\U0001f600\U0001f1e6\u0378\U0002f868\ue000\x00(«\u05d0\u0915\u3000\uac00"
CHARACTERS = ("category", "bidirectional", "combining", "decomposition", "east_asian_width", "mirrored")
for ch in SAMPLE:
    print("%04x" % ord(ch), [getattr(u, name)(ch) for name in CHARACTERS],
          [getattr(u.ucd_3_2_0, name)(ch) for name in CHARACTERS])
    print(u.decimal(ch, None), u.digit(ch, None), u.numeric(ch, None), u.name(ch, None), u.ucd_3_2_0.name(ch, "-"),
          u.ucd_3_2_0.numeric(ch, None))
    print(u.block(ch), u.grapheme_cluster_break(ch), u.indic_conjunct_break(ch), u.extended_pictographic(ch),
          u.isxidstart(ch), u.isxidcontinue(ch))
print(u.unidata_version, u.ucd_3_2_0.unidata_version, type(u.ucd_3_2_0).__name__)
for name in ("LATIN SMALL LETTER A", "digit one", "HANGUL SYLLABLE GAG", "CJK UNIFIED IDEOGRAPH-4E00", "LINE FEED",
             "KEYCAP DIGIT ONE", "NOPE", ""):
    for database in (u, u.ucd_3_2_0):
        try:
            print(ascii(database.lookup(name)))
        except KeyError as error:
            print(error)
for call in (lambda: u.decimal("a"), lambda: u.digit("a"), lambda: u.numeric("a"), lambda: u.name("\x00"),
             lambda: u.category("ab"), lambda: u.name(3), lambda: u.normalize("NFX", "a"), lambda: u.UCD()):
    try:
        print(call())
    except (TypeError, ValueError) as error:
        print(type(error).__name__, error)
for form in ("NFC", "NFD", "NFKC", "NFKD"):
    for text in ("é", "e\u0301\u0323", "ﬁ①", "\uac01", "\u1100\u1161\u11a8", "\U0002f868"):
        print(form, ascii(u.normalize(form, text)), u.is_normalized(form, text),
              ascii(u.ucd_3_2_0.normalize(form, text)))
print([str(part) for part in u.iter_graphemes("e\u0301\r\n🇫🇷👩\u200d👩\u200d👧क्ष\u1100\u1161\u11a8a")])
print([(part.start, part.end, repr(part)) for part in u.iter_graphemes("xa\u0301b", 1)])
print("ł\ud800é".encode("ascii", "namereplace"), "\N{SNOWMAN}")
