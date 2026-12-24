import fnmatch
for n, p in (("foo.py", "*.py"), ("Foo.PY", "*.py"), ("a[b", "a[[]b"), ("abc", "a?c"), ("x-", "x[!a-c]"), ("xb", "x[!a-c]"), ("a\nb", "a*b"), ("[", "["), ("a]", "a[]]"), ("-", "[a-]"), ("5", "[0-9]"), ("z", "[b-a]"), ("z", "[!b-a]"), ("^", "[^]"), ("", "*"), ("aaab", "*a*b*"), ("a.b", "a.b"), ("\\", "[\\]")):
    print(n.encode(), p, fnmatch.fnmatch(n, p), fnmatch.fnmatchcase(n, p), fnmatch.translate(p))
print(fnmatch.filter(["a.py", "b.txt", "c.py"], "*.py"), fnmatch.filterfalse(["a.py", "b.txt"], "*.py"), fnmatch.filter([b"a", b"bb"], b"?"), fnmatch.fnmatch(b"ab", b"a*"))
for bad in (lambda: fnmatch.fnmatch("a", b"a"), lambda: fnmatch.fnmatch(b"a", "a"), lambda: fnmatch.translate("[a-c-e]x**y"), lambda: fnmatch.translate("a[b--c]&&")):
    try: print(bad())
    except Exception as e: print(type(e).__name__, e)
