{-# LANGUAGE OverloadedStrings #-}
import Control.Exception
import qualified Data.Binary as Binary
import qualified Data.ByteString as S
import qualified Data.ByteString.Char8 as C
import qualified Data.ByteString.Lazy as SL
import qualified Data.Map as M
import qualified Data.Text as T
import qualified Data.Text.Encoding as E
import qualified Data.Text.IO as T
import qualified Data.Text.Lazy as L
import qualified Data.Text.Lazy.IO as L
import qualified Data.Text.Read as R
import System.IO

main :: IO ()
main = do
  let t = "héllo wörld — 你好 😀" :: T.Text
  T.putStrLn t
  print (T.length t, T.toUpper t, T.words t, T.reverse t)
  print (T.splitOn "l" t, T.replace "o" "0" t, T.breakOn "w" t)
  print (S.length (E.encodeUtf8 t), E.decodeUtf8 (E.encodeUtf8 t) == t)
  print (T.strip "  a b  ", T.justifyLeft 6 '.' "ab", T.justifyRight 6 '.' "ab", T.center 7 '*' "ab")
  print (T.foldl' (\n c -> n + fromEnum c) 0 t, T.index t 1, T.find (> 'w') t, T.zip "abc" "xy")
  print (R.signed R.decimal "-77 z" :: Either String (Integer, T.Text), either (const "bad") id (E.decodeUtf8' (S.pack [104, 255])))
  let packed = Binary.encode (t, [1 :: Int, -2], Just 'x')
  print (SL.length packed, Binary.decode packed == (t, [1 :: Int, -2], Just 'x'))
  -- One handle, read and written as strings, text and bytes in turn.
  T.writeFile "t.txt" (T.unlines ["first é", "second 你好", "", "last"])
  T.appendFile "t.txt" "more"
  h <- openFile "t.txt" ReadMode
  a <- T.hGetLine h
  b <- hGetLine h
  c <- S.hGet h 3
  rest <- T.hGetContents h
  print (a, b, c, rest)
  l <- L.readFile "t.txt"
  print (L.length l, map L.length (L.lines l))
  hSetBuffering stdout LineBuffering
  putStr "String, " >> T.putStr "Text, " >> C.putStr "bytes, " >> L.putStr "lazy text, " >> SL.putStr "lazy bytes" >> putChar '\n'
  withFile "u.bin" WriteMode (\o -> do { hSetBinaryMode o True; S.hPut o (S.pack [0 .. 255]); SL.hPut o (SL.replicate 100000 7); hPutStr o "\200x" })
  s <- S.readFile "u.bin"
  print (S.length s, S.last s, S.foldl' (\n w -> n + fromIntegral w) (0 :: Int) s)
  r <- try (T.readFile "no such file") :: IO (Either IOException T.Text)
  print r
  let count = foldr (\w -> M.insertWith (+) w (1 :: Int)) M.empty (T.words "a b a c b a")
  mapM_ (\(w, n) -> T.putStrLn (T.concat [w, ": ", T.pack (show n)])) (M.toList count)
