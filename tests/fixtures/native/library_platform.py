# platform's questions; the machine's own answers are only checked for shape.
import os, platform, sys

u = platform.uname()
print(type(u).__name__, u._fields, len(u), u.system == platform.system(), u[4] == platform.machine(), u.node == platform.node())
print(u._replace(node="n").node, platform.uname() is u, tuple(u)[:1] == (u.system,), isinstance(platform.release(), str), bool(platform.version()))
print(platform.python_implementation(), platform.python_version(), platform.python_version_tuple())
print(platform.python_branch() == platform.python_branch(), len(platform.python_build()), isinstance(platform.python_compiler(), str))
print(platform.platform() == platform.platform(), platform.platform(aliased=True, terse=True).count("-") >= 1, platform.system_alias("SunOS", "5.8", ""))
print(platform.architecture()[0] in ("64bit", "32bit"), platform.libc_ver() == platform.libc_ver(), isinstance(platform.processor(), str))
print(platform.java_ver() if hasattr(platform, "java_ver") else "no java", platform.win32_ver()[0] == "" or os.name == "nt", len(platform.mac_ver()), platform.mac_ver()[1])
print(platform.ios_ver(), platform.android_ver())
for alias in (("SunOS", "4.1", "x"), ("win32", "10", "v"), ("Linux", "5", "v")):
    print(platform.system_alias(*alias))
try:
    release = platform.freedesktop_os_release(); print("ID" in release)
except OSError as error:
    print(type(error).__name__, str(error)[:30])
platform.invalidate_caches(); print(platform.uname() == u)
print(platform._comparable_version("1.2.3rc4"), platform._sys_version("3.15.0 (main, Oct  1 2026, 00:00:00) [Clang 20.0]"))
