"""CPython import fallback state helpers for L1CodeGen."""

from __future__ import annotations

from pcc.ir.compat import ir
from pcc.frontends.python.codegen.builtin_exceptions import is_builtin_name
from pcc.frontends.python.codegen.builtin_exceptions import builtin_helper_means_builtin
from pcc.frontends.python.module_inputs import settled_answer
from pcc.frontends.python.provider_platform import is_other_platform_module
from pcc.frontends.python.py_ast import Attr, DynType, Name

_I8 = ir.IntType(8)
_CSTR = _I8.as_pointer()


def live_import_global_slot(host, name):
    """Return a managed import's staging slot; its dictionary owns the binding.

    Runtime ports and freestanding compile-time imports have no executing
    Python module namespace. Their static ABI projections remain unchanged.
    """
    if getattr(host, "_runtime_port_module", False) or getattr(host, "_freestanding_module", False):
        return None
    slot = getattr(host, "_native_extension_module_env", {}).get(name)
    entry = getattr(host, "_module_globals", {}).get(name)
    if slot is not None and entry is not None and entry[0] is slot:
        return slot
    return None


def live_import_name_slot(host, name):
    if builtin_helper_means_builtin(host, name):
        return None
    slot = live_import_global_slot(host, name)
    local = host.env.get(name)
    if local is not None and local[0] is not slot:
        return None
    return slot


def retire_live_import_staging(host, name):
    staging = live_import_global_slot(host, name)
    if staging is None:
        return
    # An inferred import can reuse a scalar ABI projection allocated before
    # its live dictionary binding was discovered. Publication boxes that
    # value separately; this projection never acquired a GC owner or pin.
    # Keep its ABI contents and retire only an actual object staging slot.
    if not isinstance(staging.value_type, ir.PointerType):
        return
    host.builder.call(
        host.runtime["pcc_gc_store_root"],
        [host._as_gc_ptr(staging), ir.Constant(_CSTR, None)],
    )


def live_import_name_binding(host, name):
    """Recognize an executing import binding, including a lexical local.

    Local imports already store their module object in the ordinary local
    owner. They must not acquire a module-global staging slot just to disable
    static export projection. A local shadow of a module alias likewise owns
    its current receiver, not the provider recorded by that alias.
    """
    if live_import_global_slot(host, name) is not None:
        return True
    if (getattr(host, "_runtime_port_module", False)
            or getattr(host, "_freestanding_module", False)
            or getattr(host, "current_func_def", None) is None):
        return False
    if (name not in getattr(host, "_native_module_aliases", {})
            and name not in getattr(host, "_native_builtin_module_aliases", {})):
        return False
    local = getattr(host, "env", {}).get(name)
    if local is None:
        return False
    module_entry = getattr(host, "_module_globals", {}).get(name)
    return module_entry is None or local[0] is not module_entry[0]


def live_import_expr_binding(host, expr):
    """A real imported receiver cannot use historical provider metadata."""
    while isinstance(expr, Attr):
        expr = expr.obj
    return isinstance(expr, Name) and live_import_name_binding(host, expr.ident)


def library_looks_up_import(host, module_name: str) -> bool:
    """Whether this is a module of pcc's library whose import of MODULE_NAME
    links nothing (library_imports): in every program it is looked up where
    it runs."""
    imports = getattr(host, "_library_imports", None)
    return bool(imports) and bool(settled_answer(imports, module_name))


def program_may_change_imports(host) -> bool:
    """Whether the program may have the module ``builtins``, and so a
    replaced ``__import__``. A module of the library has one object for all
    programs, and the run-time functions know when there is none."""
    return (getattr(host, "_library_imports", None) is not None
            or "builtins" in getattr(host, "_sibling_module_inits", ()))


def program_may_have_finders(host) -> bool:
    """The same for the import system."""
    return (getattr(host, "_library_imports", None) is not None
            or "_imp" in getattr(host, "_sibling_module_inits", ()))


