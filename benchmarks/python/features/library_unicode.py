"""Mixed Unicode lookups and working sets larger than the name cache."""

import unicodedata


def unicode_lookup(count: int) -> int:
    keys = ("latin small letter a", b"EURO SIGN", "LINE FEED", "KEYCAP DIGIT ONE",
            "hangul syllable ga", "CJK UNIFIED IDEOGRAPH-33479", "not a name", 42)
    total = 0
    for i in range(count):
        try:
            text = unicodedata.lookup(keys[i % len(keys)])
        except KeyError:
            total += 1
        except TypeError:
            total += 2
        else:
            for char in text:
                total += ord(char)
    return total


# Construct inputs once, separately from lookup. Hangul hits the compressed
# name blocks. Ideographs use the algorithmic ranges. The expected sum is the
# sum of consecutive code points from U+AC00 or U+4E00 respectively.
_INITIALS = ("G", "GG")
_VOWELS = ("A", "AE", "YA", "YAE", "EO", "E", "YEO", "YE", "O", "WA", "WAE",
           "OE", "YO", "U", "WEO", "WE", "WI", "YU", "EU", "YI", "I")
_FINALS = ("", "G", "GG", "GS", "N", "NJ", "NH", "D", "L", "LG", "LM", "LB",
           "LS", "LT", "LP", "LH", "M", "B", "BS", "S", "SS", "NG", "J", "C",
           "K", "T", "P", "H")
_HANGUL = tuple("HANGUL SYLLABLE " + initial + vowel + final
                for initial in _INITIALS for vowel in _VOWELS for final in _FINALS)
_IDEOGRAPHS = tuple("CJK UNIFIED IDEOGRAPH-" + hex(0x4E00 + i)[2:] for i in range(1024))


def hangul(count: int) -> int:
    total = 0
    for i in range(count):
        total += ord(unicodedata.lookup(_HANGUL[i % len(_HANGUL)]))
    return total


def ideographs(count: int) -> int:
    total = 0
    for i in range(count):
        total += ord(unicodedata.lookup(_IDEOGRAPHS[i % len(_IDEOGRAPHS)]))
    return total


CASES = {
    "python.stdlib.unicode-lookup": (unicode_lookup, 2688432),
    "core.unicode.hangul-table": (hangul, 2820064),
    "core.unicode.cjk-range": (ideographs, 1279968),
}
