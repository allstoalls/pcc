import cmd, io
class Shell(cmd.Cmd):
    intro = "welcome"; prompt = "> "
    def do_add(self, arg):
        "add NUMBERS"
        print(sum(int(x) for x in arg.split()), file=self.stdout)
    def do_quit(self, arg): return True
    def help_quit(self): self.stdout.write("leave\n")
    def complete_add(self, text, line, begin, end): return [w for w in ("1", "12") if w.startswith(text)]
    def emptyline(self): self.stdout.write("empty\n")
out = io.StringIO()
s = Shell(stdin=io.StringIO("add 1 2 3\n\nhelp add\nhelp\nhelp quit\nnothing here\n?zz\nquit\n"), stdout=out)
s.use_rawinput = False
s.cmdloop(); print(out.getvalue())
print(s.parseline("!ls -l"), s.parseline("add  1 2"), s.completenames("a"), s.completedefault(), s.get_names()[-3:])
s.columnize(["alpha", "b", "gamma", "delta"] * 5, displaywidth=30); print(out.getvalue()[-200:])
