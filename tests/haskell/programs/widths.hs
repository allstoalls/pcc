module Main where
import Data.Bits
import Data.Complex
import Data.Int
import Data.List.NonEmpty (NonEmpty (..))
import qualified Data.List.NonEmpty as N
import Data.Word
import Numeric
import Text.Printf

main :: IO ()
main = do
  print (maxBound :: Word8, maxBound :: Word16, maxBound :: Word32, maxBound :: Word64)
  print (minBound :: Int8, maxBound :: Int8, minBound :: Int64, maxBound :: Int64)
  print (200 + 100 :: Word8, 100 + 100 :: Int8, fromIntegral (300 :: Int) :: Word8, fromIntegral (-1 :: Int) :: Word64)
  print (complement 0 :: Word16, shiftL 1 63 :: Word64, shiftR (-16) 2 :: Int32, popCount (255 :: Word64))
  print (countLeadingZeros (1 :: Word32), countTrailingZeros (8 :: Word64), testBit (5 :: Int8) 2, xor 5 3 :: Word8)
  print (fnv "hello", [250 ..] :: [Word8])
  putStrLn (showHex (255 :: Int) "" ++ " " ++ showOct (64 :: Int) "" ++ " " ++ showFFloat (Just 3) (3.14159 :: Double) "")
  putStrLn (showEFloat (Just 2) (12345.678 :: Double) "" ++ " " ++ showGFloat (Just 2) (0.01 :: Double) "" ++ " " ++ showFFloat Nothing (1.5e10 :: Double) "")
  print (fst (head (readHex "ff" :: [(Int, String)])), fst (head (readFloat "2.5" :: [(Double, String)])))
  let z = (1 :+ 2) * (3 :+ (-1)) :: Complex Double
  print (z, magnitude (3 :+ 4 :: Complex Double), realPart (sqrt ((-4) :+ 0) :: Complex Double), conjugate z)
  printf "%d %5d|%-5d|%05d %s %c %.3f %8.2f|%x\n" (1 :: Int) (42 :: Int) (42 :: Int) (42 :: Int) "text" 'c' (2.0 / 3 :: Double) (3.14159 :: Double) (255 :: Int)
  let s = printf "%s has %d" "list" (length [1, 2, 3 :: Int]) :: String
  putStrLn s
  print (N.head (3 :| [1, 2]), N.toList (N.sort (3 :| [1, 2])), N.group "aabccc", (1 :| [2]) <> (3 :| [4 :: Int]))
  where
    fnv :: String -> Word32
    fnv = foldl (\h c -> (h `xor` fromIntegral (fromEnum c)) * 16777619) 2166136261
