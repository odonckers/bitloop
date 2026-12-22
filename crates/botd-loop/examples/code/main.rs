//! A local, owner-reviewed coding turn. Only the test tool starts a process.
#[cfg(target_os = "linux")]
mod host;
#[cfg(target_os = "linux")]
mod workspace;

#[cfg(target_os = "linux")]
#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), String> {
    use botd_loop::{Api, Conversation, Provider, run_turn};
    use host::{Coding, Endpoint, confirm, display, input};
    use std::path::Path;
    use tokio_util::sync::CancellationToken;
    use uuid::Uuid;
    use workspace::Workspace;

    const USAGE: &str = "code openai|mistral MODEL SOCKET SOURCE OUTPUT [--staged]\ncode recover SOURCE OUTPUT\nRead solution.py and test_solution.py. Use a new output directory outside SOURCE.";
    let args: Vec<_> = std::env::args().skip(1).collect();
    if args == ["--help"] {
        println!("{USAGE}");
        return Ok(());
    }
    if let [command, root, output] = &args[..]
        && command == "recover"
    {
        return host::recovery::recover(Path::new(root), Path::new(output));
    }
    let staged = args.len() == 6 && args[5] == "--staged";
    let positional = if staged { &args[..5] } else { &args[..] };
    let [api, model, path, root, output] = positional else {
        return Err(USAGE.into());
    };
    let api = match api.as_str() {
        "openai" => Api::Openai,
        "mistral" => Api::Mistral,
        _ => return Err(USAGE.into()),
    };
    let source = Path::new(root);
    let dir = Path::new(output);
    if source.canonicalize().as_deref().ok() != Some(source)
        || !dir.is_absolute()
        || dir.starts_with(source)
        || dir
            .parent()
            .is_none_or(|parent| parent.canonicalize().as_deref().ok() != Some(parent))
        || dir.try_exists().unwrap_or(true)
    {
        return Err(USAGE.into());
    }
    let endpoint = Endpoint::new(Path::new(path), model)?;
    let workspace = Workspace::load(source)?;
    let task = input("Task: ")?;
    if task.trim().is_empty() {
        return Err("A task is required.".into());
    }
    println!(
        "Review the task and selected snapshot. The local model may read both files and all test output. Check the files for secrets."
    );
    if staged {
        println!("Staged repair requires inspection and a failing test before editing.");
    }
    for (label, text) in [
        ("Model", model.as_str()),
        ("Socket", path),
        ("Task", &task),
        ("Source", root),
        ("Output", output),
        ("solution.py", workspace.solution()),
        ("test_solution.py", workspace.tests()),
    ] {
        println!("{label}  {}", display(text));
    }
    confirm("start")?;
    let locked = host::recovery::Output::create(dir)?;
    let dir = locked.path();
    let client = client(path)?;
    let provider = Provider::new(api, "http://localhost/v1".into(), None, client);
    let mut conversation = Conversation::create(
        dir.join("conversation.jsonl"),
        &Uuid::new_v4().to_string(),
        "code",
    )
    .map_err(|_| "Cannot create conversation.")?;
    let host = Coding::new(endpoint, workspace, dir, staged, source)?;
    run_turn(
        &provider,
        &host,
        &mut conversation,
        if staged {
            host::STAGED
        } else {
            host::INSTRUCTION
        },
        &host::tools(),
        task,
        &Uuid::new_v4().to_string(),
        &CancellationToken::new(),
    )
    .await
    .map_err(|_| "Coding turn stopped. No candidate exported.")?;
    locked.verify()?;
    host.export(dir)
}

#[cfg(not(target_os = "linux"))]
fn main() -> Result<(), String> {
    Err("Isolated coding requires Linux and Bubblewrap.".into())
}

#[cfg(target_os = "linux")]
fn client(path: &str) -> Result<reqwest::Client, String> {
    reqwest::Client::builder()
        .unix_socket(path.to_owned())
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .timeout(std::time::Duration::from_secs(90))
        .build()
        .map_err(|_| "Cannot configure local provider.".into())
}
