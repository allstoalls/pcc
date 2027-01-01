"""Builtin functions as first-class values, written in Python.

A builtin named at value position (``f = len``, ``key=len``, ``builtins.len``,
``from builtins import len``) needs a function object. Each supported builtin
has a Python wrapper below: it parses its arguments exactly as CPython's C
implementation does (Argument Clinic messages included) and then calls the
builtin directly, so the value shares the direct-call lowering's semantics.

``inject_builtin_function_values`` adds the wrappers a module references to
that module's AST. Code generation publishes a wrapper through the runtime's
process-wide builtin table, which flags it as a builtin function and keeps
one object per name: ``len is len`` across every compiled module.
"""

from __future__ import annotations

from pcc.frontends.python import py_parse as pp
from pcc.frontends.python.pipeline_profile import profile_begin, profile_end, _stream_timing_enabled
from pcc.frontends.python.replaced_builtins import live_name
from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_names, _py_ast_field_value, _py_ast_node_replace
from pcc.frontends.python.py_ast import (
    Assign, Attr, AugAssign, BoolLit, Call, ClassDef, Delete, ExprStmt, For, FuncDef,
    Global, If, Import, ImportFrom, Lambda, ListExpr, Module, Name, Subscript,
    Try, TupleExpr, While, With,
)

BUILTIN_VALUE_PREFIX = "__pcc_builtin_value_"
BUILTIN_HELPER_PREFIX = "__pcc_builtin_"
BUILTIN_SOURCE_FILE = "<pcc-builtins>"
# What a lowered async generator calls (async_generators.py).
ASYNC_GENERATOR_HELPER = BUILTIN_HELPER_PREFIX + "async_generator"
ASYNC_YIELD_HELPER = BUILTIN_HELPER_PREFIX + "async_yield"

_HELPERS = {
    "eval_explicit": \
'''def __pcc_builtin_eval_explicit(source, namespace):
    import _pcc_eval
    return _pcc_eval.run_in_namespace("eval", source, namespace)
''',
    "exec_explicit": \
'''def __pcc_builtin_exec_explicit(source, namespace):
    import _pcc_eval
    _pcc_eval.run_in_namespace("exec", source, namespace)
''',
    "exactly_one": \
'''def __pcc_builtin_exactly_one(name, args, kwargs):
    if kwargs:
        raise TypeError(name + "() takes no keyword arguments")
    if len(args) != 1:
        raise TypeError(name + "() takes exactly one argument (" + str(len(args)) + " given)")
''',
    "positional": \
'''def __pcc_builtin_positional(name, args, kwargs, low, high):
    if kwargs:
        raise TypeError(name + "() takes no keyword arguments")
    count = len(args)
    if low == high:
        if count != low:
            raise TypeError(name + " expected " + str(low) + " arguments, got " + str(count))
    elif count < low:
        noun = " argument, got " if low == 1 else " arguments, got "
        raise TypeError(name + " expected at least " + str(low) + noun + str(count))
    elif count > high:
        noun = " argument, got " if high == 1 else " arguments, got "
        raise TypeError(name + " expected at most " + str(high) + noun + str(count))
''',
    "input_fd": \
'''def __pcc_builtin_input_fd(stream, expected):
    import sys
    try:
        fd = stream.fileno()
    except:
        # input() discards every exception from fileno(), even a signal.
        return False
    # Like itertools._ssize, get the index without pulling in operator.
    # A failed fileno() selects ordinary streams. A bad return is an error.
    if type(fd) is not int:
        fd = range(fd).stop
    limit = 2147483647 if sys.platform == "win32" else sys.maxsize
    if fd > limit or fd < -limit - 1:
        raise OverflowError("Python int too large to convert to C long")
    return fd == expected
''',
    "clinic": \
'''def __pcc_builtin_clinic(name, args, kwargs, names, required, keyword_from):
    count = len(args)
    if count > len(names):
        raise TypeError(name + "() takes at most " + str(len(names)) + " arguments (" + str(count) + " given)")
    values = list(args)
    index = count
    while index < len(names):
        parameter = names[index]
        if index >= keyword_from and parameter in kwargs:
            values.append(kwargs[parameter])
        elif index < required:
            raise TypeError(name + "() missing required argument '" + parameter + "' (pos " + str(index + 1) + ")")
        else:
            values.append(None)
        index += 1
    for keyword in kwargs:
        position = -1
        index = keyword_from
        while index < len(names):
            if names[index] == keyword:
                position = index
            index += 1
        if position < 0:
            raise TypeError(name + "() got an unexpected keyword argument '" + keyword + "'")
        if position < count:
            raise TypeError("argument for " + name + "() given by name ('" + keyword + "') and position (" + str(position + 1) + ")")
    return values
''',
    # The objects that site puts in builtins: their module is imported the
    # first time a name is read.
    "site": \
'''def __pcc_builtin_site(name):
    if name == "copyright" or name == "credits" or name == "license":
        import _pcc_site_texts
        return getattr(_pcc_site_texts, name)
    import _pcc_site
    return getattr(_pcc_site, name)
''',
    "async_generator": \
'''def __pcc_builtin_async_generator(body, name):
    import _pcc_async
    return _pcc_async.async_generator(body, name)
''',
    "async_yield": \
'''def __pcc_builtin_async_yield(value):
    import _pcc_async
    return _pcc_async.Yielded(value)
''',
    "min_max": \
'''def __pcc_builtin_min_max(name, args, kwargs, want_max):
    key = None
    has_default = False
    default = None
    for keyword in kwargs:
        if keyword == "key":
            key = kwargs[keyword]
        elif keyword == "default":
            has_default = True
            default = kwargs[keyword]
        else:
            raise TypeError(name + "() got an unexpected keyword argument '" + keyword + "'")
    count = len(args)
    if count == 0:
        raise TypeError(name + " expected at least 1 argument, got 0")
    if count == 1:
        items = args[0]
    elif has_default:
        raise TypeError("Cannot specify a default for " + name + "() with multiple positional arguments")
    else:
        items = args
    found = False
    best = None
    best_key = None
    for item in items:
        item_key = item if key is None else key(item)
        if not found:
            found = True
            best = item
            best_key = item_key
        elif want_max:
            if item_key > best_key:
                best = item
                best_key = item_key
        elif item_key < best_key:
            best = item
            best_key = item_key
    if not found:
        if has_default:
            return default
        raise ValueError(name + "() iterable argument is empty")
    return best
''',
}


