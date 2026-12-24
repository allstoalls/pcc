import html, html.parser
print(html.escape("<a href='x'>&\"</a>"), html.escape("'\"", quote=False), html.unescape("&lt;&#62;&#x41;&eacute;&notit;&notin;&#0;&#xD800;&#x110000;&bogus;&amp"), html.unescape("&#128;&#x9f;&#1;"))
class P(html.parser.HTMLParser):
    def __init__(s, **k): super().__init__(**k); s.e = []
    def handle_starttag(s, t, a): s.e.append(("s", t, a, s.get_starttag_text(), s.getpos()))
    def handle_startendtag(s, t, a): s.e.append(("se", t, a))
    def handle_endtag(s, t): s.e.append(("e", t))
    def handle_data(s, d): s.e.append(("d", d))
    def handle_comment(s, d): s.e.append(("c", d))
    def handle_decl(s, d): s.e.append(("decl", d))
    def handle_pi(s, d): s.e.append(("pi", d))
    def handle_entityref(s, n): s.e.append(("ent", n))
    def handle_charref(s, n): s.e.append(("ch", n))
    def unknown_decl(s, d): s.e.append(("u", d))
for k in ({}, {"convert_charrefs": False}):
    for t in ("<!DOCTYPE html><p class=x id='y' z=\"a&amp;b\" q>a &lt; b<br/>c</P>", "<!-- c --><!x><![CDATA[z]]><?php x?><a", "<script>if (a < b) '</p>' &amp;</script>t", "<textarea><b></textarea><title>&lt;<i></title>", "a & b &copy; &#65; &#x42 <", "<a b='c'd></a ><//x></ y><p\n x\n=\n1>", "<style>x</sty</style>", "<!--a--!>b<!-->c<!--->d"):
        p = P(**k); [p.feed(c) for c in t]; n = p.e; p.close(); print(p.e, p.rawdata, p.getpos())
        q = P(**k); q.feed(t); q.close(); print(len(q.e)); q.reset()
