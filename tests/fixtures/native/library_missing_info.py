import _missing_stdlib_info as info
# The build of CPython writes the table: these modules are missing off Windows in every one.
messages = info._MISSING_STDLIB_MODULE_MESSAGES
print([(name, messages[name]) for name in ("_overlapped", "_testconsole", "_winapi", "_wmi", "msvcrt", "winreg") if name in messages])
