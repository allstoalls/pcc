"""frame.clear() of frames that run, wait and were left."""
import sys
import traceback


def kept():
    try:
        value = 1 // 0
    except ZeroDivisionError as error:
        try:
            error.__traceback__.tb_frame.clear()
        except RuntimeError as problem:
            print(problem)
        traceback.clear_frames(error.__traceback__)
        return error


def values():
    yield 1


error = kept()
print(error.__traceback__.tb_frame.clear(), type(error.__traceback__.tb_frame).clear)
generator = values()
next(generator)
for action in (sys._getframe().clear, generator.gi_frame.clear):
    try:
        print(action())
    except RuntimeError as problem:
        print(problem)
try:
    type(sys._getframe()).clear(3)
except TypeError as problem:
    print(problem)
print("clear" in dir(sys._getframe()))
