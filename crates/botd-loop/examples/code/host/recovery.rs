//! Offline finish of an owner-reviewed staged edit. No model or conversation replay.
use super::{Edit, Inspection, State, Workspace, confirm, display};
use serde::{Deserialize, Serialize};
use std::fs::File;
use std::io::Read as _;
use std::os::fd::AsRawFd as _;
use std::os::unix::fs::{DirBuilderExt as _, MetadataExt as _, OpenOptionsExt as _};
use std::path::{Path, PathBuf};

const INVALID: &str = "No recoverable edit. Inspect the original private records.";
const LIMIT: u64 = 8 * 1024 * 1024;

pub(crate) struct Output {
    lock: File,
    root: PathBuf,
    path: PathBuf,
}

impl Output {
    pub(crate) fn create(root: &Path) -> Result<Self, String> {
        std::fs::DirBuilder::new()
            .mode(0o700)
            .create(root)
            .map_err(|_| "Cannot create private output.")?;
        let locked = Self::acquire(root)?;
        sync(root.parent().ok_or(INVALID)?)?;
        Ok(locked)
    }

    pub(crate) fn verify(&self) -> Result<(), String> {
        let md = self.root.symlink_metadata().map_err(|_| INVALID)?;
        let held = self.lock.metadata().map_err(|_| INVALID)?;
        if !md.is_dir()
            || md.ino() != held.ino()
            || md.dev() != held.dev()
            || md.mode() & 0o777 != 0o700
            || md.uid() != rustix::process::geteuid().as_raw()
        {
            return Err(INVALID.into());
        }
        Ok(())
    }

    pub(crate) fn acquire(root: &Path) -> Result<Self, String> {
        if root.canonicalize().as_deref().ok() != Some(root) {
            return Err(INVALID.into());
        }
        let file = File::options()
            .read(true)
            .custom_flags(
                (rustix::fs::OFlags::DIRECTORY | rustix::fs::OFlags::NOFOLLOW)
                    .bits()
                    .cast_signed(),
            )
            .open(root)
            .map_err(|_| INVALID)?;
        let meta = file.metadata().map_err(|_| INVALID)?;
        if meta.uid() != rustix::process::geteuid().as_raw() || meta.mode() & 0o777 != 0o700 {
            return Err(INVALID.into());
        }
        file.try_lock()
            .map_err(|_| "Cannot exclusively lock this run.")?;
        let path = PathBuf::from(format!("/proc/self/fd/{}", file.as_raw_fd()));
        Ok(Self {
            lock: file,
            path,
            root: root.to_owned(),
        })
    }

    pub(crate) fn path(&self) -> &Path {
        &self.path
    }
}

pub(super) fn sync(dir: &Path) -> Result<(), String> {
    File::open(dir)
        .and_then(|f| f.sync_all())
        .map_err(|_| "Cannot sync output directory.".into())
}

pub(super) fn claim(dir: &Path) -> Result<(), String> {
    File::create_new(dir.join("publication.claim"))
        .and_then(|f| f.sync_all())
        .map_err(|_| "Publication unavailable. Inspect the output before continuing.")?;
    sync(dir)
}

#[derive(Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub(super) struct Binding {
    version: u8,
    source: PathBuf,
    original: String,
    tests: String,
    device: u64,
    inode: u64,
}

impl Binding {
    pub(super) fn new(source: &Path, dir: &Path, workspace: &Workspace) -> Result<Self, String> {
        let meta = dir.metadata().map_err(|_| INVALID)?;
        Ok(Self {
            version: 1,
            source: source.to_owned(),
            original: workspace.solution().into(),
            tests: workspace.tests().into(),
            device: meta.dev(),
            inode: meta.ino(),
        })
    }