def _fixed(name, parameters, statement="return "):
    """A builtin of a fixed argument count.

    Its positional-only formals are CPython's, so a call of the value needs
    no argument tuple or keyword dict; the runtime words the TypeError of a
    call that does not bind (py_func.py, _builtin_signature_error).
    """
    return ((), "def " + BUILTIN_VALUE_PREFIX + name + "(" + parameters + ", /):\n"
                "    " + statement + name + "(" + parameters + ")\n")


def _positional(name, low, high, bodies):
    lines = ["def " + BUILTIN_VALUE_PREFIX + name + "(*args, **kwargs):\n",
             "    __pcc_builtin_positional(\"" + name + "\", args, kwargs, "
             + str(low) + ", " + str(high) + ")\n"]
    for count in range(low, high + 1):
        call = bodies[count]
        if count == high:
            lines.append("    " + call + "\n")
        else:
            lines.append("    if len(args) == " + str(count) + ":\n")
            lines.append("        " + call + "\n")
    return (("positional",), "".join(lines))


def _no_frame(name):
    """The body of a call that would read the caller's locals: a wrapper has
    no way to them."""
    return ("raise NotImplementedError(\"" + name + "() called through a value cannot read"
            " the caller's locals\")")


_SOURCES = {
    "dir": _positional("dir", 0, 1, {0: _no_frame("dir"), 1: "return dir(args[0])"}),
    # Each module has its own wrapper, so this is the module that names it.
    "globals": ((),
                "def " + BUILTIN_VALUE_PREFIX + "globals(*args, **kwargs):\n"
                "    if kwargs:\n"
                "        raise TypeError(\"globals() takes no keyword arguments\")\n"
                "    if args:\n"
                "        raise TypeError(\"globals() takes no arguments (\" + str(len(args)) + \" given)\")\n"
                "    return globals()\n"),
    # Only a module that the program holds can be imported.
    "__import__": ((),
                   # The name is apart from its arguments here and below, so that
                   # pcc.driver.source_closure does not take the text for an
                   # import that the compiler computes.
                   "def " + BUILTIN_VALUE_PREFIX + "__import__" "(name, globals=None, locals=None, fromlist=(), level=0):\n"
                   "    return __import__" "(name, globals, locals, fromlist, level)\n"),
    "locals": ((),
               "def " + BUILTIN_VALUE_PREFIX + "locals(*args, **kwargs):\n"
               "    " + _no_frame("locals") + "\n"),
    "vars": _positional("vars", 0, 1, {0: _no_frame("vars"), 1: "return vars(args[0])"}),
    "breakpoint": ((),
                   "def " + BUILTIN_VALUE_PREFIX + "breakpoint(*args, **kws):\n"
                   "    import sys\n"
                   "    hook = getattr(sys, \"breakpointhook\", None)\n"
                   "    if hook is None:\n"
                   "        raise RuntimeError(\"lost sys.breakpointhook\")\n"
                   "    return hook(*args, **kws)\n"),
    "abs": _fixed("abs", "number"),
    "all": _fixed("all", "iterable"),
    "any": _fixed("any", "iterable"),
    "ascii": _fixed("ascii", "obj"),
    "bin": _fixed("bin", "integer"),
    "callable": _fixed("callable", "obj"),
    "chr": _fixed("chr", "i"),
    "hash": _fixed("hash", "obj"),
    "hex": _fixed("hex", "integer"),
    "id": _fixed("id", "obj"),
    "len": _fixed("len", "obj"),
    "oct": _fixed("oct", "integer"),
    "ord": _fixed("ord", "character"),
    "repr": _fixed("repr", "obj"),
    "delattr": _fixed("delattr", "obj, name", ""),
    "divmod": _fixed("divmod", "x, y"),
    "format": _positional("format", 1, 2, {1: "return format(args[0])",
                                            2: "return format(args[0], args[1])"}),
    "getattr": _positional("getattr", 2, 3, {2: "return getattr(args[0], args[1])",
                                              3: "return getattr(args[0], args[1], args[2])"}),
    "hasattr": _fixed("hasattr", "obj, name"),
    # The text streams do the work, but a program that has imported readline
    # edits the line on a terminal.
    "input": (("positional", "input_fd"), "def " + BUILTIN_VALUE_PREFIX + r'''input(*args, **kwargs):
    import sys
    if kwargs or len(args) > 1:
        __pcc_builtin_positional("input", args, kwargs, 0, 1)
    try:
        source = sys.stdin
    except AttributeError:
        source = None
    if source is None:
        raise RuntimeError("lost sys.stdin")
    try:
        output = sys.stdout
    except AttributeError:
        output = None
    if output is None:
        raise RuntimeError("lost sys.stdout")
    try:
        error = sys.stderr
    except AttributeError:
        error = None
    if error is None:
        raise RuntimeError("lost sys.stderr")
    try:
        error.flush()
    except BaseException:
        pass
    if (__pcc_builtin_input_fd(source, 0) and sys.__stdin__.isatty()
            and __pcc_builtin_input_fd(output, 1) and sys.__stdout__.isatty()):
        editor = sys.modules.get("readline")
        if editor is not None:
            line = editor._input(source, output, args)
            if line is not None:
                return line
    if args:
        output.write(str(args[0]))
    try:
        output.flush()
    except BaseException:
        pass
    line = source.readline()
    kind = type(line)
    if kind is str:
        if not line:
            raise EOFError("EOF when reading a line")
        return line.removesuffix("\n")
    if issubclass(kind, str):
        data = str.__str__(line)
        end = "\n"
    elif issubclass(kind, bytes):
        data = line if kind is bytes else bytes.__getitem__(line, slice(None))
        end = 10
    else:
        raise TypeError(type(source).__name__ + ".readline() must return a str, not " + kind.__name__)
    if not data:
        raise EOFError("EOF when reading a line")
    if data[-1] == end:
        return data[:-1]
    return line
'''),
    "isinstance": _fixed("isinstance", "obj, class_or_tuple"),
    "issubclass": _fixed("issubclass", "cls, class_or_tuple"),
    "iter": _positional("iter", 1, 2, {1: "return iter(args[0])", 2: "return iter(args[0], args[1])"}),
    "next": _positional("next", 1, 2, {1: "return next(args[0])", 2: "return next(args[0], args[1])"}),
    "setattr": _fixed("setattr", "obj, name, value", ""),
    "max": (("min_max",),
            "def " + BUILTIN_VALUE_PREFIX + "max(*args, **kwargs):\n"
            "    return __pcc_builtin_min_max(\"max\", args, kwargs, True)\n"),
    "min": (("min_max",),
            "def " + BUILTIN_VALUE_PREFIX + "min(*args, **kwargs):\n"
            "    return __pcc_builtin_min_max(\"min\", args, kwargs, False)\n"),
    "pow": (("clinic",),
            "def " + BUILTIN_VALUE_PREFIX + "pow(*args, **kwargs):\n"
            "    values = __pcc_builtin_clinic(\"pow\", args, kwargs, (\"base\", \"exp\", \"mod\"), 2, 0)\n"
            "    return pow(values[0], values[1], values[2])\n"),
    "round": (("clinic",),
              "def " + BUILTIN_VALUE_PREFIX + "round(*args, **kwargs):\n"
              "    values = __pcc_builtin_clinic(\"round\", args, kwargs, (\"number\", \"ndigits\"), 1, 0)\n"
              "    if values[1] is None:\n"
              "        return round(values[0])\n"
              "    return round(values[0], values[1])\n"),
    # The builtin binder supplies the same integer zero as sum(iterable)
    # and diagnoses invalid calls before touching the iterable.
    "sum": ((),
            "def " + BUILTIN_VALUE_PREFIX + "sum(iterable, /, start=0):\n"
            "    return sum(iterable, start)\n"),
    "aiter": (("exactly_one",),
              "def " + BUILTIN_VALUE_PREFIX + "aiter(*args, **kwargs):\n"
              "    __pcc_builtin_exactly_one(\"aiter\", args, kwargs)\n"
              "    import _pcc_async\n"
              "    return _pcc_async.aiter(args[0])\n"),
    "anext": (("positional",),
              "def " + BUILTIN_VALUE_PREFIX + "anext(*args, **kwargs):\n"
              "    __pcc_builtin_positional(\"anext\", args, kwargs, 1, 2)\n"
              "    import _pcc_async\n"
              "    waited = _pcc_async.anext(args[0])\n"
              "    if len(args) == 1:\n"
              "        return waited\n"
              "    return _pcc_async.anext_or_default(waited, args[1])\n"),
    # Their module parses and runs source text; see _pcc_eval.
    "compile": ((),
                "def " + BUILTIN_VALUE_PREFIX + "compile(*args, **kwargs):\n"
                "    import _pcc_eval\n"
                "    return _pcc_eval.run_compile(args, kwargs)\n"),
    "eval": (("eval_explicit",),
             "def " + BUILTIN_VALUE_PREFIX + "eval(*args, **kwargs):\n"
             "    import _pcc_eval\n"
             "    return _pcc_eval.run_eval(args, kwargs)\n"),
    "exec": (("exec_explicit",),
             "def " + BUILTIN_VALUE_PREFIX + "exec(*args, **kwargs):\n"
             "    import _pcc_eval\n"
             "    _pcc_eval.run_exec(args, kwargs)\n"),
    # The eight-argument call is the direct lowering's complete form.
    "open": (("clinic",),
             "def " + BUILTIN_VALUE_PREFIX + "open(*args, **kwargs):\n"
             "    values = __pcc_builtin_clinic(\"open\", args, kwargs, (\"file\", \"mode\", \"buffering\","
             " \"encoding\", \"errors\", \"newline\", \"closefd\", \"opener\"), 1, 0)\n"
             "    count = len(args)\n"
             "    mode = values[1] if count > 1 or \"mode\" in kwargs else \"r\"\n"
             "    buffering = values[2] if count > 2 or \"buffering\" in kwargs else -1\n"
             "    closefd = values[6] if count > 6 or \"closefd\" in kwargs else True\n"
             "    return open(values[0], mode, buffering, values[3], values[4], values[5], closefd, values[7])\n"),
    "print": ((),
              "def " + BUILTIN_VALUE_PREFIX + "print(*args, **kwargs):\n"
              "    sep = None\n"
              "    end = None\n"
              "    file = None\n"
              "    flush = False\n"
              "    for keyword in kwargs:\n"
              "        if keyword == \"sep\":\n"
              "            sep = kwargs[keyword]\n"
              "        elif keyword == \"end\":\n"
              "            end = kwargs[keyword]\n"
              "        elif keyword == \"file\":\n"
              "            file = kwargs[keyword]\n"
              "        elif keyword == \"flush\":\n"
              "            flush = kwargs[keyword]\n"
              "        else:\n"
              "            raise TypeError(\"print() got an unexpected keyword argument '\" + keyword + \"'\")\n"
              "    print(*args, sep=sep, end=end, file=file, flush=flush)\n"),
    "sorted": ((),
               "def " + BUILTIN_VALUE_PREFIX + "sorted(*args, **kwargs):\n"
               "    if len(args) != 1:\n"
               "        raise TypeError(\"sorted expected 1 argument, got \" + str(len(args)))\n"
               "    result = list(args[0])\n"
               "    key = None\n"
               "    reverse = False\n"
               "    for keyword in kwargs:\n"
               "        if keyword == \"key\":\n"
               "            key = kwargs[keyword]\n"
               "        elif keyword == \"reverse\":\n"
               "            reverse = kwargs[keyword]\n"
               "        else:\n"
               "            raise TypeError(\"sort() got an unexpected keyword argument '\" + keyword + \"'\")\n"
               "    result.sort(key=key, reverse=reverse)\n"
               "    return result\n"),
}


