"""Ordinary ``shutil`` provider over the owned ``os`` provider.

The compiler's builtin dispatch owns ``rmtree(path[, ignore_errors])`` and
``which(cmd[, path=])``; the copy family and ``move`` are compiled from this
source. Interpreted source use follows the host ``shutil`` module, as the
``os`` provider does.

Differences from CPython, all in metadata the owned ``os`` provider cannot
yet reach: ``copystat`` copies neither extended attributes (Linux) nor BSD
file flags (``st_flags`` on Darwin), and does not change the mode of a
symbolic link itself (Darwin's ``lchmod``). ``sys.audit`` events are not
raised.
"""

from __future__ import annotations

import fnmatch as _fnmatch
import os as _native_os
import shutil as _native_shutil
import sys as _native_sys

_WINDOWS = _native_sys.platform == "win32"
COPY_BUFSIZE = 1024 * 1024 if _WINDOWS else 256 * 1024

# stat.S_IFMT, S_IFDIR, S_IFLNK, S_IFIFO and the immutable flags.
_S_IFMT = 0o170000
_S_IFDIR = 0o040000
_S_IFLNK = 0o120000
_S_IFIFO = 0o010000
_UF_IMMUTABLE = 0x00000002
_SF_IMMUTABLE = 0x00020000


class Error(OSError):
    pass


class SameFileError(Error):
    """Raised when source and destination are the same file."""


class SpecialFileError(OSError):
    """Raised when trying to do a kind of operation (e.g. copying) which is
    not supported on a special file (e.g. a named pipe)"""


def _hosted():
    return _native_sys.implementation.name != "pcc"


def copyfileobj(fsrc, fdst, length=0):
    """copy data from file-like object fsrc to file-like object fdst"""
    if _hosted():
        return _native_shutil.copyfileobj(fsrc, fdst, length)
    if not length:
        length = COPY_BUFSIZE
    while True:
        buf = fsrc.read(length)
        if not buf:
            break
        fdst.write(buf)


def _samefile(src, dst):
    try:
        first = _native_os.stat(src)
        second = _native_os.stat(dst)
    except OSError:
        return False
    return first.st_ino == second.st_ino and first.st_dev == second.st_dev


def _islink(path):
    return _native_os.path.islink(path)


def copyfile(src, dst, *, follow_symlinks=True):
    """Copy data from src to dst in the most efficient way possible.

    If follow_symlinks is not set and src is a symbolic link, a new
    symlink will be created instead of copying the file it points to.

    """
    if _hosted():
        return _native_shutil.copyfile(src, dst, follow_symlinks=follow_symlinks)
    if _samefile(src, dst):
        raise SameFileError("{!r} and {!r} are the same file".format(src, dst))
    for name in (src, dst):
        try:
            st = _native_os.stat(name)
        except OSError:
            # File most likely does not exist
            pass
        else:
            # XXX What about other special files? (sockets, devices...)
            if (st.st_mode & _S_IFMT) == _S_IFIFO:
                raise SpecialFileError("`%s` is a named pipe" % name)
    if not follow_symlinks and _islink(src):
        _native_os.symlink(_native_os.readlink(src), dst)
        return dst
    with open(src, "rb") as fsrc:
        try:
            with open(dst, "wb") as fdst:
                copyfileobj(fsrc, fdst)
        # Issue 43219, raise a less confusing exception
        except IsADirectoryError as e:
            if not _native_os.path.exists(dst):
                raise FileNotFoundError(f"Directory does not exist: {dst}") from e
            raise
    return dst


def copymode(src, dst, *, follow_symlinks=True):
    """Copy mode bits from src to dst.

    If follow_symlinks is not set, symlinks aren't followed if and only
    if both `src` and `dst` are symlinks.

    """
    if _hosted():
        return _native_shutil.copymode(src, dst, follow_symlinks=follow_symlinks)
    if not follow_symlinks and _islink(src) and _islink(dst):
        # Neither lchmod nor a symlink-mode chmod is owned yet.
        return
    st = _native_os.stat(src)
    _native_os.chmod(dst, st.st_mode & 0o7777)


