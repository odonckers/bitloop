//! A turn against a local OpenAI-compatible server, run by a host that knows
//! nothing of botd: the loop asks, the host runs the tool, the loop asks
//! again and the turn ends on the answer.

use std::fmt::Write as _;
use std::future::{Future, ready};
use std::sync::{Arc, Mutex};

use botd_loop::{
    Api, Conversation, Event, Host, Message, Provider, Stop, ToolCall, ToolDef, run_turn,
};
use serde_json::{Value, json};
use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};
use tokio::net::TcpListener;
use tokio_util::sync::CancellationToken;

/// Answers each chat request with the next stream of `replies`, and keeps
/// the request bodies.
async fn serve(replies: Vec<String>) -> (String, Arc<Mutex<Vec<Value>>>) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let seen = Arc::new(Mutex::new(Vec::new()));
    let log = Arc::clone(&seen);
    tokio::spawn(async move {
        for reply in replies {
            let (mut socket, _) = listener.accept().await.unwrap();
            let mut buf = Vec::new();
            let mut chunk = [0u8; 4096];
            let body = loop {
                let n = socket.read(&mut chunk).await.unwrap();
                buf.extend_from_slice(&chunk[..n]);
                let Some(end) = buf.windows(4).position(|w| w == b"\r\n\r\n") else {
                    continue;
                };
                let head = String::from_utf8_lossy(&buf[..end]).to_ascii_lowercase();
                let length: usize = head
                    .lines()
                    .find_map(|l| l.strip_prefix("content-length:"))
                    .map_or(0, |v| v.trim().parse().unwrap());
                if buf.len() >= end + 4 + length {
                    break buf[end + 4..end + 4 + length].to_vec();
                }
            };
            log.lock()
                .unwrap()
                .push(serde_json::from_slice(&body).unwrap());
            let head =
                "HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\nconnection: close\r\n\r\n";
            socket.write_all(head.as_bytes()).await.unwrap();
            socket.write_all(reply.as_bytes()).await.unwrap();
            socket.shutdown().await.unwrap();
        }
    });
    (format!("http://{addr}/v1"), seen)
}

fn sse(chunks: &[Value]) -> String {
    let mut body = String::new();
    for chunk in chunks {
        let _ = write!(body, "data: {chunk}\n\n");
    }
    body.push_str("data: [DONE]\n\n");
    body
}

/// A host with one tool, `clock`, that records what the turn does.
#[derive(Default)]
struct Clock {
    events: Mutex<Vec<Event>>,
    calls: Mutex<Vec<String>>,
}

impl Host for Clock {
    fn model(&self) -> Result<String, Stop> {
        Ok("small".to_owned())
    }

    fn steered(&self, _close: bool) -> Vec<String> {
        Vec::new()
    }

    fn event(&self, event: Event) -> impl Future<Output = ()> + Send {
        self.events.lock().unwrap().push(event);
        ready(())
    }

    fn call_tool(
        &self,
        _step: usize,
        _n: usize,
        call: &ToolCall,
    ) -> impl Future<Output = Result<(String, bool), Stop>> + Send {
        self.calls.lock().unwrap().push(call.name.clone());
        ready(Ok(("It is noon.".to_owned(), false)))
    }
}