# The builtins site adds and the module of each: the "site" helper reads them.
SITE_BUILTIN_MODULES = {
    "copyright": "_pcc_site_texts",
    "credits": "_pcc_site_texts",
    "exit": "_pcc_site",
    "help": "_pcc_site",
    "license": "_pcc_site_texts",
    "quit": "_pcc_site",
}
SITE_BUILTIN_NAMES = tuple(SITE_BUILTIN_MODULES)
# What a call of one of them imports. A program that may call it links that.
SITE_BUILTIN_CALL_MODULES = {
    "copyright": "_pyrepl.pager",
    "credits": "_pyrepl.pager",
    "help": "pydoc",
    "license": "_pyrepl.pager",
}

# The builtin classes that are written in Python and the module of each: a
# module that names one without binding it imports it from there.
PYTHON_BUILTIN_CLASSES = {
    "BaseExceptionGroup": "_pcc_exception_groups",
    "ExceptionGroup": "_pcc_exception_groups",
    "ImportCycleError": "_pcc_rare_exceptions",
    "PythonFinalizationError": "_pcc_rare_exceptions",
    "_IncompleteInputError": "_pcc_incomplete",
    "frozendict": "_pcc_frozendict",
    "sentinel": "_pcc_sentinel",
}

# ``sys.exit`` as a value: a builtin function of module sys that parses
# its arguments as CPython's sys_exit does.
SYS_EXIT_VALUE = BUILTIN_VALUE_PREFIX + "sys_exit"
_SYS_EXIT_SOURCE = (
    "def " + SYS_EXIT_VALUE + "(*args, **kwargs):\n"
    "    if kwargs:\n"
    "        raise TypeError(\"sys.exit() takes no keyword arguments\")\n"
    "    if len(args) > 1:\n"
    "        raise TypeError(\"exit expected at most 1 argument, got \" + str(len(args)))\n"
    "    raise SystemExit(*args)\n"
)