def copystat(src, dst, *, follow_symlinks=True):
    """Copy file metadata

    Copy the permission bits, last access time, and last modification time
    from `src` to `dst`. On Linux, copystat() also copies the "extended
    attributes" where possible. The file contents, owner, and group are
    unaffected. `src` and `dst` are path-like objects or path names given as
    strings.

    If the optional flag `follow_symlinks` is not set, symlinks aren't
    followed if and only if both `src` and `dst` are symlinks.
    """
    if _hosted():
        return _native_shutil.copystat(src, dst, follow_symlinks=follow_symlinks)
    follow = follow_symlinks or not (_islink(src) and _islink(dst))
    st = _native_os.stat(src, follow_symlinks=follow)
    mode = st.st_mode & 0o7777
    _native_os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns), follow_symlinks=follow)
    if follow:
        _native_os.chmod(dst, mode)


def copy(src, dst, *, follow_symlinks=True):
    """Copy data and mode bits ("cp src dst"). Return the file's destination.

    The destination may be a directory.

    If follow_symlinks is false, symlinks won't be followed. This
    resembles GNU's "cp -P src dst".

    If source and destination are the same file, a SameFileError will be
    raised.

    """
    if _hosted():
        return _native_shutil.copy(src, dst, follow_symlinks=follow_symlinks)
    if _native_os.path.isdir(dst):
        dst = _native_os.path.join(dst, _native_os.path.basename(src))
    copyfile(src, dst, follow_symlinks=follow_symlinks)
    copymode(src, dst, follow_symlinks=follow_symlinks)
    return dst


def copy2(src, dst, *, follow_symlinks=True):
    """Copy data and metadata. Return the file's destination.

    Metadata is copied with copystat(). Please see the copystat function
    for more information.

    The destination may be a directory.

    If follow_symlinks is false, symlinks won't be followed. This
    resembles GNU's "cp -P src dst".
    """
    if _hosted():
        return _native_shutil.copy2(src, dst, follow_symlinks=follow_symlinks)
    if _native_os.path.isdir(dst):
        dst = _native_os.path.join(dst, _native_os.path.basename(src))
    copyfile(src, dst, follow_symlinks=follow_symlinks)
    copystat(src, dst, follow_symlinks=follow_symlinks)
    return dst


def ignore_patterns(*patterns):
    """Function that can be used as copytree() ignore parameter.

    Patterns is a sequence of glob-style patterns
    that are used to exclude files"""
    if _hosted():
        return _native_shutil.ignore_patterns(*patterns)

    def _ignore_patterns(path, names):
        ignored_names = []
        for pattern in patterns:
            ignored_names.extend(_fnmatch.filter(names, pattern))
        return set(ignored_names)

    return _ignore_patterns


def _entry_kind(path):
    """(is_symlink, is_dir) for a directory entry, as os.DirEntry answers:
    is_dir follows a symbolic link."""
    mode = _native_os.lstat(path).st_mode & _S_IFMT
    if mode == _S_IFLNK:
        return True, _native_os.path.isdir(path)
    return False, mode == _S_IFDIR


