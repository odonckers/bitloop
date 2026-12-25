"""Live local failures. No request, key or error body is printed."""
import json
import os
import select
import subprocess
import ssl
import sys
from pathlib import Path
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
        self.send_header("Retry-After", "2.5")
        self.send_header("X-Should-Retry", "false")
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
            assert error["reason"]["http"]["headers"] == {"x-should-retry": "false"}
            if status in (429, 503):
                assert error["reason"]["retryAfterMs"] == 2500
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

# Exercise certificate rejection with the normal driver. The optional second
# driver trusts the temporary loopback certificate for this test alone.

certificate = Path(driver).parent / "fixture.pem"
pair = subprocess.run([
    "openssl", "req", "-newkey", "rsa:2048", "-nodes", "-x509", "-days", "1",
    "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
    "-keyout", "/dev/stdout", "-out", "/dev/stdout"
], capture_output=True, check=True).stdout
public = b"-----BEGIN CERTIFICATE-----"
certificate.write_bytes(pair[pair.index(public):])
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
fd = os.memfd_create("fixture")
try:
    os.write(fd, pair)
    os.lseek(fd, 0, os.SEEK_SET)
    ctx.load_cert_chain(f"/proc/self/fd/{fd}")
finally:
    os.close(fd)
    del pair


class Secure(Handler):
    def do_POST(self):
        if self.headers.get("Authorization") != "Bearer " + canary.decode():
            self.send_error(400)
            return
        super().do_POST()


with ThreadingHTTPServer(("127.0.0.1", 0), Secure) as server:
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    Thread(target=server.serve_forever, daemon=True).start()
    base = f"https://127.0.0.1:{server.server_port}"
    url = base + "/401"
    before = len(requests)
    result = subprocess.run([driver, url, "tls"], input=body(url), capture_output=True, timeout=5, check=True)
    assert len(requests) == before
    assert json.loads(result.stdout)["reason"]["code"] == "ERR_TLS_CERT_VERIFY"
    assert not result.stderr and canary not in result.stdout
    if len(sys.argv) > 2:
        for status in (401, 302):
            url = base + "/" + str(status)
            result = subprocess.run([sys.argv[2], url, "tls"], input=body(url), capture_output=True,
                                    cwd=certificate.parent, timeout=5, check=True)
            assert json.loads(result.stdout)["reason"]["http"]["status"] == status
            assert not result.stderr and canary not in result.stdout
        assert len(requests) == before + 2
    server.shutdown()
print("TLS peer verification and credential isolation passed")
