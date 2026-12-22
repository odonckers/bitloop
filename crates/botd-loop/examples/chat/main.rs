//! One prompt per process, with a JSONL conversation shared across runs.

mod demo;

use std::env;
use std::future::{Future, ready};
use std::io::{self, Read as _, Write as _};
use std::path::PathBuf;
use std::time::Duration;

use botd_loop::{Api, Conversation, Event, Host, Key, Provider, Stop, ToolCall, run_turn};
use tokio_util::sync::CancellationToken;
use uuid::Uuid;

const USAGE: &str = "Read a prompt from stdin. Choose one mode:
  chat --demo FILE
  chat --live mistral|openai HTTPS_BASE_URL MODEL FILE
Live mode sends the prompt and saved history to the selected provider and may incur charges.";

struct Terminal(String);

impl Host for Terminal {
    fn model(&self) -> Result<String, Stop> {
        Ok(self.0.clone())
    }

    fn steered(&self, _: bool) -> Vec<String> {
        Vec::new()
    }

    fn event(&self, event: Event) -> impl Future<Output = ()> + Send {
        if let Event::Text { text, .. } = event {
            let mut out = io::stdout().lock();
            let _ = write!(out, "{}", printable(&text));
            let _ = out.flush();
        }
        ready(())
    }

    fn call_tool(
        &self,
        _: usize,
        _: usize,
        _: &ToolCall,
    ) -> impl Future<Output = Result<(String, bool), Stop>> + Send {
        ready(Err(Stop::Failed("This chat offers no tools.".into())))
    }
}

fn printable(text: &str) -> String {
    text.chars()
        .filter(|c| !c.is_control() || matches!(c, '\n' | '\t'))
        .collect()
}

fn live_url(base: &str) -> Result<String, String> {
    let url = reqwest::Url::parse(base).map_err(|_| "Invalid provider URL.")?;
    if url.scheme() != "https"
        || !url.username().is_empty()
        || url.password().is_some()
        || url.query().is_some()
        || url.fragment().is_some()
    {
        return Err("Use an HTTPS base URL without credentials, query or fragment.".into());
    }
    Ok(url.into())
}

async fn chat(args: &[String], prompt: String) -> Result<(), String> {
    if prompt.trim().is_empty() {
        return Err("Provide a nonempty prompt on stdin.".into());
    }
    let (api, base, key, model, file) = match args {
        [mode, file] if mode == "--demo" => (
            Api::Openai,
            demo::serve().await.map_err(|e| e.to_string())?,
            None,
            "local-fixture".to_owned(),
            file,
        ),
        [mode, api, base, model, file] if mode == "--live" && !model.trim().is_empty() => {
            let api = match api.as_str() {
                "mistral" => Api::Mistral,
                "openai" => Api::Openai,
                _ => return Err(USAGE.into()),
            };
            let base = live_url(base)?;
            let key = env::var("BOTD_LOOP_API_KEY")
                .ok()
                .and_then(Key::new)
                .ok_or("Set BOTD_LOOP_API_KEY for live mode.")?;
            (api, base, Some(key), model.clone(), file)
        }
        _ => return Err(USAGE.into()),
    };
    let client = reqwest::Client::builder()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .timeout(Duration::from_secs(120))
        .build()
        .map_err(|e| e.to_string())?;
    let provider = Provider::new(api, base, key, client);
    let path = PathBuf::from(file);
    let mut conversation = if path.try_exists().map_err(|e| e.to_string())? {
        Conversation::resume(path)
    } else {
        Conversation::create(path, &Uuid::new_v4().to_string(), "standalone")
    }
    .map_err(|e| format!("Opening conversation: {e}"))?;
    let result = run_turn(
        &provider,
        &Terminal(model),
        &mut conversation,
        "Answer concisely.",
        &[],
        prompt,
        &Uuid::new_v4().to_string(),
        &CancellationToken::new(),
    )
    .await;
    println!();
    result.map_err(|_| "Turn failed. Check the conversation before retrying.".to_owned())
}

#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), String> {
    let args: Vec<_> = env::args().skip(1).collect();
    if args.is_empty() || args == ["--help"] {
        println!("{USAGE}");
        return Ok(());
    }
    let mut prompt = String::new();
    io::stdin()
        .read_to_string(&mut prompt)
        .map_err(|e| e.to_string())?;
    chat(&args, prompt).await
}

#[cfg(test)]
mod tests {
    use super::*;
    use botd_loop::Message;

    #[tokio::test]
    async fn demo_resumes_the_saved_history() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("chat.jsonl");
        let args = ["--demo".to_owned(), path.to_string_lossy().into_owned()];
        for prompt in ["First", "Second"] {
            chat(&args, prompt.to_owned()).await.unwrap();
        }
        let messages = Conversation::open(path).unwrap().context();
        assert_eq!(messages.len(), 4);
        assert!(matches!(&messages[3], Message::Assistant { text, .. }
            if text == "Offline demo. User messages in context: 2."));
    }

    #[test]
    fn live_mode_requires_https_without_inline_credentials() {
        for base in [
            "http://example.org/v1",
            "https://key@example.org",
            "https://example.org/?key=secret",
            "https://example.org/#fragment",
        ] {
            assert!(live_url(base).is_err());
        }
        assert_eq!(
            live_url("https://example.org/v1").unwrap(),
            "https://example.org/v1"
        );
    }
}
