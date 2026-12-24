module Main where
import Control.Exception
import System.IO
main :: IO ()
main = do
  mapM_ (\n -> putStrLn (replicate 90 'x' ++ show n)) [1 .. 300 :: Int]
  writeFile "check.txt" "one\ntwo \955\n"
  appendFile "check.txt" "three\n"
  readFile "check.txt" >>= putStr . unlines . zipWith (\n l -> show n ++ ": " ++ l) [1 :: Int ..] . lines
  r <- try (readFile "/nonexistent/file") :: IO (Either IOException String)
  putStrLn (either (const "no such file") id r)
  writeFile "check.txt" ""