def builtin_function_value_names() -> frozenset:
    """Builtin functions that have a first-class value wrapper."""
    return frozenset(_SOURCES)


def builtin_function_value_name_exists(name: str) -> bool:
    """Query the live string-keyed wrapper registry without a snapshot."""
    if type(name) is str and type(_SOURCES) is dict:
        return name in _SOURCES
    return name in builtin_function_value_names()


# Keywords a builtin's direct call lowering parses itself. Any other keyword,
# and a * or ** argument (print parses its own *args), takes the wrapper.
_DIRECT_CALL_KEYWORDS = {
    "open": ("encoding", "errors", "newline"),
    "print": ("sep", "end", "file", "flush"),
    "sorted": ("key", "reverse"),
}
_UNPACK_MARKERS = ("*", "__starred__", "**")
# Builtins without a direct lowering: every call runs the wrapper.
_WRAPPER_ONLY = ("compile", "eval", "exec", "input", "aiter", "breakpoint")


def builtin_call_needs_wrapper(name: str, call: Call) -> bool:
    """Whether a call of builtin ``name`` runs its Python wrapper.

    The wrapper parses arguments as CPython's C implementation does; it
    takes every shape the builtin's direct lowering does not parse.
    """
    if name not in _SOURCES:
        return False
    if name in _WRAPPER_ONLY:
        return True
    for argument in call.args:
        if (isinstance(argument, Call) and isinstance(argument.func, Name)
                and argument.func.ident in _UNPACK_MARKERS):
            if name != "print" or argument.func.ident == "**":
                return True
    if name == "anext" and len(call.args) != 1:
        # anext(iterator, default) wraps the awaitable, even when default is None.
        return True
    if name == "open" and len(call.args) not in (1, 2):
        return True
    allowed = _DIRECT_CALL_KEYWORDS.get(name, ())
    keywords = [keyword for keyword, _value in call.kwargs]
    for keyword, value in call.kwargs:
        if keyword not in allowed:
            return True
        # print drops a bool-literal flush (it always flushes); a computed
        # flush is evaluated by the wrapper, or by the file-stream path.
        if (name == "print" and keyword == "flush" and "file" not in keywords
                and not isinstance(value, BoolLit)):
            return True
    return False


