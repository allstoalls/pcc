# Actual Windows registry reads. Run unchanged under CPython and owned PCC
# on the same hosted runner; no registry values are created or modified.
import winreg

_registry_path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
with winreg.OpenKeyEx(winreg.HKEY_LOCAL_MACHINE, _registry_path) as _registry_key:
    assert bool(_registry_key) and int(_registry_key) != 0
    _current_type, _current_kind = winreg.QueryValueEx(_registry_key, "CurrentType")
    _edition, _edition_kind = winreg.QueryValueEx(_registry_key, "EditionId")
    assert isinstance(_current_type, str) and _current_kind == winreg.REG_SZ
    assert isinstance(_edition, str) and _edition_kind == winreg.REG_SZ
    print("registry-current-type", repr(_current_type), _current_kind)
    print("registry-edition", repr(_edition), _edition_kind)
assert not _registry_key and int(_registry_key) == 0
_registry_key.Close()
winreg.CloseKey(_registry_key)
assert platform.win32_edition() == _edition

# Detach must transfer exactly one real HKEY to the caller and leave the
# managed owner closed. Query the raw handle, then close it explicitly.
_registry_other = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _registry_path)
_registry_raw = _registry_other.Detach()
assert _registry_raw != 0 and not _registry_other and _registry_other.Detach() == 0
_registry_other.Close()
try:
    assert winreg.QueryValueEx(_registry_raw, "CurrentType") == (_current_type, _current_kind)
    try:
        winreg.QueryValueEx(_registry_raw, "PCC-ReadOnly-Missing-248C79438A9B4A45")
    except FileNotFoundError as _missing_registry:
        print("registry-missing", _missing_registry.errno, _missing_registry.winerror, _missing_registry.strerror)
    else:
        raise AssertionError("registry read-only missing value unexpectedly exists")
finally:
    winreg.CloseKey(_registry_raw)
winreg.CloseKey(None)
winreg.CloseKey(0)
print("registry-ownership", True)
