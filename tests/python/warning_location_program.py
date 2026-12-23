import time, warnings
from time import gmtime

class C:
    convert = time.localtime
    other = gmtime

def deprecated():
    warnings.warn("old", DeprecationWarning, stacklevel=2)

print(C().convert(0).tm_year in (1969, 1970), C().other(0)[:3], time.localtime is C.convert, type(time.sleep).__name__)
deprecated()
warnings.warn("here")
with warnings.catch_warnings(record=True) as seen:
    warnings.simplefilter("always")
    deprecated()
    print([(w.lineno, str(w.message), w.category.__name__) for w in seen])
