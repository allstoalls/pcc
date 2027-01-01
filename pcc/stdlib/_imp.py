"""``_imp`` for compiled programs, and the start of the import system.

importlib is CPython's own files. What CPython's import.c does below them is
here. A program has this module only when it uses the import system: the first
import of this module starts it, and from then on the import of a module that
``sys.modules`` does not have goes through ``sys.meta_path``. Other programs
import their linked modules directly.

A linked module is found by ``LinkedImporter``, whose spec names the module's
source file, or by ``BuiltinImporter`` when CPython has the module in the
interpreter. No module is a frozen one: this is CPython run with
``-X frozen_modules=off``.
"""
import sys

import _thread
import _warnings
import _weakref
from _namespace import give_module_constructor

from pcc.extern import c_int64, c_obj, c_str, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

# CPython's _imp is C code: none of its functions counts toward the recursion
# limit or has a frame.
__pcc_recursion_counts__ = ()

_linked_state = extern("py_linked_module_state", (c_str,), c_int64)
_linked_names = extern("py_linked_module_names", (), c_obj)
_linked_file = extern("py_linked_module_file", (c_str,), c_obj)
_linked_new = extern("py_linked_module_new", (c_str,), c_obj)
_linked_exec = extern("py_linked_module_exec", (c_str, c_obj, c_int64), c_int64)
_linked_import = extern("py_linked_module_import", (c_str,), c_obj)
_extension_path = extern("py_native_extension_path", (c_str,), c_obj)
_extension_load = extern("py_native_extension_load", (c_str, c_str), c_obj)
_main_spec_name = extern("py_main_module_spec_name", (), c_obj)
_system_start = extern("py_import_system_start", (c_obj,), c_int64)
_error_pending = extern("py_err_occurred", (), c_int64)

check_hash_based_pycs = "default"
# Of the .pyc files that this program reads and writes: 50000 and up, where
# CPython has 3000 and up, before "\r\n". It is one more when a stored code
# object (_pcc_compile.stored) or one of its instructions changes.
pyc_magic_number_token = 50003 | 0x0A0D << 16

# The modules that CPython always has as frozen ones.
_FROZEN = ("_frozen_importlib", "_frozen_importlib_external")

_import_lock = _thread.RLock()


def lock_held():
    """Return True if the import lock is currently held, else False."""
    return _import_lock.locked()


def acquire_lock():
    """Acquires the interpreter's import lock for the current thread."""
    _import_lock.acquire()


def release_lock():
    """Release the interpreter's import lock."""
    try:
        _import_lock.release()
    except RuntimeError:
        raise RuntimeError("not holding the import lock") from None


def _macos_major():
    # importlib is starting up. Importing platform, plistlib or sysconfig
    # here would need the very file finders we are constructing.
    try:
        with open("/System/Library/CoreServices/SystemVersion.plist", "rb") as stream:
            data = stream.read(65536)
    except OSError:
        return 12
    version = data.partition(b"<key>ProductVersion</key>")[2].partition(b"<string>")[2]
    major = version.partition(b"</string>")[0].partition(b".")[0]
    if len(major) == 2 and major.isdigit():
        return int(major)
    return 12


def _native_suffixes(platform, machine, major):
    # Match pcc.package.schema.pcc_native_extension_suffix and the wheel
    # deployment floors. Compiled programs do not contain the package manager.
    prefix = ".pcc3-pcc_native-"
    if platform == "win32":
        return [prefix + "win_amd64.so", ".pyd"]
    if platform == "darwin":
        suffixes = []
        if machine in ("arm64", "x86_64"):
            for version in range(major, 11, -1):
                if version <= 15 or version >= 26:
                    suffixes.append(prefix + "macosx_" + str(version) + "_0_" + machine + ".so")
            # sysconfig's target is independent of the wheel deployment floor.
            suffixes.append(prefix + "darwin_" + machine + ".so")
        return suffixes + [".so", ".dylib"]
    if platform == "linux":
        if machine == "arm64":
            machine = "aarch64"
        if machine in ("aarch64", "x86_64"):
            return [prefix + "linux_" + machine + ".so", ".so"]
    return [".so"]


_extension_suffix_cache = None