def _referenced_assignment_target_values(target, found: set) -> None:
    """Collect reads needed to assign, not the names being bound."""
    if isinstance(target, Name):
        return
    if isinstance(target, (TupleExpr, ListExpr)):
        for item in target.elems:
            _referenced_assignment_target_values(item, found)
        return
    if isinstance(target, Attr):
        _referenced_builtin_values(target.obj, found)
        return
    if isinstance(target, Subscript):
        _referenced_builtin_values(target.obj, found)
        _referenced_builtin_values(target.idx, found)
        return
    if isinstance(target, Call) and isinstance(target.func, Name):
        if target.func.ident in ("*", "__starred__") and len(target.args) == 1:
            _referenced_assignment_target_values(target.args[0], found)
            return
        if target.func.ident in ("_walrus", "__walrus__") and len(target.args) == 2:
            # A nested walrus in target position encodes a chained assignment:
            # both operands are destinations for the enclosing value.
            for item in target.args:
                _referenced_assignment_target_values(item, found)
            return
    # Keep unknown target shapes conservative rather than losing a read.
    _referenced_builtin_values(target, found)


def _referenced_builtin_values(node, found: set) -> None:
    """Collect builtin names at value position: every Name except a call's
    own callee, ``builtins.<name>`` attributes and ``from builtins import``;
    a call shape only the wrapper parses also needs the wrapper."""
    if isinstance(node, Name):
        name = live_name(node.ident) or node.ident
        if name in _SOURCES or name in SITE_BUILTIN_NAMES or name in PYTHON_BUILTIN_CLASSES:
            found.add(name)
        return
    if isinstance(node, Attr):
        obj = node.obj
        if isinstance(obj, Name) and obj.ident == "builtins" and node.name in _SOURCES:
            found.add(node.name)
        if isinstance(obj, Name) and obj.ident == "sys" and node.name == "exit":
            found.add(SYS_EXIT_VALUE)
    if isinstance(node, ImportFrom):
        if node.module == "builtins":
            for attr_name, _as_name in node.names:
                if attr_name in _SOURCES:
                    found.add(attr_name)
        if node.module == "sys":
            for attr_name, _as_name in node.names:
                if attr_name == "exit":
                    found.add(SYS_EXIT_VALUE)
        return
    if isinstance(node, Assign):
        for target in node.targets:
            _referenced_assignment_target_values(target, found)
        _referenced_builtin_values(node.value, found)
        _referenced_builtin_values(node.annotation, found)
        return
    if isinstance(node, Call):
        if (
            isinstance(node.func, Name)
            and node.func.ident in ("_walrus", "__walrus__")
            and len(node.args) == 2
        ):
            _referenced_assignment_target_values(node.args[0], found)
            _referenced_builtin_values(node.args[1], found)
            for _keyword, value in node.kwargs:
                _referenced_builtin_values(value, found)
            return
        func = node.func
        if not isinstance(func, Name):
            # ``sys.exit(code)`` has its own lowering: only a value needs
            # the function.
            if not (isinstance(func, Attr) and isinstance(func.obj, Name)
                    and func.obj.ident == "sys" and func.name == "exit"):
                _referenced_builtin_values(func, found)
        elif live_name(func.ident):
            _referenced_builtin_values(func, found)
        elif builtin_call_needs_wrapper(func.ident, node):
            found.add(func.ident)
        elif func.ident in SITE_BUILTIN_NAMES or func.ident in PYTHON_BUILTIN_CLASSES:
            found.add(func.ident)
        for argument in node.args:
            _referenced_builtin_values(argument, found)
        for _keyword, value in node.kwargs:
            _referenced_builtin_values(value, found)
        return
    if isinstance(node, (list, tuple)):
        for item in node:
            _referenced_builtin_values(item, found)
        return
    # Primitive leaves have no fields. (None must be skipped explicitly: its
    # class name matches the ``NoneType`` type node's closed-world kind.)
    if node is None or isinstance(node, (str, int, float, bool)):
        return
    if isinstance(node, ClassDef) and _may_have_prepared_namespace(node):
        _class_scope_builtins(node, found)
    for field in _py_ast_field_names(node):
        if field in ("span", "ty"):
            continue
        _referenced_builtin_values(_py_ast_field_value(node, field, None), found)


