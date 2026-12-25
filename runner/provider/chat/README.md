# Chat Completions provider

Check request bodies and streamed events against a synthetic loopback server with the [transport tests](#reproduction). This adapter requires a separate native build. The offline attempt executable never opens an HTTP connection.

The [OpenCode fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/ai/src) and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/ai/src) share commit `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`. See the [MIT notice](../../LICENSE.opencode).

| Blood source | OpenCode source under packages/ai/src |
| --- | --- |
| request.blood | protocols/openai-chat.ts, fromRequest and lowerMessages |
| stream.blood | route/framing.ts, protocols/openai-chat.ts, protocols/utils/lifecycle.ts and protocols/utils/tool-stream.ts |
| transport.blood and transport.blood.in | route/client.ts, route/executor.ts and provider-error.ts |

## Host boundary

Use the validated compact LLMRequest from the primary runner. The language model has a chat-completions API, openai metadata key, explicit baseURL and auth of type none. The request includes system text, messages, tool definitions and optional maxTokens. Stream options are empty. Only the host supplies a bearer token. Keep it out of the request, command line and recordings.

For the native build copy transport.blood.in to native.blood in this directory in a staging copy of runner. Apply the FFI stanza from stage.sh to the staged package. A separate consuming package needs a public Curl service and an FFI grant. The C bridge handles libcurl options, callback buffering and polling. The host provides the following layers alongside its publications layer.

```blood
provide { runner.provider.chat.Curl, runner.provider.chat.Native(baseURL, token, cancelFD, fiber), Sink } {
  // Consume one stream at a time and always defer AI.close after opening.
}
```

The context is None or Some(fiber). The host owns the cancellation descriptor. Use -1 when absent. Readability or hangup interrupts the stream. The model URL must match the pinned base URL exactly, without trailing slash, query, fragment or userinfo. HTTPS validates the chain and host. Only literal HTTP 127.0.0.1 with an explicit port and empty token is allowed for local tests. Redirects and proxy discovery are off. Connection timeout is 15 seconds. The low-speed limit is one byte per second for 120 seconds.

The client posts to /chat/completions. A pull yields one JSON StreamEvent, EOF, an AI.Error or an interrupt. Finish stays an event. The host owns retries and tool execution. The decoder bounds one frame and aggregate tool arguments to 1 MiB each and limits a stream to 128 calls. Loopback is an in-memory fixture only.

## Reproduction

Follow the [OpenCode setup](../../differential/README.md#prepare-opencode). Also install system libcurl with development headers and `curl_easy_header`, OpenSSL and Python with `memfd_create`. From the Heme root in the same shell run

```bash
(cd "$fork" && bun install --frozen-lockfile --ignore-scripts --filter @opencode/ai)
bash runner/provider/chat/verify.sh "$fork"
```

The oracle runs AI.Service.stream with AI.layerFetch and the native driver against the same synthetic loopback server. It compares complete POST bodies and JSON event lines including the last LF. It does not compare HTTP header order. The error cases explicitly assert unequal error bytes. They compare categories and provider problems separately because upstream carries URL, response headers and body that may echo credentials. The adapter drops those details and retains status, boolean x-should-retry and numeric retry delays where applicable. In-band error codes guide classification while http.status retains the actual response status. HTTP failures use up to 64 KiB of transient error data to distinguish insufficient_quota, context_length_exceeded and rate_limit_exceeded before redaction. HTTP-date delays and other body-specific classification remain unqualified.

The TLS test first requires rejection by the normal driver. A second staged test build supplies the fixture certificate as its CA file and keeps peer and hostname checks on. The synthetic key stays in memory. The tests cover blocked cancellation, disconnect, redirects and reflected errors.

## Qualification limits

The comparison covers text, scalar reasoning, basic token usage, function tools, tool history and selected provider defaults. Structured reasoning, media, custom tools, full partial JSON previews, all model-specific ID rewrites, billing extensions, malformed frame parity, concurrent streams, reconnects and full transport error equivalence remain unqualified. No live model, real credential or macOS execution is part of this check.
