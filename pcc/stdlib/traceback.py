"""Extract, format and print information about Python stack traces.

A port of CPython 3.15's Lib/traceback.py for native programs. The
runtime records each frame an exception passes through, with its
file, line, function and source text; ``__traceback__`` builds
traceback objects from those records, and each entry keeps the
recorded source text in ``_pcc_source`` and the caret line printed
under it in ``_pcc_carets`` (both computed by the compiler as CPython
formats them), so a traceback formats without reading its source
files. Colour output and the "Did you
mean" suggestions are not ported, as the runtime's own printer has
neither. Under CPython, format_exc and print_exc delegate to the
host's module.
"""
from __future__ import annotations

import sys as _native_sys
import traceback as _host_traceback
from pcc.extern import c_obj, c_void, extern

_format_current = extern("py_exc_traceback_format_current", (), c_obj)
_print_current = extern("py_exc_traceback_print_current", (), c_void)
_handled_current = extern("py_exc_handled_current", (), c_obj)

__all__ = ['extract_stack', 'extract_tb', 'format_exception',
           'format_exception_only', 'format_list', 'format_stack',
           'format_tb', 'print_exc', 'format_exc', 'print_exception',
           'print_last', 'print_stack', 'print_tb', 'clear_frames',
           'FrameSummary', 'StackSummary', 'TracebackException',
           'walk_stack', 'walk_tb', 'print_list']


def _is_native():
    return _native_sys.implementation.name == "pcc"


def _current_exception():
    """The exception being handled, or None."""
    if _is_native():
        return _handled_current()
    return _native_sys.exception()


def _write(file, text):
    if file is None:
        file = _native_sys.stderr
    file.write(text)


def _indent_lines(text, prefix):
    """Prefix every line of ``text``, blank ones included."""
    if not prefix:
        return text
    out = []
    for line in text.splitlines(True):
        out.append(prefix + line)
    return "".join(out)


def _dedent(text):
    """textwrap.dedent: remove the whitespace common to every line that
    is not blank, and blank out whitespace-only lines."""
    lines = text.split("\n")
    margin = ""
    have_margin = False
    for line in lines:
        stripped = line.lstrip(" \t")
        if not stripped:
            continue
        indent = line[:len(line) - len(stripped)]
        if not have_margin:
            margin = indent
            have_margin = True
        else:
            common = 0
            limit = min(len(margin), len(indent))
            while common < limit and margin[common] == indent[common]:
                common += 1
            margin = margin[:common]
    out = []
    for line in lines:
        if not line.lstrip(" \t"):
            out.append("")
        elif margin:
            out.append(line[len(margin):])
        else:
            out.append(line)
    return "\n".join(out)


#
# Formatting and printing lists of traceback lines.
#


def print_list(extracted_list, file=None):
    """Print the list of tuples as returned by extract_tb() or
    extract_stack() as a formatted stack trace to the given file."""
    for item in StackSummary.from_list(extracted_list).format():
        _write(file, item)


def format_list(extracted_list):
    """Format a list of tuples or FrameSummary objects for printing."""
    return StackSummary.from_list(extracted_list).format()


#
# Printing and Extracting Tracebacks.
#


def print_tb(tb, limit=None, file=None):
    """Print up to 'limit' stack trace entries from the traceback 'tb'."""
    print_list(extract_tb(tb, limit=limit), file=file)


def format_tb(tb, limit=None):
    """A shorthand for 'format_list(extract_tb(tb, limit))'."""
    return extract_tb(tb, limit=limit).format()


def extract_tb(tb, limit=None):
    """Return a StackSummary of the pre-processed entries of a traceback."""
    return StackSummary._extract_from_extended_frame_gen(
        _walk_tb_with_full_positions(tb), limit=limit)


#
# Exception formatting and output.
#

_cause_message = (
    "\nThe above exception was the direct cause "
    "of the following exception:\n\n")

_context_message = (
    "\nDuring handling of the above exception, "
    "another exception occurred:\n\n")


class _Sentinel:
    def __repr__(self):
        return "<implicit>"


_sentinel = _Sentinel()


