use botd_loop_tools::command::{Ran, describe};
use std::time::Duration;

fn command(exit_code: Option<i32>) -> Ran {
    Ran {
        output: String::from("building"),
        exit_code,
        timed_out: None,
        interrupted: false,
    }
}

#[test]
fn only_a_zero_exit_code_indicates_success() {
    assert_eq!(describe(&command(Some(0))), ("building".into(), false));
    assert_eq!(
        describe(&command(Some(1))),
        ("building\n\nCommand exited with code 1".into(), true)
    );
    assert_eq!(
        describe(&command(None)),
        (
            "building\n\nCommand ended without an exit code".into(),
            true
        )
    );
}

#[test]
fn missing_exit_code_preserves_known_cause() {
    let mut ran = command(None);
    ran.interrupted = true;
    assert_eq!(
        describe(&ran),
        ("building\n\nCommand interrupted".into(), true)
    );
    ran.interrupted = false;
    ran.timed_out = Some(Duration::from_secs(3));
    assert_eq!(
        describe(&ran),
        ("building\n\nCommand timed out after 3 seconds".into(), true)
    );
}