#[tokio::test]
async fn a_turn_runs_a_tool_call_and_ends_on_the_answer_with_no_botd_code() {
    let (url, seen) = serve(vec![
        sse(&[
            json!({"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "clock", "arguments": "{}"}}]}}]}),
            json!({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 20, "completion_tokens": 5}}),
        ]),
        sse(&[
            json!({"choices": [{"index": 0, "delta": {"content": "Noon."}}]}),
            json!({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 30, "completion_tokens": 2}}),
        ]),
    ])
    .await;
    let provider = Provider::new(Api::Openai, url, None, reqwest::Client::new());
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("chat.jsonl");
    let mut chat = Conversation::create(path.clone(), "chat", "phone").unwrap();
    let tools = [ToolDef {
        name: "clock".to_owned(),
        description: "The time.".to_owned(),
        parameters: json!({"type": "object", "properties": {}}),
    }];
    let host = Clock::default();

    run_turn(
        &provider,
        &host,
        &mut chat,
        "Be brief.",
        &tools,
        "What time is it?".to_owned(),
        "turn-1",
        &CancellationToken::new(),
    )
    .await
    .unwrap();

    assert_eq!(*host.calls.lock().unwrap(), ["clock"]);
    let events = host.events.lock().unwrap();
    assert!(events.contains(&Event::Text {
        step: 2,
        text: "Noon.".to_owned()
    }));
    assert!(events.iter().any(|e| matches!(
        e,
        Event::Usage(u) if u.input_tokens == 50 && u.output_tokens == 7
    )));
    let requests = seen.lock().unwrap();
    assert_eq!(requests.len(), 2);
    assert_eq!(requests[0]["model"], "small");
    let second = requests[1]["messages"].as_array().unwrap();
    assert!(
        second
            .iter()
            .any(|m| m["role"] == "tool" && m["content"] == "It is noon.")
    );
    // The conversation is on disk and reads back the same.
    let again = Conversation::open(path).unwrap();
    assert_eq!(again.context(), chat.context());
    assert!(matches!(
        again.context().last(),
        Some(Message::Assistant { text, .. }) if text == "Noon."
    ));
}

fn calls(names: &[&str]) -> String {
    let tools: Vec<_> = names
        .iter()
        .enumerate()
        .map(|(index, name)| {
            json!({"index": index, "id": format!("call{index}"), "type": "function",
            "function": {"name": name, "arguments": "{}"}})
        })
        .collect();
    sse(&[json!({"choices": [{"delta": {"tool_calls": tools}, "finish_reason": "tool_calls"}]})])
}

fn answer() -> String {
    sse(&[json!({"choices": [{"delta": {"content": "Done."}, "finish_reason": "stop"}]})])
}

async fn exercise(
    host: &impl Host,
    replies: Vec<String>,
    cancel: &CancellationToken,
) -> (Result<(), Stop>, Vec<Value>, Vec<Message>) {
    let (url, requests) = serve(replies).await;
    let provider = Provider::new(Api::Openai, url, None, reqwest::Client::new());
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("chat.jsonl");
    let mut chat = Conversation::create(path.clone(), "chat", "test").unwrap();
    let tools = ["clock", "calendar"].map(|name| ToolDef {
        name: name.into(),
        description: format!("Use {name}."),
        parameters: json!({"type": "object"}),
    });
    let result = run_turn(
        &provider,
        host,
        &mut chat,
        "Be brief.",
        &tools,
        "Now?".into(),
        "one",
        cancel,
    )
    .await;
    let sent = requests.lock().unwrap().clone();
    (result, sent, Conversation::open(path).unwrap().context())
}

#[derive(Default)]
struct Scoped {
    steps: Mutex<Vec<usize>>,
    invoked: Mutex<Vec<(usize, usize, String)>>,
    cancel: Option<CancellationToken>,
    steer: Mutex<Vec<String>>,
}

impl Host for Scoped {
    fn model(&self) -> Result<String, Stop> {
        Ok("small".into())
    }

    fn step_tool_names(&self, step: usize) -> Result<Option<Vec<String>>, Stop> {
        self.steps.lock().unwrap().push(step);
        Ok(Some(match step {
            1 => vec!["ghost".into(), "clock".into(), "clock".into()],
            2 => vec!["calendar".into()],
            3 | 4 => vec![],
            _ => return Err(Stop::Failed("policy unavailable".into())),
        }))
    }

    fn steered(&self, _close: bool) -> Vec<String> {
        std::mem::take(&mut *self.steer.lock().unwrap())
    }

    fn event(&self, _event: Event) -> impl Future<Output = ()> + Send {
        ready(())
    }

    fn call_tool(
        &self,
        step: usize,
        n: usize,
        call: &ToolCall,
    ) -> impl Future<Output = Result<(String, bool), Stop>> + Send {
        self.invoked
            .lock()
            .unwrap()
            .push((step, n, call.name.clone()));
        if let Some(cancel) = &self.cancel {
            cancel.cancel();
        }
        ready(Ok(("Done.".into(), false)))
    }
}