def copytree(src, dst, symlinks=False, ignore=None, copy_function=copy2,
             ignore_dangling_symlinks=False, dirs_exist_ok=False):
    """Recursively copy a directory tree and return the destination directory.

    If exception(s) occur, an Error is raised with a list of reasons.

    If the optional symlinks flag is true, symbolic links in the
    source tree result in symbolic links in the destination tree; if
    it is false, the contents of the files pointed to by symbolic
    links are copied. If the file pointed to by the symlink doesn't
    exist, an exception will be added in the list of errors raised in
    an Error exception at the end of the copy process.

    You can set the optional ignore_dangling_symlinks flag to true if you
    want to silence this exception. Notice that this has no effect on
    platforms that don't support os.symlink.

    The optional ignore argument is a callable. If given, it
    is called with the `src` parameter, which is the directory
    being visited by copytree(), and `names` which is the list of
    `src` contents, as returned by os.listdir():

        callable(src, names) -> ignored_names

    Since copytree() is called recursively, the callable will be
    called once for each directory that is copied. It returns a
    list of names relative to the `src` directory that should
    not be copied.

    The optional copy_function argument is a callable that will be used
    to copy each file. It will be called with the source path and the
    destination path as arguments. By default, copy2() is used, but any
    function that supports the same signature (like copy()) can be used.

    If dirs_exist_ok is false (the default) and `dst` already exists, a
    `FileExistsError` is raised. If `dirs_exist_ok` is true, the copying
    operation will continue if it encounters existing directories, and files
    within the `dst` tree will be overwritten by corresponding files from the
    `src` tree.
    """
    if _hosted():
        return _native_shutil.copytree(src, dst, symlinks, ignore, copy_function,
                                       ignore_dangling_symlinks, dirs_exist_ok)
    names = _native_os.listdir(src)
    if ignore is not None:
        ignored_names = ignore(_native_os.fspath(src), names)
    else:
        ignored_names = ()

    _native_os.makedirs(dst, exist_ok=dirs_exist_ok)
    errors = []
    for name in names:
        if name in ignored_names:
            continue
        srcname = _native_os.path.join(src, name)
        dstname = _native_os.path.join(dst, name)
        try:
            is_symlink, is_dir = _entry_kind(srcname)
            if is_symlink:
                linkto = _native_os.readlink(srcname)
                if symlinks:
                    # We can't just leave it to `copy_function` because legacy
                    # code with a custom `copy_function` may rely on copytree
                    # doing the right thing.
                    _native_os.symlink(linkto, dstname)
                    copystat(srcname, dstname, follow_symlinks=not symlinks)
                else:
                    # ignore dangling symlink if the flag is on
                    if not _native_os.path.exists(linkto) and ignore_dangling_symlinks:
                        continue
                    # otherwise let the copy occur. copy2 will raise an error
                    if is_dir:
                        copytree(srcname, dstname, symlinks, ignore,
                                 copy_function, ignore_dangling_symlinks,
                                 dirs_exist_ok)
                    else:
                        copy_function(srcname, dstname)
            elif is_dir:
                copytree(srcname, dstname, symlinks, ignore, copy_function,
                         ignore_dangling_symlinks, dirs_exist_ok)
            else:
                # Will raise a SpecialFileError for unsupported file types
                copy_function(srcname, dstname)
        # catch the Error from the recursive copytree so that we can
        # continue with other files
        except Error as err:
            errors.extend(err.args[0])
        except OSError as why:
            errors.append((srcname, dstname, str(why)))
    try:
        copystat(src, dst)
    except OSError as why:
        # Copying file access times may fail on Windows
        if getattr(why, "winerror", None) is None:
            errors.append((src, dst, str(why)))
    if errors:
        raise Error(errors)
    return dst


def rmtree(path, ignore_errors=False, onerror=None, *, onexc=None, dir_fd=None):
    """Recursively delete a directory tree."""
    if _hosted():
        return _native_shutil.rmtree(path, ignore_errors, onerror, onexc=onexc, dir_fd=dir_fd)
    if onerror is not None or onexc is not None or dir_fd is not None:
        raise NotImplementedError("owned shutil.rmtree supports only path and ignore_errors")
    _native_shutil.rmtree(path, ignore_errors)


def get_terminal_size(fallback=(80, 24)):
    """Get the size of the terminal window.

    For each of the two dimensions, the environment variable, COLUMNS
    and LINES respectively, is checked. If the variable is defined and
    the value is a positive integer, it is used.

    When COLUMNS or LINES is not defined, which is the common case,
    the terminal connected to sys.__stdout__ is queried
    by invoking os.get_terminal_size.

    If the terminal size cannot be successfully queried, either because
    the system doesn't support querying, or because we are not
    connected to a terminal, the value given in fallback parameter
    is used. Fallback defaults to (80, 24) which is the default
    size used by many terminal emulators.

    The value returned is a named tuple of type os.terminal_size.
    """
    if _hosted():
        return _native_shutil.get_terminal_size(fallback)
    # columns, lines are the working values
    try:
        columns = int(_native_os.environ['COLUMNS'])
    except (KeyError, ValueError):
        columns = 0

    try:
        lines = int(_native_os.environ['LINES'])
    except (KeyError, ValueError):
        lines = 0

    # only query if necessary
    if columns <= 0 or lines <= 0:
        try:
            size = _native_os.get_terminal_size(_native_sys.__stdout__.fileno())
        except (AttributeError, ValueError, OSError):
            # stdout is None, closed, detached, or not a terminal, or
            # os.get_terminal_size() is unsupported
            size = _native_os.terminal_size(fallback)
        if columns <= 0:
            columns = size.columns or fallback[0]
        if lines <= 0:
            lines = size.lines or fallback[1]

    return _native_os.terminal_size((columns, lines))


