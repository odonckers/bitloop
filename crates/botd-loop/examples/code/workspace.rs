//! Read a bounded snapshot without granting the worker host filesystem access.
use std::fs::File;
use std::io::{self, Read};
use std::os::fd::AsRawFd;
use std::os::unix::fs::MetadataExt;
use std::path::Path;

use rustix::fs::{Mode, OFlags, open, openat};

const LIMIT: usize = 16 * 1024;

fn directory(root: &Path) -> io::Result<File> {
    if root.as_os_str().is_empty() {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let flags = OFlags::PATH | OFlags::DIRECTORY | OFlags::NOFOLLOW | OFlags::CLOEXEC;
    let mut dir = open(".", flags, Mode::empty())?;
    for component in root.components() {
        dir = openat(&dir, component.as_os_str(), flags, Mode::empty())?;
    }
    Ok(dir.into())
}

fn snapshot(dir: &File, name: &str) -> io::Result<String> {
    // Inspect the inode before opening it for I/O, so even a device node
    // cannot trigger an open. Reopen that same inode through Linux procfs.
    let flags = OFlags::PATH | OFlags::NOFOLLOW | OFlags::CLOEXEC;
    let pinned = File::from(openat(dir, name, flags, Mode::empty())?);
    let meta = pinned.metadata()?;
    if !meta.is_file() || meta.nlink() != 1 || meta.len() > LIMIT as u64 {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let path = format!("/proc/self/fd/{}", pinned.as_raw_fd());
    let flags = OFlags::RDONLY | OFlags::CLOEXEC | OFlags::NOCTTY | OFlags::NONBLOCK;
    let file = File::from(open(path, flags, Mode::empty())?);
    let mut text = String::new();
    (&file).take(LIMIT as u64 + 1).read_to_string(&mut text)?;
    let after = file.metadata()?;
    if text.len() > LIMIT
        || text.len() as u64 != meta.len()
        || after.len() != meta.len()
        || after.nlink() != 1
        || after.dev() != meta.dev()
        || after.ino() != meta.ino()
        || after.ctime() != meta.ctime()
        || after.ctime_nsec() != meta.ctime_nsec()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }
    Ok(text)
}

pub(super) struct Workspace {
    original: String,
    solution: String,
    tests: String,
    verdict: Option<bool>,
}

impl Workspace {
    pub(super) fn load(root: &Path) -> Result<Self, String> {
        let dir = directory(root)
            .map_err(|_| "cannot open the workspace directory without following links")?;
        let read = |name: &str| {
            snapshot(&dir, name).map_err(|_| {
                format!(
                    "{name} must be a readable, single-link regular UTF-8 file of at most 16 KiB"
                )
            })
        };
        let solution = read("solution.py")?;
        Ok(Self {
            original: solution.clone(),
            solution,
            tests: read("test_solution.py")?,
            verdict: None,
        })
    }

    pub(super) fn solution(&self) -> &str {
        &self.solution
    }

    pub(super) fn tests(&self) -> &str {
        &self.tests
    }

    pub(super) fn preview(&self, old_text: &str, new_text: &str) -> Result<String, String> {
        if old_text.is_empty() || old_text == new_text {
            return Err("provide a nonempty match and a different replacement".into());
        }
        let start = self.solution.find(old_text).ok_or("no exact match")?;
        // Search from the next character so overlapping matches count too.
        let remaining = &self.solution[start..];
        if remaining[remaining.ceil_char_boundary(1)..].contains(old_text) {
            return Err("multiple matches, include more surrounding text".into());
        }
        if (self.solution.len() - old_text.len()).saturating_add(new_text.len()) > LIMIT {
            return Err("updated solution exceeds 16 KiB".into());
        }
        let mut updated = self.solution.clone();
        updated.replace_range(start..start + old_text.len(), new_text);
        Ok(updated)
    }

    pub(super) fn apply(&mut self, updated: String) {
        self.solution = updated;
        self.verdict = None;
    }

    pub(super) fn previous_test(&self) -> Option<bool> {
        self.verdict
    }

    pub(super) fn tested(&mut self, passed: bool) {
        self.verdict = Some(passed);
    }

    pub(super) fn candidate(&self) -> Option<&str> {
        (self.verdict == Some(true) && self.solution != self.original).then_some(self.solution())
    }
}

#[cfg(test)]
mod tests {
    use super::Workspace;
    use std::{fs, os::unix::fs::symlink};

    fn fixture() -> tempfile::TempDir {
        let dir = tempfile::tempdir().unwrap();
        fs::write(dir.path().join("solution.py"), "aaaé").unwrap();
        fs::write(dir.path().join("test_solution.py"), "tests").unwrap();
        dir
    }

    #[test]
    fn only_the_latest_successful_changed_snapshot_is_a_candidate() {
        let dir = fixture();
        let mut work = Workspace::load(dir.path()).unwrap();
        fs::write(dir.path().join("test_solution.py"), "other").unwrap();
        assert_eq!(work.tests(), "tests");
        work.tested(true);
        assert_eq!(work.candidate(), None);
        let update = work.preview("é", "z").unwrap();
        assert_eq!(work.solution(), "aaaé");
        work.apply(update);
        assert_eq!(work.previous_test(), None);
        assert_eq!(work.candidate(), None);
        work.tested(true);
        assert_eq!(work.candidate(), Some("aaaz"));
        work.tested(false);
        assert_eq!(work.previous_test(), Some(false));
        assert_eq!(work.candidate(), None);
        work.tested(true);
        work.apply(work.preview("z", "").unwrap());
        assert_eq!(work.candidate(), None);
        work.apply(work.preview("aaa", "aaaé").unwrap());
        work.tested(true);
        assert_eq!(work.candidate(), None);
        assert_eq!(
            fs::read_to_string(dir.path().join("solution.py")).unwrap(),
            "aaaé"
        );
    }

    #[test]
    fn preview_requires_a_single_exact_change_including_overlaps() {
        let dir = fixture();
        let work = Workspace::load(dir.path()).unwrap();
        for old in ["", "a", "aa", "A", "absent"] {
            assert!(work.preview(old, "x").is_err());
        }
        assert!(work.preview("é", "é").is_err());
        assert!(work.preview("aaa", &"é".repeat(8191)).is_ok());
        assert!(work.preview("aaa", &"é".repeat(8192)).is_err());
    }

    #[test]
    fn both_files_are_byte_bounded_utf8() {
        for name in ["solution.py", "test_solution.py"] {
            let dir = fixture();
            let path = dir.path().join(name);
            fs::write(&path, "é".repeat(8192)).unwrap();
            assert!(Workspace::load(dir.path()).is_ok());
            fs::write(&path, "x".repeat(16385)).unwrap();
            assert!(Workspace::load(dir.path()).is_err());
            fs::write(&path, [0xff]).unwrap();
            assert!(Workspace::load(dir.path()).is_err());
        }
    }

    #[test]
    fn rejects_linked_inputs_and_special_files_without_a_fifo_writer() {
        use rustix::fs::{CWD, Mode, mkfifoat};
        let dir = fixture();
        let root = dir.path();
        symlink(".", root.join("link")).unwrap();
        assert!(Workspace::load(&root.join("link")).is_err());
        let path = root.join("solution.py");
        let backup = root.join("backup");
        fs::rename(&path, &backup).unwrap();
        symlink(&backup, &path).unwrap();
        assert!(Workspace::load(root).is_err());
        fs::remove_file(&path).unwrap();
        fs::hard_link(&backup, &path).unwrap();
        assert!(Workspace::load(root).is_err());
        fs::remove_file(&path).unwrap();
        mkfifoat(CWD, &path, Mode::RUSR).unwrap();
        assert!(Workspace::load(root).is_err());
    }
}