def extension_suffixes():
    """Returns the list of file suffixes used to identify extension modules."""
    global _extension_suffix_cache
    if _extension_suffix_cache is None:
        machine = ""
        if sys.platform in ("darwin", "linux"):
            import posix
            try:
                machine = posix.uname().machine
            except OSError:
                pass
        major = _macos_major() if sys.platform == "darwin" else 0
        _extension_suffix_cache = _native_suffixes(sys.platform, machine, major)
    return list(_extension_suffix_cache)


def is_builtin(name, /):
    if not isinstance(name, str):
        raise TypeError("is_builtin() argument must be str, not " + _kind(name))
    if name in ("sys", "builtins"):
        return -1
    return 1 if name in sys.builtin_module_names and _linked_state(name) else 0


def create_builtin(spec, /):
    """Create an extension module."""
    module = _linked_new(spec.name)
    if _error_pending():
        raise
    return type(sys)(spec.name) if module is None else module


def exec_builtin(module, /):
    """Initialize a built-in module. One that ran keeps what it has."""
    _linked_exec(module.__name__, module, 0)
    if _error_pending():
        raise
    return 0


def create_dynamic(spec, file=None, /):
    """Create an extension module. pcc's loader also runs it."""
    module = _extension_load(spec.name, spec.origin)
    if _error_pending():
        raise
    return module


def exec_dynamic(module, /):
    """Initialize an extension module, which create_dynamic() already did."""
    return 0


def is_frozen(name, /):
    """Returns True if the module name corresponds to a frozen module."""
    return _started and name in _FROZEN


def is_frozen_package(name, /):
    """Returns True if the module name is of a frozen package."""
    if name not in _FROZEN:
        raise _no_frozen(name)
    return False


def find_frozen(name, /, *, withdata=False):
    """Return info about the corresponding frozen module (if there is one) or None."""
    if not is_frozen(name):
        return None
    return (None, False, name)


def get_frozen_object(name, data=None, /):
    """Create a code object for a frozen module."""
    raise _no_frozen(name)


def init_frozen(name, /):
    """Initializes a frozen module."""
    return sys.modules[name] if name in _FROZEN else None


def _no_frozen(name):
    return ImportError("No such frozen object named " + name, name=name)


def _frozen_module_names():
    """Returns the list of available frozen modules."""
    return list(_FROZEN)


def _override_frozen_modules_for_tests(override, /):
    """(internal-only) Override PyConfig.use_frozen_modules."""


_multi_interp_check = 0


def _override_multi_interp_extensions_check(override, /):
    """(internal-only) Override PyInterpreterConfig.check_multi_interp_extensions."""
    global _multi_interp_check
    old = _multi_interp_check
    _multi_interp_check = override
    return old


def _fix_co_filename(code, path, /):
    """Changes code.co_filename to specify the passed-in file path."""
    if code.co_filename != path:
        _rename(code, code.co_filename, path)


def _rename(code, old, new):
    if code.co_filename == old:
        code._filename = new
        for value in code._consts:
            if type(value) is type(code):
                _rename(value, old, new)


def _set_lazy_attributes(module, name, /):
    """Sets attributes to lazy submodules on the module, as side effects."""


def source_hash(key, source):
    """The SipHash-1-3 of a source file, as a checked .pyc file has it."""
    mask = 0xFFFFFFFFFFFFFFFF
    data = bytes(source)
    v0 = 0x736F6D6570736575 ^ key
    v1 = 0x646F72616E646F6D
    v2 = 0x6C7967656E657261 ^ key
    v3 = 0x7465646279746573
    size = len(data)
    words = [int.from_bytes(data[at:at + 8], "little") for at in range(0, size - 7, 8)]
    words.append(int.from_bytes(data[size - size % 8:], "little") | (size & 255) << 56)
    # After the text, three rounds finish the state.
    for word in (*words, None, None, None):
        if word is None:
            if size >= 0:
                v2 ^= 0xFF
                size = -1
            word = 0
        v3 ^= word
        v0 = (v0 + v1) & mask
        v2 = (v2 + v3) & mask
        v1 = ((v1 << 13 | v1 >> 51) & mask) ^ v0
        v3 = ((v3 << 16 | v3 >> 48) & mask) ^ v2
        v0 = (v0 << 32 | v0 >> 32) & mask
        v2 = (v2 + v1) & mask
        v0 = (v0 + v3) & mask
        v1 = ((v1 << 17 | v1 >> 47) & mask) ^ v2
        v3 = ((v3 << 21 | v3 >> 43) & mask) ^ v0
        v2 = (v2 << 32 | v2 >> 32) & mask
        v0 ^= word
    return (v0 ^ v1 ^ v2 ^ v3).to_bytes(8, "little")


