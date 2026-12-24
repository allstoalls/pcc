"""GHC.Prim: the operations of GHC on unboxed values, on bytes and on the state of the world.

An unboxed type is the ordinary one here, so `Int#` is `Int`, and `I#` only evaluates.
A state has no place at run time. The functional layer reads and writes the bytes.
"""

BOXES = (("I#", "Int"), ("W#", "Word"), ("C#", "Char"), ("D#", "Double"), ("F#", "Float"),
         *((f"{letter}{size}#", f"{name}{size}") for letter, name in (("I", "Int"), ("W", "Word")) for size in (8, 16, 32, 64)))
_SIZED = [f"{name}{size}" for name in ("Int", "Word") for size in (8, 16, 32, 64)]
_COMPARISONS = {"eq": "==", "ne": "/=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
# (operation, its meaning) by the type that it works on.
_COMPARED = {
    "Int": {"==#": "==", "/=#": "/=", "<#": "<", "<=#": "<=", ">#": ">", ">=#": ">="},
    "Double": {"==##": "==", "/=##": "/=", "<##": "<", "<=##": "<=", ">##": ">", ">=##": ">="},
    **{name: {f"{word}{name}#": symbol for word, symbol in _COMPARISONS.items()}
       for name in ("Word", "Char", "Float", *_SIZED)},
    "Addr#": {f"{word}Addr#": symbol for word, symbol in _COMPARISONS.items()},
}
_BINARY = {
    "Int": {"+#": "+", "-#": "-", "*#": "*", "quotInt#": "quot", "remInt#": "rem", "andI#": ".&.", "orI#": ".|.",
            "xorI#": "xor"},
    "Double": {"+##": "+", "-##": "-", "*##": "*", "/##": "/", "**##": "**"},
    "Word": {"plusWord#": "+", "minusWord#": "-", "timesWord#": "*", "quotWord#": "quot", "remWord#": "rem",
             "and#": ".&.", "or#": ".|.", "xor#": "xor"},
    "Float": {"plusFloat#": "+", "minusFloat#": "-", "timesFloat#": "*", "divideFloat#": "/", "powerFloat#": "**"},
    **{name: {f"{word}{name}#": meaning for word, meaning in (
        ("plus", "+"), ("sub", "-"), ("times", "*"), ("quot", "quot"), ("rem", "rem"))} for name in _SIZED},
}
for _size in (8, 16, 32):
    _BINARY[f"Word{_size}"].update({f"{word}Word{_size}#": meaning for word, meaning in (
        ("and", ".&."), ("or", ".|."), ("xor", "xor"))})
_BINARY["Word64"].update({"and64#": ".&.", "or64#": ".|.", "xor64#": "xor"})
_UNARY = {
    "negateInt#": ("Int", "Int", "negate"), "notI#": ("Int", "Int", "complement"), "not#": ("Word", "Word", "complement"),
    "not64#": ("Word64", "Word64", "complement"), "negateInt64#": ("Int64", "Int64", "negate"),
    "int2Word#": ("Int", "Word", "fromIntegral"), "word2Int#": ("Word", "Int", "fromIntegral"),
    "int2Double#": ("Int", "Double", "fromIntegral"), "double2Int#": ("Double", "Int", "truncate"),
    "int2Float#": ("Int", "Float", "fromIntegral"), "float2Int#": ("Float", "Int", "truncate"),
    "word2Double#": ("Word", "Double", "fromIntegral"), "word2Float#": ("Word", "Float", "fromIntegral"),
    "double2Float#": ("Double", "Float", "realToFrac"), "float2Double#": ("Float", "Double", "realToFrac"),
    "ord#": ("Char", "Int", "P.ord"),
    **{name + kind + "#": (type_, type_, name) for kind, type_ in (("Double", "Double"), ("Float", "Float"))
       for name in ("negate", "exp", "log", "sqrt", "sin", "cos", "tan")},
    "fabsDouble#": ("Double", "Double", "abs"), "fabsFloat#": ("Float", "Float", "abs"),
}
for _size in (8, 16, 32, 64):
    _UNARY.update({
        f"intToInt{_size}#": ("Int", f"Int{_size}", "fromIntegral"), f"int{_size}ToInt#": (f"Int{_size}", "Int", "fromIntegral"),
        f"wordToWord{_size}#": ("Word", f"Word{_size}", "fromIntegral"),
        f"word{_size}ToWord#": (f"Word{_size}", "Word", "fromIntegral"),
        f"int{_size}ToWord{_size}#": (f"Int{_size}", f"Word{_size}", "fromIntegral"),
        f"word{_size}ToInt{_size}#": (f"Word{_size}", f"Int{_size}", "fromIntegral")})
    if _size < 64:
        _UNARY.update({f"narrow{_size}{name}#": (name, name, f"(fromIntegral :: {name}{_size} -> {name}) . fromIntegral")
                       for name in ("Int", "Word")})
for _size, _type in (("", "Word"), *((size, "Word") for size in (8, 16, 32)), (64, "Word64")):
    _part = "" if _size in ("", 64) else f" . (fromIntegral :: Word -> Word{_size})"
    _UNARY.update({f"{name}{_size}#": (_type, "Word", f"fromIntegral . {meaning}{_part}") for name, meaning in (
        ("popCnt", "popCount"), ("clz", "countLeadingZeros"), ("ctz", "countTrailingZeros"))})
_SHIFTS = {"uncheckedIShiftL#": ("Int", "shiftL#"), "uncheckedIShiftRA#": ("Int", "P.shiftRight#"),
           "uncheckedIShiftRL#": ("Int", "P.shiftRightLogical#"),
           "uncheckedShiftL#": ("Word", "shiftL#"), "uncheckedShiftRL#": ("Word", "P.shiftRightLogical#"),
           "uncheckedShiftL64#": ("Word64", "shiftL#"), "uncheckedShiftRL64#": ("Word64", "P.shiftRightLogical#"),
           "uncheckedIShiftL64#": ("Int64", "shiftL#"), "uncheckedIShiftRA64#": ("Int64", "P.shiftRight#"),
           "uncheckedIShiftRL64#": ("Int64", "P.shiftRightLogical#")}
# What an array of bytes and memory hold: the type, its name in the functional layer and its size.
STORED = {"Word8": ("Word8", "u8", 1), "Word16": ("Word16", "u16", 2), "Word32": ("Word32", "u32", 4),
          "Word64": ("Word64", "u64", 8), "Word": ("Word", "u64", 8), "Int8": ("Int8", "i8", 1),
          "Int16": ("Int16", "i16", 2), "Int32": ("Int32", "i32", 4), "Int64": ("Int64", "u64", 8), "Int": ("Int", "u64", 8),
          "Char": ("Char", "u8", 1), "WideChar": ("Char", "u32", 4), "Float": ("Float", "f32", 4),
          "Double": ("Double", "f64", 8), "Addr": ("Addr#", "u64", 8)}


def _named(name):
    return name if name[0].isalpha() else f"({name})"


def _applied(meaning, *arguments):
    return f"{arguments[0]} {meaning} {arguments[1]}" if not meaning[0].isalpha() else " ".join((meaning, *arguments))


def _numbers():
    lines = ["infix 4 " + ", ".join([*_COMPARED["Int"], *_COMPARED["Double"]]), "infixl 6 +#, -#, +##, -##",
             "infixl 7 *#, *##, /##"]
    for box, type_ in BOXES:
        lines += [f"type {type_}# = {type_}", f"pattern {box} :: {type_}# -> {type_}", f"pattern {box} x <- !x where {box} !x = x"]
    for type_, table in _COMPARED.items():
        for name, meaning in table.items():
            lines += [f"{_named(name)} :: {type_} -> {type_} -> Int",
                      f"{_named(name)} a b = if {_applied(meaning, 'a', 'b')} then 1 else 0"]
    for type_, table in _BINARY.items():
        for name, meaning in table.items():
            lines += [f"{_named(name)} :: {type_} -> {type_} -> {type_}", f"{_named(name)} a b = {_applied(meaning, 'a', 'b')}"]
    for name, (type_, result, meaning) in _UNARY.items():
        lines += [f"{name} :: {type_} -> {result}", f"{name} a = ({meaning}) a"]
    for name, (type_, meaning) in _SHIFTS.items():
        lines += [f"{name} :: {type_} -> Int -> {type_}", f"{name} a b = P.coerce# ({meaning} (P.coerce# a) b)"]
    return lines


def _accesses():
    """The operations that read and write bytes. An index counts elements, or bytes when the name has `As`."""
    lines = []
    for place, block, frozen, open_ in (("Array", "text", "ByteArray#", "MutableByteArray# s"),
                                        ("OffAddr", "memory", "Addr#", "Addr#")):
        for name, (type_, kind, size) in STORED.items():
            each = [f"{verb}{name}{place}#" if size == 1 else f"{verb}Word8{place}As{name}#" for verb in ("index", "read", "write")]
            signatures = [f"{frozen} -> Int -> {type_}", f"{open_} -> Int -> State# s -> (# State# s, {type_} #)",
                          f"{open_} -> Int -> {type_} -> State# s -> State# s"]
            for own, operation, signature in zip(each, ("get", "get", "set"), signatures):
                lines.append(f'foreign import prim "{block}_{operation}_{kind}" {own} :: {signature}')
            if size > 1:
                for own, verb, signature in zip(each, ("index", "read", "write"), signatures):
                    lines += [f"{verb}{name}{place}# :: {signature}", f"{verb}{name}{place}# a i = {own} a (P.times# i {size})"]
    return lines


PRIM = "\n".join([r'''
{-# LANGUAGE MagicHash, PatternSynonyms, BangPatterns, UnboxedTuples, RankNTypes #-}
module GHC.Prim (module GHC.Prim, State#, RealWorld, seq, coerce, Coercible) where
import Data.Bits
import Data.Coerce
import Data.Int
import Data.Word
import qualified Pcc.Base as P
import Pcc.Base (State#, RealWorld)

newtype Addr# = Addr## Int deriving (Eq, Ord)
data ByteArray#
data MutableByteArray# s
newtype MutVar# s a = MutVar## (P.Array# a)
''', *_numbers(), *_accesses(), r'''
shiftL# :: Int -> Int -> Int
shiftL# = P.shiftLeft#
chr# :: Int -> Char
chr# !n = P.coerce# n

-- More than one word of a result.
foreign import prim "wide_high_product" highProduct# :: Int -> Int -> Int
foreign import prim "wide_high_product_unsigned" highProductWord# :: Word -> Word -> Word
quotRemInt# :: Int -> Int -> (# Int, Int #)
quotRemInt# a b = (# quot a b, rem a b #)
quotRemWord# :: Word -> Word -> (# Word, Word #)
quotRemWord# a b = (# quot a b, rem a b #)
timesWord2# :: Word -> Word -> (# Word, Word #)
timesWord2# a b = (# highProductWord# a b, a * b #)
timesInt2# :: Int -> Int -> (# Int, Int, Int #)
timesInt2# a b = case a * b of !low -> case highProduct# a b of !high -> (# if high == shiftR low 63 then 0 else 1, high, low #)
mulIntMayOflo# :: Int -> Int -> Int
mulIntMayOflo# a b = case timesInt2# a b of (# c, _, _ #) -> c
addIntC#, subIntC# :: Int -> Int -> (# Int, Int #)
addIntC# a b = case a + b of !c -> (# c, if xor a c .&. xor b c < 0 then 1 else 0 #)
subIntC# a b = case a - b of !c -> (# c, if xor a b .&. xor a c < 0 then 1 else 0 #)
addWordC#, subWordC# :: Word -> Word -> (# Word, Int #)
addWordC# a b = case a + b of !c -> (# c, if c < a then 1 else 0 #)
subWordC# a b = (# a - b, if a < b then 1 else 0 #)
plusWord2# :: Word -> Word -> (# Word, Word #)
plusWord2# a b = case a + b of !c -> (# if c < a then 1 else 0, c #)
byteSwap#, byteSwap16#, byteSwap32# :: Word -> Word
byteSwap# = fromIntegral . byteSwap64 . fromIntegral
byteSwap16# x = shiftR x 8 .&. 255 .|. shiftL (x .&. 255) 8
byteSwap32# x = shiftR (byteSwap# x) 32
byteSwap64# :: Word64 -> Word64
byteSwap64# = byteSwap64

-- Addresses.
nullAddr# :: Addr#
nullAddr# = Addr## 0
plusAddr# :: Addr# -> Int -> Addr#
plusAddr# (Addr## a) n = Addr## (a + n)
minusAddr#, remAddr2# :: Addr# -> Addr# -> Int
minusAddr# (Addr## a) (Addr## b) = a - b
remAddr2# (Addr## a) (Addr## b) = rem a b
remAddr# :: Addr# -> Int -> Int
remAddr# (Addr## a) n = rem a n
addr2Int# :: Addr# -> Int
addr2Int# (Addr## a) = a
int2Addr# :: Int -> Addr#
int2Addr# = Addr##

-- Arrays of bytes. They never move, so every one is pinned.
foreign import prim "new_text" newByteArray# :: Int -> State# s -> (# State# s, MutableByteArray# s #)
foreign import prim "new_text" newPinnedByteArray# :: Int -> State# s -> (# State# s, MutableByteArray# s #)
newAlignedPinnedByteArray# :: Int -> Int -> State# s -> (# State# s, MutableByteArray# s #)
newAlignedPinnedByteArray# n _ s = newByteArray# n s
foreign import prim "length" sizeofByteArray# :: ByteArray# -> Int
foreign import prim "length" sizeofMutableByteArray# :: MutableByteArray# s -> Int
foreign import prim "length" getSizeofMutableByteArray# :: MutableByteArray# s -> State# s -> (# State# s, Int #)
foreign import prim "text_address" byteArrayContents# :: ByteArray# -> Addr#
foreign import prim "text_address" mutableByteArrayContents# :: MutableByteArray# s -> Addr#
foreign import prim "shorten_text" shrinkMutableByteArray# :: MutableByteArray# s -> Int -> State# s -> State# s
resizeMutableByteArray# :: MutableByteArray# s -> Int -> State# s -> (# State# s, MutableByteArray# s #)
resizeMutableByteArray# a n s = let old = sizeofMutableByteArray# a in
  if n <= old then case shrinkMutableByteArray# a n s of s1 -> (# s1, a #)
  else case newByteArray# n s of (# s1, b #) -> case copyMutableByteArray# a 0 b 0 old s1 of s2 -> (# s2, b #)
unsafeFreezeByteArray# :: MutableByteArray# s -> State# s -> (# State# s, ByteArray# #)
unsafeFreezeByteArray# a s = (# s, P.coerce# a #)
unsafeThawByteArray# :: ByteArray# -> State# s -> (# State# s, MutableByteArray# s #)
unsafeThawByteArray# a s = (# s, P.coerce# a #)
isByteArrayPinned#, isByteArrayWeaklyPinned# :: ByteArray# -> Int
isByteArrayPinned# _ = 1
isByteArrayWeaklyPinned# _ = 1
isMutableByteArrayPinned# :: MutableByteArray# s -> Int
isMutableByteArrayPinned# _ = 1
sameByteArray# :: ByteArray# -> ByteArray# -> Int
sameByteArray# a b = if P.same# a b then 1 else 0
sameMutableByteArray# :: MutableByteArray# s -> MutableByteArray# s -> Int
sameMutableByteArray# a b = if P.same# a b then 1 else 0
foreign import prim "copy_text" copyInto# :: MutableByteArray# s -> Int -> ByteArray# -> Int -> Int -> State# s -> State# s
foreign import prim "copy_text_to_memory" copyOut# :: Addr# -> Int -> ByteArray# -> Int -> Int -> State# s -> State# s
foreign import prim "copy_memory_to_text" copyIn# :: MutableByteArray# s -> Int -> Addr# -> Int -> Int -> State# s -> State# s
foreign import prim "copy_memory" copyAt# :: Addr# -> Int -> Addr# -> Int -> Int -> State# s -> State# s
copyByteArray# :: ByteArray# -> Int -> MutableByteArray# s -> Int -> Int -> State# s -> State# s
copyByteArray# a i b j n s = copyInto# b j a i n s
copyMutableByteArray#, copyMutableByteArrayNonOverlapping# ::
  MutableByteArray# s -> Int -> MutableByteArray# s -> Int -> Int -> State# s -> State# s
copyMutableByteArray# a i b j n s = copyInto# b j (P.coerce# a) i n s
copyMutableByteArrayNonOverlapping# = copyMutableByteArray#
copyByteArrayToAddr# :: ByteArray# -> Int -> Addr# -> Int -> State# s -> State# s
copyByteArrayToAddr# a i p n s = copyOut# p 0 a i n s
copyMutableByteArrayToAddr# :: MutableByteArray# s -> Int -> Addr# -> Int -> State# s -> State# s
copyMutableByteArrayToAddr# a i p n s = copyOut# p 0 (P.coerce# a) i n s
copyAddrToByteArray# :: Addr# -> MutableByteArray# s -> Int -> Int -> State# s -> State# s
copyAddrToByteArray# p a i n s = copyIn# a i p 0 n s
copyAddrToAddr#, copyAddrToAddrNonOverlapping# :: Addr# -> Addr# -> Int -> State# s -> State# s
copyAddrToAddr# p q n s = copyAt# q 0 p 0 n s
copyAddrToAddrNonOverlapping# = copyAddrToAddr#
foreign import prim "fill_text" setByteArray# :: MutableByteArray# s -> Int -> Int -> Int -> State# s -> State# s
foreign import prim "fill_memory" setAt# :: Addr# -> Int -> Int -> Int -> State# s -> State# s
setAddrRange# :: Addr# -> Int -> Int -> State# s -> State# s
setAddrRange# p n c s = setAt# p 0 n c s
foreign import prim "compare_text" compareByteArrays# :: ByteArray# -> Int -> ByteArray# -> Int -> Int -> Int

-- Variables and the state.
newMutVar# :: a -> State# s -> (# State# s, MutVar# s a #)
newMutVar# x s = case P.newArray# 1 x of !r -> (# s, MutVar## r #)
readMutVar# :: MutVar# s a -> State# s -> (# State# s, a #)
readMutVar# (MutVar## r) s = P.readArray# r 0
writeMutVar# :: MutVar# s a -> a -> State# s -> State# s
writeMutVar# (MutVar## r) x s = case P.writeArray# r 0 x of !_ -> s
sameMutVar# :: MutVar# s a -> MutVar# s a -> Int
sameMutVar# (MutVar## a) (MutVar## b) = if P.same# a b then 1 else 0
realWorld# :: State# RealWorld
realWorld# = P.theWorld
runRW# :: (State# RealWorld -> o) -> o
runRW# f = f P.theWorld
foreign import prim "keep" touch# :: a -> State# s -> State# s
keepAlive# :: a -> State# RealWorld -> (State# RealWorld -> (# State# RealWorld, b #)) -> (# State# RealWorld, b #)
keepAlive# x s f = case f s of (# s1, r #) -> case touch# x s1 of s2 -> (# s2, r #)
seq# :: a -> State# s -> (# State# s, a #)
seq# x s = x `seq` (# s, x #)
noDuplicate# :: State# s -> State# s
noDuplicate# s = s
catch# :: (State# RealWorld -> (# State# RealWorld, a #)) -> (P.SomeException -> State# RealWorld -> (# State# RealWorld, a #))
  -> State# RealWorld -> (# State# RealWorld, a #)
catch# = P.catch#
raise# :: P.SomeException -> b
raise# = P.raise#
raiseIO# :: P.SomeException -> State# RealWorld -> (# State# RealWorld, b #)
raiseIO# e s = P.raise# e
unsafeCoerce# :: a -> b
unsafeCoerce# = P.coerce#
-- "No" only means that nothing is known.
reallyUnsafePtrEquality# :: a -> a -> Int
reallyUnsafePtrEquality# _ _ = 0
'''])