def _parse_value_tb(exc, value, tb):
    if (value is _sentinel) != (tb is _sentinel):
        raise ValueError("Both or neither of value and tb must be given")
    if value is _sentinel and tb is _sentinel:
        if exc is not None:
            if isinstance(exc, BaseException):
                return exc, exc.__traceback__
            raise TypeError(f'Exception expected for value, '
                            f'{type(exc).__name__} found')
        return None, None
    return value, tb


def print_exception(exc, /, value=_sentinel, tb=_sentinel, limit=None,
                    file=None, chain=True, **kwargs):
    """Print exception up to 'limit' stack trace entries from 'tb' to 'file'."""
    value, tb = _parse_value_tb(exc, value, tb)
    te = TracebackException(type(value), value, tb, limit=limit, compact=True)
    te.print(file=file, chain=chain)


def format_exception(exc, /, value=_sentinel, tb=_sentinel, limit=None,
                     chain=True, **kwargs):
    """Format a stack trace and the exception information."""
    value, tb = _parse_value_tb(exc, value, tb)
    te = TracebackException(type(value), value, tb, limit=limit, compact=True)
    return list(te.format(chain=chain))


def format_exception_only(exc, /, value=_sentinel, *, show_group=False, **kwargs):
    """Format the exception part of a traceback."""
    if value is _sentinel:
        value = exc
    te = TracebackException(type(value), value, None, compact=True)
    return list(te.format_exception_only(show_group=show_group))


def _format_final_exc_line(etype, value, *, insert_final_newline=True, colorize=False):
    valuestr = _safe_string(value, 'exception')
    end_char = "\n" if insert_final_newline else ""
    if value is None or not valuestr:
        return f"{etype}{end_char}"
    return f"{etype}: {valuestr}{end_char}"


def _safe_string(value, what, func=str):
    try:
        return func(value)
    except BaseException:
        return f'<{what} {func.__name__}() failed>'


def print_exc(limit=None, file=None, chain=True, **kwargs):
    """Shorthand for 'print_exception(sys.exception(), limit=limit, file=file, chain=chain)'."""
    if not _is_native():
        _host_traceback.print_exc(limit=limit, file=file, chain=chain)
        return
    if limit is None and file is None and chain is True:
        _print_current()
        return
    print_exception(_current_exception(), limit=limit, file=file, chain=chain)


def format_exc(limit=None, chain=True):
    """Like print_exc() but return a string."""
    if not _is_native():
        return _host_traceback.format_exc(limit=limit, chain=chain)
    if limit is None and chain is True:
        return _format_current()
    return "".join(format_exception(_current_exception(), limit=limit, chain=chain))


def print_last(limit=None, file=None, chain=True):
    """Print sys.last_exc, as print_exception does."""
    if not hasattr(_native_sys, "last_exc") and not hasattr(_native_sys, "last_type"):
        raise ValueError("no last exception")
    if hasattr(_native_sys, "last_exc"):
        print_exception(_native_sys.last_exc, limit=limit, file=file, chain=chain)
    else:
        print_exception(_native_sys.last_type, _native_sys.last_value,
                        _native_sys.last_traceback, limit=limit, file=file,
                        chain=chain)


#
# Printing and Extracting Stacks.
#


def print_stack(f=None, limit=None, file=None):
    """Print a stack trace from its invocation point."""
    if f is None:
        f = _native_sys._getframe().f_back
    print_list(extract_stack(f, limit=limit), file=file)


def format_stack(f=None, limit=None):
    """Shorthand for 'format_list(extract_stack(f, limit))'."""
    if f is None:
        f = _native_sys._getframe().f_back
    return format_list(extract_stack(f, limit=limit))


def extract_stack(f=None, limit=None):
    """Extract the raw traceback from the current stack frame, oldest
    frame first."""
    if f is None:
        f = _native_sys._getframe().f_back
    stack = StackSummary.extract(walk_stack(f), limit=limit)
    stack.reverse()
    return stack


def clear_frames(tb):
    "Clear all references to local variables in the frames of a traceback."
    while tb is not None:
        try:
            tb.tb_frame.clear()
        except (AttributeError, RuntimeError):
            # A recorded frame holds no locals; a running one keeps them.
            pass
        tb = tb.tb_next


