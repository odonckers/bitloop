//! A one-request loopback server. Count user messages in the actual HTTP body.

use std::io;
use tokio::io::{AsyncBufReadExt as _, AsyncReadExt as _, AsyncWriteExt as _, BufReader};
use tokio::net::TcpListener;

pub async fn serve() -> io::Result<String> {
    let listener = TcpListener::bind("127.0.0.1:0").await?;
    let url = format!("http://{}/v1", listener.local_addr()?);
    tokio::spawn(reply(listener));
    Ok(url)
}

async fn reply(listener: TcpListener) -> io::Result<()> {
    let (socket, _) = listener.accept().await?;
    let mut reader = BufReader::new(socket.take(8 * 1024 * 1024));
    let mut length = None;
    loop {
        let mut line = String::new();
        if reader.read_line(&mut line).await? == 0 {
            return Err(io::Error::other("Missing request headers"));
        }
        if line == "\r\n" {
            break;
        }
        let header = line.to_ascii_lowercase();
        if header.starts_with("authorization:") {
            return Err(io::Error::other("Unexpected demo credentials"));
        }
        if let Some(value) = header.strip_prefix("content-length:") {
            length = value.trim().parse::<u64>().ok();
        }
    }
    let mut body = Vec::new();
    (&mut reader)
        .take(length.unwrap_or(0))
        .read_to_end(&mut body)
        .await?;
    let request: serde_json::Value = serde_json::from_slice(&body)?;
    let count = request["messages"]
        .as_array()
        .ok_or_else(|| io::Error::other("No messages"))?
        .iter()
        .filter(|message| message["role"] == "user")
        .count();
    let mut socket = reader.into_inner().into_inner();
    socket
        .write_all(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n",
        )
        .await?;
    for text in [
        "Offline demo. ",
        &format!("User messages in context: {count}."),
    ] {
        let event = serde_json::json!({"choices": [{"index":0, "delta":{"content": text}}]});
        socket
            .write_all(format!("data: {event}\n\n").as_bytes())
            .await?;
        tokio::time::sleep(std::time::Duration::from_millis(50)).await;
    }
    socket.write_all(b"data: [DONE]\n\n").await
}
