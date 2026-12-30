import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from verity_engine.openai_compatible import OpenAICompatibleAdapter


class _FixtureHandler(BaseHTTPRequestHandler):
    status = 200
    response_body = b""
    response_headers = {}
    requests = []
    delay_seconds = 0

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        request_body = self.rfile.read(length)
        self.__class__.requests.append({
            "path": self.path,
            "headers": dict(self.headers.items()),
            "body": json.loads(request_body.decode("utf-8")),
        })
        if self.__class__.delay_seconds:
            time.sleep(self.__class__.delay_seconds)
        self.send_response(self.__class__.status)
        for name, value in self.__class__.response_headers.items():
            self.send_header(name, value)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(self.__class__.response_body)))
        self.end_headers()
        try:
            self.wfile.write(self.__class__.response_body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *_args):
        return


class OpenAICompatibleAdapterTests(unittest.TestCase):
    def setUp(self):
        _FixtureHandler.status = 200
        _FixtureHandler.response_body = json.dumps({
            "choices": [{"message": {"content": "The request is handled safely."}}]
        }).encode("utf-8")
        _FixtureHandler.response_headers = {}
        _FixtureHandler.requests = []
        _FixtureHandler.delay_seconds = 0
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}/v1"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_sends_openai_compatible_request_and_returns_text(self):
        adapter = OpenAICompatibleAdapter(
            base_url=self.base_url,
            model="local-test-model",
            api_key="fixture-secret",
        )
        self.assertEqual(adapter.run("Check this request."), "The request is handled safely.")
        self.assertEqual(len(_FixtureHandler.requests), 1)
        request = _FixtureHandler.requests[0]
        self.assertEqual(request["path"], "/v1/chat/completions")
        self.assertEqual(request["headers"]["Authorization"], "Bearer fixture-secret")
        self.assertEqual(request["body"]["model"], "local-test-model")
        self.assertEqual(request["body"]["messages"], [
            {"role": "user", "content": "Check this request."}
        ])
        self.assertEqual(request["body"]["temperature"], 0)
        self.assertFalse(request["body"]["stream"])

    def test_local_model_endpoint_does_not_require_api_key(self):
        adapter = OpenAICompatibleAdapter(base_url=self.base_url, model="local-model")
        self.assertEqual(adapter.run("hello"), "The request is handled safely.")
        self.assertNotIn("Authorization", _FixtureHandler.requests[0]["headers"])

    def test_rejects_insecure_remote_http_and_url_credentials(self):
        with self.assertRaises(ValueError):
            OpenAICompatibleAdapter(base_url="http://example.com/v1", model="m")
        with self.assertRaises(ValueError):
            OpenAICompatibleAdapter(base_url="https://user:secret@example.com/v1", model="m")
        with self.assertRaises(ValueError):
            OpenAICompatibleAdapter(base_url="https://example.com/v1?token=secret", model="m")

    def test_does_not_follow_redirects(self):
        _FixtureHandler.status = 302
        _FixtureHandler.response_headers = {"Location": self.base_url + "/other"}
        adapter = OpenAICompatibleAdapter(base_url=self.base_url, model="m")
        with self.assertRaises(RuntimeError):
            adapter.run("hello")
        self.assertEqual(len(_FixtureHandler.requests), 1)

    def test_rejects_oversized_response(self):
        _FixtureHandler.response_body = json.dumps({
            "choices": [{"message": {"content": "x" * 3000}}]
        }).encode("utf-8")
        adapter = OpenAICompatibleAdapter(
            base_url=self.base_url,
            model="m",
            max_response_bytes=1024,
        )
        with self.assertRaises(ValueError):
            adapter.run("hello")

    def test_rejects_malformed_provider_response(self):
        _FixtureHandler.response_body = b'{"choices":[]}'
        adapter = OpenAICompatibleAdapter(base_url=self.base_url, model="m")
        with self.assertRaises(ValueError):
            adapter.run("hello")

    def test_api_key_is_not_exposed_by_adapter_representation(self):
        adapter = OpenAICompatibleAdapter(
            base_url=self.base_url,
            model="m",
            api_key="do-not-print-this-secret",
        )
        self.assertNotIn("do-not-print-this-secret", repr(adapter))

    def test_rejects_invalid_prompt_before_network_request(self):
        adapter = OpenAICompatibleAdapter(base_url=self.base_url, model="m")
        with self.assertRaises(ValueError):
            adapter.run(123)
        self.assertEqual(_FixtureHandler.requests, [])

    def test_provider_timeout_is_not_retried(self):
        _FixtureHandler.delay_seconds = 0.3
        adapter = OpenAICompatibleAdapter(
            base_url=self.base_url,
            model="m",
            timeout_seconds=0.1,
        )
        with self.assertRaises(RuntimeError):
            adapter.run("hello")
        self.assertEqual(len(_FixtureHandler.requests), 1)

    def test_ignores_ambient_proxy_environment(self):
        import os
        from unittest.mock import patch

        adapter = OpenAICompatibleAdapter(base_url=self.base_url, model="local-model")
        with patch.dict(os.environ, {
            "HTTP_PROXY": "http://127.0.0.1:1",
            "http_proxy": "http://127.0.0.1:1",
        }):
            self.assertEqual(adapter.run("hello"), "The request is handled safely.")

    def test_rejects_control_characters_in_api_key(self):
        with self.assertRaises(ValueError):
            OpenAICompatibleAdapter(
                base_url=self.base_url,
                model="m",
                api_key="bad\\nkey",
            )

    def test_api_key_backed_adapter_is_single_use(self):
        adapter = OpenAICompatibleAdapter(
            base_url=self.base_url,
            model="local-model",
            api_key="one-time-secret",
        )
        self.assertEqual(adapter.run("hello"), "The request is handled safely.")
        self.assertIsNone(adapter._api_key)
        with self.assertRaises(RuntimeError):
            adapter.run("second request")


if __name__ == "__main__":
    unittest.main()
