//! Opt-in, single-shot evaluation of two Python files. No host workspace access.

const FILE_LIMIT: usize = 16 * 1024;

/// Run the supplied solution and fixed tests in a fresh Linux Bubblewrap sandbox.
///
/// The boolean and combined output are untrusted. Code in the interpreter can
/// influence its own report. Never interpret it as authorization to install code.
/// A missing runtime or incomplete evaluation fails without a host fallback.
pub fn test_python(solution: &str, tests: &str) -> Result<(bool, String), String> {
    if solution.len() > FILE_LIMIT || tests.len() > FILE_LIMIT {
        return Err("each Python file must be at most 16 KiB".into());
    }
    #[cfg(target_os = "linux")]
    {
        let input = serde_json::to_vec(&(solution, tests)).map_err(|e| e.to_string())?;
        linux::run(&input)
    }
    #[cfg(not(target_os = "linux"))]
    Err("the Python sandbox requires Linux".into())
}

#[cfg(target_os = "linux")]
mod linux {
    use std::io::{self, Read, Write};
    use std::net::Shutdown;
    use std::os::fd::OwnedFd;
    use std::os::unix::net::UnixStream;
    use std::process::{Child, Command, ExitStatus, Stdio};
    use std::time::{Duration, Instant};

    const OUTPUT_LIMIT: usize = 32 * 1024;
    const TIMEOUT: Duration = Duration::from_secs(6);

    // Input is data on stdin, never command text. Install hard limits before
    // importing anything from /work. No site packages, bytecode or startup hooks.
    const RUNNER: &str = r"
import os
os.closerange(3, 1048576)
import resource as r
for kind, limit in (
    (r.RLIMIT_CORE, 0), (r.RLIMIT_CPU, 3), (r.RLIMIT_AS, 192 * 1024 * 1024),
    (r.RLIMIT_NPROC, 1), (r.RLIMIT_NOFILE, 32), (r.RLIMIT_FSIZE, 1024 * 1024),
):
    r.setrlimit(kind, (limit, limit))
import json, sys, unittest
solution, tests = json.load(sys.stdin.buffer)
for path, text in (('solution.py', solution), ('test_solution.py', tests)):
    with open(path, 'xb') as target:
        target.write(text.encode('utf-8'))
sys.path.insert(0, '/work')
suite = unittest.defaultTestLoader.discover('/work', pattern='test_solution.py')
result = unittest.TextTestRunner(verbosity=2).run(suite)
passed = result.wasSuccessful() and result.testsRun > len(result.skipped)
if result.testsRun <= len(result.skipped):
    print('No tests ran', file=sys.stderr)
sys.stdout.flush()
sys.stderr.flush()
os.write(1, b'\n[unittest complete]\n')
os._exit(0 if passed else 10)
";

    fn command() -> Command {
        let mut child = Command::new("/usr/bin/bwrap");
        child.current_dir("/").env_clear().args([
            "--unshare-user",
            "--unshare-all",
            "--disable-userns",
            "--assert-userns-disabled",
            "--die-with-parent",
            "--new-session",
            "--clearenv",
            "--cap-drop",
            "ALL",
            "--hostname",
            "sandbox",
            "--size",
            "8388608",
            "--tmpfs",
            "/",
            "--ro-bind",
            "/usr/bin/python3.13",
            "/usr/bin/python3.13",
            "--ro-bind",
            "/usr/lib",
            "/usr/lib",
            "--ro-bind",
            "/usr/lib64",
            "/usr/lib64",
            "--symlink",
            "usr/lib",
            "/lib",
            "--symlink",
            "usr/lib64",
            "/lib64",
            "--dir",
            "/work",
            "--chdir",
            "/work",
            "--",
            "/usr/bin/python3.13",
            "-I",
            "-B",
            "-S",
            "-c",
            RUNNER,
        ]);
        child
    }

    // Anonymous, one-way streams allow nonblocking host reads and writes.
    // Even a child refusing stdin or holding stdout open cannot stall a join.
    fn channel() -> io::Result<(UnixStream, UnixStream)> {
        let (reader, writer) = UnixStream::pair()?;
        reader.shutdown(Shutdown::Write)?;
        writer.shutdown(Shutdown::Read)?;
        Ok((reader, writer))
    }

    pub(super) fn run(input: &[u8]) -> Result<(bool, String), String> {
        let (status, output) = evaluate(input).map_err(|e| format!("Python sandbox: {e}"))?;
        let Some(report) = output.strip_suffix(b"\n[unittest complete]\n") else {
            return Err("Python sandbox failed or the test runner stopped early".into());
        };
        let passed = match status.code() {
            Some(0) => true,
            Some(10) => false,
            _ => return Err("unexpected Python sandbox exit".into()),
        };
        let report = std::str::from_utf8(report).map_err(|_| "non-UTF-8 test output")?;
        Ok((passed, report.to_owned()))
    }

