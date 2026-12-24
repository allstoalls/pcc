import Text.Printf
import Data.Fixed
main :: IO ()
main = do
  printf "%d %5d|%-5d|%05d|%+d|% d\n" (1 :: Int) (2 :: Int) (3 :: Int) (4 :: Int) (5 :: Int) (6 :: Int)
  printf "%x %X %#x %o %#o %b %u %u\n" (255 :: Int) (255 :: Int) (255 :: Int) (8 :: Int) (8 :: Int) (5 :: Int) (-1 :: Int) (7 :: Int)
  printf "%s|%10s|%-10s|%.2s|%c|%v|%v\n" "abc" "def" "ghi" "jkl" 'm' 'n' (3 :: Int)
  printf "%f %.3f %8.2f|%-8.2f|%08.2f|%e %.2e %g %g %g\n" (3.14159 :: Double) (2.71828 :: Double) (1.5 :: Double) (1.5 :: Double) (-1.5 :: Double) (1234.5 :: Double) (0.00012 :: Double) (0.5 :: Double) (1e10 :: Double) (1e-5 :: Double)
  printf "%*d|%-*d|%.*f|%%|%.5d|%hhd\n" (6 :: Int) (42 :: Int) (6 :: Int) (42 :: Int) (2 :: Int) (1.23456 :: Double) (77 :: Int) (12 :: Int)
  let s = printf "%d-%s" (10 :: Integer) (show [1, 2 :: Int]) :: String
  putStrLn s
  print (3.14159 :: Centi, -2.5 :: Milli, 7 :: Uni, 1/3 :: Pico)
  print ((1.25 :: Centi) * 3.5, 10 / 3 :: Micro, negate 0.05 :: Deci)
  print (7.5 `mod'` 2 :: Double, (-7) `div'` 2 :: Int, (-7.5) `divMod'` 2 :: (Int, Double))
  putStrLn (showFixed True (1.500 :: Milli))
  print (truncate (2.9 :: Centi) :: Int, round (2.5 :: Centi) :: Int, [1.0 .. 1.04 :: Centi])
  print (Just (-1.5 :: Centi), read "2.75" :: Centi)
  let u = (1 :: Int, 'b', "c", 4.5 :: Double, True, (), Just 'x', [1 :: Int])
  print u
  print (u == u, compare u (1, 'b', "c", 4.5, True, (), Just 'y', []), (u, 9 :: Int) < (u, 10))
  print (1 :: Int, 2 :: Int, 3 :: Int, 4 :: Int, 5 :: Int, 6 :: Int, 7 :: Int, 8 :: Int, 9 :: Int, 10 :: Int, 11 :: Int, 12 :: Int, 13 :: Int, 14 :: Int, 15 :: Int)