class FrameSummary:
    """Information about a single frame from a traceback.

    - :attr:`filename` The filename for the frame.
    - :attr:`lineno` The line within filename for the frame that was
      active when the frame was captured.
    - :attr:`name` The name of the function or method that was executing
      when the frame was captured.
    - :attr:`line` The text from the linecache module for the line
      of code that was running when the frame was captured.
    - :attr:`locals` Either None if locals were not supplied, or a dict
      mapping the name to the repr() of the variable.
    - :attr:`end_lineno` The last line number of the source code for this frame.
    - :attr:`colno` The column number of the source code for this frame.
    - :attr:`end_colno` The last column number of the source code for this frame.
    """

    def __init__(self, filename, lineno, name, *, lookup_line=True,
                 locals=None, line=None,
                 end_lineno=None, colno=None, end_colno=None, **kwargs):
        self.filename = filename
        self.lineno = lineno
        self.end_lineno = lineno if end_lineno is None else end_lineno
        self.colno = colno
        self.end_colno = end_colno
        self.name = name
        self._lines = line
        self._lines_dedented = None
        # The source text the runtime recorded for a traceback entry, and
        # the caret line printed under it.
        self._pcc_source = kwargs.get("_pcc_source")
        self._pcc_carets = kwargs.get("_pcc_carets")
        if self._pcc_source is not None and self._lines is None:
            self._lines = self._pcc_source + "\n"
        if lookup_line:
            self.line
        if locals:
            captured = {}
            for k, v in locals.items():
                captured[k] = _safe_string(v, 'local', func=repr)
            self.locals = captured
        else:
            self.locals = None

    def __eq__(self, other):
        if isinstance(other, FrameSummary):
            return (self.filename == other.filename and
                    self.lineno == other.lineno and
                    self.name == other.name and
                    self.locals == other.locals)
        if isinstance(other, tuple):
            return (self.filename, self.lineno, self.name, self.line) == other
        return NotImplemented

    def __getitem__(self, pos):
        return (self.filename, self.lineno, self.name, self.line)[pos]

    def __iter__(self):
        return iter([self.filename, self.lineno, self.name, self.line])

    def __repr__(self):
        return "<FrameSummary file {filename}, line {lineno} in {name}>".format(
            filename=self.filename, lineno=self.lineno, name=self.name)

    def __len__(self):
        return 4

    def _set_lines(self):
        if (
            self._lines is None
            and self.lineno is not None
            and self.end_lineno is not None
        ):
            import linecache
            lines = []
            lineno = self.lineno
            while lineno <= self.end_lineno:
                lines.append(linecache.getline(self.filename, lineno).rstrip())
                lineno += 1
            self._lines = "\n".join(lines) + "\n"

    @property
    def _original_lines(self):
        # Returns the line as-is from the source, without modifying whitespace.
        self._set_lines()
        return self._lines

    @property
    def _dedented_lines(self):
        # Returns _original_lines, but dedented
        self._set_lines()
        if self._lines_dedented is None and self._lines is not None:
            self._lines_dedented = _dedent(self._lines)
        return self._lines_dedented

    @property
    def line(self):
        self._set_lines()
        if self._lines is None:
            return None
        # return only the first line, stripped
        return self._lines.partition("\n")[0].strip()


def walk_stack(f):
    """Walk a stack yielding the frame and line number for each frame."""
    if f is None:
        f = _native_sys._getframe().f_back
    frames = []
    while f is not None:
        frames.append((f, f.f_lineno))
        f = f.f_back
    return iter(frames)


def walk_tb(tb):
    """Walk a traceback yielding the frame and line number for each frame."""
    while tb is not None:
        yield tb.tb_frame, tb.tb_lineno
        tb = tb.tb_next


def _tb_source(tb):
    try:
        return tb._pcc_source
    except AttributeError:
        return None


def _tb_carets(tb):
    try:
        return tb._pcc_carets
    except AttributeError:
        return None


def _walk_tb_with_full_positions(tb):
    # Yields each frame with (lineno, end_lineno, colno, end_colno,
    # recorded source text, recorded caret line).
    while tb is not None:
        yield tb.tb_frame, (tb.tb_lineno, None, None, None, _tb_source(tb),
                            _tb_carets(tb))
        tb = tb.tb_next


_RECURSIVE_CUTOFF = 3


