{-# LANGUAGE MagicHash, UnboxedTuples #-}
import GHC.Exts
import GHC.Word
import GHC.ST
import Foreign
import Foreign.C.Types
import Foreign.C.String
import Data.Array.Byte
import GHC.Base (unsafeChr)

foreign import ccall unsafe "string.h strlen" c_strlen :: CString -> IO CSize
foreign import ccall unsafe "toupper" c_toupper :: CInt -> CInt

fill :: Int -> [Word8]
fill (I# n) = runST (ST $ \s0 -> case newByteArray# n s0 of
  (# s1, m #) -> let go i s | isTrue# (i >=# n) = s
                            | otherwise = case writeWord8Array# m i (wordToWord8# (int2Word# (i *# 3#))) s of s' -> go (i +# 1#) s'
    in case go 0# s1 of
      s2 -> case unsafeFreezeByteArray# m s2 of
        (# s3, a #) -> (# s3, [W8# (indexWord8Array# a i) | I# i <- [0 .. I# (n -# 1#)]] #))

main :: IO ()
main = do
  print (fill 10)
  print (unpackCString# "hello"#, I# (cstringLength# "hello"#))
  n <- withCString "Grüße" c_strlen
  print n
  print (map (unsafeChr . fromIntegral . c_toupper . fromIntegral . fromEnum) "shout")
  allocaArray 4 $ \p -> do
    pokeArray p [1, 2, 3, 70000 :: Int32]
    xs <- peekArray 8 (castPtr p :: Ptr Word16)
    print xs
    print (p `plusPtr` 8 `minusPtr` p)
  fp <- mallocForeignPtrBytes 16 :: IO (ForeignPtr Word64)
  withForeignPtr fp $ \p -> poke p 0x0102030405060708 >> pokeElemOff p 1 maxBound
  withForeignPtr fp $ \p -> do
    a <- peekByteOff p 1 :: IO Word8
    b <- peekElemOff p 1
    d <- peek (castPtr p) :: IO Double
    print (a, b, d)
  let a = fromList [1, 2, 255] :: ByteArray
  print (a, a <> a, compare a (a <> a), a == fromList [1,2,255])
  print (sizeOf (0 :: CInt), sizeOf (undefined :: Ptr ()), alignment 'x', nullPtr :: Ptr Int)
  print (byteSwap32 0x01020304, W# (byteSwap# 1##))
