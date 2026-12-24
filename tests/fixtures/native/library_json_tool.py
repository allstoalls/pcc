# json.tool as a program calls it.
import io, json.tool, os, sys, tempfile

d = tempfile.mkdtemp(); name = os.path.join(d, "in.json")
with open(name, "w", encoding="utf-8") as file:
    file.write('{"b": [1, 2.5, null], "a": {"é": "ü"}, "c": []}')


class Kept(io.StringIO):
    """The tool closes what it writes to."""
    text = ""

    def close(self):
        self.text = self.getvalue()


def run(*arguments):
    sys.argv = ["json", *arguments]
    output, sys.stdout = sys.stdout, Kept()
    code = None
    try:
        json.tool.main()
    except SystemExit as error:
        code = str(error.code).replace(d, "D")
    kept, sys.stdout = sys.stdout, output
    print(kept.text, "|", code)


run(name); run("--sort-keys", "--no-ensure-ascii", name); run("--compact", name); run("--indent", "2", name); run("--tab", name); run("--no-indent", name)
out = os.path.join(d, "out.json"); run(name, out); print(open(out).read())
lines = os.path.join(d, "lines"); open(lines, "w").write('{"x": 1}\n[2]\n'); run("--json-lines", "--compact", lines); run(lines)