class StackSummary(list):
    """A list of FrameSummary objects, representing a stack of frames."""

    @classmethod
    def extract(klass, frame_gen, *, limit=None, lookup_lines=True,
                capture_locals=False):
        """Create a StackSummary from a generator of (frame, lineno)."""
        frames = []
        for f, lineno in frame_gen:
            frames.append((f, (lineno, None, None, None, None)))
        return klass._extract_from_extended_frame_gen(
            frames, limit=limit, lookup_lines=lookup_lines,
            capture_locals=capture_locals)

    @classmethod
    def _extract_from_extended_frame_gen(klass, frame_gen, *, limit=None,
                                         lookup_lines=True, capture_locals=False):
        if limit is None:
            limit = getattr(_native_sys, 'tracebacklimit', None)
            if limit is not None and limit < 0:
                limit = 0
        frames = list(frame_gen)
        if limit is not None:
            if limit >= 0:
                frames = frames[:limit]
            else:
                frames = frames[len(frames) + limit:] if len(frames) > -limit else frames
        result = klass()
        for f, positions in frames:
            lineno = positions[0]
            source = None
            carets = None
            if len(positions) > 4:
                source = positions[4]
            if len(positions) > 5:
                carets = positions[5]
            co = f.f_code
            if capture_locals:
                f_locals = f.f_locals
            else:
                f_locals = None
            result.append(
                FrameSummary(co.co_filename, lineno, co.co_name,
                             lookup_line=False, locals=f_locals,
                             end_lineno=positions[1], colno=positions[2],
                             end_colno=positions[3], _pcc_source=source,
                             _pcc_carets=carets)
            )
        if lookup_lines:
            for f in result:
                f.line
        return result

    @classmethod
    def from_list(klass, a_list):
        """Create a StackSummary object from a supplied list of
        FrameSummary objects or old-style list of tuples."""
        result = StackSummary()
        for frame in a_list:
            if isinstance(frame, FrameSummary):
                result.append(frame)
            else:
                filename, lineno, name, line = frame
                result.append(FrameSummary(filename, lineno, name, line=line))
        return result

    def format_frame_summary(self, frame_summary, **kwargs):
        """Format the lines for a single FrameSummary."""
        row = []
        filename = frame_summary.filename
        if filename.startswith("<stdin-") and filename.endswith('>'):
            filename = "<stdin>"
        row.append('  File "{}", line {}, in {}\n'.format(
            filename, frame_summary.lineno, frame_summary.name))
        source = frame_summary._pcc_source
        if source is not None:
            # The runtime's recorded text: the source lines, dedented, and
            # the caret line under a single one.
            if source.strip():
                row.append(_indent_lines(source, '    ') + "\n")
                carets = getattr(frame_summary, "_pcc_carets", None)
                if carets:
                    row.append('    ' + carets + "\n")
        elif frame_summary._dedented_lines and frame_summary._dedented_lines.strip():
            line = frame_summary.line
            row.append('    ' + line + "\n")
        if frame_summary.locals:
            for name in sorted(frame_summary.locals):
                row.append('    {name} = {value}\n'.format(
                    name=name, value=frame_summary.locals[name]))
        return ''.join(row)

    def format(self, **kwargs):
        """Format the stack ready for printing."""
        result = []
        last_file = None
        last_line = None
        last_name = None
        count = 0
        for frame_summary in self:
            formatted_frame = self.format_frame_summary(frame_summary)
            if formatted_frame is None:
                continue
            if (last_file is None or last_file != frame_summary.filename or
                last_line is None or last_line != frame_summary.lineno or
                    last_name is None or last_name != frame_summary.name):
                if count > _RECURSIVE_CUTOFF:
                    count -= _RECURSIVE_CUTOFF
                    result.append(
                        f'  [Previous line repeated {count} more '
                        f'time{"s" if count > 1 else ""}]\n'
                    )
                last_file = frame_summary.filename
                last_line = frame_summary.lineno
                last_name = frame_summary.name
                count = 0
            count += 1
            if count > _RECURSIVE_CUTOFF:
                continue
            result.append(formatted_frame)

        if count > _RECURSIVE_CUTOFF:
            count -= _RECURSIVE_CUTOFF
            result.append(
                f'  [Previous line repeated {count} more '
                f'time{"s" if count > 1 else ""}]\n'
            )
        return result


