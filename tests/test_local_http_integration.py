import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from local_assistant import propose_actions


class LocalModelProtocolTests(unittest.TestCase):
    def test_real_loopback_http_request_round_trip(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers["Content-Length"])
                request = json.loads(self.rfile.read(length))
                self.server.received = request
                body = json.dumps(
                    {"message": {"content": '{"actions":[{"type":"key","key":"enter"}]}'}}
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, _format, *_args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.timeout = 2
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            actions = propose_actions(
                f"http://127.0.0.1:{server.server_port}",
                "test-vision-model",
                "press enter",
                b"local-test-image",
                40,
                30,
                timeout=2,
            )
            self.assertEqual(actions, [{"type": "key", "key": "enter"}])
            self.assertEqual(server.received["model"], "test-vision-model")
            self.assertEqual(server.received["messages"][1]["content"], (
                "User task: press enter\nScreenshot dimensions: 40x30."
            ))
        finally:
            server.shutdown()
            worker.join(timeout=2)
            server.server_close()


if __name__ == "__main__":
    unittest.main()
