import html, html.entities as e
print(html.escape("<a href=\"x\">&'b'</a>"), html.escape("'\"", quote=False))
for s in ("&lt;p&gt; &amp;amp; &#62; &#x3E; &#x3e &notit; &notin; &no &; &#0; &#x80; &#xD800; &#x110000; &#1; &hellip &hellipx",
          "no references", "", "&zzz; &#; &#x; &CounterClockwiseContourIntegral; &ngeqq; &amp", "caf&eacute; &eacutex"):
    print(ascii(html.unescape(s)))
print(len(e.html5), len(e.name2codepoint), len(e.codepoint2name), len(e.entitydefs), e.codepoint2name[233], e.html5["gt"])
print(html.__all__, e.__all__)
