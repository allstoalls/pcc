"""Shared, fail-closed function-definition linkage protocol.

``external_odr`` means one externally observable function address across
translation units. It is emitted as IR ``weak_odr``; it is not C inline linkage.
Unmarked ParsedFunction instances retain the historical is_global contract.
"""
from . import BackendUnavailable


def supports_external_odr_function_definitions(target_triple: str) -> bool:
    from .self_backend_target_match import (
        is_aarch64_apple_triple,
        is_aarch64_linux_triple,
        is_wasm64_triple,
        is_x86_64_linux_triple,
        is_x86_64_windows_triple,
    )
    return (is_x86_64_linux_triple(target_triple)
            or is_aarch64_apple_triple(target_triple)
            or is_wasm64_triple(target_triple)
            or is_x86_64_windows_triple(target_triple)
            or is_aarch64_linux_triple(target_triple))


def definition_linkage_from_ir(linkage: str) -> str:
    if linkage in ("", "external"):
        return "external"
    if linkage == "internal":
        return "internal"
    if linkage in ("weak_odr", "weak"):
        # Both lower to one weak symbol definition (Mach-O N_WEAK_DEF, ELF
        # STB_WEAK, a COFF weak external); a strong definition elsewhere wins at link time. The
        # IR inliner refuses to inline either, so a C weak body never
        # replaces a call another definition may win.
        return "external_odr"
    raise BackendUnavailable("unsupported function definition linkage: " + linkage)


def function_definition_linkage(function) -> str:
    linkage = function.definition_linkage
    if linkage == "":
        linkage = "external" if function.is_global else "internal"
    if linkage not in ("external", "internal", "external_odr"):
        raise BackendUnavailable("unsupported function definition linkage: " + linkage)
    if function.is_global != (linkage != "internal"):
        raise BackendUnavailable("inconsistent function definition linkage: " + function.name)
    return linkage


def checked_function_definition_linkage(function, target_triple: str) -> str:
    linkage = function_definition_linkage(function)
    if linkage == "external_odr" and not supports_external_odr_function_definitions(target_triple):
        raise BackendUnavailable("external_odr function definitions unavailable for target: " + target_triple)
    return linkage


def supports_external_odr_data_definitions(target_triple: str) -> bool:
    return supports_external_odr_function_definitions(target_triple)


def has_weak_data_linkage(prefix: str) -> bool:
    return any(word in ("weak", "weak_odr", "linkonce", "linkonce_odr", "extern_weak")
               for word in prefix.split())


def _checked_external_odr_thread_data(global_) -> bool:
    """A thread-local variable that several units define, which code can write.

    Each definition holds the same initial value, and every reference binds to
    the definition that the linker keeps. The threads never share the object.
    """
    linkage = [word for word in global_.ir_prefix.split() if not word.startswith("thread_local")]
    if global_.tls_model != "default" or linkage not in (["weak_odr"], ["weak"]) or global_.is_internal:
        raise BackendUnavailable("unsupported weak TLS definition: " + global_.name)
    init = global_.initializer
    if not init or any(word in init for word in ("undef", "poison", "@")):
        raise BackendUnavailable(
            "weak TLS data requires a complete initializer without addresses: " + global_.name)
    return True


def checked_external_odr_data(global_, target_triple: str) -> bool:
    """One object of all its definitions, or the object that C's ``weak`` lets another definition replace.

    Its initializer is complete, and a program can write what is no constant.
    """
    if not has_weak_data_linkage(global_.ir_prefix):
        return False
    if not supports_external_odr_data_definitions(target_triple):
        raise BackendUnavailable("external_odr data definitions unavailable for target: " + target_triple)
    if global_.tls_model:
        return _checked_external_odr_thread_data(global_)
    if (global_.ir_prefix not in ("weak_odr", "weak") or global_.is_internal or
            global_.tls_model or not (
                global_.type.is_array or global_.type.is_struct or global_.type.is_ptr or global_.type.is_fp or
                global_.type.is_int and global_.type.width in (1, 8, 16, 32, 64))):
        raise BackendUnavailable("unsupported external_odr data definition: " + global_.name)
    # Every definition of one object has the same alignment, which can be stricter than that of its type.
    attributes = tuple([attribute for attribute in global_.trailing_attributes if not (
        global_.ir_prefix == "weak" and attribute.startswith("section"))])  # Each target checks a section itself.
    if 0 < global_.alignment < global_.type.align or (
            attributes and attributes != ("align " + str(global_.alignment),)):
        raise BackendUnavailable("unsupported external_odr data attributes: " + global_.name)
    init = global_.initializer
    if not global_.type.is_int:
        # The data owner of the target checks each element that it emits.
        if not init or any(word in init for word in ("undef", "poison")):
            raise BackendUnavailable("external_odr data requires a complete initializer: " + global_.name)
        return True
    if init in ("true", "false") and global_.type.width == 1:
        return True
    if init == "zeroinitializer":
        return True
    try:
        value = int(init)
    except ValueError:
        raise BackendUnavailable("external_odr data requires concrete integer: " + global_.name)
    if str(value) != init or not -(1 << (global_.type.width - 1)) <= value < (1 << global_.type.width):
        raise BackendUnavailable("external_odr data initializer out of range: " + global_.name)
    return True