    fn check(&self, source: &Path, dir: &Path) -> Result<(), String> {
        if *self != Self::new(source, dir, &Workspace::load(source)?)? {
            return Err("Source changed. Review the original run.".into());
        }
        Ok(())
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Row {
    event: String,
    details: String,
    edit: Option<Edit>,
    binding: Option<Binding>,
}

#[derive(Clone, Copy, PartialEq)]
enum Phase {
    Ready,
    Testing,
    Failed,
    Passed,
}

fn restore(log: &str, expected: &Binding, workspace: &mut Workspace) -> Result<Phase, String> {
    if !log.ends_with('\n') {
        return Err(INVALID.into());
    }
    let mut rows = log
        .lines()
        .map(|line| serde_json::from_str::<Row>(line).map_err(|_| INVALID));
    let start = rows.next().ok_or(INVALID)??;
    if start.event != "start"
        || start.details.is_empty()
        || start.binding.as_ref() != Some(expected)
        || start.edit.is_some()
    {
        return Err(INVALID.into());
    }
    let mut phase = Phase::Ready;
    for row in rows {
        let row = row?;
        if row.binding.is_some() || (row.event == "edit") != row.edit.is_some() {
            return Err(INVALID.into());
        }
        phase = match (phase, row.event.as_str()) {
            (Phase::Ready, "test")
                if row.details
                    == format!(
                        "solution.py\n{}\ntest_solution.py\n{}",
                        workspace.solution(),
                        workspace.tests()
                    ) =>
            {
                Phase::Testing
            }
            (Phase::Testing, "FAIL") => Phase::Failed,
            (Phase::Testing, "PASS") => Phase::Passed,
            (Phase::Failed, "edit") => {
                let edit = row.edit.ok_or(INVALID)?;
                let next = workspace.preview(&edit.old_text, &edit.new_text)?;
                if row.details
                    != format!(
                        "solution.py before\n{}\nsolution.py after\n{next}",
                        workspace.solution()
                    )
                {
                    return Err(INVALID.into());
                }
                workspace.apply(next);
                Phase::Ready
            }
            (Phase::Ready | Phase::Passed, "recover")
                if row.details == workspace.solution() && row.details != expected.original =>
            {
                phase
            }
            _ => return Err(INVALID.into()),
        };
    }
    if phase == Phase::Testing {
        return Err("Test outcome unknown. No automatic retry.".into());
    }
    if phase == Phase::Failed || workspace.solution() == expected.original {
        return Err(INVALID.into());
    }
    if phase == Phase::Passed {
        workspace.tested(true);
    }
    Ok(phase)
}

fn log_file(dir: &Path) -> Result<(File, String), String> {
    let flags =
        rustix::fs::OFlags::PATH | rustix::fs::OFlags::NOFOLLOW | rustix::fs::OFlags::CLOEXEC;
    let pinned = File::from(
        rustix::fs::open(dir.join("reviews.jsonl"), flags, rustix::fs::Mode::empty())
            .map_err(|_| INVALID)?,
    );
    let m = pinned.metadata().map_err(|_| INVALID)?;
    if !m.is_file()
        || m.nlink() != 1
        || m.mode() & 0o777 != 0o600
        || m.uid() != rustix::process::geteuid().as_raw()
        || m.len() > LIMIT
    {
        return Err(INVALID.into());
    }
    let file = File::options()
        .read(true)
        .append(true)
        .open(format!("/proc/self/fd/{}", pinned.as_raw_fd()))
        .map_err(|_| INVALID)?;
    let mut log = String::new();
    (&file)
        .take(LIMIT + 1)
        .read_to_string(&mut log)
        .map_err(|_| INVALID)?;
    if log.len() as u64 != m.len() {
        return Err(INVALID.into());
    }
    Ok((file, log))
}

pub(crate) fn recover(source: &Path, output: &Path) -> Result<(), String> {
    if source.canonicalize().as_deref().ok() != Some(source) || output.starts_with(source) {
        return Err(INVALID.into());
    }
    let lock = Output::acquire(output)?;
    let dir = lock.path();
    for name in ["solution.py", "publication.claim"] {
        if !matches!(dir.join(name).symlink_metadata(),Err(e) if e.kind()==std::io::ErrorKind::NotFound)
        {
            return Err("Publication already claimed or output unavailable.".into());
        }
    }
    let mut workspace = Workspace::load(source)?;
    let binding = Binding::new(source, dir, &workspace)?;
    let (audit, log) = log_file(dir)?;
    let phase = restore(&log, &binding, &mut workspace)?;
    println!("Offline recovery. Authorize export only after a passing test.");
    for (label, value) in [
        ("Source", source.to_str().ok_or(INVALID)?),
        ("Output", output.to_str().ok_or(INVALID)?),
        ("Original solution.py", &binding.original),
        ("Edited solution.py", workspace.solution()),
        ("test_solution.py", workspace.tests()),
    ] {
        println!("{label}  {}", display(value));
    }
    println!(
        "{}",
        if phase == Phase::Passed {
            "Recorded PASS. No test will run."
        } else {
            "Untested edit. Test approval required separately."
        }
    );

    let mut state = State {
        inspection: Some(Inspection {
            solution: true,
            tests: true,
        }),
        workspace,
        audit,
    };
    if let Err(error) = confirm("recover") {
        state.record("cancelled", "recover").map_err(|_| INVALID)?;
        return Err(error);
    }
    let verify = || {
        lock.verify()?;
        binding.check(source, dir)
    };
    verify()?;
    let edited = state.workspace.solution().to_owned();
    state.record("recover", &edited).map_err(|_| INVALID)?;
    if phase == Phase::Ready {
        state
            .run_test(|| verify().map_err(botd_loop::Stop::Failed))
            .map_err(|_| "Test interrupted. Check the review log.")?;
    }
    verify()?;
    state.export(dir)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn locked_directory_survives_rename_but_cannot_publish_twice() {
        let temp = tempfile::tempdir().unwrap();
        let root = temp.path().join("run");
        let lock = Output::create(&root).unwrap();
        assert!(Output::acquire(&root).is_err());
        claim(lock.path()).unwrap();
        assert!(claim(lock.path()).is_err());
        let moved = temp.path().join("moved");
        std::fs::rename(&root, &moved).unwrap();
        let replacement = Output::create(&root).unwrap();
        assert!(lock.verify().is_err());
        assert!(lock.path().join("publication.claim").exists());
        assert!(!replacement.path().join("publication.claim").exists());
        drop(lock);
        assert!(claim(Output::acquire(&moved).unwrap().path()).is_err());
    }

    #[test]
    fn linked_review_records_are_not_authoritative() {
        let temp = tempfile::tempdir().unwrap();
        let original = temp.path().join("original");
        let log = temp.path().join("reviews.jsonl");
        File::options()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&original)
            .unwrap();
        symlink(&original, &log).unwrap();
        assert!(log_file(temp.path()).is_err());
        std::fs::remove_file(&log).unwrap();
        std::fs::hard_link(&original, &log).unwrap();
        assert!(log_file(temp.path()).is_err());
        std::fs::remove_file(&original).unwrap();
        assert!(log_file(temp.path()).is_ok());
    }
}
