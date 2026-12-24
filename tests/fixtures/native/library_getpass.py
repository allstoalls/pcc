import getpass, os
os.environ["LOGNAME"] = "someone"
print(getpass.getuser(), issubclass(getpass.GetPassWarning, UserWarning), getpass.__all__)