def _kind(value):
    return "None" if value is None else type(value).__name__


# --- the start of the import system ---------------------------------------------

_started = False
give_module_constructor(type(sys))
sys.meta_path = []
sys.path_hooks = []
sys.path_importer_cache = {}

import _frozen_importlib
import _frozen_importlib_external

# _setup() below gives the three modules to _frozen_importlib by setattr(),
# which its compiled functions do not see.
_frozen_importlib._thread = _thread
_frozen_importlib._warnings = _warnings
_frozen_importlib._weakref = _weakref
_frozen_importlib._install(sys, sys.modules[__name__])
_frozen_importlib._install_external_importers()


class LinkedLoader(_frozen_importlib_external.SourceFileLoader):
    """Loader of a module that the compiler linked into the program. Its
    source file need not be there, except for the methods that read it."""

    def create_module(self, spec):
        module = _linked_new(spec.name)
        if _error_pending():
            raise
        return module

    def exec_module(self, module):
        """Run the module's compiled code."""
        _linked_exec(self.name, module, 1)
        if _error_pending():
            raise


class LinkedImporter:
    """Meta path import for the modules of the program itself.

    All methods are class methods to avoid the need to instantiate the class.
    """

    @classmethod
    def find_spec(cls, fullname, path=None, target=None):
        if _linked_state(fullname):
            file = _linked_file(fullname)
            if file is None:  # the runtime itself has the module, as abc
                return _frozen_importlib.ModuleSpec(fullname, LinkedLoader(fullname, None))
            spec = _frozen_importlib_external.spec_from_file_location(
                fullname, file, loader=LinkedLoader(fullname, file))
            if spec.submodule_search_locations is None and fullname in _below:
                # A package that pcc has as one file: collections.
                spec.submodule_search_locations = [file.removesuffix(".py")]
            for folder in spec.submodule_search_locations or ():
                if folder.startswith(_LIBRARY) or not _frozen_importlib_external._path_isdir(folder):
                    sys.path_importer_cache.setdefault(folder, LinkedFinder(fullname))
            return spec
        file = _extension_path(fullname)
        if file is not None:
            return _frozen_importlib_external.spec_from_file_location(
                fullname, file, loader=_frozen_importlib_external.ExtensionFileLoader(fullname, file))
        if fullname in _below or fullname in _namespaces:
            return _namespace_spec(fullname, path)
        return None


class LinkedFinder:
    """Path entry finder for the folder of a linked package that is not
    there when the program runs elsewhere, or that is part of the library:
    it has the package's linked modules."""

    def __init__(self, package):
        self.package = package

    def find_spec(self, fullname, target=None):
        return LinkedImporter.find_spec(fullname)

    def iter_modules(self, prefix=""):
        """What pkgutil.iter_modules() gives."""
        for name in _submodules(self.package):
            spec = LinkedImporter.find_spec(self.package + "." + name)
            yield prefix + name, spec.submodule_search_locations is not None


def _namespace_spec(fullname, path):
    """The spec of a package that only its linked modules show. Its folders
    need not be on sys.path, nor be there, when the program runs."""
    finder = _frozen_importlib_external.PathFinder
    spec = finder.find_spec(fullname, path)
    if spec is None:
        folders = _namespace_folders(fullname)
        spec = _frozen_importlib.ModuleSpec(fullname, None, is_package=True)
        spec.submodule_search_locations = _frozen_importlib_external.NamespacePath(
            fullname, folders, finder._get_spec)
        for folder in folders:
            if not _frozen_importlib_external._path_isdir(folder):
                sys.path_importer_cache.setdefault(folder, LinkedFinder(fullname))
    return spec


def _namespace_folders(package):
    """The folders that the modules directly below ``package`` were in."""
    folders = []
    for name in _submodules(package) + _namespaces.get(package, []):
        file = _linked_file(package + "." + name)
        if file is None:
            inner = _namespace_folders(package + "." + name)
        else:
            inner = [file.removesuffix("/__init__.py")]
        for place in inner:
            folder = place.rpartition("/")[0]
            if folder and folder not in folders:
                folders.append(folder)
    return folders


