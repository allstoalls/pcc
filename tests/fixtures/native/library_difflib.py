import difflib
a, b = "one\ntwo\nthree\nfour\n".splitlines(True), "ore\ntree\nthree\nemu\nfour\n".splitlines(True)
print("".join(difflib.ndiff(a, b))); print("".join(difflib.unified_diff(a, b, "a", "b", "d1", "d2", n=1))); print("".join(difflib.context_diff(a, b, "a", "b")))
s = difflib.SequenceMatcher(None, "private Thread currentThread;", "private volatile Thread currentThread;"); print(round(s.ratio(), 3), s.quick_ratio(), s.real_quick_ratio(), s.get_matching_blocks(), s.get_opcodes(), list(s.get_grouped_opcodes(1)), s.find_longest_match(0, 5, 0, 5))
s = difflib.SequenceMatcher(lambda x: x == " ", " abcd", "abcd abcd"); print(s.find_longest_match(0, 5, 0, 9), s.bjunk, s.bpopular); print(difflib.get_close_matches("appel", ["ape", "apple", "peach", "puppy"]), difflib.get_close_matches("x", [], 3, .5))
print(list(difflib.restore(difflib.ndiff(a, b), 1)), difflib.IS_LINE_JUNK("  # "), difflib.IS_CHARACTER_JUNK("\t"), difflib.Match(1, 2, 3))
print(difflib.HtmlDiff(tabsize=2, wrapcolumn=20).make_table(a, b, "x", "y", context=True, numlines=1)); print(len(difflib.HtmlDiff().make_file(a, b)))
print(list(difflib.diff_bytes(difflib.unified_diff, [b"a\n"], [b"b\xff\n"], b"x", b"y")))
for bad in (lambda: difflib.get_close_matches("a", [], 0), lambda: difflib.get_close_matches("a", [], 1, 2), lambda: list(difflib.unified_diff([b"a"], ["b"])), lambda: list(difflib.restore([], 3))):
    try: print(bad())
    except Exception as e: print(type(e).__name__, e)
print("".join(difflib.Differ(charjunk=difflib.IS_CHARACTER_JUNK).compare(["  a b c\n", "same\n"], ["  a x c\n", "same\n", "\tq\n"])))
for i in range(3): print(difflib.SequenceMatcher(None, list(range(300)) * 2, list(range(150, 400)) * 2, autojunk=bool(i % 2)).ratio())
