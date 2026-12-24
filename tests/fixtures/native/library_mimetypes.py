import mimetypes
for u in ("a.html", "x.tar.gz", "http://h/p/q.png?a", "z.unknownext", "data:text/plain;base64,xx", "data:,A", "f.JPG", "s.svgz"):
    print(u, mimetypes.guess_type(u))
print(mimetypes.guess_extension("text/html"), sorted(mimetypes.guess_all_extensions("image/jpeg"))[:3], mimetypes.guess_file_type("/x/y.py"))
m = mimetypes.MimeTypes(); m.add_type("a/b", ".zz"); print(m.guess_type("q.zz"), m.guess_all_extensions("a/b"))
import io; m.readfp(io.StringIO("x/y  ext1 ext2 # note\n")); print(m.guess_type("w.ext2"))