def _format_note(note, indent):
    out = []
    for l in note.split("\n"):
        out.append(f"{indent}{l}\n")
    return out


class _ExceptionPrintContext:
    def __init__(self):
        self.seen = set()
        self.exception_group_depth = 0
        self.need_close = False

    def indent(self):
        return ' ' * (2 * self.exception_group_depth)

    def emit(self, text_gen, margin_char=None):
        if margin_char is None:
            margin_char = '|'
        indent_str = self.indent()
        if self.exception_group_depth:
            indent_str += margin_char + ' '
        if isinstance(text_gen, str):
            return [_indent_lines(text_gen, indent_str)]
        out = []
        for text in text_gen:
            out.append(_indent_lines(text, indent_str))
        return out


def _is_exception_group(value):
    try:
        group = BaseExceptionGroup
    except NameError:
        return False
    return isinstance(value, group)


class TracebackException:
    """An exception ready for rendering.

    Use `from_exception` to create TracebackException instances from exception
    objects, or the constructor to create TracebackException instances from
    individual components.
    """

    def __init__(self, exc_type, exc_value, exc_traceback, *, limit=None,
                 lookup_lines=True, capture_locals=False, compact=False,
                 max_group_width=15, max_group_depth=10, save_exc_type=True,
                 _seen=None):
        is_recursive_call = _seen is not None
        if _seen is None:
            _seen = set()
        _seen.add(id(exc_value))

        self.max_group_width = max_group_width
        self.max_group_depth = max_group_depth

        self.stack = StackSummary._extract_from_extended_frame_gen(
            _walk_tb_with_full_positions(exc_traceback),
            limit=limit, lookup_lines=lookup_lines,
            capture_locals=capture_locals)

        self._exc_type = exc_type if save_exc_type else None

        self._str = _safe_string(exc_value, 'exception')
        try:
            self.__notes__ = getattr(exc_value, '__notes__', None)
        except Exception as e:
            self.__notes__ = [
                f'Ignored error getting __notes__: {_safe_string(e, "__notes__", repr)}']

        self._is_syntax_error = False
        self._have_exc_type = exc_type is not None
        if exc_type is not None:
            self.exc_type_qualname = exc_type.__qualname__
            self.exc_type_module = exc_type.__module__
        else:
            self.exc_type_qualname = None
            self.exc_type_module = None

        if exc_type is not None and issubclass(exc_type, SyntaxError):
            self.filename = exc_value.filename
            lno = exc_value.lineno
            self.lineno = str(lno) if lno is not None else None
            end_lno = exc_value.end_lineno
            self.end_lineno = str(end_lno) if end_lno is not None else None
            self.text = exc_value.text
            self.offset = exc_value.offset
            self.end_offset = exc_value.end_offset
            self.msg = exc_value.msg
            self._is_syntax_error = True
        if lookup_lines:
            self._load_lines()
        if exc_value is not None:
            self.__suppress_context__ = exc_value.__suppress_context__
        else:
            self.__suppress_context__ = False

        self.__cause__ = None
        self.__context__ = None
        self.exceptions = None
        # Convert __cause__ and __context__ to TracebackExceptions, with a
        # queue to avoid recursion (only the top-level call gets _seen None).
        if not is_recursive_call:
            queue = [(self, exc_value)]
            while queue:
                te, e = queue.pop()
                cause = None
                if (e is not None and e.__cause__ is not None
                        and id(e.__cause__) not in _seen):
                    cause = TracebackException(
                        type(e.__cause__),
                        e.__cause__,
                        e.__cause__.__traceback__,
                        limit=limit,
                        lookup_lines=lookup_lines,
                        capture_locals=capture_locals,
                        max_group_width=max_group_width,
                        max_group_depth=max_group_depth,
                        _seen=_seen)
                if compact:
                    need_context = (cause is None and
                                    e is not None and
                                    not e.__suppress_context__)
                else:
                    need_context = True
                context = None
                if (e is not None and e.__context__ is not None
                        and need_context and id(e.__context__) not in _seen):
                    context = TracebackException(
                        type(e.__context__),
                        e.__context__,
                        e.__context__.__traceback__,
                        limit=limit,
                        lookup_lines=lookup_lines,
                        capture_locals=capture_locals,
                        max_group_width=max_group_width,
                        max_group_depth=max_group_depth,
                        _seen=_seen)
                exceptions = None
                if e is not None and _is_exception_group(e):
                    exceptions = []
                    for exc in e.exceptions:
                        texc = TracebackException(
                            type(exc),
                            exc,
                            exc.__traceback__,
                            limit=limit,
                            lookup_lines=lookup_lines,
                            capture_locals=capture_locals,
                            max_group_width=max_group_width,
                            max_group_depth=max_group_depth,
                            _seen=_seen)
                        exceptions.append(texc)
                te.__cause__ = cause
                te.__context__ = context
                te.exceptions = exceptions
                if cause:
                    queue.append((te.__cause__, e.__cause__))
                if context:
                    queue.append((te.__context__, e.__context__))
                if exceptions:
                    index = 0
                    while index < len(exceptions):
                        queue.append((te.exceptions[index], e.exceptions[index]))
                        index += 1

    @classmethod
    def from_exception(cls, exc, *args, **kwargs):
        """Create a TracebackException from an exception."""
        return cls(type(exc), exc, exc.__traceback__, *args, **kwargs)

    @property
    def exc_type(self):
        return self._exc_type

    @property
    def exc_type_str(self):
        if not self._have_exc_type:
            return None
        stype = self.exc_type_qualname
        smod = self.exc_type_module
        if smod not in ("__main__", "builtins"):
            if not isinstance(smod, str):
                smod = "<unknown>"
            stype = smod + '.' + stype
        return stype

    def _load_lines(self):
        """Private API. force all lines in the stack to be loaded."""
        for frame in self.stack:
            frame.line

    def __eq__(self, other):
        if isinstance(other, TracebackException):
            return self.__dict__ == other.__dict__
        return NotImplemented

    def __str__(self):
        return self._str

    def format_exception_only(self, *, show_group=False, _depth=0, **kwargs):
        """Format the exception part of the traceback: a list of strings,
        each ending in a newline."""
        out = []
        indent = 3 * _depth * ' '
        if not self._have_exc_type:
            out.append(indent + _format_final_exc_line(None, self._str))
            return out

        stype = self.exc_type_str
        if not self._is_syntax_error:
            if _depth > 0:
                # Nested exceptions needs correct handling of multiline messages.
                formatted = _format_final_exc_line(
                    stype, self._str, insert_final_newline=False).split('\n')
                for l in formatted:
                    out.append(indent + l + '\n')
            else:
                out.append(_format_final_exc_line(stype, self._str))
        else:
            for l in self._format_syntax_error(stype):
                out.append(indent + l)

        notes = self.__notes__
        if (notes is not None and not isinstance(notes, (str, bytes))
                and isinstance(notes, (list, tuple))):
            for note in notes:
                note = _safe_string(note, 'note')
                out.extend(_format_note(note, indent))
        elif notes is not None:
            note = _safe_string(notes, '__notes__', func=repr)
            out.extend(_format_note(note, indent))

        if self.exceptions and show_group:
            for ex in self.exceptions:
                out.extend(ex.format_exception_only(show_group=show_group, _depth=_depth + 1))
        return out

    def _format_syntax_error(self, stype, **kwargs):
        """Format SyntaxError exceptions (internal helper)."""
        out = []
        filename_suffix = ''
        if self.lineno is not None:
            out.append('  File "{}", line {}\n'.format(
                self.filename or "<string>", self.lineno))
        elif self.filename is not None:
            filename_suffix = ' ({})'.format(self.filename)

        text = self.text
        if isinstance(text, str):
            rtext = text.rstrip('\n')
            ltext = rtext.lstrip(' \n\f')
            spaces = len(rtext) - len(ltext)
            if self.offset is None:
                out.append('    {}\n'.format(ltext))
            elif isinstance(self.offset, int):
                offset = self.offset
                if self.lineno == self.end_lineno:
                    if isinstance(self.end_offset, int) and self.end_offset != 0:
                        end_offset = self.end_offset
                    else:
                        end_offset = offset
                else:
                    end_offset = len(rtext) + 1

                if self.text and offset > len(self.text):
                    offset = len(rtext) + 1
                if self.text and end_offset > len(self.text):
                    end_offset = len(rtext) + 1
                if offset >= end_offset or end_offset < 0:
                    end_offset = offset + 1

                # Convert 1-based column offset to 0-based index into stripped text
                colno = offset - 1 - spaces
                end_colno = end_offset - 1 - spaces
                if colno >= 0:
                    highlighted = ltext[colno:end_colno]
                    caret_count = len(highlighted) if highlighted else (end_colno - colno)
                    out.append('    {}\n'.format(ltext))
                    out.append('    {}{}\n'.format(' ' * colno, '^' * caret_count))
                else:
                    out.append('    {}\n'.format(ltext))
        msg = self.msg or "<no detail available>"
        out.append("{}: {}{}\n".format(stype, msg, filename_suffix))
        return out

    def format(self, *, chain=True, _ctx=None, **kwargs):
        """Format the exception: a list of strings, each ending in a
        newline and some containing internal newlines."""
        if _ctx is None:
            _ctx = _ExceptionPrintContext()

        output = []
        exc = self
        if chain:
            while exc:
                if exc.__cause__ is not None:
                    chained_msg = _cause_message
                    chained_exc = exc.__cause__
                elif (exc.__context__ is not None and
                      not exc.__suppress_context__):
                    chained_msg = _context_message
                    chained_exc = exc.__context__
                else:
                    chained_msg = None
                    chained_exc = None

                output.append((chained_msg, exc))
                exc = chained_exc
        else:
            output.append((None, exc))

        out = []
        index = len(output) - 1
        while index >= 0:
            msg, exc = output[index]
            index -= 1
            if msg is not None:
                out.extend(_ctx.emit(msg))
            if exc.exceptions is None:
                if exc.stack:
                    out.extend(_ctx.emit('Traceback (most recent call last):\n'))
                    out.extend(_ctx.emit(exc.stack.format()))
                out.extend(_ctx.emit(exc.format_exception_only()))
            elif _ctx.exception_group_depth > self.max_group_depth:
                # exception group, but depth exceeds limit
                out.extend(_ctx.emit(
                    f"... (max_group_depth is {self.max_group_depth})\n"))
            else:
                # format exception group
                is_toplevel = (_ctx.exception_group_depth == 0)
                if is_toplevel:
                    _ctx.exception_group_depth += 1

                if exc.stack:
                    if is_toplevel:
                        margin = '+'
                    else:
                        margin = None
                    out.extend(_ctx.emit(
                        'Exception Group Traceback (most recent call last):\n',
                        margin_char=margin))
                    out.extend(_ctx.emit(exc.stack.format()))

                out.extend(_ctx.emit(exc.format_exception_only()))
                num_excs = len(exc.exceptions)
                if num_excs <= self.max_group_width:
                    n = num_excs
                else:
                    n = self.max_group_width + 1
                _ctx.need_close = False
                i = 0
                while i < n:
                    last_exc = (i == n - 1)
                    if last_exc:
                        # The closing frame may be added by a recursive call
                        _ctx.need_close = True
                    if self.max_group_width is not None:
                        truncated = (i >= self.max_group_width)
                    else:
                        truncated = False
                    if not truncated:
                        title = f'{i + 1}'
                    else:
                        title = '...'
                    if i == 0:
                        lead = '+-'
                    else:
                        lead = '  '
                    out.append(_ctx.indent() + lead +
                               f'+---------------- {title} ----------------\n')
                    _ctx.exception_group_depth += 1
                    if not truncated:
                        out.extend(exc.exceptions[i].format(chain=chain, _ctx=_ctx))
                    else:
                        remaining = num_excs - self.max_group_width
                        plural = 's' if remaining > 1 else ''
                        out.extend(_ctx.emit(
                            f"and {remaining} more exception{plural}\n"))

                    if last_exc and _ctx.need_close:
                        out.append(_ctx.indent() +
                                   "+------------------------------------\n")
                        _ctx.need_close = False
                    _ctx.exception_group_depth -= 1
                    i += 1

                if is_toplevel:
                    _ctx.exception_group_depth = 0
        return out

    def print(self, *, file=None, chain=True, **kwargs):
        """Print the result of self.format(chain=chain) to 'file'."""
        for line in self.format(chain=chain):
            _write(file, line)
