import _missing_stdlib_info as info
print(sorted(info.__dict__["_MISSING_STDLIB_MODULE_MESSAGES"])[:5] if "_MISSING_STDLIB_MODULE_MESSAGES" in info.__dict__ else sorted(n for n in vars(info) if not n.startswith("__")))