def _may_have_prepared_namespace(node: ClassDef) -> bool:
    """Whether a metaclass, named here or brought by a base, may give the
    class body a mapping of its own from ``__prepare__``."""
    from pcc.frontends.python.codegen.builtin_exceptions import builtin_exc_tag_or_missing

    for keyword, value in node.keywords:
        if keyword == "**" or keyword == "metaclass" and not (
                isinstance(value, Name) and value.ident == "ABCMeta"
                or isinstance(value, Attr) and value.name == "ABCMeta"):
            return True
    for base in node.bases:
        if not isinstance(base, Name) or base.ident != "object" and builtin_exc_tag_or_missing(base.ident) < 0:
            return True
    return False


def _class_scope_builtins(node: ClassDef, found: set) -> None:
    """Collect every builtin the class body reads, a call's callee too: a
    mapping from ``__prepare__`` is asked for the name first, so the call
    goes through the value that the lookup finds."""
    from pcc.frontends.python.class_body_statements import class_scope_reads, is_run_function

    names = list(class_scope_reads(node.body))
    for statement in node.body:
        if isinstance(statement, FuncDef) and is_run_function(statement):
            names.extend(class_scope_reads(statement.body))
    for name in names:
        if name in _SOURCES and name not in _WRAPPER_ONLY:
            found.add(name)


def _target_names(target, names: set) -> None:
    """Add the names an assignment or deletion target binds."""
    if isinstance(target, Name):
        names.add(target.ident)
    elif isinstance(target, (TupleExpr, ListExpr)):
        for item in target.elems:
            _target_names(item, names)
    elif (isinstance(target, Call) and isinstance(target.func, Name)
            and target.func.ident in ("*", "__starred__", "_walrus", "__walrus__")):
        for item in target.args:
            _target_names(item, names)


def _global_names(body, names: set) -> None:
    """Add the names ``global`` statements in ``body`` declare, nested
    blocks and functions included."""
    for node in body:
        if isinstance(node, Global):
            for name in node.names:
                names.add(name)
        elif isinstance(node, (FuncDef, ClassDef)):
            _global_names(node.body, names)
        elif isinstance(node, (For, If, While)):
            _global_names(node.body, names)
            _global_names(node.else_body, names)
        elif isinstance(node, Try):
            _global_names(node.body, names)
            for handler in node.handlers:
                _global_names(handler.body, names)
            _global_names(node.else_body, names)
            _global_names(node.finally_body, names)
        elif isinstance(node, With):
            _global_names(node.body, names)


def global_names(body, names: set) -> None:
    """Add the names the ``global`` statements in ``body`` declare."""
    _global_names(body, names)


def _module_bound_names(body, names: set) -> None:
    """Add the names ``body`` binds in the module namespace.

    While a module global is bound it hides the builtin of the same name,
    and a read falls back to the builtin only while it is unbound (Language
    Reference 4.2.2). Function bodies bind module names through ``global``.
    """
    for node in body:
        if isinstance(node, (FuncDef, ClassDef)):
            names.add(node.source_name or node.name)
            _global_names(node.body, names)
        elif isinstance(node, Assign):
            for target in node.targets:
                _target_names(target, names)
        elif isinstance(node, AugAssign):
            _target_names(node.target, names)
        elif isinstance(node, Delete):
            for target in node.targets:
                _target_names(target, names)
        elif isinstance(node, Import):
            for module_name, alias in node.names:
                names.add(alias or module_name.split(".")[0])
        elif isinstance(node, ImportFrom):
            for attr_name, alias in node.names:
                if attr_name != "*":
                    names.add(alias or attr_name)
        elif isinstance(node, For):
            _target_names(node.target, names)
            _module_bound_names(node.body, names)
            _module_bound_names(node.else_body, names)
        elif isinstance(node, (If, While)):
            _module_bound_names(node.body, names)
            _module_bound_names(node.else_body, names)
        elif isinstance(node, Try):
            _module_bound_names(node.body, names)
            for handler in node.handlers:
                if handler.name:
                    names.add(handler.name)
                _module_bound_names(handler.body, names)
            _module_bound_names(node.else_body, names)
            _module_bound_names(node.finally_body, names)
        elif isinstance(node, With):
            for _context, target in node.items:
                if target is not None:
                    _target_names(target, names)
            _module_bound_names(node.body, names)



def _walrus_target_names(node, names: set) -> None:
    """Add the names ``:=`` binds in the scope that runs ``node``.

    The lift spells a chained assignment (``a = b = value``) the same way.
    A function, class or lambda body runs in a scope of its own.
    """
    if isinstance(node, (list, tuple)):
        for item in node:
            _walrus_target_names(item, names)
        return
    # None must be skipped explicitly: its class name matches the
    # ``NoneType`` type node's closed-world kind.
    if node is None or isinstance(node, (str, int, float, bool)):
        return
    if (
        isinstance(node, Call)
        and isinstance(node.func, Name)
        and node.func.ident in ("_walrus", "__walrus__")
        and len(node.args) == 2
    ):
        _target_names(node.args[0], names)
    own_scope = isinstance(node, (FuncDef, ClassDef, Lambda))
    for field in _py_ast_field_names(node):
        if field in ("span", "ty") or (own_scope and field == "body"):
            continue
        _walrus_target_names(_py_ast_field_value(node, field, None), names)


