{-# LANGUAGE OverloadedStrings #-}
import qualified Data.ByteString as S
import qualified Data.ByteString.Char8 as C
import qualified Data.ByteString.Lazy as L
import qualified Data.ByteString.Lazy.Char8 as LC
import qualified Data.ByteString.Builder as B
import qualified Data.ByteString.Short as SB
import qualified Data.ByteString.Unsafe as U
import qualified Data.ByteString.Internal as I
import Data.Word
import System.IO (stdout)
main :: IO ()
main = do
  let b = B.intDec (-42) <> B.char7 ' ' <> B.word64Hex 0xdeadbeef <> B.string7 " s " <> B.byteString "bytes" <> B.doubleDec 2.5 <> B.charUtf8 '你'
        <> B.int32BE 258 <> B.word16LE 513 <> B.lazyByteString "lazy" <> B.integerDec (2 ^ (100 :: Int)) <> B.floatHexFixed 1
  print (B.toLazyByteString b)
  B.hPutBuilder stdout (mconcat [B.wordDec n <> B.char7 ',' | n <- [1 .. 20]])
  print (L.length (L.replicate 100000 1), LC.lines "x\ny\nz", L.toChunks (L.fromChunks ["a", "", "b"]))
  let s = SB.toShort "short string"
  print (s, SB.length s, SB.fromShort (SB.take 5 s), SB.index s 2, SB.unpack (SB.reverse "abc"), s < "t")
  print (C.split ',' "a,b,,c", C.spanEnd (/= '/') "dir/file", C.breakSubstring "needle" "hay needle hay", C.count 'a' "banana", C.unwords ["a", "b"])
  print (S.zipWith (+) "ab" "cd", S.findIndices (> 98) "abcd", S.group "aabbb", S.isInfixOf "nan" "banana", S.intercalate ", " ["x", "y"], C.strip "  q ")
  print (C.readInteger "123456789012345678901234567890z", C.readInt "-17", C.readInt "x", S.stripSuffix "ing" "string", S.partition even (S.pack [1 .. 10]))
  print (U.unsafeIndex "abc" 1, I.c2w 'z', S.isValidUtf8 "ok", S.isValidUtf8 (S.pack [0xff]), S.scanl (+) 0 (S.pack [1, 2, 3]), S.sort "hello", S.minimum "hello")
  print (fst <$> S.unsnoc "abc", S.uncons "abc", S.mapAccumL (\n w -> (n + fromIntegral w, w + 1)) (0 :: Int) "abc", read "\"q\\255\"" == ("q\255" :: S.ByteString), S.unfoldrN 5 (\n -> Just (n, n + 1)) 65)
  print (L.fromStrict "z", hash "some bytes")
  let t = "hello, bytes" :: S.ByteString
  print (S.length t, S.take 5 t, S.reverse t, C.unpack (C.map succ t), S.elemIndex 44 t, S.isPrefixOf "hell" t)
  C.putStrLn (S.append t " and more")
  where hash = S.foldl' (\h w -> h * 31 + fromIntegral w) (7 :: Word64)
