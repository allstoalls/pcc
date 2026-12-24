import System.IO
import System.IO.Error
import Control.Exception
import Control.Monad
import qualified Data.IORef as R

main :: IO ()
main = do
  print stdout
  hSetBuffering stdout NoBuffering
  putStr "no buffer\n"
  hGetBuffering stdout >>= print
  hSetBuffering stdout (BlockBuffering Nothing)
  r <- tryIOError (openFile "/no/such/file" ReadMode)
  either print (const (return ())) r
  r <- try (readFile "/no/such/file") :: IO (Either IOException String)
  either (\e -> print (isDoesNotExistError e, ioeGetFileName e, e)) putStrLn r
  let name = "handles.txt"
  writeFile name "héllo\nwörld\n√∞😀\n"
  readFile name >>= putStr
  appendFile name "last line without end"
  h <- openFile name ReadMode
  hFileSize h >>= print
  hGetLine h >>= putStrLn
  hTell h >>= print
  c <- hLookAhead h
  d <- hGetChar h
  print (c, d)
  hSeek h AbsoluteSeek 7
  hGetLine h >>= print
  hSeek h SeekFromEnd (-3)
  hGetContents h >>= print
  r <- try (hGetLine h) :: IO (Either IOException String)
  print r
  h <- openFile name ReadWriteMode
  hSetNewlineMode h universalNewlineMode
  a <- hGetLine h
  hPutStr h "WORLD"
  hSeek h AbsoluteSeek 0
  s <- hGetContents h
  putStrLn s
  hClose h
  let loop h n = hIsEOF h >>= \e -> if e then return n else hGetLine h >> loop h (n + 1 :: Int)
  withFile name ReadMode (\h -> loop h 0) >>= print
  withBinaryFile name ReadMode (\h -> hGetChar h >> hGetChar h >>= print)
  h <- openFile name ReadMode
  r <- try (hPutStrLn h "x") :: IO (Either IOException ())
  print r
  r <- try getLine :: IO (Either IOException String)
  print r
  r <- try (evaluate (read "x" :: Int)) :: IO (Either ErrorCall Int)
  print r
  r <- try (readIO "x" :: IO Int) :: IO (Either IOException Int)
  print r
  r <- try (ioError (userError "mine"))
  case r of { Left e -> putStrLn (ioeGetErrorString e) >> print (e :: IOException); Right () -> return () }
  hSetNewlineMode stdout (NewlineMode LF CRLF)
  putStrLn "crlf"
  hSetNewlineMode stdout noNewlineTranslation
  print (mkIOError illegalOperationErrorType "here" (Just stdin) Nothing)
  hPutStrLn stderr "to stderr"
  hClose stdout