def walrus_target_names(node) -> set:
    """The names the ``:=`` expressions of ``node`` bind in its scope.

    A comprehension's ``:=`` binds in the scope that contains the
    comprehension (PEP 572), so at module level it binds a module global.
    """
    names: set = set()
    _walrus_target_names(node, names)
    return names


def module_bound_names(body) -> set:
    """The names a module's statements ``body`` bind in its namespace.

    While such a binding is unbound, a read of its name falls back to the
    builtin of the same name (Language Reference 4.2.2).
    """
    names: set = set()
    _module_bound_names(body, names)
    _walrus_target_names(body, names)
    return names


def star_import_modules(body) -> list:
    """The modules whose names the module's statements ``body`` import with
    ``*``; a relative one is ``""``."""
    modules: list = []
    _star_import_modules(body, modules)
    return modules


def _star_import_modules(body, modules: list) -> None:
    for node in body:
        if isinstance(node, ImportFrom):
            for attr_name, _alias in node.names:
                if attr_name == "*":
                    modules.append("" if node.level else node.module)
        elif isinstance(node, (If, For, While)):
            _star_import_modules(node.body, modules)
            _star_import_modules(node.else_body, modules)
        elif isinstance(node, With):
            _star_import_modules(node.body, modules)
        elif isinstance(node, Try):
            _star_import_modules(node.body, modules)
            for handler in node.handlers:
                _star_import_modules(handler.body, modules)
            _star_import_modules(node.else_body, modules)
            _star_import_modules(node.finally_body, modules)


def _binds_here(statement) -> set:
    """The names ``statement`` of a class body always binds in the class."""
    names: set = set()
    if isinstance(statement, Assign):
        if statement.has_value:
            for target in statement.targets:
                _target_names(target, names)
    elif isinstance(statement, (FuncDef, ClassDef, Import, ImportFrom)):
        _module_bound_names((statement,), names)
    return names


def _reads_global(node, name: str) -> bool:
    """Whether ``node`` reads ``name`` where no scope around the read binds it.

    A comprehension's own target counts as a read: the module then imports a
    builtin that it does not use, and nothing else changes.
    """
    if isinstance(node, (list, tuple)):
        for item in node:
            if _reads_global(item, name):
                return True
        return False
    if node is None or isinstance(node, (str, int, float, bool)):
        return False
    if isinstance(node, Name):
        return node.ident == name
    if isinstance(node, Assign):
        for target in node.targets:
            found: set = set()
            _target_names(target, found)
            if name not in found and _reads_global(target, name):
                return True
        return _reads_global(node.value, name) or _reads_global(node.annotation, name)
    if isinstance(node, ClassDef):
        if (_reads_global(node.decorators, name) or _reads_global(node.bases, name)
                or _reads_global(node.keywords, name)):
            return True
        bound = False
        for statement in node.body:
            if isinstance(statement, FuncDef):
                if (not bound and _header_reads_global(statement, name)) or _body_reads_global(statement, name):
                    return True
            elif (not bound or isinstance(statement, ClassDef)) and _reads_global(statement, name):
                return True
            elif bound and _nested_scope_reads_global(statement, name):
                return True
            if isinstance(statement, ExprStmt):
                # A call that runs a compound statement or a ``del`` of the
                # body, which may unbind the name.
                bound = False
            elif name in _binds_here(statement):
                bound = True
        return False
    if isinstance(node, FuncDef):
        return _header_reads_global(node, name) or _body_reads_global(node, name)
    if isinstance(node, Lambda):
        for parameter in node.params:
            if _reads_global(parameter.default, name):
                return True
        for parameter in node.params:
            if parameter.name == name:
                return False
        return _reads_global(node.body, name)
    for field in _py_ast_field_names(node):
        if field not in ("span", "ty") and _reads_global(_py_ast_field_value(node, field, None), name):
            return True
    return False


def _header_reads_global(node: FuncDef, name: str) -> bool:
    """The same for what a definition evaluates in the scope that holds it."""
    if _reads_global(node.decorators, name) or _reads_global(node.return_ty, name):
        return True
    for parameter in node.args:
        if _reads_global(parameter.default, name) or _reads_global(parameter.annotation, name):
            return True
    return False


def _body_reads_global(node: FuncDef, name: str) -> bool:
    declared: set = set()
    for statement in node.body:
        if isinstance(statement, Global):
            declared.update(statement.names)
    if name not in declared:
        for parameter in node.args:
            if parameter.name == name:
                return False
        if name in module_bound_names(node.body):
            return False
    return _reads_global(node.body, name)


def _nested_scope_reads_global(node, name: str) -> bool:
    """Whether a lambda or a comprehension in ``node``, a statement of a class
    body, reads ``name``: the names of the class are not visible there."""
    from pcc.frontends.python.class_body_statements import nested_scope_reads

    return len(nested_scope_reads(node, {name})) > 0


_PARSED: dict = {}


def _parse_function(name: str, source: str) -> FuncDef:
    cached = _PARSED.get(name)
    if cached is not None:
        return cached
    from pcc.frontends.python.py_lift import lift_module

    module = lift_module(pp.parse(source, filename=BUILTIN_SOURCE_FILE), BUILTIN_SOURCE_FILE, "builtins")
    function = module.body[0]
    if isinstance(function, FuncDef):
        _PARSED[name] = function
        return function
    raise TypeError("builtin function source must start with a function definition")


