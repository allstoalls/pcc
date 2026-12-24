module Main where
import Control.Monad
import Control.Monad.Fix
import Control.Monad.State
import Control.Monad.Reader
import Control.Monad.Writer
import Control.Monad.Except
import Control.Monad.Trans.Maybe
import Data.Bits
import Data.Functor.Compose
import Numeric.Natural
import System.IO

counter :: State Int Int
counter = do { n <- get; put (n + 1); modify (* 2); gets (+ 100) }

type App = ReaderT Int (StateT [String] (Either String))
app :: Int -> App Int
app x = do
  limit <- ask
  lift (modify (("saw " ++ show x) :))
  when (x > limit) $ throwError ("too large: " ++ show x)
  local (+ 1) (asks (+ x))

collatz :: Int -> Writer [Int] Int
collatz 1 = tell [1] >> return 0
collatz n = tell [n] >> fmap (+ 1) (collatz (if even n then n `div` 2 else 3 * n + 1))

main :: IO ()
main = do
  print (runState counter 5)
  print (runStateT (runReaderT (mapM app [1, 2, 3]) 5) [])
  print (runStateT (runReaderT (mapM app [1, 9]) 5) [])
  print (runWriter (collatz 6))
  r <- runMaybeT (do { x <- MaybeT (return (Just 1)); liftIO (print x); MaybeT (return Nothing); liftIO (print (x + 1 :: Int)) })
  print r
  n <- execStateT (forM_ [1 .. 1000 :: Int] $ \i -> modify' (+ i)) 0
  print n
  print (take 5 (fix (\xs -> 1 : map (* 2) xs)))
  xs <- mfix (\xs -> return (1 : take 4 (map (+ 1) xs)))
  print (xs :: [Int])
  print (Compose [Just 1, Nothing], fmap (+ 1) (Compose [Just 1, Nothing]))
  print (2 ^ 70 .&. (2 ^ 69 + 2 ^ 70 + 5) :: Integer, (2 ^ 70) .|. (-1) :: Integer, xor (2 ^ 65) (-3) :: Integer, 5 - 3 :: Natural)
  withFile "check.txt" WriteMode $ \h -> hPutStrLn h "alpha" >> hPutStr h "beta\ngamma"
  h <- openFile "check.txt" ReadMode
  a <- hGetLine h
  end <- hIsEOF h
  rest <- hGetContents h
  print (a, end, lines rest)
  hClose h
