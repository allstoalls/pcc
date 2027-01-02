"""Addresses, memory and the modules of GHC that show how values and actions are built."""

CSTRING = r'''
{-# LANGUAGE MagicHash, BangPatterns #-}
module GHC.CString where
import GHC.Prim
import Data.Bits
import Data.Word
unpackFoldrCString#, unpackFoldrCStringUtf8# :: Addr# -> (Char -> a -> a) -> a -> a
unpackFoldrCString# p f z = go 0 where
  go i = case indexCharOffAddr# p i of !c -> if c == '\0' then z else f c (go (i + 1))
unpackFoldrCStringUtf8# p f z = go 0 where
  go i = case at i of
    !b | b == 0 -> z
       | b < 128 -> f (chr# b) (go (i + 1))
       | b < 224 -> f (chr# (shiftL (b .&. 31) 6 .|. low (i + 1))) (go (i + 2))
       | b < 240 -> f (chr# (shiftL (b .&. 15) 12 .|. shiftL (low (i + 1)) 6 .|. low (i + 2))) (go (i + 3))
       | otherwise -> f (chr# (shiftL (b .&. 7) 18 .|. shiftL (low (i + 1)) 12 .|. shiftL (low (i + 2)) 6 .|. low (i + 3))) (go (i + 4))
  low i = at i .&. 63
  at :: Int -> Int
  at i = fromIntegral (indexWord8OffAddr# p i)
unpackAppendCString#, unpackAppendCStringUtf8# :: Addr# -> [Char] -> [Char]
unpackAppendCString# p = unpackFoldrCString# p (:)
unpackAppendCStringUtf8# p = unpackFoldrCStringUtf8# p (:)
unpackCString#, unpackCStringUtf8# :: Addr# -> [Char]
unpackCString# p = unpackAppendCString# p []
unpackCStringUtf8# p = unpackAppendCStringUtf8# p []
unpackNBytes# :: Addr# -> Int -> [Char]
unpackNBytes# p n = go 0 where go i = if i >= n then [] else indexCharOffAddr# p i : go (i + 1)
cstringLength# :: Addr# -> Int
cstringLength# p = go 0 where go i = if indexWord8OffAddr# p i == 0 then i else go (i + 1)
'''

PTR = r'''
{-# LANGUAGE MagicHash, RoleAnnotations #-}
module GHC.Ptr where
import GHC.Prim
import Numeric (showHex)
newtype Ptr a = Ptr Addr# deriving (Eq, Ord)
newtype FunPtr a = FunPtr Addr# deriving (Eq, Ord)
instance Show (Ptr a) where
  showsPrec _ (Ptr a) = showString "0x" . showString (replicate (16 - length digits) '0') . showString digits
    where digits = showHex (fromIntegral (addr2Int# a) :: Word) ""
instance Show (FunPtr a) where showsPrec d = showsPrec d . castFunPtrToPtr
nullPtr :: Ptr a
nullPtr = Ptr nullAddr#
castPtr :: Ptr a -> Ptr b
castPtr = coerce
plusPtr :: Ptr a -> Int -> Ptr b
plusPtr (Ptr a) n = Ptr (plusAddr# a n)
minusPtr :: Ptr a -> Ptr b -> Int
minusPtr (Ptr a) (Ptr b) = minusAddr# a b
alignPtr :: Ptr a -> Int -> Ptr a
alignPtr p@(Ptr a) n = case remAddr# a n of { 0 -> p; r -> Ptr (plusAddr# a (n - r)) }
nullFunPtr :: FunPtr a
nullFunPtr = FunPtr nullAddr#
castFunPtr :: FunPtr a -> FunPtr b
castFunPtr = coerce
castFunPtrToPtr :: FunPtr a -> Ptr b
castFunPtrToPtr (FunPtr a) = Ptr a
castPtrToFunPtr :: Ptr a -> FunPtr b
castPtrToFunPtr (Ptr a) = FunPtr a
'''

