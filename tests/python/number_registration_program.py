import abc


class Number(metaclass=abc.ABCMeta):
    __slots__ = ()
    __hash__ = None


class Real(Number):
    __slots__ = ()

    @abc.abstractmethod
    def __float__(self):
        raise NotImplementedError


class Integral(Real):
    __slots__ = ()


Real.register(float)
Integral.register(int)
for v in (5, True, 2.5, "a", 10**30):
    print(repr(v), [isinstance(v, k) for k in (Number, Real, Integral)], [issubclass(type(v), k) for k in (Number, Real, Integral)])


class Mine:
    pass


print(isinstance(Mine(), Number))
print(Number.register(Mine) is Mine)
print(isinstance(Mine(), Number), issubclass(Mine, Number), issubclass(Mine, Real))
try:
    Real()
except TypeError as error:
    print(error)