def _submodules(package):
    """The names of the linked modules directly below ``package``."""
    return sorted(_below.get(package, ()))


def _names_below(names):
    """The last parts of the dotted names, by what stands before the last dot.

    A program looks up every linked module when it starts, so a scan of the
    names each time grew with the square of their number.
    pcc/proof/names_below.py proves that a package has the names here that the
    scan found.
    """
    below = {}
    for name in names:
        package, _, last = name.rpartition(".")
        if package in below:
            below[package].append(last)
        else:
            below[package] = [last]
    # A name without a dot is below no package.
    below.pop("", None)
    return below


def _namespaces_below(below):
    """The last parts of the packages that are no linked modules themselves,
    by the package they are in."""
    found = {}
    for package in below:
        while "." in package and not _linked_state(package):
            package, _, last = package.rpartition(".")
            names = found.setdefault(package, [])
            if last in names:
                break
            names.append(last)
    return found


def _invalidate_caches():
    """Call the invalidate_caches() method on all path entry finders
    stored in sys.path_importer_cache (where implemented)."""
    for name, finder in list(sys.path_importer_cache.items()):
        if finder is None or not _frozen_importlib_external._path_isabs(name):
            del sys.path_importer_cache[name]
        elif hasattr(finder, "invalidate_caches"):
            finder.invalidate_caches()
    _frozen_importlib_external.NamespacePath._epoch += 1
    # CPython imports importlib.metadata here. While the program has not, its
    # finder has nothing in its cache.
    metadata = sys.modules.get("importlib.metadata")
    if metadata is not None:
        metadata.MetadataPathFinder.invalidate_caches()


def _describe_modules():
    """Give the modules imported so far what the import system gives a module."""
    for name, module in list(sys.modules.items()):
        if not isinstance(module, type(sys)) or getattr(module, "__spec__", None) is not None:
            continue
        if name == "__main__":
            module.__spec__ = None
            file = getattr(module, "__file__", None)
            run_as = _main_spec_name()  # by -m
            if file is not None:
                loader = _frozen_importlib_external.SourceFileLoader(run_as or name, file)
                module.__loader__ = loader
                if run_as is not None:
                    module.__spec__ = _frozen_importlib_external.spec_from_file_location(run_as, file, loader=loader)
            continue
        if name in _FROZEN:
            spec = _frozen_importlib.spec_from_loader(name, _frozen_importlib.FrozenImporter, origin="frozen")
        else:
            spec = LinkedImporter.find_spec(name)
        if spec is not None:
            _frozen_importlib._init_module_attrs(spec, module)


def _drop_importlib_frames(error):
    """Take the frames of importlib out of a failed import's traceback: all
    of them for an ImportError, else those that called into the module."""
    always = isinstance(error, ImportError)
    kept = []
    chunk = 0  # where the current run of importlib's frames starts in kept
    inside = False
    entry = error.__traceback__
    while entry is not None:
        code = entry.tb_frame.f_code
        now_inside = code.co_filename in _own_files
        if now_inside and not inside:
            chunk = len(kept)
        inside = now_inside
        kept.append(entry)
        if inside and (always or code.co_name == "_call_with_frames_removed"):
            del kept[chunk:]
        entry = entry.tb_next
    following = None
    for entry in reversed(kept):
        entry.tb_next = following
        following = entry
    error.__traceback__ = following


def _find_and_load(name):
    """The import of a module that sys.modules does not have, or that is
    still running."""
    try:
        return _frozen_importlib._find_and_load(name, _frozen_importlib._gcd_import)
    except BaseException as error:
        _drop_importlib_frames(error)
        raise


_LIBRARY = __file__.removesuffix("_imp.py")
_below = _names_below(_linked_names())
_namespaces = _namespaces_below(_below)
_own_files = (_frozen_importlib.__file__, _frozen_importlib_external.__file__)
_frozen_importlib_external.PathFinder.invalidate_caches = staticmethod(_invalidate_caches)
sys.meta_path.insert(2, LinkedImporter)
if _linked_state("zipimport"):
    sys.path_hooks.insert(0, _linked_import("zipimport").zipimporter)
_describe_modules()
_started = True
_system_start(_find_and_load)
if _error_pending():
    raise