    fn evaluate(input: &[u8]) -> io::Result<(ExitStatus, Vec<u8>)> {
        let (stdin, mut writer) = channel()?;
        let (mut reader, stdout) = channel()?;
        writer.set_nonblocking(true)?;
        reader.set_nonblocking(true)?;
        let deadline = Instant::now() + TIMEOUT;
        let mut child = command()
            .stdin(Stdio::from(OwnedFd::from(stdin)))
            .stdout(Stdio::from(OwnedFd::from(stdout.try_clone()?)))
            .stderr(Stdio::from(OwnedFd::from(stdout)))
            .spawn()?;
        let result = collect(&mut child, &mut writer, input, &mut reader, deadline);
        if result.is_err() {
            let _ = child.kill();
            child.wait()?;
        }
        result
    }

    fn collect(
        child: &mut Child,
        writer: &mut UnixStream,
        mut input: &[u8],
        reader: &mut UnixStream,
        deadline: Instant,
    ) -> io::Result<(ExitStatus, Vec<u8>)> {
        let mut output = Vec::new();
        let mut buffer = [0; 4096];
        let mut eof = false;
        while Instant::now() < deadline {
            if !input.is_empty() {
                match writer.write(input) {
                    Ok(0) => return Err(io::ErrorKind::WriteZero.into()),
                    Ok(n) => {
                        input = &input[n..];
                        if input.is_empty() {
                            writer.shutdown(Shutdown::Write)?;
                        }
                    }
                    Err(e) if e.kind() == io::ErrorKind::WouldBlock => {}
                    Err(e) => return Err(e),
                }
            }
            if !eof {
                match reader.read(&mut buffer) {
                    Ok(0) => eof = true,
                    Ok(n) if output.len() + n > OUTPUT_LIMIT => {
                        return Err(io::Error::other("test output exceeded 32 KiB"));
                    }
                    Ok(n) => {
                        output.extend_from_slice(&buffer[..n]);
                        continue;
                    }
                    Err(e) if e.kind() == io::ErrorKind::WouldBlock => {}
                    Err(e) => return Err(e),
                }
            }
            if eof && let Some(status) = child.try_wait()? {
                return Ok((status, output));
            }
            std::thread::sleep(Duration::from_millis(5));
        }
        Err(io::Error::new(io::ErrorKind::TimedOut, "test timed out"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_oversize_files_before_launching_anything() {
        let large = "é".repeat(FILE_LIMIT / 2 + 1);
        assert!(test_python(&large, "").is_err());
        assert!(test_python("", &large).is_err());
    }

    #[cfg(target_os = "linux")]
    const CASE: &str = r"
import os, resource, unittest
from solution import value
class Example(unittest.TestCase):
    def test_environment(self):
        self.assertFalse(set(os.environ) - {'LC_CTYPE', 'PWD'})
        self.assertEqual(os.getcwd(), '/work')
        self.assertEqual(sorted(os.listdir('.')), ['solution.py', 'test_solution.py'])
        for path in ['/proc', '/dev', '/home', '/workspace', '/bin/sh', '/usr/bin/sh']:
            self.assertFalse(os.path.exists(path))
        for fd in range(3, 32):
            with self.assertRaises(OSError):
                os.fstat(fd)
        self.assertEqual(resource.getrlimit(resource.RLIMIT_NPROC), (1, 1))
        self.assertLessEqual(resource.getrlimit(resource.RLIMIT_AS)[1], 192 * 1024**2)
    def test_value(self):
        self.assertEqual(value, 42)
";

    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "requires Debian Python 3.13, Bubblewrap and unprivileged user namespaces"]
    fn real_isolation_and_unittest_results() {
        let (passed, report) = test_python("value = 42", CASE).unwrap();
        assert!(passed, "{report}");
        let (passed, report) = test_python("value = 41", CASE).unwrap();
        assert!(!passed && report.contains("41 != 42"), "{report}");
        assert!(!test_python("", "").unwrap().0);
        assert!(!test_python("value =", CASE).unwrap().0);
        assert!(test_python("import os; os._exit(0)", CASE).is_err());
    }

    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "requires Bubblewrap and intentionally waits for the wall timeout"]
    fn real_output_and_wall_limits() {
        let flood = test_python("import sys; sys.stderr.write('x' * 65536)", CASE).unwrap_err();
        assert!(flood.contains("output exceeded"), "{flood}");
        let timeout = test_python("import time; time.sleep(60)", CASE).unwrap_err();
        assert!(timeout.contains("timed out"), "{timeout}");
    }
}
