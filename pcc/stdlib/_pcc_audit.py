"""``sys.audit`` and ``sys.addaudithook``.

pcc lowers each ``sys`` function it supports on its own; a call of
``sys.audit`` or ``sys.addaudithook`` is a call of the function of the same
name in this module, which keeps the process's hooks as CPython's
interpreter does (Python/sysmodule.c):

- ``addaudithook(hook)`` first raises the ``sys.addaudithook`` event; when
  an existing hook raises an ``Exception``, the new hook is silently left
  out. Otherwise it is appended.
- ``audit(event, *args)`` requires a str event that encodes to UTF-8
  without a NUL, and then calls each hook in the order they were added, with
  the event and a tuple of the remaining arguments. A hook's exception
  propagates to the caller. Without hooks nothing else happens.

pcc raises no events of its own (CPython's ``open``, ``exec``, ``import``
and others): a hook sees the events a program raises with ``sys.audit``.
"""

_hooks = []


def audit(*args, **kwargs):
    if kwargs:
        raise TypeError("sys.audit() takes no keyword arguments")
    if not args:
        raise TypeError("audit expected at least 1 argument, got 0")
    event = args[0]
    if not isinstance(event, str):
        shown = "None" if event is None else type(event).__name__
        raise TypeError("audit() argument 1 must be str, not " + shown)
    # CPython hands the event to C as UTF-8, hooks or not: a surrogate
    # raises UnicodeEncodeError, then a NUL raises ValueError.
    if not event.isascii():
        event.encode("utf-8")
    if "\0" in event:
        raise ValueError("embedded null character")
    if not _hooks:
        return None
    if type(event) is not str:
        # Hooks receive the event as an exact str.
        event = str.__str__(event)
    arguments = args[1:]
    for hook in _hooks:
        hook(event, arguments)
    return None


def addaudithook(*args, **kwargs):
    given = len(args) + len(kwargs)
    if given > 1:
        raise TypeError("addaudithook() takes at most 1 argument (" + str(given) + " given)")
    if args:
        hook = args[0]
    elif "hook" in kwargs:
        hook = kwargs["hook"]
    else:
        raise TypeError("addaudithook() missing required argument 'hook' (pos 1)")
    try:
        audit("sys.addaudithook")
    except Exception:
        return None
    _hooks.append(hook)
    return None