def builtin_helper_definition(name: str) -> FuncDef:
    """The definition of the helper function ``name``, prefix included."""
    return _parse_function(name, _HELPERS[name[len(BUILTIN_HELPER_PREFIX):]])


_RAW_MODULE_DIRECTIVES = ("__pcc_freestanding__", "__pcc_runtime_port__")


def declares_raw_module(module: Module) -> bool:
    """Freestanding and runtime-port modules have no Python builtins."""
    for stmt in module.body:
        if (
            isinstance(stmt, Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], Name)
            and stmt.targets[0].ident in _RAW_MODULE_DIRECTIVES
        ):
            return True
    return False


def _sys_aliases(node, aliases: set) -> None:
    """Add the names ``import sys as name`` binds anywhere in ``node``."""
    if isinstance(node, (list, tuple)):
        for item in node:
            _sys_aliases(item, aliases)
        return
    if node is None or isinstance(node, (str, int, float, bool)):
        return
    if isinstance(node, Import):
        for module_name, alias in node.names:
            if module_name == "sys" and alias:
                aliases.add(alias)
        return
    for field in _py_ast_field_names(node):
        if field in ("span", "ty"):
            continue
        _sys_aliases(_py_ast_field_value(node, field, None), aliases)


def _names_attribute_of(node, owners: set, attribute: str) -> bool:
    """Whether ``node`` contains ``owner.attribute`` for a name in ``owners``."""
    if isinstance(node, (list, tuple)):
        for item in node:
            if _names_attribute_of(item, owners, attribute):
                return True
        return False
    if node is None or isinstance(node, (str, int, float, bool)):
        return False
    if (isinstance(node, Attr) and node.name == attribute
            and isinstance(node.obj, Name) and node.obj.ident in owners):
        return True
    for field in _py_ast_field_names(node):
        if field in ("span", "ty"):
            continue
        if _names_attribute_of(_py_ast_field_value(node, field, None), owners, attribute):
            return True
    return False


def _reads_aliased_sys_exit(body) -> bool:
    """Whether ``body`` names ``exit`` of sys imported under another name
    (``import sys as s; f = s.exit``). A direct call does not need the
    function value, but injecting it for one is harmless."""
    aliases: set = set()
    _sys_aliases(body, aliases)
    if not aliases:
        return False
    return _names_attribute_of(body, aliases, "exit")


def inject_builtin_function_values(module: Module) -> Module:
    """Add the wrapper (and helper) definitions ``module`` references."""
    timing = _stream_timing_enabled()
    if timing:
        started = profile_begin(None)
    raw_module = declares_raw_module(module)
    if timing:
        profile_end(None, "lift_builtin_raw_check", started, None)
    if raw_module:
        return module
    found: set = set()
    if timing:
        started = profile_begin(None)
    _referenced_builtin_values(module.body, found)
    if SYS_EXIT_VALUE not in found and _reads_aliased_sys_exit(module.body):
        found.add(SYS_EXIT_VALUE)
    # A builtin whose name the module binds is the fallback of every read
    # of that name while the binding is unbound, its calls included.
    for name in module_bound_names(module.body):
        # Unlike directly lowered calls, every read and call of these
        # names was already visited above. A declaration alone needs no
        # wrapper that would import another module.
        if name in _WRAPPER_ONLY:
            continue
        if name in _SOURCES or name in SITE_BUILTIN_NAMES:
            found.add(name)
    imports: list = []
    for name in sorted(PYTHON_BUILTIN_CLASSES):
        if name in found:
            found.discard(name)
            if name not in module_bound_names(module.body) and _reads_global(module.body, name):
                imports.append(ImportFrom(
                    module.body[0].span, PYTHON_BUILTIN_CLASSES[name], ((name, None),)))
    for name in SITE_BUILTIN_NAMES:
        # The module that defines the object is where the helper reads it.
        if module.name == SITE_BUILTIN_MODULES[name]:
            found.discard(name)
    if timing:
        profile_end(None, "lift_builtin_discovery", started, None)
    if not found and not imports:
        return module
    if timing:
        started = profile_begin(None)
    helpers: list = []
    wrappers: list = []
    for name in SITE_BUILTIN_NAMES:
        if name in found:
            found.discard(name)
            if "site" not in helpers:
                helpers.append("site")
    if SYS_EXIT_VALUE in found:
        found.discard(SYS_EXIT_VALUE)
        wrappers.append(_parse_function(SYS_EXIT_VALUE, _SYS_EXIT_SOURCE))
    for name in sorted(found):
        depends, source = _SOURCES[name]
        for helper in depends:
            if helper not in helpers:
                helpers.append(helper)
        wrappers.append(_parse_function(BUILTIN_VALUE_PREFIX + name, source))
    definitions = [_parse_function(BUILTIN_HELPER_PREFIX + helper, _HELPERS[helper]) for helper in helpers]
    result = _py_ast_node_replace(module, {"body": tuple(definitions) + tuple(wrappers) + tuple(imports) + tuple(module.body)})
    if timing:
        profile_end(None, "lift_builtin_injection", started, None)
    return result
