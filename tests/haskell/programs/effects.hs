{-# LANGUAGE ScopedTypeVariables, LambdaCase, TupleSections #-}
module Main where
import Control.Exception
import Control.Monad
import Data.IORef
import System.IO
import Control.Monad.ST
import Data.STRef

data Bad = Bad Int deriving Show
instance Exception Bad

newtype State s a = State { runState :: s -> (a, s) }
instance Functor (State s) where fmap = liftM
instance Applicative (State s) where { pure a = State (a,); (<*>) = ap }
instance Monad (State s) where m >>= k = State $ \s -> let (a, s') = runState m s in runState (k a) s'
get :: State s s
get = State $ \s -> (s, s)
put :: s -> State s ()
put s = State $ const ((), s)

counter :: State Int Int
counter = do
  n <- get
  when (n < 10) $ do
    put (n + 3)
    void counter
  m <- get
  return (m * 2)

sumST :: [Int] -> Int
sumST xs = runST $ do
  r <- newSTRef 0
  forM_ xs $ \x -> modifySTRef' r (+ x)
  readSTRef r

main :: IO ()
main = do
  hSetBuffering stdout NoBuffering
  r <- newIORef (0 :: Int)
  forM_ [1 .. 100] $ \i -> modifyIORef r (+ i)
  readIORef r >>= print
  print (runState counter 0, sumST [1 .. 1000])
  a <- try (evaluate (1 `div` (0 :: Int)))
  case a of
    Left DivideByZero -> putStrLn "division"
    Left e -> print e
    Right n -> print n
  b <- try (throwIO (Bad 7)) :: IO (Either Bad ())
  print b
  c <- try (evaluate (head ([] :: [Int])))
  putStrLn $ either (\(_ :: SomeException) -> "empty") show c
  handle (\case ErrorCall m -> putStrLn ("caught " ++ m)) (void (evaluate (error "boom" :: Int)))
  (putStrLn "body" >> throwIO (Bad 1)) `catch` (\(e :: Bad) -> print e) `finally` putStrLn "finally"
  xs <- forM [1 .. 3 :: Int] (\x -> return (x * x))
  print xs
  print =<< foldM (\acc x -> do { when (x == 2) (putStrLn "two"); return (acc + x) }) 0 [1, 2, 3 :: Int]
  let loop :: Int -> IO ()
      loop 0 = return ()
      loop n = modifyIORef' r (+ 1) >> loop (n - 1)
  loop 100000
  readIORef r >>= print
  print (sequence [Just 1, Just 2 :: Maybe Int], sequence [Just 1, Nothing :: Maybe Int], replicateM 2 "ab")
  print (do { x <- [1, 2, 3 :: Int]; y <- "ab"; guard (x /= 2); return (x, y) })
  hPutStrLn stderr "to stderr"
  _ <- evaluate (length [1 .. 10 :: Int])
  error "the end"
