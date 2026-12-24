"""Drive a built Heme over pipes. No daemon, provider or user directory required."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BINARY = Path(sys.argv.pop(1)).resolve()
PROOF = "heme-proof.txt"


class Turn(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.cwd = Path(scratch.name)
        self.proof = self.cwd / PROOF
        self.start()

    def start(self):
        self.worker = subprocess.Popen(
            [BINARY], cwd=self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            env={"HOME": str(self.cwd)},
        )
        self.addCleanup(self.stop, self.worker)
        self.send("initialize", 1, protocolVersion=1, clientCapabilities={})
        self.assertEqual(self.recv()["result"]["protocolVersion"], 1)
        self.send("session/new", 2, cwd=str(self.cwd), mcpServers=[])
        self.session = self.recv()["result"]["sessionId"]

    @staticmethod
    def stop(worker):
        worker.stdin.close()
        worker.wait(timeout=3)
        worker.stdout.close()

    def write(self, frame):
        data = json.dumps({"jsonrpc": "2.0", **frame}).encode()
        self.worker.stdin.write(data[:8])
        self.worker.stdin.flush()
        self.worker.stdin.write(data[8:] + b"\n")
        self.worker.stdin.flush()

    def send(self, method, number=None, **params):
        frame = {"method": method, "params": params}
        if number is not None:
            frame["id"] = number
        self.write(frame)

    def recv(self):
        line = self.worker.stdout.readline()
        self.assertTrue(line, "worker exited")
        frame = json.loads(line)
        self.assertEqual(frame["jsonrpc"], "2.0")
        return frame

    def update(self, expected):
        frame = self.recv()
        self.assertEqual(frame["method"], "session/update")
        self.assertEqual(frame["params"]["sessionId"], self.session)
        update = frame["params"]["update"]
        self.assertEqual(update["sessionUpdate"], expected)
        return update

    def prompt(self, text="heme edit", number=3):
        self.send("session/prompt", number, sessionId=self.session, prompt=[
            {"type": "text", "text": "intro"}, {"type": "text", "text": text},
        ])

    def request(self):
        call = self.update("tool_call")
        frame = self.recv()
        self.assertEqual(frame["method"], "session/request_permission")
        self.assertEqual(frame["params"]["toolCall"]["toolCallId"], call["toolCallId"])
        self.assertEqual([o["optionId"] for o in frame["params"]["options"]],
                         ["allow_once", "reject_once"])
        return call, frame["id"]

    def answer(self, request, choice="allow_once"):
        self.write({"id": request, "result": {
            "outcome": {"outcome": "selected", "optionId": choice}
        }})

    def terminal(self, number=3, reason="end_turn"):
        text = self.update("agent_message_chunk")["content"]["text"]
        frame = self.recv()
        self.assertEqual(frame["id"], number)
        self.assertEqual(frame["result"]["stopReason"], reason)
        return text, frame["result"]["usage"]

    def raw(self, line):
        self.worker.stdin.write((line + "\n").encode())
        self.worker.stdin.flush()

    def ambiguous_then_grant(self, frame):
        self.prompt()
        _, request = self.request()
        self.raw(frame.replace("GRANT", request))
        self.answer(request)
        # Close the input so the assertion covers every buffered frame.
        self.worker.stdin.close()
        self.worker.wait(timeout=3)
        self.assertFalse(self.proof.exists(), "late grant created heme-proof.txt")
        self.assertEqual(self.update("tool_call_update")["status"], "failed")
        self.terminal(reason="cancelled")
        self.assertEqual(self.worker.stdout.read(), b"")

    def test_cancel_matching_first(self):
        self.ambiguous_then_grant(
            '{"jsonrpc":"2.0","method":"session/cancel",'
            '"params":{"sessionId":"heme","sessionId":"other"}}')

    def test_cancel_matching_last(self):
        self.ambiguous_then_grant(
            '{"jsonrpc":"2.0","method":"session/cancel",'
            '"params":{"sessionId":"other","sessionId":"heme"}}')

    def test_escaped_cancel(self):
        self.ambiguous_then_grant(
            r'{"jsonrpc":"2.0","method":"session/cancel",'
            r'"params":{"sessionId":"other","session\u0049d":"heme"}}')

    def test_duplicate_envelope(self):
        self.ambiguous_then_grant(
            '{"jsonrpc":"2.0","method":"session/cancel","params":{},'
            '"params":{"sessionId":"heme"}}')

    def test_duplicate_response_id(self):
        self.ambiguous_then_grant(
            '{"jsonrpc":"2.0","id":"GRANT","id":"other","result":'
            '{"outcome":{"outcome":"selected","optionId":"allow_once"}}}')

    def test_invalid_cancel(self):
        self.ambiguous_then_grant('{"jsonrpc":"2.0","method":"session/cancel","params":{}}')

    def test_ambiguous_requests(self):
        for params in [
            '{"sessionId":"heme","sessionId":"other","prompt":[{"type":"text","text":"heme edit"}]}',
            '{"sessionId":"heme","prompt":[{"type":"text","text":"heme edit","text":"x"}]}',
            '{"sessionId":"heme","prompt":[{"type":"text","type":"image","text":"heme edit"}]}',
        ]:
            self.raw('{"jsonrpc":"2.0","method":"session/prompt","id":3,"params":' + params + '}')
            self.assertEqual(self.recv()["error"]["code"], -32600)
        self.assertFalse(self.proof.exists())

    def test_grant(self):
        self.prompt()
        _, request = self.request()
        self.assertFalse(self.proof.exists())
        self.answer(request)
        self.assertEqual(self.update("tool_call_update")["status"], "completed")
        self.terminal()
        self.assertEqual(self.proof.read_bytes(), b"approved\n")

    def test_deny_and_stale_grant(self):
        self.prompt()
        _, request = self.request()
        self.answer(request, "reject_once")
        self.assertEqual(self.update("tool_call_update")["status"], "failed")
        self.terminal()
        self.prompt(number=4)
        _, next_request = self.request()
        self.assertNotEqual(request, next_request)
        self.answer(request)
        self.send("session/cancel", sessionId=self.session)
        self.assertEqual(self.update("tool_call_update")["status"], "failed")
        self.terminal(4, "cancelled")
        self.assertFalse(self.proof.exists())

    def test_duplicate_answer(self):
        self.prompt()
        _, request = self.request()
        self.answer(request)
        self.answer(request)
        self.assertEqual(self.update("tool_call_update")["status"], "completed")
        self.terminal()
        self.prompt("é", number=4)
        _, request = self.request()
        self.answer(request)
        self.assertEqual(self.update("tool_call_update")["status"], "completed")
        self.assertEqual(self.terminal(4)[0], "2 UTF-8 bytes")

    def test_ambiguous_grant(self):
        self.prompt()
        _, request = self.request()
        self.worker.stdin.write((
            '{"jsonrpc":"2.0","id":"' + request + '","result":{"outcome":'
            '{"outcome":"selected","optionId":"allow_once","optionId":"reject_once"}}}\n'
        ).encode())
        self.worker.stdin.flush()
        self.assertEqual(self.update("tool_call_update")["status"], "failed")
        self.terminal(reason="cancelled")
        self.assertFalse(self.proof.exists())

    def test_hold(self):
        self.prompt("heme hold")
        _, request = self.request()
        self.answer(request)
        self.assertEqual(self.update("tool_call_update")["status"], "completed")
        self.assertEqual(self.update("agent_message_chunk")["content"]["text"], "heme approved")
        self.send("session/cancel", sessionId=self.session)
        self.terminal(reason="cancelled")

    def test_loss_during_approval(self):
        self.prompt()
        self.request()
        self.worker.kill()
        self.worker.wait(timeout=3)
        self.assertFalse(self.proof.exists())

    def test_restart_after_edit(self):
        (self.cwd / "heme-input.txt").write_bytes(b"ready\n")
        self.prompt("heme sequence")
        for _ in range(2):
            _, request = self.request()
            self.answer(request)
            self.assertEqual(self.update("tool_call_update")["status"], "completed")
        self.request()
        self.worker.kill()
        self.worker.wait(timeout=3)
        before = self.proof.stat()
        self.start()
        self.prompt()
        _, request = self.request()
        self.answer(request)
        self.assertEqual(self.update("tool_call_update")["status"], "failed")
        self.terminal()
        self.assertEqual(self.proof.stat().st_mtime_ns, before.st_mtime_ns)
        self.assertEqual(self.proof.read_bytes(), b"approved\n")

    def test_symlink(self):
        target = self.cwd / "untouched"
        target.write_text("original")
        self.proof.symlink_to(target)
        self.prompt()
        _, request = self.request()
        self.answer(request)
        self.assertEqual(self.update("tool_call_update")["status"], "failed")
        self.terminal()
        self.assertEqual(target.read_text(), "original")

    def test_unknown_choice(self):
        self.prompt()
        _, request = self.request()
        self.answer(request, "allow_always")
        self.assertEqual(self.update("tool_call_update")["status"], "failed")
        self.terminal()
        self.assertFalse(self.proof.exists())

    def test_reference(self):
        # Compare the shared facts without rewriting IDs, arguments or results.
        (self.cwd / "heme-input.txt").write_bytes(b"ready\n")
        self.prompt("heme sequence")
        trace = Path(__file__).parent / "opencode" / "trace.jsonl"
        for line in trace.read_text().splitlines():
            event = json.loads(line)
            kind = event["type"]
            data = event.get("data", {})
            if kind == "session.tool.called":
                call, request = self.request()
                self.assertEqual(call["toolCallId"], data["id"])
                self.assertEqual(call["rawInput"], data["input"])
            elif kind == "host.decision":
                self.assertEqual(request, event["request"])
                self.assertEqual(call["toolCallId"], event["id"])
                self.answer(request, "allow_once" if event["allow"] else "reject_once")
            elif kind in ("session.tool.success", "session.tool.failed"):
                result = self.update("tool_call_update")
                self.assertEqual(result["toolCallId"], data["id"])
                ok = kind == "session.tool.success"
                self.assertEqual(result["status"], "completed" if ok else "failed")
                text = data["content"][0]["text"] if ok else data["error"]["message"]
                self.assertEqual(result["content"][0]["content"]["text"], text)
            elif kind == "session.text.ended":
                self.assertEqual(data["text"], text)
            elif kind == "provider.finish":
                if event["finish"] == "tool-calls":
                    first = event["usage"]
                    continue
                self.assertEqual(event["finish"], "stop")
                message, usage = self.terminal(reason="end_turn")
                self.assertEqual(message, text)
                self.assertEqual(usage["inputTokens"], first["nonCachedInputTokens"]
                                 + event["usage"]["nonCachedInputTokens"])
                self.assertEqual(usage["outputTokens"], first["outputTokens"]
                                 + event["usage"]["outputTokens"])
                if not ok:
                    self.assertFalse(self.proof.exists())
                    return
                self.assertEqual(self.proof.read_bytes(), b"approved\n")
                self.proof.unlink()
                self.worker.stdin.close()
                self.worker.wait(timeout=3)
                self.start()
                self.prompt("heme sequence")
        self.fail("missing denial reference")


if __name__ == "__main__":
    unittest.main()
