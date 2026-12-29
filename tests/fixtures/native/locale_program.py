"""The locale module on the system's own locales."""
import locale


def attempt(function, *arguments):
    try:
        return function(*arguments)
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


print(locale.setlocale(locale.LC_ALL, "C"), locale.getlocale(), locale.getpreferredencoding(False))
print(locale.localeconv())
print(format(1234567, "n"), format(1234567.891, "n"), locale.format_string("%d %.2f", (1234567, 9876.543), grouping=True))
print(locale.Error.__module__, locale.Error.__mro__, locale.LC_ALL != locale.LC_NUMERIC, locale.CHAR_MAX)
print(sorted(locale.__all__))
for name in ("de", "en_US", "ja_JP.eucJP", "xx", "C", "pt_BR.UTF-8@euro"):
    print(name, locale.normalize(name))
for arguments in ((locale.LC_ALL, "nope"), (locale.LC_ALL, "a\0b"), (locale.LC_ALL, 5), (-5,), (2 ** 40,), ("x",)):
    print(attempt(locale.setlocale, *arguments))
print(attempt(locale.strcoll, "a", "b") < 0, attempt(locale.strcoll, "a", 1), attempt(locale.strxfrm, "a\0b"))
for name in ("de_DE.UTF-8", "en_US.UTF-8", "fr_FR.UTF-8", "ja_JP.UTF-8", "C.UTF-8"):
    chosen = attempt(locale.setlocale, locale.LC_ALL, name)
    print(name, chosen)
    if chosen.startswith("Error"):
        continue
    print(locale.getlocale(), locale.getlocale(locale.LC_NUMERIC), locale.getencoding())
    print(locale.localeconv())
    print(format(1234567, "n"), format(1234567.891, "n"), format(-1234567, "015n"), format(1e30, ".20n"), format(3 + 4j, "n"))
    print(locale.format_string("%d %.2f %s", (1234567, 9876.543, "x"), grouping=True), locale.str(1.5))
    print(attempt(locale.currency, 1234.5, True, True), attempt(locale.currency, -1234.5, True, False, True))
    print(attempt(locale.atof, "1.234,5"), attempt(locale.atoi, "1234"), attempt(locale.localize, "1234.5", True),
          attempt(locale.delocalize, "1.234,5"))
    print(sorted(["z", "\u00e9", "a", "Z", "\u00e4"], key=locale.strxfrm), locale.strcoll("a", "b") < 0)
    for sample in ("\u00df", "a\u0308", "ぁゝ", "中", "𝄞"):
        print([ord(c) for c in locale.strxfrm(sample)], locale.strcoll(sample, "a"))
    if hasattr(locale, "nl_langinfo"):
        print([locale.nl_langinfo(getattr(locale, item)) for item in (
            "CODESET", "D_T_FMT", "D_FMT", "T_FMT", "RADIXCHAR", "THOUSEP", "YESEXPR", "NOEXPR", "CRNCYSTR",
            "DAY_1", "ABDAY_7", "MON_3", "ABMON_12")])
print(locale.setlocale(locale.LC_ALL, "C"), format(1234567, "n"))