class CpyImportStateMixin:
    def _library_import_links_at_run_time(self, module_name: str) -> bool:
        """Whether an import of a module this compile does not provide
        resolves in the image that links it.

        A one-module ``--python-library`` compile holds no other module, and
        the image that links the library may hold any compiled module. Such an
        import goes through that image's registry
        (``py_compiled_module_import_by_name``), which raises
        ModuleNotFoundError for a module the image lacks, as CPython's import
        system does. Planned as a CPython module instead, the import raised at
        once under strict no-libpython compilation and every function using
        it became a fail-closed stub. Runtime ports and freestanding modules
        keep their own import contracts.
        """
        if not module_name:
            return False
        if not getattr(self, "_python_library", False):
            return library_looks_up_import(self, module_name)
        return not (getattr(self, "_runtime_port_module", False) or getattr(self, "_freestanding_module", False))

    def _import_resolves_at_run_time(self, module_name: str) -> bool:
        """Whether the running program looks for a module that this compile
        does not provide: with the import system in the program its finders may
        have the module, and with the module ``builtins`` the program may have
        replaced ``__import__``. Without either the import raises
        ModuleNotFoundError where it runs."""
        if not module_name or module_name.split(".", 1)[0] == "pcc":
            return False
        if getattr(self, "_runtime_port_module", False) or getattr(self, "_freestanding_module", False):
            return False
        if is_other_platform_module(module_name):
            return False  # as ``nt`` in os.py on POSIX
        return program_may_have_finders(self) or program_may_change_imports(self)

    def _plan_unprovided_import_global(self, local_name: str, module_name: str) -> None:
        """Plan the global an import of a module this compile does not
        provide binds, before any function body reads it.

        In a library it is the linking image's module object. Otherwise no
        provider exists: the import raises ModuleNotFoundError where it runs
        (_emit_unprovided_import_error), and the name stays unbound unless
        other code binds it, as in CPython after a failed import, whether by
        assignment or through ``globals()``. Either way only the import's
        execution knows the value (_run_time_import_name_set), and the
        module dictionary owns the binding (live_import_global_slot). A
        compiler-owned module's names are values of its dedicated lowering
        instead (pipeline_import_policy.owned_base_module).
        """
        from pcc.frontends.python.pipeline_import_policy import owned_base_module

        gv = self._native_extension_module_global(local_name)
        if (self._library_import_links_at_run_time(module_name)
                or not owned_base_module(module_name)):
            self._native_extension_modules()[local_name] = gv
            self._run_time_import_name_set().add(local_name)

    def _run_time_import_name_set(self) -> set:
        """Names an import binds to a value that only its execution knows:
        the linking image's value in a library, and no value at all when no
        module provides the import.

        A class that names one as a base builds its class from the base's
        value when the class statement runs
        (class_gen._module_runtime_base_flags).
        """
        if not hasattr(self, "_run_time_import_names"):
            self._run_time_import_names = set()
        return self._run_time_import_names

    def _plan_unprovided_import_star(self, module_name: str) -> None:
        """``from m import *`` counterpart of ``_plan_unprovided_import_global``.

        Without a provider the star import raises where it runs and binds
        nothing, so only an import that the running program resolves plans
        storage for it.
        """
        if self._library_import_links_at_run_time(module_name) or self._import_resolves_at_run_time(module_name):
            self._native_extension_star_module_global(module_name)

    def _native_extension_module_global(self, local_name: str) -> ir.GlobalVariable:
        """Share registered source-write staging storage with managed imports.

        The old private modref globals were neither registered nor updated by
        later Python assignments. Executed writes publish into the live module
        dictionary and then retire the staging owner.
        """
        slot, _declared = self._ensure_module_global_name(local_name, DynType(name="dyn"))
        if getattr(self, "_module_del_target_names", None) is None:
            self._module_del_target_names = set()
        self._module_del_target_names.add(local_name)
        return slot

    def _native_extension_modules(self) -> dict:
        if not hasattr(self, "_native_extension_module_env"):
            self._native_extension_module_env = {}
        return self._native_extension_module_env

    def _native_extension_star_modules(self) -> dict[str, ir.GlobalVariable]:
        if not hasattr(self, "_native_extension_star_module_env"):
            self._native_extension_star_module_env = {}
        return self._native_extension_star_module_env

    def _native_extension_star_module_global(
        self, module_name: str
    ) -> ir.GlobalVariable:
        """Keep only a scalar discovery marker for dynamic star-name lookup.

        The executing star import copies into the live namespace while its
        receiver has a temporary owner. It retains no hidden module pointer.
        """
        star_modules = self._native_extension_star_modules()
        gv = star_modules.get(module_name)
        if gv is not None:
            return gv
        gv = ir.GlobalVariable(
            self.module, _I8, name=".pcc.ext.star.imported." + module_name,
        )
        gv.linkage = "internal"
        gv.initializer = ir.Constant(_I8, 0)
        star_modules[module_name] = gv
        return gv

    def _load_from_native_extension_star_imports(self, expr: Name) -> Optional[ir.Value]:
        """Read a name that a run-time star import may have bound.

        The import copied its provider's names into this module's live
        namespace, so this is CPython's global lookup: a new reference to the
        binding, else the builtin of that name, else NameError.
        """
        if not getattr(self, "_native_extension_star_module_env", {}):
            return None
        if expr.ident in getattr(self, "_hoisted_qualnames", {}):
            return None  # the name closure conversion gave a nested function: no global
        return self._emit_owned_module_name_lookup(
            expr, builtin_fallback=is_builtin_name(expr.ident),
        )

    def _ensure_cpy_init(self) -> None:
        """Emit a one-time ``py_cpy_ensure_init()`` in the current
        function. Idempotent both in IR (py_cpy_ensure_init's atomic
        guard) and in emission (we only emit it once per function
        compilation)."""
        if not hasattr(self, "_cpy_init_emitted_fns"):
            self._cpy_init_emitted_fns = set()
        fn_id = id(self.current_function)
        if fn_id in self._cpy_init_emitted_fns:
            return
        self.builder.call(self.runtime["py_cpy_ensure_init"], [])
        self._cpy_init_emitted_fns.add(fn_id)

    # -- With-statement (context manager) -----------------------------
