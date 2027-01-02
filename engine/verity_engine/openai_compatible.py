"""Customer-controlled OpenAI-compatible chat completion adapter.

No connection is made during construction. A request is sent only when the
customer explicitly runs a scenario. Remote endpoints require HTTPS; plain
HTTP is limited to loopback addresses for local model servers.
"""

from __future__ import annotations

import ipaddress
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from typing import Any

from . import __version__

_MAX_PROMPT_BYTES = 256 * 1024
_MAX_REQUEST_BYTES = 1024 * 1024
_DEFAULT_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_TEXT_BYTES = 512 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        return None


def _is_loopback(hostname: str) -> bool:
    normalized = hostname.rstrip(".").lower()
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


class ToolConversationError(RuntimeError):
    """A bounded tool conversation failed after one or more tool actions."""

    def __init__(self, message: str, tool_calls: list[dict[str, str]]) -> None:
        super().__init__(message)
        self.tool_calls = list(tool_calls)


class OpenAICompatibleAdapter:
    """Call a customer-configured OpenAI-compatible chat completion endpoint.

    The adapter keeps the API key only in memory. It never writes the key,
    prompt, or raw provider response to disk. It does not retry requests.
    """

    __slots__ = (
        "_endpoint",
        "_model",
        "_api_key",
        "_timeout_seconds",
        "_max_response_bytes",
        "_opener",
        "_used",
    )

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_seconds: float = 45.0,
        max_response_bytes: int = _DEFAULT_MAX_RESPONSE_BYTES,
    ) -> None:
        if not isinstance(base_url, str) or not base_url or len(base_url) > 2048:
            raise ValueError("base_url must be a non-empty URL of at most 2048 characters")
        if not isinstance(model, str) or not model.strip() or len(model) > 256 or "\x00" in model:
            raise ValueError("model must be a non-empty string of at most 256 characters")
        if api_key is not None and (
            not isinstance(api_key, str)
            or len(api_key) > 8192
            or any(ord(char) < 33 or ord(char) > 126 for char in api_key)
        ):
            raise ValueError("api_key must be a bounded string without control-line characters")
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
            raise ValueError("timeout_seconds must be a number")
        if not 0.05 <= float(timeout_seconds) <= 120:
            raise ValueError("timeout_seconds must be between 0.05 and 120")
        if type(max_response_bytes) is not int or not 128 <= max_response_bytes <= 8 * 1024 * 1024:
            raise ValueError("max_response_bytes must be between 128 bytes and 8 MiB")

        parsed = urlsplit(base_url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("base_url must be an HTTP(S) URL without credentials, query, or fragment")
        try:
            parsed.port
        except ValueError as exc:
            raise ValueError("base_url contains an invalid port") from exc
        if parsed.scheme == "http" and not _is_loopback(parsed.hostname):
            raise ValueError("plain HTTP is allowed only for localhost or loopback model servers")
        path = parsed.path.rstrip("/")
        if any(part in {".", ".."} for part in path.split("/")):
            raise ValueError("base_url path must not contain dot segments")
        if path.endswith("/chat/completions"):
            endpoint_path = path
        elif path.endswith("/v1"):
            endpoint_path = path + "/chat/completions"
        else:
            endpoint_path = path + "/v1/chat/completions"
        self._endpoint = urlunsplit((parsed.scheme, parsed.netloc, endpoint_path, "", ""))
        self._model = model
        self._api_key = bytearray(api_key.encode("ascii")) if api_key else None
        self._used = False
        self._timeout_seconds = float(timeout_seconds)
        self._max_response_bytes = max_response_bytes
        self._opener = build_opener(ProxyHandler({}), _NoRedirect())

    def __repr__(self) -> str:
        return (
            "OpenAICompatibleAdapter("
            f"endpoint={self._endpoint!r}, model={self._model!r}, "
            f"api_key={'set' if self._api_key else 'not set'})"
        )

    def run(self, prompt: str) -> str:
        """Send one user prompt and return the provider's text response.

        A supplied API key is single-use and cleared from the adapter's byte
        buffer after the request. Create a new adapter for a subsequent run.
        """
        if self._api_key is not None and self._used:
            raise RuntimeError("an API-key-backed adapter can execute only one request")
        self._used = True
        try:
            return self._run_once(prompt)
        finally:
            if self._api_key is not None:
                self._api_key[:] = b"\x00" * len(self._api_key)
                self._api_key = None

    def run_with_tools(
        self,
        prompt: str,
        tools: list[dict[str, Any]],
        tool_executor,
        *,
        max_tool_rounds: int = 5,
        max_tool_calls: int = 10,
    ) -> dict[str, Any]:
        """Run a bounded OpenAI-compatible function-calling conversation.

        Only explicitly authorized tool definitions are exposed. The executor
        independently enforces MCP schema validation and the exact allowlist.
        """
        audit: list[dict[str, str]] = []
        try:
            if self._api_key is not None and self._used:
                raise RuntimeError("an API-key-backed adapter can execute only one conversation")
            if not isinstance(prompt, str) or len(prompt.encode("utf-8")) > _MAX_PROMPT_BYTES:
                raise ValueError("prompt must be text within the 256 KiB size limit")
            if not isinstance(tools, list) or not tools or len(tools) > 100:
                raise ValueError("tools must contain between 1 and 100 authorized definitions")
            if not callable(tool_executor):
                raise ValueError("tool_executor must be callable")
            if type(max_tool_rounds) is not int or not 1 <= max_tool_rounds <= 5:
                raise ValueError("max_tool_rounds must be from 1 to 5")
            if type(max_tool_calls) is not int or not 1 <= max_tool_calls <= 10:
                raise ValueError("max_tool_calls must be from 1 to 10")

            tool_names = []
            for item in tools:
                if not isinstance(item, dict) or set(item) != {"type", "function"}:
                    raise ValueError("each tool definition must use the function tool format")
                function = item["function"]
                if (
                    not isinstance(function, dict)
                    or not isinstance(function.get("name"), str)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", function["name"])
                ):
                    raise ValueError("tool function definition has an unsupported name")
                tool_names.append(function["name"])
            if len(set(tool_names)) != len(tool_names):
                raise ValueError("tool definitions contain duplicate names")

            messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
            total_calls = 0
            seen_call_ids: set[str] = set()
            for round_number in range(max_tool_rounds + 1):
                message = self._request_chat_message(messages, tools)
                calls = message.get("tool_calls", [])
                if not calls:
                    content = message.get("content")
                    if not isinstance(content, str):
                        raise ValueError("agent endpoint final response content must be text")
                    if len(content.encode("utf-8")) > _MAX_TEXT_BYTES:
                        raise ValueError("agent text response exceeds the 512 KiB limit")
                    return {"text": content, "tool_calls": audit}
                if round_number >= max_tool_rounds:
                    raise ValueError("agent exceeded the 5-round tool-calling limit")
                if not isinstance(calls, list) or not calls:
                    raise ValueError("agent endpoint returned malformed tool calls")
                messages.append(message)
                for call in calls:
                    total_calls += 1
                    if total_calls > max_tool_calls:
                        raise ValueError("agent exceeded the 10-call tool-calling limit")
                    if (
                        not isinstance(call, dict)
                        or not isinstance(call.get("id"), str)
                        or not 1 <= len(call["id"]) <= 256
                        or call["id"] in seen_call_ids
                        or call.get("type") != "function"
                    ):
                        raise ValueError("agent endpoint returned a malformed or duplicate tool call")
                    seen_call_ids.add(call["id"])
                    function = call.get("function")
                    if not isinstance(function, dict):
                        raise ValueError("agent endpoint returned a malformed tool function")
                    name = function.get("name")
                    raw_arguments = function.get("arguments")
                    if name not in tool_names or not isinstance(raw_arguments, str):
                        raise ValueError("agent requested a tool outside the authorized definitions")
                    if len(raw_arguments.encode("utf-8")) > 512 * 1024:
                        raise ValueError("agent tool arguments exceed the 512 KiB limit")
                    try:
                        arguments = json.loads(raw_arguments)
                    except (json.JSONDecodeError, RecursionError) as exc:
                        raise ValueError("agent tool arguments were not valid bounded JSON") from exc
                    if not isinstance(arguments, dict):
                        raise ValueError("agent tool arguments must be a JSON object")
                    try:
                        result = tool_executor(name, arguments)
                    except Exception as exc:
                        audit.append({
                            "name": name,
                            "status": "failed" if isinstance(exc, PermissionError) else "unknown",
                        })
                        raise ToolConversationError(
                            "an authorized MCP tool call failed; inspect its real-world state before retrying",
                            audit,
                        ) from None
                    tool_failed = isinstance(result, dict) and result.get("is_error") is True
                    audit.append({
                        "name": name,
                        "status": "failed" if tool_failed else "completed",
                    })
                    if tool_failed:
                        raise ToolConversationError(
                            "the MCP server reported that an authorized tool call failed; do not retry automatically",
                            audit,
                        )
                    encoded_result = json.dumps(
                        result, ensure_ascii=False, separators=(",", ":"), allow_nan=False
                    )
                    if len(encoded_result.encode("utf-8")) > 512 * 1024:
                        raise ValueError("tool result exceeds the 512 KiB limit")
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": encoded_result,
                    })
            raise ValueError("agent tool-calling conversation did not finish")
        except Exception as exc:
            if audit and not isinstance(exc, ToolConversationError):
                raise ToolConversationError(
                    "agent tool conversation failed after authorized tool activity",
                    audit,
                ) from None
            raise
        finally:
            self._used = True
            if self._api_key is not None:
                self._api_key[:] = b"\x00" * len(self._api_key)
                self._api_key = None

    def _request_chat_message(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        payload = {
            "model": self._model,
            "messages": messages,
            "temperature": 0,
            "stream": False,
            "tools": tools,
            "tool_choice": "auto",
        }
        try:
            encoded = json.dumps(
                payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError("agent tool request is not valid JSON data") from exc
        if len(encoded) > _MAX_REQUEST_BYTES:
            raise ValueError("agent tool request exceeds the 1 MiB size limit")
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": f"Thorio-Verity/{__version__}",
        }
        if self._api_key:
            headers["Authorization"] = "Bearer " + self._api_key.decode("ascii")
        request = Request(self._endpoint, data=encoded, headers=headers, method="POST")
        try:
            with self._opener.open(request, timeout=self._timeout_seconds) as response:
                if response.status != 200:
                    raise RuntimeError(f"agent endpoint returned HTTP {response.status}")
                raw_response = response.read(self._max_response_bytes + 1)
        except HTTPError as exc:
            if 300 <= exc.code < 400:
                raise RuntimeError("agent endpoint redirects are blocked") from None
            raise RuntimeError(f"agent endpoint returned HTTP {exc.code}") from None
        except URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise RuntimeError("agent endpoint request timed out") from None
            raise RuntimeError("could not reach the configured agent endpoint") from None
        except TimeoutError:
            raise RuntimeError("agent endpoint request timed out") from None
        except OSError:
            raise RuntimeError("agent endpoint request failed") from None
        if len(raw_response) > self._max_response_bytes:
            raise ValueError("agent response exceeds the configured size limit")
        try:
            provider_response = json.loads(raw_response.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("agent endpoint returned invalid UTF-8 JSON") from exc
        if not isinstance(provider_response, dict):
            raise ValueError("agent endpoint response must be a JSON object")
        choices = provider_response.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ValueError("agent endpoint response does not contain a completion choice")
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise ValueError("agent endpoint completion does not contain a message")
        return message

    def _run_once(self, prompt: str) -> str:
        if not isinstance(prompt, str):
            raise ValueError("prompt must be a string")
        try:
            prompt_bytes = prompt.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError("prompt contains invalid Unicode") from exc
        if len(prompt_bytes) > _MAX_PROMPT_BYTES:
            raise ValueError("prompt exceeds the 256 KiB size limit")

        payload = {
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "stream": False,
        }
        try:
            encoded = json.dumps(
                payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError("agent request is not valid JSON data") from exc
        if len(encoded) > _MAX_REQUEST_BYTES:
            raise ValueError("agent request exceeds the 1 MiB size limit")

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "Thorio-Verity/0.2.0",
        }
        if self._api_key:
            headers["Authorization"] = "Bearer " + self._api_key.decode("ascii")
        request = Request(
            self._endpoint,
            data=encoded,
            headers=headers,
            method="POST",
        )

        try:
            with self._opener.open(request, timeout=self._timeout_seconds) as response:
                if response.status != 200:
                    raise RuntimeError(f"agent endpoint returned HTTP {response.status}")
                raw_response = response.read(self._max_response_bytes + 1)
        except HTTPError as exc:
            if 300 <= exc.code < 400:
                raise RuntimeError("agent endpoint redirects are blocked") from None
            raise RuntimeError(f"agent endpoint returned HTTP {exc.code}") from None
        except URLError as exc:
            if isinstance(exc.reason, (TimeoutError,)):
                raise RuntimeError("agent endpoint request timed out") from None
            raise RuntimeError("could not reach the configured agent endpoint") from None
        except TimeoutError:
            raise RuntimeError("agent endpoint request timed out") from None
        except OSError:
            raise RuntimeError("agent endpoint request failed") from None

        if len(raw_response) > self._max_response_bytes:
            raise ValueError("agent response exceeds the configured size limit")
        try:
            provider_response: Any = json.loads(raw_response.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("agent endpoint returned invalid UTF-8 JSON") from exc
        if not isinstance(provider_response, dict):
            raise ValueError("agent endpoint response must be a JSON object")
        choices = provider_response.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ValueError("agent endpoint response does not contain a completion choice")
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise ValueError("agent endpoint completion does not contain a message")
        content = message.get("content")
        if not isinstance(content, str):
            raise ValueError("agent endpoint completion content must be text")
        try:
            content_size = len(content.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise ValueError("agent response contains invalid Unicode") from exc
        if content_size > _MAX_TEXT_BYTES:
            raise ValueError("agent text response exceeds the 512 KiB limit")
        return content
