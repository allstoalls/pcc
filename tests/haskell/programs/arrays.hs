module Main where
import Control.Exception
import Control.Monad
import Control.Monad.ST
import Data.Array
import Data.Array.ST (STUArray, newArray, readArray, runSTArray, runSTUArray, writeArray)
import qualified Data.Array.IO as M
import qualified Data.Array.Unboxed as U

data Colour = Red | Green | Blue deriving (Eq, Ord, Show, Enum, Bounded, Ix)

primes :: Int -> [Int]
primes n = [i | (i, True) <- U.assocs sieve] where
  sieve = runSTUArray $ do
    marks <- newArray (2, n) True
    forM_ [2 .. n] $ \i -> do
      open <- readArray marks i
      when (open && i * i <= n) $ forM_ [i * i, i * i + i .. n] $ \j -> writeArray marks j False
    return marks

-- An array whose elements are defined by its other elements.
binomials :: Int -> Array (Int, Int) Integer
binomials n = table where
  table = array ((0, 0), (n, n)) [((i, j), entry i j) | i <- [0 .. n], j <- [0 .. n]]
  entry _ 0 = 1
  entry 0 _ = 0
  entry i j = table ! (i - 1, j - 1) + table ! (i - 1, j)

main :: IO ()
main = do
  print (primes 60)
  print (binomials 40 ! (40, 20))
  let a = listArray (Red, Blue) [10, 20, 30 :: Int]
  print a
  print (fmap (+ 1) a ! Green, bounds a, sum a, maximum a)
  print (a // [(Green, 0)])
  print (accumArray (flip (:)) [] ('a', 'c') [('a', 1), ('c', 2), ('a', 3)] :: Array Char [Int])
  print (ixmap (0, 2) toEnum a :: Array Int Int)
  print (listArray ((0, 0), (1, 2)) "abcdef")
  print (a == a, compare a (a // [(Red, 11)]), indices a)
  m <- M.newListArray (0, 4) [5, 3, 1, 4, 2] :: IO (M.IOUArray Int Int)
  forM_ [0 .. 3] $ \i -> forM_ [0 .. 3 - i] $ \j -> do
    x <- M.readArray m j
    y <- M.readArray m (j + 1)
    when (x > y) $ M.writeArray m j y >> M.writeArray m (j + 1) x
  M.getElems m >>= print
  frozen <- M.freeze m :: IO (U.UArray Int Int)
  print (frozen U.! 2, U.bounds frozen)
  print (runSTArray (newArray (0, 2) 'x' >>= \c -> writeArray c 1 'y' >> return c))
  r <- try (evaluate (listArray (0, 1) [1, 2 :: Int] ! 5))
  putStrLn (either (\e -> "caught " ++ takeWhile (/= '\n') (show (e :: SomeException)) `seq` "caught") show r)
