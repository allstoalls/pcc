import tokenize, io, token
src = 'def f(a, *b):\n    """doc"""\n    x = 0x1F + 1_0.5e3j  # c\n    if a:\n        pass\n    return f"{a!r:>{b}} t{{" + rb"\\x" \\\n        "z"\n\n\u00e9 = [1,\n  2]\n'
for t in tokenize.generate_tokens(io.StringIO(src).readline): print(tokenize.tok_name[t.type], repr(t.string), t.start, t.end, tokenize.tok_name[t.exact_type])
toks = list(tokenize.tokenize(io.BytesIO(src.encode()).readline)); print(toks[0], tokenize.untokenize(toks) == src.encode())
print(tokenize.untokenize([(t.type, t.string) for t in toks]).decode())
print(tokenize.detect_encoding(io.BytesIO(b"# -*- coding: latin-1 -*-\nx").readline), tokenize.detect_encoding(io.BytesIO(b"\xef\xbb\xbfx").readline), tokenize.detect_encoding(io.BytesIO(b"").readline))
for bad in ("(", "'''a", "x = $", "  a\n b\n", "'a\n", "0_", "1a"):
    try: print([t.string for t in tokenize.generate_tokens(io.StringIO(bad).readline)])
    except Exception as e: print(type(e).__name__, e)
try: tokenize.detect_encoding(io.BytesIO(b"# coding: zzz\n").readline)
except SyntaxError as e: print(e)
print(token.ISTERMINAL(3), token.ISNONTERMINAL(300), token.ISEOF(0), token.EXACT_TOKEN_TYPES["->"], tokenize.Name, tokenize.Number[:30])
