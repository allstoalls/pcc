module Main where
import Data.Word
import Data.Int
import Data.Bits
import Data.List (foldl')
import Control.Exception

hash :: String -> Int
hash = foldl' (\h c -> (h * 33) `xor` fromEnum c) 5381

xorshift :: Word64 -> Word64
xorshift a = let { b = a `xor` (a `shiftL` 13); c = b `xor` (b `shiftR` 7) } in c `xor` (c `shiftL` 17)

fnv :: String -> Word32
fnv = foldl' (\h c -> (h `xor` fromIntegral (fromEnum c)) * 16777619) 2166136261

popular :: (FiniteBits a, Num a) => a -> (Int, Int, Int, Int)
popular x = (popCount x, countLeadingZeros x, countTrailingZeros x, finiteBitSize x)

attempt :: Int -> IO ()
attempt x = do { r <- try (evaluate x); print (r :: Either ArithException Int) }

main :: IO ()
main = do
  print (minBound :: Int, maxBound :: Int, maxBound + 1 :: Int, minBound - 1 :: Int, negate minBound :: Int)
  print (hash "the quick brown fox jumps over the lazy dog", fnv "hello world")
  print (take 5 (iterate xorshift 88172645463325252))
  print (maxBound :: Word, fromIntegral (-1 :: Int) :: Word, fromIntegral (maxBound :: Word) :: Int, (maxBound :: Word) `quotRem` 10)
  print (map (4611686018427387904 +) [-1, 0, 1 :: Int], (4611686018427387904 :: Int) * 2, 3037000500 * 3037000500 :: Int)
  print ((maxBound :: Int) `quotRem` 7, (minBound :: Int) `divMod` 7, (minBound :: Int) `quotRem` 2, minBound `rem` (-1) :: Int)
  mapM_ attempt [minBound `quot` (-1), minBound `div` (-1), 5 `div` 0, abs minBound]
  print (popular (0 :: Int), popular (-1 :: Int), popular (40 :: Word), popular (-128 :: Int8), popular (0xF0 :: Word16))
  print (complement 0 :: Word64, complement 0 :: Int64, shiftR (-1) 63 :: Int, shiftR (maxBound :: Word) 63, shiftL 1 63 :: Int, bit 63 :: Word)
  print (rotateL (0x8000000000000001 :: Word64) 4, rotateR (1 :: Int) 1, rotateL (0x81 :: Word8) 1, rotateR (-127 :: Int8) 3, rotate (1 :: Int32) (-1))
  print (toInteger (minBound :: Int), fromInteger (2 ^ 64 + 5) :: Int, fromInteger (-(2 ^ 63)) :: Int, fromInteger (2 ^ 63) :: Int)
  print (truncate (9.0e18 :: Double) :: Int, fromIntegral (maxBound :: Int) :: Double, fromIntegral (maxBound :: Word) :: Double, round (-4.7e18 :: Double) :: Int)
  print ([maxBound - 2 ..] :: [Int], [maxBound - 2 ..] :: [Word], [250 ..] :: [Word8], sum [1 .. 100 :: Word16])
  print (compare (maxBound :: Word) 1, (maxBound :: Word) > 5, minimum [3, maxBound, 4 :: Word], compare (minBound :: Int) maxBound)
  print (case (9223372036854775807 :: Int) of { 1 -> "one"; 9223372036854775807 -> "largest"; _ -> "other" }, read "-9223372036854775808" :: Int)
  print (fromIntegral (300 :: Int) :: Word8, fromIntegral (200 :: Word8) :: Int8, fromIntegral (-1 :: Int8) :: Word32, fromIntegral (2 ^ 40 + 7 :: Integer) :: Int32)
  print (testBit (minBound :: Int) 63, setBit (0 :: Int) 63, clearBit (-1 :: Int) 63, (minBound :: Int) .|. 1, (-1 :: Int) .&. maxBound, xor minBound maxBound :: Int)