#[tokio::test]
async fn a_step_uses_the_same_subset_for_the_request_and_every_call_in_its_reply() {
    let host = Scoped::default();
    let (result, sent, history) = exercise(
        &host,
        vec![
            calls(&["ghost", "clock", "calendar"]),
            calls(&["clock", "calendar"]),
            calls(&["calendar"]),
            answer(),
        ],
        &CancellationToken::new(),
    )
    .await;
    result.unwrap();
    assert_eq!(*host.steps.lock().unwrap(), [1, 2, 3, 4]);
    assert_eq!(
        *host.invoked.lock().unwrap(),
        [(1, 1, "clock".into()), (2, 1, "calendar".into())]
    );
    for (request, name) in sent.iter().zip(["clock", "calendar"]) {
        assert_eq!(
            request["tools"],
            json!([{"type": "function", "function": {
                "name": name, "description": format!("Use {name}."), "parameters": {"type": "object"}
            }}])
        );
    }
    for request in &sent[2..] {
        assert!(request.get("tools").is_none());
        assert!(request.get("tool_choice").is_none());
    }
    let results: Vec<_> = history
        .iter()
        .filter_map(|message| match message {
            Message::Tool {
                name,
                call_id,
                is_error,
                ..
            } => Some((name.as_str(), call_id.as_str(), *is_error)),
            _ => None,
        })
        .collect();
    assert_eq!(
        results,
        [
            ("ghost", "call0", true),
            ("clock", "call1", false),
            ("calendar", "call2", true),
            ("clock", "call0", true),
            ("calendar", "call1", false),
            ("calendar", "call0", true),
        ]
    );
    let messages = sent[1]["messages"].as_array().unwrap();
    assert_eq!(messages.last().unwrap()["role"], "tool");
    assert_eq!(
        messages.last().unwrap()["content"],
        "Tool unavailable for this step."
    );
}

#[tokio::test]
async fn a_policy_error_stops_before_sending_another_request() {
    let host = Scoped::default();
    let (result, sent, _) =
        exercise(&host, vec![calls(&["ghost"]); 4], &CancellationToken::new()).await;
    assert_eq!(result, Err(Stop::Failed("policy unavailable".into())));
    assert_eq!(sent.len(), 4);
    assert!(host.invoked.lock().unwrap().is_empty());
}

#[tokio::test]
async fn steering_after_an_answer_uses_the_next_steps_selection() {
    let host = Scoped::default();
    host.steer.lock().unwrap().push("Continue.".into());
    let (result, sent, _) =
        exercise(&host, vec![answer(), answer()], &CancellationToken::new()).await;
    result.unwrap();
    assert_eq!(sent[1]["tools"][0]["function"]["name"], "calendar");
    assert_eq!(sent[1]["messages"][3]["content"], "Continue.");
}

#[tokio::test]
async fn cancellation_answers_remaining_calls_including_excluded_ones() {
    let cancel = CancellationToken::new();
    let host = Scoped {
        cancel: Some(cancel.clone()),
        ..Scoped::default()
    };
    let (result, _, history) =
        exercise(&host, vec![calls(&["clock", "ghost", "clock"])], &cancel).await;
    assert_eq!(result, Err(Stop::Interrupted));
    assert_eq!(host.invoked.lock().unwrap().len(), 1);
    for message in &history[history.len() - 2..] {
        assert!(
            matches!(message, Message::Tool { is_error: true, content, .. } if content.contains("interrupted"))
        );
    }
}

#[tokio::test]
async fn default_hosts_still_receive_unknown_calls() {
    let host = Clock::default();
    let (result, sent, _) = exercise(
        &host,
        vec![calls(&["ghost"]), answer()],
        &CancellationToken::new(),
    )
    .await;
    result.unwrap();
    assert_eq!(*host.calls.lock().unwrap(), ["ghost"]);
    assert_eq!(sent[0]["tools"].as_array().unwrap().len(), 2);
}
