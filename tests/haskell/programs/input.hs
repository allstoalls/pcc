module Main where
import System.IO
import qualified Data.Char as C
main :: IO ()
main = do
  name <- getLine
  n <- readLn :: IO Int
  putStrLn ("hello " ++ name ++ " " ++ show (n * 2))
  c <- getChar
  print c
  rest <- getContents
  let ls = lines rest
  mapM_ (putStrLn . reverse) ls
  print (length ls, sum (map read (words (last ls))) :: Int)