_STORABLE = (("Int", "Int", 8), ("Word", "Word", 8), ("Char", "WideChar", 4), ("Double", "Double", 8), ("Float", "Float", 4),
             *((f"{name}{size}", f"{name}{size}", size // 8) for name in ("Int", "Word") for size in (8, 16, 32, 64)))

STORABLE = r'''
{-# LANGUAGE MagicHash, UnboxedTuples #-}
module Foreign.Storable where
import Data.Int
import Data.Word
import GHC.Prim
import GHC.Ptr
import Pcc.Base (IO(..))
class Storable a where
  sizeOf, alignment :: a -> Int
  peekElemOff :: Ptr a -> Int -> IO a
  pokeElemOff :: Ptr a -> Int -> a -> IO ()
  peekByteOff :: Ptr b -> Int -> IO a
  pokeByteOff :: Ptr b -> Int -> a -> IO ()
  peek :: Ptr a -> IO a
  poke :: Ptr a -> a -> IO ()
  peekElemOff p i = at# undefined where
    at# x = peekByteOff p (i * sizeOf x) `asTypeOf` fmap (`asTypeOf` x) (peek p)
  pokeElemOff p i x = pokeByteOff p (i * sizeOf x) x
  peekByteOff p n = peek (plusPtr p n)
  pokeByteOff p n = poke (plusPtr p n)
  peek p = peekByteOff p 0
  poke p = pokeByteOff p 0
instance Storable () where { sizeOf _ = 0; alignment _ = 1; peek _ = return (); poke _ _ = return () }
instance Storable Bool where
  sizeOf _ = 4
  alignment _ = 4
  peekByteOff p n = fmap (/= (0 :: Int32)) (peekByteOff p n)
  pokeByteOff p n x = pokeByteOff p n (if x then 1 else 0 :: Int32)
''' + "".join(f"""instance Storable {type_} where
  sizeOf _ = {size}
  alignment _ = {size}
  peekByteOff (Ptr p) n = IO (\\world -> readWord8OffAddrAs{name}# p n world)
  pokeByteOff (Ptr p) n x = IO (\\world -> case writeWord8OffAddrAs{name}# p n x world of world1 -> (# world1, () #))
""" if size > 1 else f"""instance Storable {type_} where
  sizeOf _ = 1
  alignment _ = 1
  peekByteOff (Ptr p) n = IO (\\world -> read{name}OffAddr# p n world)
  pokeByteOff (Ptr p) n x = IO (\\world -> case write{name}OffAddr# p n x world of world1 -> (# world1, () #))
""" for type_, name, size in _STORABLE) + "".join(f"""instance Storable ({type_} a) where
  sizeOf _ = 8
  alignment _ = 8
  peekByteOff (Ptr p) n = IO (\\world -> case readWord8OffAddrAsAddr# p n world of (# world1, a #) -> (# world1, {type_} a #))
  pokeByteOff (Ptr p) n ({type_} a) = IO (\\world -> case writeWord8OffAddrAsAddr# p n a world of world1 -> (# world1, () #))
""" for type_ in ("Ptr", "FunPtr"))

FOREIGN_PTR_NAMES = """Ptr, nullPtr, castPtr, plusPtr, alignPtr, minusPtr, FunPtr, nullFunPtr, castFunPtr, castFunPtrToPtr,
  castPtrToFunPtr, freeHaskellFunPtr, IntPtr(..), ptrToIntPtr, intPtrToPtr, WordPtr(..), ptrToWordPtr, wordPtrToPtr"""
FOREIGN_PTR = r'''
{-# LANGUAGE MagicHash, DerivingStrategies, GeneralizedNewtypeDeriving #-}
module Foreign.Ptr (''' + FOREIGN_PTR_NAMES + r''') where
import Data.Bits
import Foreign.Storable
import GHC.Prim
import GHC.Ptr
newtype IntPtr = IntPtr Int deriving newtype (Eq, Ord, Num, Enum, Real, Integral, Bits, FiniteBits, Bounded, Storable)
newtype WordPtr = WordPtr Word deriving newtype (Eq, Ord, Num, Enum, Real, Integral, Bits, FiniteBits, Bounded, Storable)
instance Show IntPtr where showsPrec d (IntPtr n) = showParen (d > 10) (showString "IntPtr " . showsPrec 11 n)
instance Show WordPtr where showsPrec d (WordPtr n) = showParen (d > 10) (showString "WordPtr " . showsPrec 11 n)
ptrToIntPtr :: Ptr a -> IntPtr
ptrToIntPtr (Ptr a) = IntPtr (addr2Int# a)
intPtrToPtr :: IntPtr -> Ptr a
intPtrToPtr (IntPtr n) = Ptr (int2Addr# n)
ptrToWordPtr :: Ptr a -> WordPtr
ptrToWordPtr (Ptr a) = WordPtr (fromIntegral (addr2Int# a))
wordPtrToPtr :: WordPtr -> Ptr a
wordPtrToPtr (WordPtr n) = Ptr (int2Addr# (fromIntegral n))
freeHaskellFunPtr :: FunPtr a -> IO ()
freeHaskellFunPtr _ = return ()
'''

MARSHAL = r'''
{-# LANGUAGE MagicHash, UnboxedTuples, ForeignFunctionInterface #-}
module Pcc.Marshal where
import Foreign.Storable
import GHC.Prim
import GHC.Ptr
import Pcc.Base (IO(..), IOException(..), IOErrorType(..), ioError)
type FinalizerPtr a = FunPtr (Ptr a -> IO ())
foreign import ccall "malloc" malloc# :: Int -> IO (Ptr a)
foreign import ccall "calloc" calloc# :: Int -> Int -> IO (Ptr a)
foreign import ccall "realloc" realloc# :: Ptr a -> Int -> IO (Ptr b)
foreign import ccall "free" free :: Ptr a -> IO ()
foreign import ccall "&free" finalizerFree :: FinalizerPtr a
found# :: String -> IO (Ptr a) -> IO (Ptr a)
found# name get = get >>= \p -> if p == nullPtr then ioError (IOError Nothing ResourceExhausted name "out of memory" Nothing Nothing) else return p
mallocBytes, callocBytes :: Int -> IO (Ptr a)
mallocBytes n = found# "malloc" (malloc# (max 1 n))
callocBytes n = found# "calloc" (calloc# 1 (max 1 n))
reallocBytes :: Ptr a -> Int -> IO (Ptr a)
reallocBytes p n = if n == 0 then free p >> return nullPtr else found# "realloc" (realloc# p n)
allocaBytes :: Int -> (Ptr a -> IO b) -> IO b
allocaBytes n f = IO (\world -> case newPinnedByteArray# n world of
  (# world1, a #) -> case f (Ptr (mutableByteArrayContents# a)) of
    IO m -> case m world1 of (# world2, r #) -> case touch# a world2 of world3 -> (# world3, r #))
allocaBytesAligned :: Int -> Int -> (Ptr a -> IO b) -> IO b
allocaBytesAligned n _ = allocaBytes n
alloca :: Storable a => (Ptr a -> IO b) -> IO b
alloca = go undefined where
  go :: Storable a => a -> (Ptr a -> IO b) -> IO b
  go x = allocaBytes (sizeOf x)
malloc, calloc :: Storable a => IO (Ptr a)
malloc = go undefined where { go :: Storable a => a -> IO (Ptr a); go x = mallocBytes (sizeOf x) }
calloc = go undefined where { go :: Storable a => a -> IO (Ptr a); go x = callocBytes (sizeOf x) }
realloc :: Storable b => Ptr a -> IO (Ptr b)
realloc p = go undefined where go x = fmap (`asPointer` x) (reallocBytes (castPtr p) (sizeOf x))
asPointer :: Ptr a -> a -> Ptr a
asPointer p _ = p

copyBytes, moveBytes :: Ptr a -> Ptr a -> Int -> IO ()
copyBytes (Ptr to) (Ptr from) n = IO (\world -> case copyAddrToAddr# from to n world of world1 -> (# world1, () #))
moveBytes = copyBytes
with :: Storable a => a -> (Ptr a -> IO b) -> IO b
with x f = allocaBytes (sizeOf x) (\p -> poke p x >> f p)
new :: Storable a => a -> IO (Ptr a)
new x = mallocBytes (sizeOf x) >>= \p -> poke p x >> return p
fromBool :: Num a => Bool -> a
fromBool x = if x then 1 else 0
toBool :: (Eq a, Num a) => a -> Bool
toBool = (/= 0)
maybeNew :: (a -> IO (Ptr b)) -> Maybe a -> IO (Ptr b)
maybeNew = maybe (return nullPtr)
maybeWith :: (a -> (Ptr b -> IO c) -> IO c) -> Maybe a -> (Ptr b -> IO c) -> IO c
maybeWith = maybe (\f -> f nullPtr)
maybePeek :: (Ptr a -> IO b) -> Ptr a -> IO (Maybe b)
maybePeek f p = if p == nullPtr then return Nothing else fmap Just (f p)
withMany :: (a -> (b -> r) -> r) -> [a] -> ([b] -> r) -> r
withMany _ [] f = f []
withMany w (x:xs) f = w x (\y -> withMany w xs (\ys -> f (y : ys)))

size# :: Storable a => Ptr a -> Int
size# p = go p undefined where { go :: Storable a => Ptr a -> a -> Int; go _ x = sizeOf x }
advancePtr :: Storable a => Ptr a -> Int -> Ptr a
advancePtr p n = plusPtr p (n * size# p)
mallocArray, mallocArray0, callocArray, callocArray0 :: Storable a => Int -> IO (Ptr a)
mallocArray n = go nullPtr where { go :: Storable a => Ptr a -> IO (Ptr a); go p = mallocBytes (n * size# p) }
mallocArray0 n = mallocArray (n + 1)
callocArray n = go nullPtr where { go :: Storable a => Ptr a -> IO (Ptr a); go p = callocBytes (n * size# p) }
callocArray0 n = callocArray (n + 1)
reallocArray, reallocArray0 :: Storable a => Ptr a -> Int -> IO (Ptr a)
reallocArray p n = reallocBytes p (n * size# p)
reallocArray0 p n = reallocArray p (n + 1)
allocaArray, allocaArray0 :: Storable a => Int -> (Ptr a -> IO b) -> IO b
allocaArray n = go nullPtr where { go :: Storable a => Ptr a -> (Ptr a -> IO b) -> IO b; go p = allocaBytes (n * size# p) }
allocaArray0 n = allocaArray (n + 1)
peekArray :: Storable a => Int -> Ptr a -> IO [a]
peekArray n p = go (n - 1) [] where go i xs = if i < 0 then return xs else peekElemOff p i >>= \x -> go (i - 1) (x : xs)
peekArray0 :: (Storable a, Eq a) => a -> Ptr a -> IO [a]
peekArray0 end p = lengthArray0 end p >>= \n -> peekArray n p
pokeArray :: Storable a => Ptr a -> [a] -> IO ()
pokeArray p = go 0 where { go _ [] = return (); go i (x:xs) = pokeElemOff p i x >> go (i + 1) xs }
pokeArray0 :: Storable a => a -> Ptr a -> [a] -> IO ()
pokeArray0 end p xs = pokeArray p (xs ++ [end])
newArray :: Storable a => [a] -> IO (Ptr a)
newArray xs = mallocArray (length xs) >>= \p -> pokeArray p xs >> return p
newArray0 :: Storable a => a -> [a] -> IO (Ptr a)
newArray0 end xs = newArray (xs ++ [end])
withArray :: Storable a => [a] -> (Ptr a -> IO b) -> IO b
withArray xs f = withArrayLen xs (\_ p -> f p)
withArray0 :: Storable a => a -> [a] -> (Ptr a -> IO b) -> IO b
withArray0 end xs = withArray (xs ++ [end])
withArrayLen :: Storable a => [a] -> (Int -> Ptr a -> IO b) -> IO b
withArrayLen xs f = let n = length xs in allocaArray n (\p -> pokeArray p xs >> f n p)
withArrayLen0 :: Storable a => a -> [a] -> (Int -> Ptr a -> IO b) -> IO b
withArrayLen0 end xs f = withArrayLen (xs ++ [end]) (\n p -> f (n - 1) p)
copyArray, moveArray :: Storable a => Ptr a -> Ptr a -> Int -> IO ()
copyArray to from n = copyBytes to from (n * size# to)
moveArray = copyArray
lengthArray0 :: (Storable a, Eq a) => a -> Ptr a -> IO Int
lengthArray0 end p = go 0 where go i = peekElemOff p i >>= \x -> if x == end then return i else go (i + 1)
'''
FILL_BYTES = r'''
{-# LANGUAGE MagicHash, UnboxedTuples #-}
module Foreign.Marshal.Utils (with, new, fromBool, toBool, maybeNew, maybeWith, maybePeek, withMany, copyBytes, moveBytes,
  fillBytes) where
import Data.Word
import GHC.Prim
import GHC.Ptr
import Pcc.Base (IO(..))
import Pcc.Marshal
fillBytes :: Ptr a -> Word8 -> Int -> IO ()
fillBytes (Ptr p) x n = IO (\world -> case setAddrRange# p n (fromIntegral x) world of world1 -> (# world1, () #))
'''
ALLOC_NAMES = """alloca, allocaBytes, allocaBytesAligned, malloc, mallocBytes, calloc, callocBytes, realloc, reallocBytes, free,
  FinalizerPtr, finalizerFree"""
ARRAY_NAMES = """mallocArray, mallocArray0, allocaArray, allocaArray0, reallocArray, reallocArray0, callocArray, callocArray0,
  peekArray, peekArray0, pokeArray, pokeArray0, newArray, newArray0, withArray, withArray0, withArrayLen, withArrayLen0,
  copyArray, moveArray, lengthArray0, advancePtr"""

# A finalizer runs when the program asks for it. The end of the pointer does not run it yet.
GHC_FOREIGN_PTR = r'''
{-# LANGUAGE MagicHash, UnboxedTuples, ForeignFunctionInterface #-}
module GHC.ForeignPtr where
import Data.IORef
import Foreign.Storable
import GHC.Prim
import GHC.Ptr
import Pcc.Base (IO(..))
import Pcc.Marshal (FinalizerPtr, size#)
data ForeignPtr a = ForeignPtr !Addr# !ForeignPtrContents
newtype Finalizers = HaskellFinalizers [IO ()]
data ForeignPtrContents = PlainForeignPtr !(IORef Finalizers) | FinalPtr
  | MallocPtr !(MutableByteArray# RealWorld) !(IORef Finalizers) | PlainPtr !(MutableByteArray# RealWorld)
type FinalizerEnvPtr env a = FunPtr (Ptr env -> Ptr a -> IO ())
foreign import ccall "dynamic" run# :: FinalizerPtr a -> Ptr a -> IO ()
foreign import ccall "dynamic" runWith# :: FinalizerEnvPtr env a -> Ptr env -> Ptr a -> IO ()
instance Eq (ForeignPtr a) where p == q = unsafeForeignPtrToPtr p == unsafeForeignPtrToPtr q
instance Ord (ForeignPtr a) where compare p q = compare (unsafeForeignPtrToPtr p) (unsafeForeignPtrToPtr q)
instance Show (ForeignPtr a) where showsPrec d = showsPrec d . unsafeForeignPtrToPtr
newForeignPtr_ :: Ptr a -> IO (ForeignPtr a)
newForeignPtr_ (Ptr a) = fmap (ForeignPtr a . PlainForeignPtr) (newIORef (HaskellFinalizers []))
newConcForeignPtr :: Ptr a -> IO () -> IO (ForeignPtr a)
newConcForeignPtr p end = newForeignPtr_ p >>= \f -> addForeignPtrConcFinalizer f end >> return f
mallocForeignPtr, mallocPlainForeignPtr :: Storable a => IO (ForeignPtr a)
mallocForeignPtr = go nullPtr where { go :: Storable a => Ptr a -> IO (ForeignPtr a); go p = mallocForeignPtrBytes (size# p) }
mallocPlainForeignPtr = go nullPtr where { go :: Storable a => Ptr a -> IO (ForeignPtr a); go p = mallocPlainForeignPtrBytes (size# p) }
mallocForeignPtrBytes, mallocPlainForeignPtrBytes :: Int -> IO (ForeignPtr a)
mallocForeignPtrBytes n
  | n < 0 = errorWithoutStackTrace "mallocForeignPtrBytes: size must be >= 0"
  | otherwise = newIORef (HaskellFinalizers []) >>= \r -> IO (\world -> case newPinnedByteArray# n world of
      (# world1, a #) -> (# world1, ForeignPtr (mutableByteArrayContents# a) (MallocPtr a r) #))
mallocPlainForeignPtrBytes n
  | n < 0 = errorWithoutStackTrace "mallocPlainForeignPtrBytes: size must be >= 0"
  | otherwise = IO (\world -> case newPinnedByteArray# n world of
      (# world1, a #) -> (# world1, ForeignPtr (mutableByteArrayContents# a) (PlainPtr a) #))
mallocForeignPtrAlignedBytes, mallocPlainForeignPtrAlignedBytes :: Int -> Int -> IO (ForeignPtr a)
mallocForeignPtrAlignedBytes n _ = mallocForeignPtrBytes n
mallocPlainForeignPtrAlignedBytes n _ = mallocPlainForeignPtrBytes n
unsafeForeignPtrToPtr :: ForeignPtr a -> Ptr a
unsafeForeignPtrToPtr (ForeignPtr a _) = Ptr a
castForeignPtr :: ForeignPtr a -> ForeignPtr b
castForeignPtr = coerce
plusForeignPtr :: ForeignPtr a -> Int -> ForeignPtr b
plusForeignPtr (ForeignPtr a c) n = ForeignPtr (plusAddr# a n) c
touchForeignPtr :: ForeignPtr a -> IO ()
touchForeignPtr (ForeignPtr _ c) = IO (\world -> case touch# c world of world1 -> (# world1, () #))
withForeignPtr, unsafeWithForeignPtr :: ForeignPtr a -> (Ptr a -> IO b) -> IO b
withForeignPtr p@(ForeignPtr a c) f = case f (Ptr a) of
  IO m -> IO (\world -> case m world of (# world1, r #) -> case touch# c world1 of world2 -> (# world2, r #))
unsafeWithForeignPtr = withForeignPtr
finalizers# :: ForeignPtr a -> Maybe (IORef Finalizers)
finalizers# (ForeignPtr _ c) = case c of { PlainForeignPtr r -> Just r; MallocPtr _ r -> Just r; _ -> Nothing }
addForeignPtrConcFinalizer :: ForeignPtr a -> IO () -> IO ()
addForeignPtrConcFinalizer p end = case finalizers# p of
  Just r -> modifyIORef r (\(HaskellFinalizers ends) -> HaskellFinalizers (end : ends))
  Nothing -> errorWithoutStackTrace "GHC.ForeignPtr: attempt to add a finalizer to plain pointer or a final pointer"
addForeignPtrFinalizer :: FinalizerPtr a -> ForeignPtr a -> IO ()
addForeignPtrFinalizer end p = addForeignPtrConcFinalizer p (run# end (unsafeForeignPtrToPtr p))
addForeignPtrFinalizerEnv :: FinalizerEnvPtr env a -> Ptr env -> ForeignPtr a -> IO ()
addForeignPtrFinalizerEnv end env p = addForeignPtrConcFinalizer p (runWith# end env (unsafeForeignPtrToPtr p))
finalizeForeignPtr :: ForeignPtr a -> IO ()
finalizeForeignPtr p = case finalizers# p of
  Just r -> readIORef r >>= \(HaskellFinalizers ends) -> writeIORef r (HaskellFinalizers []) >> sequence_ ends
  Nothing -> return ()
newForeignPtr :: FinalizerPtr a -> Ptr a -> IO (ForeignPtr a)
newForeignPtr end p = newForeignPtr_ p >>= \f -> addForeignPtrFinalizer end f >> return f
newForeignPtrEnv :: FinalizerEnvPtr env a -> Ptr env -> Ptr a -> IO (ForeignPtr a)
newForeignPtrEnv end env p = newForeignPtr_ p >>= \f -> addForeignPtrFinalizerEnv end env f >> return f
mallocForeignPtrArray, mallocForeignPtrArray0 :: Storable a => Int -> IO (ForeignPtr a)
mallocForeignPtrArray n = go nullPtr where { go :: Storable a => Ptr a -> IO (ForeignPtr a); go p = mallocForeignPtrBytes (n * size# p) }
mallocForeignPtrArray0 n = mallocForeignPtrArray (n + 1)
'''
FOREIGN_FOREIGN_PTR_NAMES = """ForeignPtr, FinalizerPtr, FinalizerEnvPtr, newForeignPtr, newForeignPtr_, newForeignPtrEnv,
  addForeignPtrFinalizer, addForeignPtrFinalizerEnv, withForeignPtr, finalizeForeignPtr, touchForeignPtr, castForeignPtr,
  plusForeignPtr, mallocForeignPtr, mallocForeignPtrBytes, mallocForeignPtrArray, mallocForeignPtrArray0"""
CONCURRENT = r'''
module Foreign.Concurrent where
import GHC.ForeignPtr (ForeignPtr, addForeignPtrConcFinalizer, newConcForeignPtr)
import GHC.Ptr (Ptr)
newForeignPtr :: Ptr a -> IO () -> IO (ForeignPtr a)
newForeignPtr = newConcForeignPtr
addForeignPtrFinalizer :: ForeignPtr a -> IO () -> IO ()
addForeignPtrFinalizer = addForeignPtrConcFinalizer
'''

_C_TYPES = {
    "CChar": "Int8", "CSChar": "Int8", "CUChar": "Word8", "CShort": "Int16", "CUShort": "Word16", "CInt": "Int32",
    "CUInt": "Word32", "CLong": "Int64", "CULong": "Word64", "CPtrdiff": "Int64", "CSize": "Word64", "CWchar": "Int32",
    "CSigAtomic": "Int32", "CLLong": "Int64", "CULLong": "Word64", "CBool": "Word8", "CIntPtr": "Int64",
    "CUIntPtr": "Word64", "CIntMax": "Int64", "CUIntMax": "Word64"}


def _c_types(module, whole, other=""):
    return ("{-# LANGUAGE DerivingStrategies, GeneralizedNewtypeDeriving #-}\n"
            f"module {module} where\nimport Data.Bits\nimport Data.Int\nimport Data.Word\nimport Foreign.Storable\n" + "".join(
                f"newtype {name} = {name} {type_} deriving newtype (Eq, Ord, Num, Enum, Real, Integral, Bits, FiniteBits, "
                "Bounded, Storable, Read, Show)\n" for name, type_ in whole.items()) + other)


C_TYPES = _c_types("Foreign.C.Types", _C_TYPES, "".join(
    f"newtype {name} = {name} {type_} deriving newtype (Eq, Ord, Num, Enum, Real, {more}Storable, Read, Show)\n"
    for name, type_, more in (("CTime", "Int64", ""), ("CClock", "Word64", ""), ("CUSeconds", "Word32", ""),
                              ("CSUSeconds", "Int32", ""),
                              ("CFloat", "Float", "Fractional, Floating, RealFrac, RealFloat, "),
                              ("CDouble", "Double", "Fractional, Floating, RealFrac, RealFloat, "))))
POSIX_TYPES = _c_types("System.Posix.Types", {
    "CDev": "Int32", "CIno": "Word64", "CMode": "Word16", "COff": "Int64", "CPid": "Int32", "CSsize": "Int64",
    "CGid": "Word32", "CNlink": "Word16", "CUid": "Word32", "Fd": "Int32"})

C_STRING = r'''
{-# LANGUAGE MagicHash #-}
module Foreign.C.String where
import Data.Char (chr, ord)
import Data.Word
import Foreign.C.Types
import Foreign.Storable
import GHC.Ptr
import Pcc.Base (encodeUtf8#, decodeUtf8#)
import Pcc.Marshal
type CString = Ptr CChar
type CStringLen = (Ptr CChar, Int)
-- The encoding is UTF-8.
peekCString, peekCAString :: CString -> IO String
peekCString p = lengthArray0 0 p >>= \n -> peekCStringLen (p, n)
peekCAString p = lengthArray0 0 p >>= \n -> peekCAStringLen (p, n)
peekCStringLen, peekCAStringLen :: CStringLen -> IO String
peekCStringLen (p, n) = fmap (decodeUtf8# . map fromIntegral) (peekArray n (castPtr p :: Ptr Word8))
peekCAStringLen (p, n) = fmap (map castCCharToChar) (peekArray n p)
bytes# :: String -> [CChar]
bytes# = map fromIntegral . encodeUtf8#
newCString, newCAString :: String -> IO CString
newCString = newArray0 0 . bytes#
newCAString = newArray0 0 . map castCharToCChar
newCStringLen, newCAStringLen :: String -> IO CStringLen
newCStringLen s = let b = bytes# s in newArray b >>= \p -> return (p, length b)
newCAStringLen s = newArray (map castCharToCChar s) >>= \p -> return (p, length s)
withCString, withCAString :: String -> (CString -> IO a) -> IO a
withCString = withArray0 0 . bytes#
withCAString = withArray0 0 . map castCharToCChar
withCStringLen, withCAStringLen :: String -> (CStringLen -> IO a) -> IO a
withCStringLen s f = withArrayLen (bytes# s) (\n p -> f (p, n))
withCAStringLen s f = withArrayLen (map castCharToCChar s) (\n p -> f (p, n))
castCharToCChar :: Char -> CChar
castCharToCChar = fromIntegral . ord
castCCharToChar :: CChar -> Char
castCCharToChar c = chr (fromIntegral (fromIntegral c :: Word8))
castCharToCUChar :: Char -> CUChar
castCharToCUChar = fromIntegral . ord
castCUCharToChar :: CUChar -> Char
castCUCharToChar = chr . fromIntegral
castCharToCSChar :: Char -> CSChar
castCharToCSChar = fromIntegral . ord
castCSCharToChar :: CSChar -> Char
castCSCharToChar c = chr (fromIntegral (fromIntegral c :: Word8))
'''
STABLE_PTR = r'''
{-# LANGUAGE MagicHash #-}
module Foreign.StablePtr where
import GHC.Ptr
import Pcc.Base (coerce#)
-- The value itself. It lives as long as the pointer, so nothing has to be freed.
newtype StablePtr a = StablePtr# a
newStablePtr :: a -> IO (StablePtr a)
newStablePtr = return . StablePtr#
deRefStablePtr :: StablePtr a -> IO a
deRefStablePtr (StablePtr# x) = return x
freeStablePtr :: StablePtr a -> IO ()
freeStablePtr _ = return ()
'''

GHC_FLOAT = r'''
{-# LANGUAGE MagicHash #-}
module GHC.Float (module GHC.Float, Float(F#), Double(D#), Floating(..), RealFloat(..), floatToDigits, roundTo) where
import Data.Word
import GHC.Prim
import Pcc.Numeric (floatToDigits, roundTo)
foreign import prim "bits_of_f64" castDoubleToWord64 :: Double -> Word64
foreign import prim "f64_of_bits" castWord64ToDouble :: Word64 -> Double
foreign import prim "bits_of_f32" castFloatToWord32 :: Float -> Word32
foreign import prim "f32_of_bits" castWord32ToFloat :: Word32 -> Float
int2Double :: Int -> Double
int2Double = fromIntegral
double2Int :: Double -> Int
double2Int = truncate
int2Float :: Int -> Float
int2Float = fromIntegral
float2Int :: Float -> Int
float2Int = truncate
float2Double :: Float -> Double
float2Double = realToFrac
double2Float :: Double -> Float
double2Float = realToFrac
showSignedFloat :: RealFloat a => (a -> ShowS) -> Int -> a -> ShowS
showSignedFloat f d x = if x < 0 || isNegativeZero x then showParen (d > 6) (showChar '-' . f (negate x)) else f x
'''

GHC_ST = r'''
{-# LANGUAGE MagicHash, UnboxedTuples #-}
module GHC.ST (module GHC.ST, ST(..), runST, unsafeInterleaveST) where
import GHC.Prim
import Pcc.Base (ST(..), runST, unsafeInterleaveST, coerce#)
type STRep s a = State# s -> (# State# s, a #)
data STret s a = STret (State# s) a
unST# :: ST s a -> STRep s a
unST# (ST m) = m
unsafeIOToST :: IO a -> ST s a
unsafeIOToST = coerce#
unsafeSTToIO :: ST s a -> IO a
unsafeSTToIO = coerce#
unsafeDupableInterleaveST :: ST s a -> ST s a
unsafeDupableInterleaveST = unsafeInterleaveST
'''
GHC_IO = r'''
{-# LANGUAGE MagicHash, UnboxedTuples, RankNTypes #-}
module GHC.IO (module GHC.IO, IO(..), unsafePerformIO, unsafeInterleaveIO, unsafeIOToST, unsafeSTToIO, stToIO, throwIO, catch,
  evaluate, onException, bracket, finally, mask, mask_, uninterruptibleMask, uninterruptibleMask_, FilePath) where
import GHC.Prim
import GHC.ST (unsafeIOToST, unsafeSTToIO)
import Pcc.Base (IO(..), ST(..), coerce#, unsafePerformIO, unsafeInterleaveIO, stToIO, throwIO, catch, evaluate, onException,
  bracket, finally, mask, mask_, uninterruptibleMask, uninterruptibleMask_)
unIO :: IO a -> (State# RealWorld -> (# State# RealWorld, a #))
unIO (IO m) = m
ioToST :: IO a -> ST RealWorld a
ioToST (IO m) = ST m
unsafeDupablePerformIO :: IO a -> a
unsafeDupablePerformIO = unsafePerformIO
unsafeDupableInterleaveIO :: IO a -> IO a
unsafeDupableInterleaveIO = unsafeInterleaveIO
unsafeUnmask :: IO a -> IO a
unsafeUnmask m = m
noDuplicate :: IO ()
noDuplicate = return ()
'''

_BASE_NAMES = """GHC.Prim, module Prelude, IO(..), Int(I#), Word(W#), Char(C#), Double(D#), Float(F#), NonEmpty(..),
  Alternative(..), MonadPlus(..), Void, ord, liftA, liftA3, join, when, ap, liftM, liftM2, foldM, build, augment, isTrue#,
  returnIO, bindIO, thenIO, unIO, oneShot, unpackCString#, unpackAppendCString#, unpackFoldrCString#, unpackCStringUtf8#,
  unpackNBytes#, cstringLength#"""
GHC_BASE = r'''
{-# LANGUAGE MagicHash, UnboxedTuples #-}
module GHC.Base (module GHC.Base, module ''' + _BASE_NAMES + r''') where
import Control.Applicative (Alternative(..), liftA, liftA3)
import Control.Monad
import Data.Char (ord)
import Data.List.NonEmpty (NonEmpty(..))
import Data.Void (Void)
import Data.Word (Word)
import GHC.CString
import GHC.Exts (build, augment, isTrue#, oneShot)
import GHC.IO (unIO)
import GHC.Prim
import Pcc.Base (IO(..), returnIO, bindIO, thenIO)
unsafeChr :: Int -> Char
unsafeChr n = chr# n
eqInt, neInt, gtInt, geInt, ltInt, leInt :: Int -> Int -> Bool
eqInt = (==)
neInt = (/=)
gtInt = (>)
geInt = (>=)
ltInt = (<)
leInt = (<=)
quotInt, remInt, divInt, modInt :: Int -> Int -> Int
quotInt = quot
remInt = rem
divInt = div
modInt = mod
quotRemInt, divModInt :: Int -> Int -> (Int, Int)
quotRemInt = quotRem
divModInt = divMod
maxInt, minInt :: Int
maxInt = maxBound
minInt = minBound
eqString :: String -> String -> Bool
eqString = (==)
'''
GHC_TYPES = r'''
{-# LANGUAGE MagicHash #-}
module GHC.Types (Int(I#), Word(W#), Char(C#), Double(D#), Float(F#), Bool(..), Ordering(..), IO(..), SPEC(..), Type, Constraint,
  Coercible, isTrue#) where
import Data.Coerce
import Data.Kind
import Data.Word (Word)
import GHC.Exts (SPEC(..), isTrue#)
import GHC.Prim
import Pcc.Base (IO(..))
'''
SHOW_NAMES = "Show(..), ShowS, shows, showChar, showString, showParen, showSpace, showCommaSpace, showList__, intToDigit, appPrec, appPrec1"
GHC_SHOW = "module GHC.Show (" + SHOW_NAMES + r''') where
import Data.Char (intToDigit)
import Text.Show
showSpace, showCommaSpace :: ShowS
showSpace = showChar ' '
showCommaSpace = showString ", "
showList__ :: (a -> ShowS) -> [a] -> ShowS
showList__ = showListWith
appPrec, appPrec1 :: Int
appPrec = 10
appPrec1 = 11
'''
GHC_CHAR = r'''
module GHC.Char where
import qualified Data.Char
chr :: Int -> Char
chr = Data.Char.chr
eqChar, neChar :: Char -> Char -> Bool
eqChar = (==)
neChar = (/=)
'''
BYTE_ORDER = r'''
module GHC.ByteOrder where
data ByteOrder = BigEndian | LittleEndian deriving (Eq, Ord, Bounded, Enum, Read, Show)
targetByteOrder :: ByteOrder
targetByteOrder = LittleEndian
'''
VERSION = r'''
module Data.Version where
import Data.List (intercalate, sort)
data Version = Version { versionBranch :: [Int], versionTags :: [String] } deriving (Read, Show)
instance Eq Version where a == b = versionBranch a == versionBranch b && sort (versionTags a) == sort (versionTags b)
instance Ord Version where compare a b = compare (versionBranch a) (versionBranch b)
showVersion :: Version -> String
showVersion (Version branch tags) = intercalate "." (map show branch) ++ concatMap ('-' :) tags
makeVersion :: [Int] -> Version
makeVersion b = Version b []
'''

ARRAY_BYTE = r'''
{-# LANGUAGE MagicHash, UnboxedTuples, TypeFamilies #-}
module Data.Array.Byte where
import Control.DeepSeq (NFData)
import Data.Bits
import Data.Data (Data(..), mkNoRepType)
import Data.Semigroup
import Data.Word
import GHC.IsList
import GHC.Prim
import GHC.Show (intToDigit)
import Language.Haskell.TH.Syntax (Lift)
import Pcc.Base (ST(..), runST)
data ByteArray = ByteArray ByteArray#
data MutableByteArray s = MutableByteArray (MutableByteArray# s)
instance NFData ByteArray
instance NFData (MutableByteArray s)
instance Lift ByteArray
instance Data ByteArray where
  toConstr _ = errorWithoutStackTrace "toConstr"
  gunfold _ _ = errorWithoutStackTrace "gunfold"
  dataTypeOf _ = mkNoRepType "Data.Array.Byte.ByteArray"
size# :: ByteArray -> Int
size# (ByteArray a) = sizeofByteArray# a
instance Eq ByteArray where
  x@(ByteArray a) == y@(ByteArray b) = size# x == size# y && compareByteArrays# a 0 b 0 (size# x) == 0
instance Eq (MutableByteArray s) where MutableByteArray a == MutableByteArray b = sameMutableByteArray# a b == 1
-- Shorter arrays come first.
instance Ord ByteArray where
  compare x@(ByteArray a) y@(ByteArray b) = compare (size# x) (size# y) <> compare (compareByteArrays# a 0 b 0 (size# x)) 0
instance Show ByteArray where
  showsPrec _ x@(ByteArray a) = showString "[" . go 0 where
    go i | i == size# x = showChar ']'
         | otherwise = (if i == 0 then id else showString ", ") . showString "0x" . hex (indexWord8Array# a i) . go (i + 1)
    hex n = showChar (digit (shiftR n 4)) . showChar (digit (n .&. 15))
    digit = intToDigit . fromIntegral
instance IsList ByteArray where
  type Item ByteArray = Word8
  fromList xs = fromListN (length xs) xs
  fromListN n xs = made# n (\m s -> write m 0 xs s) where
    write _ _ [] s = s
    write m i (y:ys) s = case writeWord8Array# m i y s of s1 -> write m (i + 1) ys s1
  toList x@(ByteArray a) = [indexWord8Array# a i | i <- [0 .. size# x - 1]]
made# :: Int -> (forall s. MutableByteArray# s -> State# s -> State# s) -> ByteArray
made# n f = runST (ST (\s -> case newByteArray# n s of
  (# s1, m #) -> case f m s1 of s2 -> case unsafeFreezeByteArray# m s2 of (# s3, a #) -> (# s3, ByteArray a #)))
foreign import prim "concat_text" appendBytes# :: ByteArray# -> ByteArray# -> ByteArray#
instance Semigroup ByteArray where
  ByteArray x <> ByteArray y = ByteArray (appendBytes# x y)
  stimes n x = if n < 0 then errorWithoutStackTrace "stimes: negative multiplier" else sconcat# (replicate (fromIntegral n) x)
instance Monoid ByteArray where
  mempty = sconcat# []
  mconcat = sconcat#
sconcat# :: [ByteArray] -> ByteArray
sconcat# xs = made# (sum (map size# xs)) (\m s -> copy m 0 xs s) where
  copy _ _ [] s = s
  copy m i (y@(ByteArray a) : ys) s = case copyByteArray# a 0 m i (size# y) s of s1 -> copy m (i + size# y) ys s1
'''
