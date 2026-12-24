"""Live local failures. No request, key or error body is printed."""
import json
import os
import select
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread

driver = sys.argv[1]
canary = b"synthetic-reflection"
opened = Event()
disconnected = Event()
requests = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        requests.append(self.path)
        self.rfile.read(int(self.headers["Content-Length"]))
        status = int(self.path.split("/")[1])
        self.send_response(status)
        self.send_header("Content-Type", "text/event-stream" if status != 201 else "text/html")
        self.send_header("Location", base + "/200")
        self.end_headers()
        if status == 202:
            self.wfile.write(b'data: {"choices":[{"delta":{"content":"first"}}]}\n\n')
            self.wfile.flush()
            opened.set()
            self.connection.settimeout(5)
            if self.connection.recv(1) == b"":
                disconnected.set()
        elif status == 200:
            self.wfile.write(b"data: [DONE]\n\n")
        elif status == 203:
            self.wfile.write(b"data: " + canary + b"\n\n")
        else:
            self.wfile.write(canary)


def body(url):
    return json.dumps({
        "model": {"id": "local", "provider": "local", "auth": {"type": "none"},
                  "api": {"name": "chat-completions", "metadataKey": "openai", "baseURL": url}},
        "system": [], "tools": [], "messages": []
    }, separators=(",", ":")).encode()


with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
    base = "http://127.0.0.1:" + str(server.server_port)
    Thread(target=server.serve_forever, daemon=True).start()
    for status, tag in [(200, "Provider"), (201, "InvalidOutput"), (203, "InvalidOutput"),
                        (302, "InvalidRequest"), (401, "Authentication"), (429, "RateLimit"), (503, "Provider")]:
        url = f"{base}/{status}"
        result = subprocess.run([driver, url], input=body(url), capture_output=True, timeout=5, check=True)
        assert not result.stderr and canary not in result.stdout
        error = json.loads(result.stdout)
        assert error["_tag"] == "AI.Error" and error["reason"]["_tag"] == tag
        if status >= 300:
            assert error["reason"]["http"]["status"] == status
    assert len(requests) == 7
    # Pass only a cancellation pipe as descriptor 3 to the driver.
    url = base + "/202"
    read, write = os.pipe()
    with subprocess.Popen(["sh", "-c", 'exec 3<&"$1"; exec "$2" "$3" cancel',
                           "cancel", str(read), driver, url], pass_fds=(read,),
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        os.close(read)
        try:
            proc.stdin.write(body(url))
            proc.stdin.close()
            assert opened.wait(5)
            assert select.select([proc.stdout], [], [], 5)[0]
            assert json.loads(proc.stdout.readline())["type"] == "text-start"
            assert json.loads(proc.stdout.readline())["text"] == "first"
            os.write(write, b"!")
            assert proc.wait(timeout=3) == 0
            assert proc.stdout.read() == b"77\n" and not proc.stderr.read()
            assert disconnected.wait(3)
        finally:
            os.close(write)
            if proc.poll() is None:
                proc.kill()
    server.shutdown()
print("HTTP failures, redaction, redirect denial and blocked-read interruption passed")
