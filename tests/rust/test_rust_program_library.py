"""Programs that use Rust's own library, which the whole-crate frontend compiles from its sources.

The sources are those of LIBRARY_VERSION (see `program_sources`), pcc's back end and linker make the program, and pcc's
runtime has the functions of C. rustc is a labeled reference: it compiles the same file, and both programs have to
write the same and end the same way. The programs run without it against the text that they wrote then.
"""
import os
import subprocess

import pytest

from tests.rust import program_sources
from tests.rust.program_sources import LIBRARY_VERSION, RUSTC, UNAVAILABLE

COLLECTIONS = r"""
use std::cell::RefCell;
use std::collections::{BTreeMap, HashMap, HashSet};
use std::fmt;
use std::io::{self, BufRead, BufReader, Cursor, Write};
use std::sync::{mpsc, Arc, LazyLock, Mutex, OnceLock};
use std::thread;

thread_local! { static DEPTH: RefCell<Vec<i32>> = const { RefCell::new(Vec::new()) }; }
static NAME: OnceLock<String> = OnceLock::new();
static SMALL: LazyLock<Vec<i32>> = LazyLock::new(|| (1..5).collect());
static TOTAL: Mutex<u64> = Mutex::new(0);

#[derive(Debug, Clone, PartialEq, Eq, Hash, PartialOrd, Ord)]
enum Key { Id(u32), Name(String) }
#[derive(Debug)]
enum Failure { Io(io::Error), Parse(std::num::ParseIntError) }
impl fmt::Display for Failure {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        match self { Failure::Io(e) => write!(f, "io: {e}"), Failure::Parse(e) => write!(f, "parse: {e}") }
    }
}
impl From<io::Error> for Failure { fn from(e: io::Error) -> Self { Failure::Io(e) } }
impl From<std::num::ParseIntError> for Failure { fn from(e: std::num::ParseIntError) -> Self { Failure::Parse(e) } }
fn sum(text: &str) -> Result<i64, Failure> {
    let mut total = 0;
    for line in BufReader::new(Cursor::new(text)).lines() { total += line?.trim().parse::<i64>()?; }
    Ok(total)
}

fn main() {
    let mut map: HashMap<Key, Vec<u32>> = HashMap::new();
    for i in 0..20u32 {
        map.entry(if i % 2 == 0 { Key::Id(i / 4) } else { Key::Name(format!("n{}", i % 3)) }).or_default().push(i);
    }
    let sorted: BTreeMap<_, _> = map.iter().map(|(k, v)| (k.clone(), v.iter().sum::<u32>())).collect();
    println!("{sorted:?}");
    println!("{:#?}", sorted.iter().next_back());
    let letters: HashSet<char> = "mississippi".chars().collect();
    let mut letters: Vec<_> = letters.into_iter().collect();
    letters.sort_unstable_by(|a, b| b.cmp(a));
    println!("{letters:?} {:?} {}", sum("1\n2\n 39 "), sum("1\nx").unwrap_err());
    let data = Arc::new(Mutex::new(Vec::new()));
    let threads: Vec<_> = (0..4).map(|i| {
        let data = Arc::clone(&data);
        thread::spawn(move || {
            for j in 0..50 { data.lock().unwrap().push(i * j); *TOTAL.lock().unwrap() += 1; }
            DEPTH.with(|depth| { depth.borrow_mut().push(i); depth.borrow().len() as i32 + i * 10 })
        })
    }).collect();
    let results: Vec<i32> = threads.into_iter().map(|t| t.join().unwrap()).collect();
    println!("{results:?} {} {}", data.lock().unwrap().len(), *TOTAL.lock().unwrap());
    let (sender, receiver) = mpsc::channel();
    for i in 0..3 { let sender = sender.clone(); thread::spawn(move || sender.send(i * i).unwrap()); }
    drop(sender);
    let mut squares: Vec<i32> = receiver.iter().collect();
    squares.sort();
    println!("{squares:?} {} {:?}", NAME.get_or_init(|| "once".to_string()), *SMALL);
    println!("{:.4} {:e} {:08.3} {:?} {:?}", 2f64.sqrt(), 1234.5f64, -2.5f32, 0.1f64 + 0.2, f64::MIN_POSITIVE);
    println!("{:>6}|{:<6}|{:^6}|{:+}|{:#x}|{:#010b}", "ab", "cd", "ef", 7, 255, 5);
    println!("{:?} {:?}", "tab\t\u{1F600}\u{7f}", "x".parse::<f32>().is_err());
    writeln!(io::stdout().lock(), "{}", "stra\u{df}e".to_uppercase()).unwrap();
    eprintln!("to stderr");
    std::process::exit(3);
}
"""
UNWINDING = r"""
use std::cell::RefCell;
use std::panic::{self, AssertUnwindSafe};

thread_local!(static LOG: RefCell<Vec<String>> = RefCell::new(Vec::new()));
struct D(&'static str);
impl Drop for D { fn drop(&mut self) { LOG.with(|l| l.borrow_mut().push(format!("-{}", self.0))); } }
struct P(&'static str);
impl Drop for P { fn drop(&mut self) { LOG.with(|l| l.borrow_mut().push(format!("!{}", self.0))); panic!("drop {}", self.0); } }
fn boom(n: i32) -> i32 { if n > 2 { panic!("boom {n}") } else { n } }
fn give(s: &'static str, n: i32) -> D { boom(n); D(s) }
fn eat(_a: D, _b: D) { boom(3); }
fn part(p: (D, D), c: bool) { if c { let _x = p.0; boom(5); } boom(6); }

fn attempt<R>(what: &str, f: impl FnOnce() -> R) {
    let result = panic::catch_unwind(AssertUnwindSafe(f));
    let text = match &result {
        Ok(_) => "fine".to_string(),
        Err(e) => e.downcast_ref::<String>().cloned().or_else(|| e.downcast_ref::<&str>().map(|s| s.to_string()))
            .unwrap_or("?".into()),
    };
    drop(result);
    LOG.with(|l| println!("{what} [{text}]: {}", l.borrow_mut().drain(..).collect::<Vec<_>>().join(" ")));
}

fn main() {
    panic::set_hook(Box::new(|_| {}));
    attempt("plain", || { let _a = D("a"); let _b = D("b"); boom(3); let _c = D("c"); });
    attempt("fine", || { let _a = D("a"); boom(1) });
    attempt("arguments", || { eat(D("x"), give("y", 9)); });
    attempt("moved", || { eat(D("x"), D("y")); });
    attempt("part", || part((D("0"), D("1")), true));
    attempt("fields", || { let _t = (D("a"), P("p"), D("b")); });
    attempt("vec", || { let mut v = vec![D("0"), D("1")]; v.push(give("2", 5)); });
    attempt("dyn", || { let _v: Vec<Box<dyn std::any::Any>> = vec![Box::new(D("0")), Box::new(P("1")), Box::new(D("2"))]; });
    attempt("nested", || {
        let _a = D("a");
        assert!(panic::catch_unwind(|| { let _b = D("b"); boom(3) }).is_err());
        let _c = D("c");
        boom(4)
    });
    attempt("index", || { let _a = D("a"); let v: Vec<i32> = Vec::new(); v[1] });
    attempt("lock", || {
        let m = std::sync::Mutex::new(1);
        assert!(panic::catch_unwind(AssertUnwindSafe(|| { let _g = m.lock().unwrap(); boom(3) })).is_err());
        println!("poisoned {}", m.is_poisoned());
    });
    println!("thread {}", std::thread::spawn(|| { let _d = D("t"); boom(12) }).join().is_err());
    let _last = D("last");
    boom(77);
}
"""
FILES = r"""
use std::env;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::os::unix::fs::{symlink, PermissionsExt};
use std::process::{Command, Stdio};

fn main() -> io::Result<()> {
    if env::args().nth(1).as_deref() == Some("child") {
        let mut text = String::new();
        io::stdin().read_to_string(&mut text)?;
        println!("{} {:?}", text.trim().to_uppercase(), env::var("GIVEN"));
        eprintln!("child's error");
        std::process::exit(7);
    }
    let place = env::temp_dir().join(format!("pcc-rust-files-{}", std::process::id()));
    fs::create_dir_all(place.join("a/b"))?;
    let (one, two) = (place.join("one.txt"), place.join("a/two.txt"));
    fs::write(&one, "line 1\nline 2\n")?;
    fs::set_permissions(&one, fs::Permissions::from_mode(0o640))?;
    println!("{} {:o}", fs::copy(&one, &two)?, fs::metadata(&two)?.permissions().mode() & 0o777);
    OpenOptions::new().append(true).open(&two)?.write_all(b"line 3\n")?;
    let mut file = File::open(&two)?;
    file.seek(SeekFrom::End(-7))?;
    let mut rest = String::new();
    file.read_to_string(&mut rest)?;
    symlink("one.txt", place.join("link"))?;
    println!("{rest:?} {} {:?}", fs::read_to_string(place.join("link"))?.len(), fs::read_link(place.join("link"))?);
    fs::rename(&two, place.join("a/b/three.txt"))?;
    let mut names: Vec<_> = fs::read_dir(&place)?.map(|e| e.map(|e| (e.file_name(), e.file_type().unwrap().is_dir())))
        .collect::<Result<_, _>>()?;
    names.sort();
    println!("{names:?} {}", fs::canonicalize(place.join("a/../link"))?.ends_with("one.txt"));
    println!("{:?}", fs::read(&two).unwrap_err().kind());
    fs::remove_dir_all(&place)?;
    println!("{} {}", place.exists(), File::open(&one).unwrap_err());
    let mut child = Command::new(env::current_exe()?).arg("child").env("GIVEN", "value").stdin(Stdio::piped())
        .stdout(Stdio::piped()).stderr(Stdio::piped()).spawn()?;
    child.stdin.take().unwrap().write_all(b"to the child\n")?;
    let output = child.wait_with_output()?;
    println!("{:?} {:?} {:?}", output.status.code(), String::from_utf8_lossy(&output.stdout), output.stderr.len());
    println!("{}", Command::new("pcc-has-no-such-program").spawn().unwrap_err());
    Err(io::Error::other("the end"))
}
"""
# name: (program, status, standard output, standard error)
PROGRAMS = {
    "collections": (COLLECTIONS, 3, """\
{Id(0): 2, Id(1): 10, Id(2): 18, Id(3): 26, Id(4): 34, Name("n0"): 27, Name("n1"): 40, Name("n2"): 33}
Some(
    (
        Name(
            "n2",
        ),
        33,
    ),
)
['s', 'p', 'm', 'i'] Ok(42) parse: invalid digit found in string
[1, 11, 21, 31] 200 200
[0, 1, 4] once [1, 2, 3, 4]
1.4142 1.2345e3 -002.500 0.30000000000000004 2.2250738585072014e-308
    ab|cd    |  ef  |+7|0xff|0b00000101
"tab\\t\U0001f600\\u{7f}" true
STRASSE
""", "to stderr\n"),
    "files": (FILES, 1, """\
14 640
"line 3\\n" 14 "one.txt"
[("a", true), ("link", false), ("one.txt", false)] true
NotFound
false No such file or directory (os error 2)
Some(7) "TO THE CHILD Ok(\\"value\\")\\n" 14
No such file or directory (os error 2)
""", "Error: Custom { kind: Other, error: \"the end\" }\n"),
    "unwinding": (UNWINDING, 101, """\
plain [boom 3]: -b -a
fine [fine]: -a
arguments [boom 9]: -x
moved [boom 3]: -y -x
part [boom 5]: -0 -1
fields [drop p]: -a !p -b
vec [boom 5]: -0 -1
dyn [drop 1]: -0 !1 -2
nested [boom 4]: -b -c -a
index [index out of bounds: the len is 0 but the index is 1]: -a
poisoned true
lock [fine]: 
thread true
""", ""),
}


