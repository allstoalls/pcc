f = open("/dev/null"); print(f, dir(f)[-3:])
f = open("/dev/null", "rb"); print(f)
f = open("/dev/null", "rb", 0); print(f)