def which(cmd, mode=_native_os.F_OK | _native_os.X_OK, path=None):
    """Given a command, mode, and a PATH string, return the path which
    conforms to the given mode on the PATH, or None if there is no such
    file."""
    if _hosted():
        return _native_shutil.which(cmd, mode, path)
    if mode != _native_os.F_OK | _native_os.X_OK:
        raise NotImplementedError("owned shutil.which only supports the default mode")
    return _native_shutil.which(cmd, path=path)


def _basename(path):
    path = _native_os.fspath(path)
    sep = _native_os.path.sep + (_native_os.path.altsep or "")
    return _native_os.path.basename(path.rstrip(sep))


def _destinsrc(src, dst):
    src = _native_os.path.abspath(src)
    dst = _native_os.path.abspath(dst)
    if not src.endswith(_native_os.path.sep):
        src += _native_os.path.sep
    if not dst.endswith(_native_os.path.sep):
        dst += _native_os.path.sep
    return dst.startswith(src)


def _is_immutable(src):
    if _native_sys.platform != "darwin":
        return False
    flags = _native_os.stat(src).st_flags
    return flags == _UF_IMMUTABLE or flags == _SF_IMMUTABLE


def move(src, dst, copy_function=copy2):
    """Recursively move a file or directory to another location. This is
    similar to the Unix "mv" command. Return the file or directory's
    destination.

    If dst is an existing directory or a symlink to a directory, then src is
    moved inside that directory. The destination path in that directory must
    not already exist.

    If dst already exists but is not a directory, it may be overwritten
    depending on os.rename() semantics.

    If the destination is on our current filesystem, then rename() is used.
    Otherwise, src is copied to the destination and then removed. Symlinks are
    recreated under the new name if os.rename() fails because of cross
    filesystem renames.

    The optional `copy_function` argument is a callable that will be used
    to copy the source or it will be delegated to `copytree`.
    By default, copy2() is used, but any function that supports the same
    signature (like copy()) can be used.

    A lot more could be done here...  A look at a mv.c shows a lot of
    the issues this implementation glosses over.

    """
    if _hosted():
        return _native_shutil.move(src, dst, copy_function)
    real_dst = dst
    if _native_os.path.isdir(dst):
        if _samefile(src, dst) and not _islink(src):
            # We might be on a case insensitive filesystem,
            # perform the rename anyway.
            _native_os.rename(src, dst)
            return
        # Using _basename instead of os.path.basename is important, as we must
        # ignore any trailing slash to avoid the basename returning ''
        real_dst = _native_os.path.join(dst, _basename(src))
        if _native_os.path.exists(real_dst):
            raise Error("Destination path '%s' already exists" % real_dst)
    try:
        _native_os.rename(src, real_dst)
    except OSError:
        if _islink(src):
            linkto = _native_os.readlink(src)
            _native_os.symlink(linkto, real_dst)
            _native_os.unlink(src)
        elif _native_os.path.isdir(src):
            if _destinsrc(src, dst):
                raise Error("Cannot move a directory '%s' into itself"
                            " '%s'." % (src, dst))
            if (_is_immutable(src)
                    or (not _native_os.access(src, _native_os.W_OK) and _native_os.listdir(src)
                        and _native_sys.platform == "darwin")):
                raise PermissionError("Cannot move the non-empty directory "
                                      "'%s': Lacking write permission to '%s'."
                                      % (src, src))
            copytree(src, real_dst, copy_function=copy_function,
                     symlinks=True)
            rmtree(src)
        else:
            copy_function(src, real_dst)
            _native_os.unlink(src)
    return real_dst
