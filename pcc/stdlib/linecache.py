"""Cache lines from Python source files, after CPython 3.15's Lib/linecache.py.

A file is read as UTF-8 text, the default source encoding; CPython's
tokenize-based coding-cookie detection, PEP 302 loader lookups through
module globals and the interactive-code cache are not ported, so a
file that is not on disk has no lines.
"""

__all__ = ["getline", "clearcache", "checkcache", "lazycache"]


# Maps filenames to a tuple (size, mtime, lines, fullname) once loaded.
cache = {}


def clearcache():
    """Clear the cache entirely."""
    cache.clear()


def getline(filename, lineno, module_globals=None):
    """Get a line for a Python source file from the cache.
    Update the cache if it doesn't contain an entry for this file already."""
    lines = getlines(filename, module_globals)
    if 1 <= lineno <= len(lines):
        return lines[lineno - 1]
    return ''


def getlines(filename, module_globals=None):
    """Get the lines for a Python source file from the cache.
    Update the cache if it doesn't contain an entry for this file already."""
    entry = cache.get(filename, None)
    if entry is not None:
        return entry[2]
    try:
        return updatecache(filename, module_globals)
    except MemoryError:
        clearcache()
        return []


def _source_unavailable(filename):
    """Return True if the source code is unavailable for such file name."""
    return (
        not filename
        or (filename.startswith('<')
            and filename.endswith('>')
            and not filename.startswith('<frozen '))
    )


def checkcache(filename=None):
    """Discard cache entries that are out of date.
    (This is not checked upon each call!)"""
    import os

    if filename is None:
        filenames = list(cache.keys())
    else:
        filenames = [filename]
    for name in filenames:
        entry = cache.get(name, None)
        if entry is None:
            continue
        size, mtime, lines, fullname = entry
        if mtime is None:
            continue
        try:
            stat = os.stat(fullname)
        except (OSError, ValueError):
            cache.pop(name, None)
            continue
        if size != stat.st_size or mtime != stat.st_mtime:
            cache.pop(name, None)


def updatecache(filename, module_globals=None):
    """Update a cache entry and return its list of lines.
    If something's wrong, discard the cache entry and return an empty list."""
    import os
    import sys

    cache.pop(filename, None)
    if _source_unavailable(filename):
        return []
    if filename.startswith('<frozen '):
        if module_globals is None:
            return []
        fullname = module_globals.get('__file__')
        if fullname is None:
            return []
    else:
        fullname = filename
    try:
        stat = os.stat(fullname)
    except OSError:
        # Look through the module search path, which is only useful when
        # handling a relative filename.
        if os.path.isabs(filename):
            return []
        stat = None
        for dirname in sys.path:
            if not isinstance(dirname, str):
                continue
            fullname = os.path.join(dirname, filename)
            try:
                stat = os.stat(fullname)
                break
            except (OSError, ValueError):
                pass
        if stat is None:
            return []
    except ValueError:
        return []
    try:
        with open(fullname, encoding='utf-8') as fp:
            lines = fp.readlines()
    except (OSError, UnicodeDecodeError):
        return []
    if not lines:
        lines = ['\n']
    elif not lines[-1].endswith('\n'):
        lines[-1] += '\n'
    cache[filename] = (stat.st_size, stat.st_mtime, lines, fullname)
    return lines


def lazycache(filename, module_globals):
    """Seed the cache for filename with module_globals.

    No PEP 302 loader is consulted, so no lazy load is ever registered
    and the result, whether one is, is always False."""
    return False
