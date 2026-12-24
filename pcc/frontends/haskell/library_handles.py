"""Part of the base library: handles, files and the errors of input and output.

A handle has one block of bytes for what is read and what is to be written. The
text functions here use it directly. The modules GHC.IO.* show the same bytes as
the buffers of GHC, for libraries that work on those.
"""
TEXT = r'''
-- Errors of input and output ----------------------------------------------------

data IOErrorType = AlreadyExists | NoSuchThing | ResourceBusy | ResourceExhausted | EOF | IllegalOperation | PermissionDenied
  | UserError | UnsatisfiedConstraints | SystemError | ProtocolError | OtherError | InvalidArgument | InappropriateType
  | HardwareFault | UnsupportedOperation | TimeExpired | ResourceVanished | Interrupted deriving (Eq, Ord)
instance Show IOErrorType where
  showsPrec _ e = showString (case e of
    AlreadyExists -> "already exists"; NoSuchThing -> "does not exist"; ResourceBusy -> "resource busy"
    ResourceExhausted -> "resource exhausted"; EOF -> "end of file"; IllegalOperation -> "illegal operation"
    PermissionDenied -> "permission denied"; UserError -> "user error"; HardwareFault -> "hardware fault"
    InappropriateType -> "inappropriate type"; Interrupted -> "interrupted"; InvalidArgument -> "invalid argument"
    OtherError -> "failed"; ProtocolError -> "protocol error"; ResourceVanished -> "resource vanished"
    SystemError -> "system error"; TimeExpired -> "timeout"; UnsatisfiedConstraints -> "unsatisfied constraints"
    UnsupportedOperation -> "unsupported operation")
data IOException = IOError { ioe_handle :: Maybe Handle, ioe_type :: IOErrorType, ioe_location :: String,
  ioe_description :: String, ioe_errno :: Maybe Int, ioe_filename :: Maybe FilePath }
type IOError = IOException
instance Eq IOException where
  IOError h1 e1 loc1 str1 en1 fn1 == IOError h2 e2 loc2 str2 en2 fn2 =
    e1 == e2 && str1 == str2 && h1 == h2 && loc1 == loc2 && en1 == en2 && fn1 == fn2
instance Show IOException where
  showsPrec p (IOError h e loc s _ fn) = place . (if null loc then id else showString loc . showString ": ") . showsPrec p e
      . (if null s then id else showString " (" . showString s . showString ")")
    where place = case fn of
            Just name -> showString name . showString ": "
            Nothing -> case h of { Nothing -> id; Just h' -> showsPrec p h' . showString ": " }
instance Exception IOException
ioError :: IOError -> IO a
ioError = throwIO
userError :: String -> IOError
userError s = IOError Nothing UserError "" s Nothing Nothing
ioeGetErrorString :: IOError -> String
ioeGetErrorString e = if isUserError e then ioe_description e else show (ioe_type e)
isEOFError, isUserError, isDoesNotExistError :: IOError -> Bool
isEOFError e = ioe_type e == EOF
isUserError e = ioe_type e == UserError
isDoesNotExistError e = ioe_type e == NoSuchThing
catchIOError :: IO a -> (IOError -> IO a) -> IO a
catchIOError = catch
handleError# :: Handle -> IOErrorType -> String -> String -> IOError
handleError# h@(Handle# name _ _ _) e loc s = IOError (Just h) e loc s Nothing (Just name)
-- What the number of an error of the system means.
systemError# :: Maybe Handle -> String -> FilePath -> Int -> IOError
systemError# h loc name code = IOError h e loc s (Just code) (Just name) where
  (e, s) = case code of
    1 -> (PermissionDenied, "Operation not permitted"); 2 -> (NoSuchThing, "No such file or directory")
    4 -> (Interrupted, "Interrupted system call"); 5 -> (HardwareFault, "Input/output error")
    9 -> (InvalidArgument, "Bad file descriptor"); 13 -> (PermissionDenied, "Permission denied")
    17 -> (AlreadyExists, "File exists"); 20 -> (InappropriateType, "Not a directory")
    21 -> (InappropriateType, "Is a directory"); 22 -> (InvalidArgument, "Invalid argument")
    24 -> (ResourceExhausted, "Too many open files"); 28 -> (ResourceExhausted, "No space left on device")
    29 -> (UnsupportedOperation, "Illegal seek"); 30 -> (PermissionDenied, "Read-only file system")
    32 -> (ResourceVanished, "Broken pipe"); _ -> (OtherError, "error " ++ show code)

-- Handles -----------------------------------------------------------------------

foreign import prim "read_text" readInto# :: Int -> Text -> Int -> Int -> Int
foreign import prim "write_text" writeFrom# :: Int -> Text -> Int -> Int -> Int
foreign import prim "seek" seek# :: Int -> Int -> Int -> Int
foreign import prim "copy_text" moveBytes# :: Text -> Int -> Text -> Int -> Int -> Int
foreign import prim "open_update" openUpdate# :: Text -> Int

-- The state of a handle, by places of an array: the descriptor; the next byte of the block and the end of what was read;
-- the number of bytes to write; its use, where 0 is closed, 1 semi-closed, 2 reads, 3 writes, 4 appends and 5 reads and
-- writes; its buffering, where 0 is none, 1 by lines, 2 by blocks and more is a size and 3; whether its characters are
-- bytes; whether lines of input and of output end with two characters.
data Handle = Handle# !FilePath !(Array# Int) !Text !(Array# View#)
-- What the modules GHC.IO.* keep about a handle, and how the characters that they read ahead go back.
data View# = NoView# | forall v. View# v (Handle -> IO ())
instance Eq Handle where Handle# _ a _ _ == Handle# _ b _ _ = same# a b
instance Show Handle where showsPrec _ (Handle# name _ _ _) = showString "{handle: " . showString name . showString "}"
data IOMode = ReadMode | WriteMode | AppendMode | ReadWriteMode deriving (Eq, Ord, Show, Read, Enum)
data BufferMode = NoBuffering | LineBuffering | BlockBuffering (Maybe Int) deriving (Eq, Ord, Show, Read)
at# :: Array# Int -> Int -> Int
at# state i = case readArray# state i of Result !n -> n
put# :: Array# Int -> Int -> Int -> Int
put# state i !n = writeArray# state i n
handle# :: Int -> Int -> Int -> FilePath -> Handle
handle# descriptor use buffering name = case newArray# 9 0 of
  !state -> case put# state 0 descriptor of
    !_ -> case put# state 4 use of
      !_ -> case put# state 5 buffering of !_ -> Handle# name state (newText# 8192) (newArray# 1 NoView#)
stdin, stdout, stderr :: Handle
stdin = handle# 0 2 2 "<stdin>"
stdout = handle# 1 3 2 "<stdout>"
stderr = handle# 2 3 0 "<stderr>"

-- The handle must be open for this use, and what was read ahead as characters goes back to the bytes.
using# :: Bool -> String -> Handle -> IO ()
using# input what h@(Handle# _ state _ view) = IO (\world -> case at# state 4 of
    !use | eqInt use 0 -> refuse "handle is closed"
         | eqInt use 1 -> refuse "handle is semi-closed"
         | eqInt use 5 -> Result ()
         | input -> if eqInt use 2 then Result () else refuse "handle is not open for reading"
         | eqInt use 2 -> refuse "handle is not open for writing"
         | otherwise -> Result ()) >> settle# h
  where refuse s = throw (handleError# h IllegalOperation what s)
settle# :: Handle -> IO ()
settle# h@(Handle# _ _ _ view) = IO (\world -> readArray# view 0) >>= \v -> case v of { NoView# -> return (); View# _ back -> back h }

putBytes :: Handle -> String -> Int
putBytes h@(Handle# _ state block _) s = go state block (eqInt (at# state 6) 0) s where
  go state _ _ [] = if eqInt (at# state 5) 0 then flush# h theWorld else 0
  go state block wide (c:cs) = case c of !c' -> case put state block wide (ord c') of !_ -> go state block wide cs
  put state block wide n
    | less# n 128 = if eq# n 10 then line state block else byte state block n
    | not wide = byte state block (and# n 255)
    | less# n 2048 = byte state block (plus# 192 (shr# n 6)) `seq` more state block n 0
    | less# n 65536 = byte state block (plus# 224 (shr# n 12)) `seq` more state block n 6 `seq` more state block n 0
    | otherwise = byte state block (plus# 240 (shr# n 18)) `seq` more state block n 12 `seq` more state block n 6 `seq` more state block n 0
  line state block = case (if eqInt (at# state 8) 1 then byte state block 13 else 0) of
    !_ -> case byte state block 10 of !_ -> if eqInt (at# state 5) 1 then flush# h theWorld else 0
  more state block n k = byte state block (plus# 128 (and# (shr# n k) 63))
  byte state block b = case readArray# state 3 of
    Result !n -> case setByte# block n b of
      !_ -> case plus# n 1 of
        !m -> case put# state 3 m of !_ -> if eq# m 8192 then flush# h theWorld else 0
-- Write the bytes of the block.
flush# :: Handle -> World -> Int
flush# h@(Handle# name state block _) world = case at# state 3 of
  !n | eqInt n 0 -> 0
     | otherwise -> case (if eqInt (at# state 0) 2 then flush# stdout world else 0) `seq` put# state 3 0 of
         !_ -> case writeFrom# (at# state 0) block 0 n of
           !r | lessInt r 0 -> throw (systemError# (Just h) "commitBuffer" name (negate r))
              | otherwise -> 0
writeAll :: Bool -> String -> Int
writeAll toError s = case flush# stdout theWorld of
  !_ -> case packed s of !t -> if toError then writeError# t else write# t
packed :: String -> Text
packed s = case newText# (length bytes) of !t -> case fill t 0 bytes of !_ -> t
  where bytes = encodeUtf8# s
        fill _ _ [] = 0
        fill t i (b:bs) = case setByte# t i b of !_ -> fill t (plusInt i 1) bs
encodeUtf8# :: String -> [Int]
encodeUtf8# = concatMap encode
  where encode c = let n = ord c in
          if lessInt n 128 then [n]
          else if lessInt n 2048 then [192 + shiftR n 6, low n 0]
          else if lessInt n 65536 then [224 + shiftR n 12, low n 6, low n 0]
          else [240 + shiftR n 18, low n 12, low n 6, low n 0]
        low n k = 128 + (shiftR n k .&. 63)
decodeUtf8# :: [Int] -> String
decodeUtf8# = decode where
  decode [] = []
  decode (b:bs) | b < 128 = chr b : decode bs
                | b < 224 = take' 1 (b .&. 31) bs
                | b < 240 = take' 2 (b .&. 15) bs
                | otherwise = take' 3 (b .&. 7) bs
  take' :: Int -> Int -> [Int] -> String
  take' k n bs = if k == 0 then chr n : decode bs else case bs of { [] -> []; (c:cs) -> take' (k - 1) (n * 64 + (c .&. 63)) cs }

-- Output of text.
hPutStr, hPutStrLn :: Handle -> String -> IO ()
hPutStr h s = writing# "hPutStr" h >> IO (\world -> case putBytes h s of !_ -> Result ())
hPutStrLn h s = writing# "hPutStr" h >> IO (\world -> case putBytes h (s ++ "\n") of !_ -> Result ())
hPutChar :: Handle -> Char -> IO ()
hPutChar h c = writing# "hPutChar" h >> IO (\world -> case putBytes h [c] of !_ -> Result ())
-- What was read ahead does not count for the place of the next write.
writing# :: String -> Handle -> IO ()
writing# what h@(Handle# _ state _ _) = using# False what h >> IO (\world -> case at# state 2 of
  !end | eqInt end 0 -> Result ()
       | otherwise -> case seek# (at# state 0) (minusInt (at# state 1) end) 1 of !_ -> case empty# state of !_ -> Result ())
empty# :: Array# Int -> Int
empty# state = case put# state 1 0 of !_ -> put# state 2 0
hPrint :: Show a => Handle -> a -> IO ()
hPrint h x = hPutStrLn h (show x)
hFlush :: Handle -> IO ()
hFlush h = using# False "hFlush" h >> IO (\world -> case flush# h world of !_ -> Result ())
putStr, putStrLn :: String -> IO ()
putStr = hPutStr stdout
putStrLn = hPutStrLn stdout
putChar :: Char -> IO ()
putChar = hPutChar stdout
print :: Show a => a -> IO ()
print x = putStrLn (show x)

-- Input. `more#` reads bytes after those that are left in the block, which move to its start. It gives their number.
more# :: String -> Handle -> World -> Int
more# what h@(Handle# name state block _) world
  | leInt (at# state 4) 0 = 0
  | otherwise = case (if eqInt (at# state 0) 0 then flush# stdout world else if eqInt (at# state 4) 5 then flush# h world else 0) of
      !_ -> case at# state 1 of
        !next -> case minusInt (at# state 2) next of
          !left -> case (if eqInt next 0 then 0 else moveBytes# block 0 block next left) of
            !_ -> case readInto# (at# state 0) block left (minusInt 8192 left) of
              !n | lessInt n 0 -> throw (systemError# (Just h) what name (negate n))
                 | otherwise -> case put# state 1 0 of !_ -> case put# state 2 (plusInt left n) of !_ -> n
-- The next character and the number of its bytes. The character is -1 at the end.
character# :: String -> Handle -> World -> (# Int, Int #)
character# what h@(Handle# _ state block _) world = case at# state 1 of
  !next | leInt (at# state 2) next -> if eqInt (more# what h world) 0 then (# -1, 0 #) else character# what h world
        | otherwise -> case byte# block next of
            !b | lessInt b 128 -> if eqInt b 13 && eqInt (at# state 7) 1 then pair next else (# b, 1 #)
               | not (eqInt (at# state 6) 0) -> (# b, 1 #)
               | lessInt b 194 || lessInt 244 b -> wrong b
               | lessInt b 224 -> case need 2 of !ok -> if ok then finish b 2 else wrong b
               | lessInt b 240 -> case need 3 of !ok -> if ok then finish b 3 else wrong b
               | otherwise -> case need 4 of !ok -> if ok then finish b 4 else wrong b
  where
    pair next | lessInt (plusInt next 1) (at# state 2) = if eqInt (byte# block (plusInt next 1)) 10 then (# 10, 2 #) else (# 13, 1 #)
              | eqInt (more# what h world) 0 = (# 13, 1 #)
              | otherwise = pair 0
    need :: Int -> Bool
    need n = leInt n (minusInt (at# state 2) (at# state 1)) || (not (eqInt (more# what h world) 0) && need n)
    finish b n = case decoded# block (at# state 1) b n of !c -> if lessInt c 0 then wrong b else (# c, n #)
    wrong :: Int -> (# Int, Int #)
    wrong b = throw (handleError# h InvalidArgument what ("cannot decode byte sequence starting from " ++ show b))
-- The character of n bytes that start with b, or -1 when they are none.
decoded# :: Text -> Int -> Int -> Int -> Int
decoded# block at b n
  | eqInt n 2 = if follows 1 then plusInt (shl# (andInt b 31) 6) (low 1) else -1
  | eqInt n 3 = if follows 1 && follows 2 then
      case plusInt (shl# (andInt b 15) 12) (plusInt (shl# (low 1) 6) (low 2)) of
        !c | lessInt c 2048 || leInt 55296 c && lessInt c 57344 -> -1
           | otherwise -> c
      else -1
  | otherwise = if follows 1 && follows 2 && follows 3 then
      case plusInt (shl# (andInt b 7) 18) (plusInt (shl# (low 1) 12) (plusInt (shl# (low 2) 6) (low 3))) of
        !c | lessInt c 65536 || lessInt 1114111 c -> -1
           | otherwise -> c
      else -1
  where follows i = eqInt (andInt (byte# block (plusInt at i)) 192) 128
        low i = andInt (byte# block (plusInt at i)) 63
shl# :: Int -> Int -> Int
shl# = shiftLeft#
nextCharacter# :: String -> Handle -> World -> Int
nextCharacter# what h@(Handle# _ state _ _) world = case character# what h world of
  (# c, n #) -> case put# state 1 (plusInt (at# state 1) n) of !_ -> c
endOfFile# :: String -> Handle -> IO a
endOfFile# what h = ioError (handleError# h EOF what "")
hGetChar, hLookAhead :: Handle -> IO Char
hGetChar h = using# True "hGetChar" h >> IO (\world -> case nextCharacter# "hGetChar" h world of !n -> Result n) >>= \n ->
  if n < 0 then endOfFile# "hGetChar" h else return (chr n)
hLookAhead h = using# True "hLookAhead" h >> IO (\world -> case character# "hLookAhead" h world of (# n, _ #) -> Result n) >>= \n ->
  if n < 0 then endOfFile# "hLookAhead" h else return (chr n)
hGetLine, hGetContents, hGetContents' :: Handle -> IO String
hGetLine h = using# True "hGetLine" h >> go [] where
  go acc = IO (\world -> case nextCharacter# "hGetLine" h world of !n -> Result n) >>= \n ->
    if n < 0 then (if null acc then endOfFile# "hGetLine" h else return (reverse acc))
    else if n == 10 then return (reverse acc) else go (chr n : acc)
hGetContents h@(Handle# _ state _ _) = using# True "hGetContents" h >>
  IO (\world -> case put# state 4 1 of !_ -> Result (rest world)) where
    rest world = case nextCharacter# "hGetContents" h world of
      !n | lessInt n 0 -> case close h world of !_ -> []
         | otherwise -> chr n : rest world
    close h world = case hClose h of IO m -> case m world of Result _ -> 0
hGetContents' h = hGetContents h >>= \s -> length s `seq` return s
hIsEOF :: Handle -> IO Bool
hIsEOF h@(Handle# _ state _ _) = using# True "hIsEOF" h >> IO (\world ->
  if lessInt (at# state 1) (at# state 2) then Result False else case more# "hIsEOF" h world of !n -> Result (eqInt n 0))
hClose :: Handle -> IO ()
hClose h@(Handle# _ state _ view) = IO (\world -> case at# state 4 of
  !use | eqInt use 0 -> Result ()
       | otherwise -> case flush# h world of
           !_ -> case close# (at# state 0) of
             !_ -> case put# state 4 0 of !_ -> case empty# state of !_ -> case writeArray# view 0 NoView# of !_ -> Result ())
getChar :: IO Char
getChar = hGetChar stdin
getLine, getContents, getContents' :: IO String
getLine = hGetLine stdin
getContents = hGetContents stdin
getContents' = hGetContents' stdin
isEOF :: IO Bool
isEOF = hIsEOF stdin
interact :: (String -> String) -> IO ()
interact f = getContents >>= \s -> putStr (f s)
readLn :: Read a => IO a
readLn = getLine >>= readIO
readIO :: Read a => String -> IO a
readIO s = case readEither s of
  Right x -> return x
  Left e -> ioError (userError ("Prelude.readIO: " ++ (if e == "Prelude.read: no parse" then "no parse" else "ambiguous parse")))

-- How a handle works.
hSetBuffering :: Handle -> BufferMode -> IO ()
hSetBuffering h@(Handle# _ state _ _) mode = using'# "hSetBuffering" h >> hFlushAll# h >> IO (\world -> case mode of
  NoBuffering -> set 0
  LineBuffering -> set 1
  BlockBuffering Nothing -> set 2
  BlockBuffering (Just !n) | leInt n 0 -> throw (handleError# h InvalidArgument "hSetBuffering" ("illegal buffer size " ++ showsPrec 9 n ""))
                           | otherwise -> set (plusInt n 3)) where
  set !n = case put# state 5 n of !_ -> Result ()
hGetBuffering :: Handle -> IO BufferMode
hGetBuffering h@(Handle# _ state _ _) = using'# "hGetBuffering" h >> return (buffering state)
  where buffering state = case at# state 5 of { 0 -> NoBuffering; 1 -> LineBuffering; 2 -> BlockBuffering Nothing; n -> BlockBuffering (Just (n - 3)) }
hFlushAll# :: Handle -> IO ()
hFlushAll# h = IO (\world -> case flush# h world of !_ -> Result ())
using'# :: String -> Handle -> IO ()
using'# what h@(Handle# _ state _ view) = IO (\world -> if eqInt (at# state 4) 0 then
  throw (handleError# h IllegalOperation what "handle is closed") else Result ()) >> settle# h
hSetBinaryMode, hSetEcho :: Handle -> Bool -> IO ()
hSetBinaryMode h@(Handle# _ state _ _) binary = using'# "hSetBinaryMode" h >> hFlushAll# h >>
  IO (\world -> case put# state 6 (if binary then 1 else 0) of
    !_ -> case put# state 7 0 of !_ -> case put# state 8 0 of !_ -> Result ())
hSetEcho _ _ = return ()

-- Files.
openFile, openBinaryFile :: FilePath -> IOMode -> IO Handle
openFile = opened# "openFile"
openBinaryFile name mode = opened# "openBinaryFile" name mode >>= \h -> hSetBinaryMode h True >> return h
opened# :: String -> FilePath -> IOMode -> IO Handle
opened# what name mode = IO (\world -> let !path = packed (name ++ "\0") in case mode of
    ReadMode -> open (openInput# path) 2
    WriteMode -> open (openOutput# path) 3
    AppendMode -> open (created path openAppend#) 4
    ReadWriteMode -> open (created path openUpdate#) 5) where
  -- A mode that does not make a file itself.
  created path how = case how path of
    !d | eqInt d (-2) -> case openOutput# path of !e -> if lessInt e 0 then e else case close# e of !_ -> how path
       | otherwise -> d
  open !d use | lessInt d 0 = throw (systemError# Nothing what name (negate d))
              | otherwise = Result (handle# d use 2 name)
withFile, withBinaryFile :: FilePath -> IOMode -> (Handle -> IO a) -> IO a
withFile name mode = bracket (opened# "withFile" name mode) hClose
withBinaryFile name mode f = bracket (opened# "withBinaryFile" name mode) hClose (\h -> hSetBinaryMode h True >> f h)
readFile, readFile' :: FilePath -> IO String
readFile name = openFile name ReadMode >>= hGetContents
readFile' name = openFile name ReadMode >>= hGetContents'
writeFile, appendFile :: FilePath -> String -> IO ()
writeFile name s = withFile name WriteMode (\h -> hPutStr h s)
appendFile name s = withFile name AppendMode (\h -> hPutStr h s)
fixIO :: (a -> IO a) -> IO a
fixIO f = newIORef (error "cyclic evaluation in fixIO") >>= \r -> unsafeInterleaveIO (readIORef r) >>= f >>= \x -> writeIORef r x >> return x

argumentText# :: World -> Text
argumentText# world = programArguments#
getArgs :: IO [String]
getArgs = fmap (drop 1) programWords#
getProgName :: IO String
getProgName = fmap (reverse . takeWhile (/= '/') . reverse . concat . take 1) programWords#
programWords# :: IO [String]
programWords# = IO (\world -> case argumentText# world of
    !t -> Result (split (decodeUtf8# [byte# t i | i <- enumFromTo 0 (minusInt (textLength# t) 1)]))) where
  split s = case break (== '\0') s of { (_, []) -> []; (w, _:rest) -> w : split rest }
'''
