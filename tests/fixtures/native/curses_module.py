"""curses: a session on a terminal of its own, windows, pads, colors, keys, panels, text boxes, errors."""
import _curses, curses, curses.ascii, curses.panel, curses.textpad, io, os, signal, sys, tempfile, time

os.environ.update(TERM="xterm-256color", LINES="24", COLUMNS="80"); os.environ.pop("ESCDELAY", None)
log = []


def p(*a): log.append(" ".join(str(x) for x in a))


def r(f, *a, **k):
    try: log.append(repr(f(*a, **k)))
    except Exception as e: log.append(f"{type(e).__module__}.{type(e).__name__} {e}")


def drain(file):
    """Another process: curses waits for the terminal to take its output."""
    os.close(slave)
    while True:
        try: data = os.read(master, 65536)
        except OSError: os._exit(0)
        if not data: os._exit(0)
        os.write(file, data)


print([n for n in dir(curses) if not n.startswith("_") and n not in ("os", "sys")]); print([n for n in dir(curses.window) if not n.startswith("_")])
print([n for n in dir(curses.panel) if not n.startswith("_")], [n for n in dir(curses.panel.panel) if not n.startswith("_")]); print({n: getattr(_curses, n) for n in dir(_curses) if n[0] != "_" and type(getattr(_curses, n)) is int})
print(curses.ncurses_version, curses.ncurses_version.major, len(curses.ncurses_version), curses.version, _curses.__version__, curses.panel.version, curses.has_extended_color_support())
print(curses.error, curses.error.__mro__[1], curses.error.__doc__, curses.window, curses.window.__doc__, curses.panel.panel, curses.panel.panel.__doc__, curses.panel.error, curses.panel.error.__doc__)
print([getattr(curses, n).__doc__ for n in ("filter", "beep", "cbreak", "color_content", "getwin", "newwin", "initscr", "ungetmouse", "resizeterm")]); print([getattr(curses.window, n).__doc__ for n in ("addch", "clear", "chgat", "getstr", "refresh", "overlay", "encoding", "box", "subwin")])
print([getattr(curses.panel.panel, n).__doc__ for n in ("above", "hide", "userptr", "move")], curses.panel.new_panel.__doc__)
# before initscr
for f, a in ((curses.beep, ()), (curses.newwin, (1, 1)), (curses.newwin, (1,)), (curses.color_pair, (1,)), (curses.tigetstr, ("cup",)), (curses.tparm, (b"x",)), (curses.napms, (1,)), (curses.has_key, (1,)), (curses.panel.top_panel, ()), (curses.panel.update_panels, ()), (curses.window, ()), (curses.panel.panel, ()), (curses.set_escdelay, (0,)), (curses.set_tabsize, (-1,)), (curses.set_tabsize, ("a",)), (curses.unctrl, ("a",)), (curses.keyname, (-1,)), (curses.start_color, ()), (curses.termname, ()), (curses.setupterm, (5,)), (curses.setupterm, ("a\0b",)), (curses.setupterm, ("no such terminal", 1))): r(f, *a)
print(curses.get_escdelay(), curses.set_escdelay(200), curses.get_escdelay(), curses.set_escdelay(1000), curses.get_tabsize(), hasattr(curses, "ACS_HLINE"), hasattr(curses, "LINES"), hasattr(curses, "COLORS"))
sys.stdout.write("\n".join(log) + "\n"); sys.stdout.flush(); log.clear()