def run(binary):
    environment = {name: value for name, value in os.environ.items() if not name.startswith("RUST_")}
    result = subprocess.run([str(binary)], capture_output=True, timeout=60, env=environment)
    return result.returncode, result.stdout.decode(), result.stderr.decode()


@pytest.mark.integration
@pytest.mark.xdist_group(name="rust-program-library")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_programs_with_the_library_run(name, tmp_path, tmp_path_factory, pcc_runtime_archive):
    text, *expected = PROGRAMS[name]
    source, binary = tmp_path / (name + ".rs"), tmp_path / name
    source.write_text(text)
    session = program_sources.session(str(tmp_path_factory.getbasetemp() / "rust-programs"), str(pcc_runtime_archive))
    binary.write_bytes(session.source(str(source)))
    binary.chmod(0o755)
    assert run(binary) == tuple(expected)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or (
    None if RUSTC else "requires rustc " + LIBRARY_VERSION[0] + " as the reference"))
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_rustc_reference_agrees(name, tmp_path):
    text, *expected = PROGRAMS[name]
    source, binary = tmp_path / (name + ".rs"), tmp_path / name
    source.write_text(text)
    subprocess.run([str(RUSTC), "--edition=2024", "-O", "-Awarnings", "-o", str(binary), str(source)],
                   check=True, timeout=120)
    assert run(binary) == tuple(expected)
