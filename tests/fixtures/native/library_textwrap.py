import textwrap
t = "The quick brown fox jumped over the lazy dog, e.g. a well-known pangram. It is  used\tfor testing -- fonts and so-called 'type'. Supercalifragilisticexpialidocious!"
for w in (12, 20, 40, 70):
    print(textwrap.wrap(t, w)); print(textwrap.fill(t, w, initial_indent="* ", subsequent_indent="  "))
print(textwrap.wrap(t, 15, break_long_words=False, break_on_hyphens=False), textwrap.wrap(t, 30, fix_sentence_endings=True, max_lines=3, placeholder=" [..]"))
print(textwrap.wrap("a\tb\n c", 5, expand_tabs=False, replace_whitespace=False, drop_whitespace=False), textwrap.wrap("", 10), textwrap.wrap("   ", 10))
print(textwrap.shorten("Hello  world, how are you", width=15), textwrap.shorten("Hello world", width=5, placeholder="..."))
print(repr(textwrap.dedent("""
    a
      b

    \tc
   """)), repr(textwrap.dedent("  x\n\ty")), repr(textwrap.dedent("\n   \n  z\n")))
print(repr(textwrap.indent("a\n\n b\n", "> ")), repr(textwrap.indent("a\n\nb", "+", lambda line: True)))
for bad in (lambda: textwrap.wrap("abc", 0), lambda: textwrap.wrap("hello world", 3, max_lines=1, placeholder="....."), lambda: textwrap.dedent(3), lambda: textwrap.wrap("x y", -1)):
    try: print(bad())
    except Exception as e: print(type(e).__name__, e)
w = textwrap.TextWrapper(width=10, tabsize=3); w.initial_indent = ">>"; print(w.wrap("a\tbcd efghijklmnop"), w.fill("x"), w.tabsize)
class W(textwrap.TextWrapper):
    def _split(self, text): return [c for c in text.split("|") if c]
print(W(width=4).wrap("ab|cd|ef"))
