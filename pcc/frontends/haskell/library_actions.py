"""Part of the base library: actions: IO, files, exceptions and references."""
TEXT = r'''
-- Actions ---------------------------------------------------------------------

data Result a = Result a
newtype IO a = IO (World -> Result a)
returnIO :: a -> IO a
returnIO x = IO (\world -> Result x)
bindIO :: IO a -> (a -> IO b) -> IO b
bindIO (IO m) k = IO (\world -> case m world of Result a -> case k a of IO n -> n world)
thenIO :: IO a -> IO b -> IO b
thenIO (IO m) (IO n) = IO (\world -> case m world of Result _ -> n world)
instance Functor IO where fmap f (IO m) = IO (\world -> case m world of Result a -> Result (f a))
instance Applicative IO where
  pure = returnIO
  IO f <*> IO m = IO (\world -> case f world of Result g -> case m world of Result a -> Result (g a))
  liftA2 f (IO a) (IO b) = IO (\world -> case a world of Result x -> case b world of Result y -> Result (f x y))
  (*>) = thenIO
  IO a <* IO b = IO (\world -> case a world of Result x -> case b world of Result _ -> Result x)
instance Monad IO where
  (>>=) = bindIO
  (>>) = thenIO
instance MonadFail IO where fail s = ioError (IOError s)
instance Semigroup a => Semigroup (IO a) where (<>) = liftA2 (<>)
instance Monoid a => Monoid (IO a) where mempty = pure mempty
theWorld :: World
theWorld = coerce# (0 :: Int)
unsafePerformIO :: IO a -> a
unsafePerformIO (IO m) = case m theWorld of Result a -> a
unsafeInterleaveIO :: IO a -> IO a
unsafeInterleaveIO m = IO (\world -> Result (unsafePerformIO m))
unsafeInterleaveST :: ST s a -> ST s a
unsafeInterleaveST m = ST (\world -> Result (runST# m)) where runST# (ST f) = case f theWorld of Result a -> a

-- Standard output is written when the buffer is full and when the program ends.
data Buffer = Buffer !Text !(Array# Int)
buffer :: Buffer
buffer = Buffer (newText# 8192) (newArray# 1 0)
bufferText :: Text
bufferText = case buffer of Buffer text _ -> text
bufferUsed :: Array# Int
bufferUsed = case buffer of Buffer _ used -> used
putBytes :: String -> Int
putBytes s = go bufferText bufferUsed s where
  go _ _ [] = 0
  go text used (c:cs) = case c of !c' -> case put text used (ord c') of !_ -> go text used cs
  put text used n
    | lessInt n 128 = byte text used n
    | lessInt n 2048 = byte text used (plusInt 192 (shiftRight# n 6)) `seq` more text used n 0
    | lessInt n 65536 = byte text used (plusInt 224 (shiftRight# n 12)) `seq` more text used n 6 `seq` more text used n 0
    | otherwise = byte text used (plusInt 240 (shiftRight# n 18)) `seq` more text used n 12 `seq` more text used n 6 `seq` more text used n 0
  more text used n k = byte text used (plusInt 128 (andInt (shiftRight# n k) 63))
  byte text used b = case readArray# used 0 of
    Result !n -> case setByte# text n b of
      !_ -> case plusInt n 1 of
        !m -> case writeArray# used 0 m of !_ -> if eqInt m 8192 then flush# theWorld else 0
flush# :: World -> Int
flush# world = case buffer of
  Buffer text used -> case readArray# used 0 of
    Result !n | eqInt n 0 -> 0
              | otherwise -> case copy text (newText# n) 0 n of !t -> case write# t of !_ -> writeArray# used 0 0
  where copy from to i n = if eqInt i n then to else case setByte# to i (byte# from i) of !_ -> copy from to (plusInt i 1) n
writeAll :: Bool -> String -> Int
writeAll toError s = case flush# theWorld of
  !_ -> case packed s of !t -> if toError then writeError# t else write# t
packed :: String -> Text
packed s = case newText# (length bytes) of !t -> case fill t 0 bytes of !_ -> t
  where bytes = concatMap encode s
        fill _ _ [] = 0
        fill t i (b:bs) = case setByte# t i b of !_ -> fill t (plusInt i 1) bs
        encode c = let n = ord c in
          if lessInt n 128 then [n]
          else if lessInt n 2048 then [192 + shiftR n 6, low n 0]
          else if lessInt n 65536 then [224 + shiftR n 12, low n 6, low n 0]
          else [240 + shiftR n 18, low n 12, low n 6, low n 0]
        low n k = 128 + (shiftR n k .&. 63)

-- A descriptor, a name and, for a file that is read, what is left of its text.
data Handle = Handle Int String (IORef (Maybe String))
instance Eq Handle where Handle _ _ a == Handle _ _ b = a == b
instance Show Handle where showsPrec _ (Handle _ name _) = showString name
data IOMode = ReadMode | WriteMode | AppendMode | ReadWriteMode deriving (Eq, Ord, Show, Read, Enum)
data BufferMode = NoBuffering | LineBuffering | BlockBuffering (Maybe Int) deriving (Eq, Ord, Show)
stdin, stdout, stderr :: Handle
stdin = standard 0 "<stdin>"
stdout = standard 1 "<stdout>"
stderr = standard 2 "<stderr>"
standard :: Int -> String -> Handle
standard n name = Handle n name (IORef (newArray# 1 Nothing))
hPutStr, hPutStrLn :: Handle -> String -> IO ()
hPutStr (Handle n name _) s = IO (\world -> case put of !_ -> Result ()) where
  put = if eqInt n 1 then putBytes s else if eqInt n 2 then writeAll True s
        else if leInt n 0 then throw (FileError (name ++ ": hPutStr: illegal operation (handle is not open for writing)"))
        else writeTo# n (packed s)
hPutStrLn h s = hPutStr h (s ++ "\n")
hPrint :: Show a => Handle -> a -> IO ()
hPrint h x = hPutStrLn h (show x)
hFlush :: Handle -> IO ()
hFlush _ = IO (\world -> case flush# world of !_ -> Result ())
hSetBuffering :: Handle -> BufferMode -> IO ()
hSetBuffering _ _ = return ()
hSetBinaryMode, hSetEcho :: Handle -> Bool -> IO ()
hSetBinaryMode _ _ = return ()
hSetEcho _ _ = return ()
putStr, putStrLn :: String -> IO ()
putStr s = IO (\world -> case putBytes s of !_ -> Result ())
putStrLn s = IO (\world -> case putBytes s of !_ -> case putBytes "\n" of !_ -> Result ())
putChar :: Char -> IO ()
putChar c = putStr [c]
print :: Show a => a -> IO ()
print x = putStrLn (show x)

-- Standard input is read in blocks. The state holds the place and the end of what is left of a block.
data InputBuffer = InputBuffer !Text !(Array# Int)
inputBuffer :: InputBuffer
inputBuffer = InputBuffer (newText# 8192) (newArray# 2 0)
inputByte :: World -> Int
inputByte world = case inputBuffer of
  InputBuffer text state -> case readArray# state 0 of
    Result !at -> case readArray# state 1 of
      Result !end
        | lessInt at end -> case writeArray# state 0 (plusInt at 1) of !_ -> byte# text at
        | lessInt end 0 -> -1
        | otherwise -> case readBytes# 0 text of
            !n | leInt n 0 -> case writeArray# state 1 (-1) of !_ -> -1
               | otherwise -> case writeArray# state 0 1 of !_ -> case writeArray# state 1 n of !_ -> byte# text 0
inputChar :: World -> Int
inputChar world = case inputByte world of
  !b | lessInt b 128 -> b
     | lessInt b 224 -> next (andInt b 31) 1
     | lessInt b 240 -> next (andInt b 15) 2
     | otherwise -> next (andInt b 7) 3
  where next n k = if eqInt k 0 then n else case inputByte world of !b -> next (plusInt (timesInt n 64) (andInt b 63)) (minusInt k 1)
endOfFile :: String -> IO a
endOfFile name = ioError (EndOfFile name)
getChar :: IO Char
getChar = IO (\world -> case inputChar world of !n -> Result n) >>= \n -> if n < 0 then endOfFile "getChar" else return (chr n)
getLine :: IO String
getLine = go [] where
  go acc = IO (\world -> case inputChar world of !n -> Result n) >>= \n ->
    if n < 0 then (if null acc then endOfFile "getLine" else return (reverse acc))
    else if n == 10 then return (reverse acc) else go (chr n : acc)
getContents :: IO String
getContents = IO (\world -> Result (rest world)) where
  rest world = case inputChar world of !n -> if lessInt n 0 then [] else chr n : rest world
interact :: (String -> String) -> IO ()
interact f = getContents >>= \s -> putStr (f s)
readLn :: Read a => IO a
readLn = getLine >>= readIO
readIO :: Read a => String -> IO a
readIO s = case readEither s of { Right x -> return x; Left _ -> ioError (IOError "Prelude.readIO: no parse") }
isEOF :: IO Bool
isEOF = IO (\world -> case inputBuffer of
  InputBuffer text state -> case readArray# state 0 of
    Result !at -> case inputByte world of
      !b | lessInt b 0 -> Result True
         | otherwise -> case readArray# state 0 of Result !now -> case writeArray# state 0 (minusInt now 1) of !_ -> Result False)

-- Files are read and written as a whole.
readFile :: FilePath -> IO String
readFile name = IO (\world -> case openInput# (packed (name ++ "\0")) of
  !d | lessInt d 0 -> throw (FileError (name ++ ": openFile: does not exist (No such file or directory)"))
     | otherwise -> case more d of !blocks -> Result (decodeBlocks blocks)) where
  more d = case newText# 65536 of
    !t -> case readBytes# d t of
      !n | leInt n 0 -> case close# d of !_ -> []
         | otherwise -> case more d of !rest -> (t, n) : rest
decodeBlocks :: [(Text, Int)] -> String
decodeBlocks blocks = decode (concatMap (\(t, n) -> [byte# t i | i <- enumFromTo 0 (minusInt n 1)]) blocks) where
  decode [] = []
  decode (b:bs) | b < 128 = chr b : decode bs
                | b < 224 = take' 1 (b .&. 31) bs
                | b < 240 = take' 2 (b .&. 15) bs
                | otherwise = take' 3 (b .&. 7) bs
  take' :: Int -> Int -> [Int] -> String
  take' k n bs = if k == 0 then chr n : decode bs else case bs of { [] -> []; (c:cs) -> take' (k - 1) (n * 64 + (c .&. 63)) cs }
writeFile, appendFile :: FilePath -> String -> IO ()
writeFile name s = IO (\world -> writeInto (openOutput# (packed (name ++ "\0"))) name s)
appendFile name s = IO (\world -> let path = packed (name ++ "\0") in case openAppend# path of
  !d -> writeInto (if lessInt d 0 then openOutput# path else d) name s)
writeInto :: Int -> String -> String -> Result ()
writeInto d name s = case d of
  !_ | lessInt d 0 -> throw (FileError (name ++ ": withFile: permission denied (Permission denied)"))
     | otherwise -> case writeTo# d (packed s) of !_ -> case close# d of !_ -> Result ()

-- A file that is read is read when it is opened.
openFile :: FilePath -> IOMode -> IO Handle
openFile name mode = case mode of
  ReadMode -> readFile name >>= \s -> fmap (Handle (-1) name) (newIORef (Just s))
  WriteMode -> open openOutput#
  AppendMode -> open (\path -> case openAppend# path of !d -> if lessInt d 0 then openOutput# path else d)
  ReadWriteMode -> unsupported# "a file that is both read and written"
  where open how = IO (\world -> case how (packed (name ++ "\0")) of !d -> Result d) >>= \d ->
          if d < 0 then ioError (FileError (name ++ ": openFile: permission denied (Permission denied)"))
          else fmap (Handle d name) (newIORef Nothing)
hClose :: Handle -> IO ()
hClose (Handle n _ unread) = writeIORef unread Nothing >>
  if n > 2 then IO (\world -> case close# n of !_ -> Result ()) else return ()
withFile :: FilePath -> IOMode -> (Handle -> IO a) -> IO a
withFile name mode = bracket (openFile name mode) hClose
hUnread# :: String -> Handle -> IO String
hUnread# what (Handle _ name unread) = readIORef unread >>= \found -> case found of
  Just s -> return s
  Nothing -> ioError (FileError (name ++ ": " ++ what ++ ": illegal operation (handle is closed)"))
hGetContents, hGetContents', hGetLine :: Handle -> IO String
hGetContents h@(Handle n _ unread) | n == 0 = getContents
                                   | otherwise = hUnread# "hGetContents" h >>= \s -> writeIORef unread Nothing >> return s
hGetContents' h = hGetContents h >>= \s -> length s `seq` return s
hGetLine h@(Handle n name unread) | n == 0 = getLine
                                  | otherwise = hUnread# "hGetLine" h >>= \s -> case break (== '\n') s of
  ([], []) -> ioError (EndOfFile (name ++ ": hGetLine"))
  (line, rest) -> writeIORef unread (Just (drop 1 rest)) >> return line
hGetChar :: Handle -> IO Char
hGetChar h@(Handle n name unread) | n == 0 = getChar
                                  | otherwise = hUnread# "hGetChar" h >>= \s -> case s of
  [] -> ioError (EndOfFile (name ++ ": hGetChar"))
  (c:rest) -> writeIORef unread (Just rest) >> return c
hIsEOF :: Handle -> IO Bool
hIsEOF h@(Handle n _ _) = if n == 0 then isEOF else fmap null (hUnread# "hIsEOF" h)
argumentText# :: World -> Text
argumentText# world = programArguments#
getArgs :: IO [String]
getArgs = fmap (drop 1) programWords#
getProgName :: IO String
getProgName = fmap (reverse . takeWhile (/= '/') . reverse . concat . take 1) programWords#
programWords# :: IO [String]
programWords# = IO (\world -> case argumentText# world of !t -> Result (split (decodeBlocks [(t, textLength# t)]))) where
  split s = case break (== '\0') s of { (_, []) -> []; (w, _:rest) -> w : split rest }

throwIO :: Exception e => e -> IO a
throwIO e = IO (\world -> throw e)
ioError :: IOError -> IO a
ioError = throwIO
userError :: String -> IOError
userError = IOError
ioeGetErrorString :: IOError -> String
ioeGetErrorString (IOError s) = s
ioeGetErrorString (EndOfFile _) = "end of file"
ioeGetErrorString (FileError s) = s
catch :: Exception e => IO a -> (e -> IO a) -> IO a
catch (IO m) h = IO (\world -> catch# m (\e w -> case fromException e of
  Just x -> case h x of IO n -> n w
  Nothing -> raise# e) world)
catchIOError :: IO a -> (IOError -> IO a) -> IO a
catchIOError = catch
handle :: Exception e => (e -> IO a) -> IO a -> IO a
handle = flip catch
try :: Exception e => IO a -> IO (Either e a)
try a = catch (fmap Right a) (\e -> return (Left e))
evaluate :: a -> IO a
evaluate x = IO (\world -> x `seq` Result x)
bracket :: IO a -> (a -> IO b) -> (a -> IO c) -> IO c
bracket before after thing = before >>= \a -> (thing a `onException` after a) >>= \r -> after a >> return r
bracket_ :: IO a -> IO b -> IO c -> IO c
bracket_ before after thing = bracket before (const after) (const thing)
finally, onException :: IO a -> IO b -> IO a
finally a after = (a `onException` after) >>= \r -> after >> return r
onException a what = catch a (\e -> what >> throwIO (e :: SomeException))
assert :: Bool -> a -> a
assert _ x = x
exitWith :: ExitCode -> IO a
exitWith = throwIO
exitFailure, exitSuccess :: IO a
exitFailure = exitWith (ExitFailure 1)
exitSuccess = exitWith ExitSuccess
die :: String -> IO a
die s = hPutStrLn stderr s >> exitFailure

newtype IORef a = IORef (Array# a)
instance Eq (IORef a) where IORef a == IORef b = same# a b
newIORef :: a -> IO (IORef a)
newIORef x = IO (\world -> case newArray# 1 x of !r -> Result (IORef r))
readIORef :: IORef a -> IO a
readIORef (IORef r) = IO (\world -> readArray# r 0)
writeIORef :: IORef a -> a -> IO ()
writeIORef (IORef r) x = IO (\world -> case writeArray# r 0 x of !_ -> Result ())
modifyIORef, modifyIORef' :: IORef a -> (a -> a) -> IO ()
modifyIORef r f = readIORef r >>= \x -> writeIORef r (f x)
modifyIORef' r f = readIORef r >>= \x -> let y = f x in y `seq` writeIORef r y
atomicModifyIORef, atomicModifyIORef' :: IORef a -> (a -> (a, b)) -> IO b
atomicModifyIORef r f = readIORef r >>= \x -> case f x of (a, b) -> writeIORef r a >> return b
atomicModifyIORef' r f = readIORef r >>= \x -> case f x of (!a, !b) -> writeIORef r a >> return b
atomicWriteIORef :: IORef a -> a -> IO ()
atomicWriteIORef = writeIORef

newtype ST s a = ST (World -> Result a)
instance Functor (ST s) where fmap f (ST m) = ST (\world -> case m world of Result a -> Result (f a))
instance Applicative (ST s) where
  pure x = ST (\world -> Result x)
  ST f <*> ST m = ST (\world -> case f world of Result g -> case m world of Result a -> Result (g a))
  ST m *> ST n = ST (\world -> case m world of Result _ -> n world)
instance Monad (ST s) where
  ST m >>= k = ST (\world -> case m world of Result a -> case k a of ST n -> n world)
  ST m >> ST n = ST (\world -> case m world of Result _ -> n world)
runST :: ST s a -> a
runST (ST m) = case m theWorld of Result a -> a
stToIO :: ST s a -> IO a
stToIO (ST m) = IO m
newtype STRef s a = STRef (Array# a)
instance Eq (STRef s a) where STRef a == STRef b = same# a b
newSTRef :: a -> ST s (STRef s a)
newSTRef x = ST (\world -> case newArray# 1 x of !r -> Result (STRef r))
readSTRef :: STRef s a -> ST s a
readSTRef (STRef r) = ST (\world -> readArray# r 0)
writeSTRef :: STRef s a -> a -> ST s ()
writeSTRef (STRef r) x = ST (\world -> case writeArray# r 0 x of !_ -> Result ())
modifySTRef, modifySTRef' :: STRef s a -> (a -> a) -> ST s ()
modifySTRef r f = readSTRef r >>= \x -> writeSTRef r (f x)
modifySTRef' r f = readSTRef r >>= \x -> let y = f x in y `seq` writeSTRef r y

trace :: String -> a -> a
trace s x = case writeAll True (s ++ "\n") of !_ -> x
force :: a -> a
force x = x

-- Runs the program. The status is 1 when an exception is left.
runMain :: IO a -> World -> Int
runMain (IO m) world = case catch# (\w -> case m w of Result _ -> case flush# w of !_ -> Result 0) report world of Result n -> n
report :: SomeException -> World -> Result Int
report e world = case fromException e of
  Just ExitSuccess -> case flush# world of !_ -> Result 0
  Just (ExitFailure n) -> case flush# world of !_ -> case exit# n of !_ -> Result 0
  Nothing -> case writeAll True (unsafePerformIO getProgName ++ ": " ++ displayException e ++ "\n") of !_ -> case exit# 1 of !_ -> Result 1
'''