master, slave = os.openpty(); saved = os.dup(0), os.dup(1); store, name = tempfile.mkstemp(); os.unlink(name); reader = os.fork()
if not reader: drain(store)
os.dup2(slave, 0); os.dup2(slave, 1); os.close(slave)
try:
    screen = curses.initscr(); p(type(screen), screen.getmaxyx(), screen.getbegyx(), screen.getyx(), screen.getparyx(), curses.LINES, curses.COLS, _curses.LINES, screen.encoding, curses.isendwin(), curses.termname(), curses.longname(), curses.baudrate(), curses.erasechar(), curses.killchar(), curses.has_ic(), curses.has_il(), curses.has_colors(), curses.can_change_color(), curses.termattrs())
    p({n: getattr(curses, n) for n in dir(curses) if n.startswith("ACS_")})
    r(curses.color_pair, 1); curses.start_color(); p(curses.COLORS, curses.COLOR_PAIRS, curses.color_pair(3), curses.pair_number(curses.color_pair(3) | curses.A_BOLD), curses.color_content(1), curses.pair_content(0)); r(curses.init_pair, 1, curses.COLOR_RED, curses.COLOR_BLUE); p(curses.pair_content(1)); r(curses.init_pair, 1 << 20, 1, 1); r(curses.init_pair, -1, 1, 1); r(curses.init_pair, 1, 300, 1); r(curses.init_pair, 1 << 40, 1, 1); r(curses.init_pair, 2, -1, -5); r(curses.init_color, 1, 0, 500, 1001); r(curses.init_color, 1, -1, 500, 100); r(curses.init_color, 1, 100, 200, 300); r(curses.color_content, 256); r(curses.color_content, -1); r(curses.pair_content, 256); r(curses.pair_content, "a"); r(curses.use_default_colors); r(curses.assume_default_colors, 7, 0); r(curses.init_pair, 2, -1, -1); p(curses.pair_content(2))
    for name in ("cbreak", "noecho", "raw", "noraw", "nocbreak", "echo", "nl", "nonl", "def_prog_mode", "def_shell_mode", "reset_prog_mode", "savetty", "resetty", "flushinp", "qiflush", "noqiflush", "doupdate", "beep", "flash", "update_lines_cols"): r(getattr(curses, name))
    for name in ("cbreak", "echo", "raw", "nl", "qiflush"): r(getattr(curses, name), False)
    curses.cbreak(); curses.noecho(); r(curses.meta, True); r(curses.intrflush, False); r(curses.halfdelay, 5); r(curses.halfdelay, 256); r(curses.halfdelay, -1); r(curses.halfdelay, 0); curses.nocbreak(); curses.cbreak(); r(curses.curs_set, 0); r(curses.curs_set, 1); r(curses.curs_set, 7); r(curses.typeahead, -1); r(curses.typeahead, 0); r(curses.mouseinterval, 100); r(curses.mouseinterval, -1); r(curses.napms, 1); r(curses.delay_output, 1)
    for a in ("a", b"a", 7, "\x7f", "\x01", "é", "ab", b"", 1.5, True, 1 << 33, -1, 200): r(curses.unctrl, a)
    for a in (0, 65, 127, 255, 256, 258, 265, 330, 409, 410, 511, 2000, -1, "a"): r(curses.keyname, a)
    for a in ("cup", "smcup", "no", "bold", "colors", "a\0b", 5): r(curses.tigetstr, a); r(curses.tigetnum, a); r(curses.tigetflag, a)
    for a in ((b"\x1b[%i%p1%d;%p2%dH", 5, 10), (b"%p1%s", 5), (b"%p1%s",), (b"%p1%s|", 0), ("abc",), (b"a\0b",), (b"%p1%{10}%+%d", 32), (b"", 1), (b"%p1%'x'%+%c", 1 << 40), (5,), (b"%p9%d", 1, 2, 3, 4, 5, 6, 7, 8, 9), (b"%p1%d %p2%x", -1, 255)): r(curses.tparm, *a)
    r(curses.putp, b"\x1b[m"); r(curses.putp, "x"); r(curses.putp, 5); r(curses.has_key, curses.KEY_UP); r(curses.has_key, 5); r(curses.getsyx); r(curses.setsyx, 3, 4); r(curses.getsyx); r(curses.setsyx, -1, -1); r(curses.getsyx)
    # writing and reading back
    w = curses.newwin(10, 40, 2, 5); p(w.getmaxyx(), w.getbegyx(), w.encoding, w == w, w.getbkgd()); w.encoding = "latin-1"; p(w.encoding)
    for v in (5, "é", "utf-8"):
        try: w.encoding = v
        except Exception as e: p(type(e).__name__, e)
    try: del w.encoding
    except Exception as e: p(type(e).__name__, e)
    for a in (("a",), (b"b",), (99,), ("é",), ("日",), ("x", curses.A_BOLD), (1, 2, "y"), (1, 3, "z", curses.A_REVERSE | curses.color_pair(1)), ("ab",), (b"",), (1.5,), (1 << 40,), (-1,), (1 << 70,), (50, 50, "a"), (), (1, 2, 3, 4, 5), ("a", "b"), ("a", 1 << 70), (1 << 40, 0, "a"), (True,), (curses.ACS_HLINE,), ("\u0301",)): r(w.addch, *a)
    p(w.getyx(), hex(w.inch(0, 0)), hex(w.inch(1, 3)), hex(w.inch(0, 3)), w.instr(0, 0), w.instr(0, 0, 3), w.instr(1, 0, 0)); r(w.inch, 50, 50); r(w.inch, 1); r(w.instr, 50, 50); r(w.instr, 1, 2, 3, 4); r(w.instr, -1); r(w.instr, 1 << 40)
    for a in (("text",), (b"bytes",), ("text é 日本", curses.A_UNDERLINE), (3, 0, "at"), (3, 5, b"at", curses.A_BOLD), (3, 36, "too long for the line"), (9, 38, "too long"), (50, 0, "a"), (5,), ("a\0b",), (b"a\0b",), (), ("a", 1, 2, 3, 4), ("a", "b"), ("\ud800",)): r(w.addstr, *a)
    for a in (("limited", 3), (4, 0, "limited", 4), (4, 10, b"limited", 4, curses.A_DIM), ("limited", -1), ("limited",), (4, 0, "x"), (60, 0, "x", 1)): r(w.addnstr, *a)
    for a in (("ins",), (0, 0, "é!"), (0, 0, b"by", curses.A_BOLD), (50, 0, "a"), (5,)): r(w.insstr, *a)
    for a in (("insert", 3), (0, 0, "abcdef", 2), (0, 0, b"abcdef", 0, curses.A_BLINK), (0, 0, "abc", "d")): r(w.insnstr, *a)
    for a in (("q",), (0, 0, "é"), (0, 0, b"\xe9"), (0, 1, "w", curses.A_BOLD), (50, 0, "a"), ("ab",), (0, 0, 233 | curses.A_BOLD)): r(w.insch, *a)
    p([w.instr(y, 0) for y in range(10)], [hex(w.inch(0, x)) for x in range(6)])
    for a in ((1,), (curses.A_BOLD,), ("a",), (1 << 70,)): r(w.attron, *a); r(w.attroff, *a); r(w.attrset, *a)
    for a in ((1,), (3, curses.A_BOLD), (2, 0, curses.A_REVERSE), (2, 0, 5, curses.color_pair(1) | curses.A_DIM), (), (1, 2, 3, 4, 5), (50, 0, 1, 0), ("a",)): r(w.chgat, *a)
    p([hex(w.inch(2, x)) for x in range(6)])
    for a in (("-", 5), (6, 0, "=", 8), (6, 10, 42, 8, curses.A_BOLD), (50, 0, "a", 1), ("a",), ("ab", 1), ("a", "b"), (6, 0, curses.ACS_HLINE, -1)): r(w.hline, *a); r(w.vline, *a)
    p([w.instr(y, 0) for y in range(10)]); r(w.border); r(w.border, "|", "|", "-", "-", "+", "+", "+", "+"); p(w.instr(0, 0), w.instr(9, 0)); r(w.border, 0, 0, 0, 0, 0, "ab"); r(w.box); r(w.box, "|", "-"); p(w.instr(0, 0), w.instr(5, 0)); r(w.box, "|"); r(w.box, "|", 1.5)
    r(w.bkgd, " ", curses.color_pair(1)); r(w.bkgdset, "."); p(hex(w.getbkgd())); r(w.bkgd, "ab"); r(w.bkgd, "a", "b"); r(w.bkgdset, 5, 1 << 70)
    r(w.move, 1, 1); r(w.move, 50, 1); r(w.move, "a", 1); r(w.delch); r(w.delch, 1, 5); r(w.delch, 50, 5); r(w.delch, 1); r(w.deleteln); r(w.insertln); r(w.insdelln, 2); r(w.insdelln, -1); r(w.clrtoeol); r(w.clrtobot); r(w.erase); r(w.clear); p(w.instr(0, 0))
    for name in ("clearok", "idlok", "keypad", "leaveok", "nodelay", "notimeout", "scrollok", "syncok", "idcok", "immedok"): r(getattr(w, name), True); r(getattr(w, name), False); r(getattr(w, name), "a")
    r(w.scroll); w.scrollok(True); r(w.scroll); r(w.scroll, -1); r(w.scroll, 1, 2); r(w.setscrreg, 1, 5); r(w.setscrreg, 5, 1); r(w.setscrreg, 0, 9); w.scrollok(False)
    for name in ("standout", "standend", "syncup", "syncdown", "cursyncup", "touchwin", "untouchwin", "is_wintouched", "redrawwin"): r(getattr(w, name))
    r(w.touchline, 1, 2); r(w.is_linetouched, 1); r(w.is_linetouched, 5); r(w.is_linetouched, 50); r(w.touchline, 1, 1, False); r(w.is_linetouched, 1); r(w.touchline, 1); r(w.touchline, 50, 1); r(w.redrawln, 0, 2); r(w.enclose, 3, 6); r(w.enclose, 0, 0); r(w.mvwin, 3, 6); p(w.getbegyx()); r(w.mvwin, 50, 50); r(w.resize, 8, 30); p(w.getmaxyx()); r(w.resize, 0, 0); r(w.resize, -1, 5); r(w.getparyx)
    # windows within windows, pads
    w.erase(); w.addstr(0, 0, "parent window"); sub = w.subwin(3, 10, 4, 8); der = w.derwin(2, 5, 1, 1); p(sub.getmaxyx(), sub.getbegyx(), sub.getparyx(), der.getparyx(), der.getbegyx(), w.derwin(1, 1).getmaxyx(), w.subwin(4, 7).getmaxyx()); r(w.subwin, 50, 50, 1, 1); r(w.derwin, 50, 50, 1, 1); r(w.derwin, 1); r(w.subwin, 1, 2, 3); der.addstr(0, 0, "der"); p(w.instr(1, 0)); r(der.mvderwin, 2, 2); r(der.mvderwin, 20, 2); r(sub.syncup); p(curses.newwin(100, 100).getmaxyx()); r(curses.newwin, 1, 2, 3); p(curses.newwin(5, 5, 50, 50).getmaxyx())
    other = curses.newwin(4, 10, 0, 0); other.addstr(0, 0, "over"); r(other.overlay, w); r(other.overwrite, w); p(w.instr(0, 0)); r(other.overlay, w, 0, 0, 1, 1, 2, 2); r(other.overwrite, w, 0, 0, 1, 1, 50, 50); r(other.overlay, 5); r(other.overlay, w, 1); r(other.overlay)
    pad = curses.newpad(50, 100); pad.addstr(40, 90, "pad"); p(pad.getmaxyx(), pad.instr(40, 88)); r(pad.refresh); r(pad.noutrefresh); r(pad.refresh, 0, 0, 0, 0, 5, 5); r(pad.noutrefresh, 0, 0, 0, 0, 5, 5); r(pad.refresh, 0, 0, 5, 5, 0, 0); r(pad.refresh, 1, 2); r(pad.echochar, "e"); spad = pad.subpad(5, 5, 1, 1); p(spad.getmaxyx()); r(pad.subwin, 100, 500, 1, 1); r(curses.newpad, 0, 0); r(curses.newpad, -1, 5)
    r(w.refresh); r(w.refresh, 0, 0, 0, 0, 1, 1); r(w.noutrefresh, 0, 0, 0, 0, 1, 1); r(w.noutrefresh); r(curses.doupdate); r(w.echochar, "e"); r(w.echochar, "e", curses.A_BOLD); r(w.echochar, "é")
    file = io.BytesIO(); r(w.putwin, file); p(len(file.getvalue()) > 100); file.seek(0); copy = curses.getwin(file); p(copy.getmaxyx(), copy.instr(0, 0) == w.instr(0, 0)); r(curses.getwin, io.BytesIO(b"nothing")); r(curses.getwin, io.StringIO("a")); r(w.putwin, 5); r(curses.getwin, 5)
    # keys
    screen.keypad(True); screen.timeout(2000)
    def keys(data): os.write(master, data); time.sleep(0.05)
    keys(b"a\x1b[A\x1bOP\xc3\xa9"); p([screen.getch() for i in range(5)]); keys("bé日".encode() + b"\x1bOB\x1b[3~"); p([screen.get_wch() for i in range(5)]); keys(b"c\x1bOC\xc3\xa9\n"); p([screen.getkey() for i in range(5)]); keys(b"z"); p(screen.getch(3, 4), screen.getyx()); r(screen.getch, 50, 500); r(screen.getch, 1)
    r(curses.ungetch, "u"); r(curses.ungetch, 300); p(screen.getch(), screen.getch()); r(curses.unget_wch, "é"); p(screen.get_wch()); r(curses.unget_wch, 66); p(screen.get_wch()); r(curses.unget_wch, "ab"); r(curses.unget_wch, 1.5); r(curses.unget_wch, 1 << 40); r(curses.unget_wch, 1 << 70); r(curses.ungetch, "ab")
    screen.nodelay(True); r(screen.getch); r(screen.getkey); r(screen.get_wch); r(screen.getkey, 1, 1); screen.nodelay(False); screen.timeout(2000)
    keys(b"a line\nanother\nthe third one\n"); p(screen.getstr(), screen.getstr(5, 5), screen.getstr(6, 6, 5), screen.getyx()); r(screen.getstr, -1); r(screen.getstr, 1, 2, 3, 4); r(screen.getstr, 500, 500)
    # the mouse
    p(curses.mousemask(curses.ALL_MOUSE_EVENTS), curses.mousemask(0) if False else ""); r(curses.ungetmouse, 0, 5, 6, 0, curses.BUTTON1_CLICKED); p(screen.getch() == curses.KEY_MOUSE); r(curses.getmouse); r(curses.getmouse); r(curses.ungetmouse, 1 << 20, 1, 1, 1, 1); r(curses.ungetmouse, 1, 1, 1, 1, "a"); r(curses.mousemask, "a"); r(curses.mousemask, 0)
    # a handler runs while a key is waited for
    signal.signal(signal.SIGALRM, lambda *a: p("alarm")); signal.setitimer(signal.ITIMER_REAL, 0.1); screen.timeout(500); r(screen.getch); screen.timeout(2000)
    # panels
    a, b = curses.panel.new_panel(curses.newwin(3, 3, 1, 1)), curses.panel.new_panel(curses.newwin(3, 3, 2, 2)); p(curses.panel.top_panel() is b, curses.panel.bottom_panel() is a, a.above() is b, b.below() is a, a.below(), b.above(), a.hidden(), type(a), a.window().getbegyx()); r(a.top); p(curses.panel.top_panel() is a); r(a.bottom); r(a.hide); p(a.hidden()); r(a.show); r(a.move, 4, 4); r(a.move, 50, 50); p(a.window().getbegyx()); r(a.userptr); r(a.set_userptr, [1]); r(a.userptr); r(a.set_userptr, None); r(a.userptr); r(a.replace, curses.newwin(2, 2, 0, 0)); p(a.window().getmaxyx()); r(a.replace, 5); r(curses.panel.new_panel, 5); r(curses.panel.update_panels); r(curses.doupdate); del b; p(a.above(), a.below(), curses.panel.top_panel() is a)
    # text boxes, helpers
    box = curses.textpad.Textbox(curses.newwin(3, 20, 10, 10), insert_mode=True); [box.do_command(c) for c in b"hello world\x01\x05\x02\x02X\x0e"]; [box.do_command(ord(c)) for c in "second"]; p(repr(box.gather())); keys(b"typed\x07"); box = curses.textpad.Textbox(curses.newwin(1, 20, 12, 10)); p(repr(box.edit())); curses.textpad.rectangle(screen, 1, 1, 5, 20); p(screen.instr(1, 0, 25), screen.instr(3, 0, 25))
    r(curses.is_term_resized, 24, 80); r(curses.is_term_resized, 30, 90); r(curses.resizeterm, 30, 90); p(curses.LINES, curses.COLS, _curses.LINES, screen.getmaxyx()); r(curses.resize_term, 24, 80); r(curses.resizeterm, 1 << 20, 5); r(curses.resizeterm, "a", 5)
    p(curses.initscr().getmaxyx()); r(curses.endwin); p(curses.isendwin()); screen.refresh(); p(curses.isendwin()); curses.endwin()
    r(curses.wrapper, lambda win, *a, **k: (type(win).__name__, a, k), 1, two=2)
    def failing(win): raise KeyError("inside")
    r(curses.wrapper, failing); p(curses.isendwin())
finally:
    os.dup2(saved[0], 0); os.dup2(saved[1], 1); os.waitpid(reader, 0); os.lseek(store, 0, 0); shown = os.read(store, 1 << 20); os.close(store)
print("\n".join(log)); print(repr(shown.decode("utf-8", "replace")).replace("\\x1b", "\n^"))
print([(c, curses.ascii.isalpha(c), curses.ascii.isctrl(c), curses.ascii.unctrl(c)) for c in ("a", "\x01", 127, 200)], curses.ascii.controlnames[:3], curses.ascii.ctrl("a") == "\x01", curses.ascii.alt("a"), curses.ascii.ascii("á"))
