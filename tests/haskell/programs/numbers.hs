module Main where
import Data.Bits
import Data.Ratio
import Data.Char

average :: [Double] -> Double
average xs = sum xs / fromIntegral (length xs)

newton :: Double -> Double
newton a = go a (0 :: Int) where
  go x n | n > 50 || abs (x * x - a) < 1e-12 = x
         | otherwise = go ((x + a / x) / 2) (n + 1)

toBase :: Int -> Int -> String
toBase b 0 = "0"
toBase b n = reverse (go n) where { go 0 = ""; go m = intToDigit (m `mod` b) : go (m `div` b) }

main :: IO ()
main = do
  print (average [1, 2, 3, 4], newton 2, 0.1 + 0.2 :: Double, 1 / 3 :: Double)
  print [1.0, 0.1, 123456.789, 1.0e7, 12345678.9, 1.0e-2, 5.0e-324, 1.7976931348623157e308 :: Double]
  print (fromIntegral (3 :: Int) * 1.5 :: Double, truncate (-2.7 :: Double) :: Int, round 2.5 :: Int, round 3.5 :: Int, ceiling 2.1 :: Int, floor (-2.1) :: Int)
  print (sqrt 2 :: Double, sqrt 16 :: Double, pi :: Double)
  print (3 % 4 + 1 % 4 :: Rational, numerator (6 % 8), recip (3 % 4 :: Rational))
  print (5 .&. 3 :: Int, 5 .|. 3 :: Int, xor 5 3 :: Int, shiftL 1 10 :: Int, shiftR 1024 3 :: Int, popCount (255 :: Int), testBit (5 :: Int) 2)
  print (toBase 2 1023, toBase 16 48879)
  print (gcd 12 18 :: Int, lcm 4 6 :: Int, 3 ^ (5 :: Int) :: Int, 2 ^^ (-2 :: Int) :: Double)
  print (12345678901234567890 * 98765432109876543210 :: Integer)
  print (12345678901234567890123 `divMod` 987654321 :: (Integer, Integer), (-12345678901234567890123) `divMod` 987654321987 :: (Integer, Integer))
  print (fromIntegral (2 ^ 70 + 5 :: Integer) :: Double, toRational (0.75 :: Double), realToFrac (1.5 :: Double) :: Double)
  print (minimum [3.5, 2.5 :: Double], [1.0, 1.5 .. 3.0 :: Double], [10, 8 .. 1 :: Int], ['a' .. 'e'], ['a', 'c' .. 'i'])
  print (show (-5 :: Int), showsPrec 7 (-5 :: Int) "", Just (-2.5 :: Double), isNaN (0 / 0 :: Double), 1 / 0 :: Double)
  print (compare (2 ^ 64 :: Integer) (2 ^ 63), negate (2 ^ 65) :: Integer, abs (negate (2 ^ 65)) == (2 ^ 65 :: Integer), signum (-5 :: Integer))
  print (sum (map digitToInt (show (2 ^ 1000 :: Integer))))
