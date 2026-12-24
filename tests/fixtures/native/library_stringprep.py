import stringprep as s
names = [n for n in dir(s) if n.startswith(("in_table", "map_table"))]
for c in ("a", "\u00ad", "\u0221", "\u3000", "\u0627", "\ue000", "\u200e", "ß", "\U000e0001"):
    row = []
    for n in names:
        r = getattr(s, n)(c); row.append(ascii(r) if isinstance(r, str) else int(bool(r)))
    print(ascii(c), row)
