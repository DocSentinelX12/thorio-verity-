"""Explicit, local-only MCP stdio discovery and authorized tool transport.

The client starts a customer-selected executable only when discover() or
call_tool() is explicitly called. Discovery never invokes tools; call_tool
requires an exact allowlist, validated arguments, and per-call confirmation.
No shell, network access, automatic package installation, or ambient
environment inheritance is used.
"""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
from pathlib import Path
from typing import Any, Mapping, Sequence

from .mcp_schema import validate_tool_arguments
from .mcp_protocol import (
    MCP_PROTOCOL_VERSION,
    build_discover_request,
    build_legacy_initialize_request,
    build_legacy_initialized_notification,
    build_legacy_list_tools_request,
    build_list_tools_request,
    build_tool_call_request,
    build_legacy_tool_call_request,
    parse_discover_response,
    parse_legacy_initialize_response,
    parse_legacy_tools_list_response,
    parse_list_tools_response,
    parse_tool_call_response,
)

_DEFAULT_TIMEOUT_SECONDS = 10.0
_DEFAULT_MAX_MESSAGE_BYTES = 1024 * 1024
_REQUEST_ID = "verity-discovery-1"


class StdioMCPClient:
    """Customer-configured MCP stdio client with bounded reusable sessions."""

    def __init__(
        self,
        *,
        command: Sequence[str],
        env: Mapping[str, str] | None = None,
        cwd: str | os.PathLike[str] | None = None,
        timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS,
        max_message_bytes: int = _DEFAULT_MAX_MESSAGE_BYTES,
    ) -> None:
        if isinstance(command, (str, bytes)) or not isinstance(command, Sequence) or not command:
            raise ValueError("command must be a non-empty sequence of executable and arguments")
        if any(not isinstance(part, str) or not part or "\x00" in part for part in command):
            raise ValueError("every command argument must be a non-empty string without NUL")
        executable = Path(command[0])
        if not executable.is_absolute() or not executable.is_file():
            raise ValueError("command executable must be an existing absolute file path")
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
            raise ValueError("timeout_seconds must be a number")
        if not 0.05 <= float(timeout_seconds) <= 60:
            raise ValueError("timeout_seconds must be between 0.05 and 60")
        if type(max_message_bytes) is not int or not 128 <= max_message_bytes <= 8 * 1024 * 1024:
            raise ValueError("max_message_bytes must be between 128 bytes and 8 MiB")

        safe_env: dict[str, str] = {}
        if env is not None:
            if not isinstance(env, Mapping):
                raise ValueError("env must be a mapping of explicit environment variables")
            for key, value in env.items():
                if (
                    not isinstance(key, str)
                    or not key
                    or "=" in key
                    or "\x00" in key
                    or not isinstance(value, str)
                    or "\x00" in value
                ):
                    raise ValueError("environment keys and values must be valid strings")
                safe_env[key] = value

        if os.name == "nt":
            system_root = os.environ.get("SystemRoot")
            if system_root and "SystemRoot" not in safe_env:
                safe_env["SystemRoot"] = system_root

        resolved_cwd: str | None = None
        if cwd is not None:
            working_directory = Path(cwd)
            if not working_directory.is_absolute() or not working_directory.is_dir():
                raise ValueError("cwd must be an existing absolute directory")
            resolved_cwd = str(working_directory)

        self._command = tuple(command)
        self._env = safe_env
        self._cwd = resolved_cwd
        self._timeout_seconds = float(timeout_seconds)
        self._max_message_bytes = max_message_bytes
        self._process: subprocess.Popen[bytes] | None = None
        self._reader_thread: threading.Thread | None = None
        self._messages: queue.Queue[bytes | BaseException | None] = queue.Queue(maxsize=4)
        self._closed = False
        self._session_ready = False
        self._session_legacy = False
        self._session_tools: list[dict[str, Any]] = []
        self._tool_call_sequence = 0

    @property
    def is_running(self) -> bool:
        """Whether the one-shot child process is currently alive."""
        return self._process is not None and self._process.poll() is None

    def _read_one_line(self, stream: Any) -> None:
        try:
            line = stream.readline(self._max_message_bytes + 1)
            self._messages.put(line)
        except BaseException as exc:
            self._messages.put(exc)

    def _start(self) -> None:
        if self._closed:
            raise RuntimeError("MCP stdio client is closed")
        if self._process is not None:
            raise RuntimeError("MCP stdio discovery can only be started once")
        try:
            self._process = subprocess.Popen(
                self._command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=self._cwd,
                env=self._env,
                shell=False,
                close_fds=True,
                bufsize=0,
            )
        except OSError as exc:
            raise RuntimeError("could not start the configured MCP server process") from exc

    def _receive_line(self) -> bytes:
        process = self._process
        if process is None or process.stdout is None:
            raise RuntimeError("MCP server process is not running")
        reader = threading.Thread(
            target=self._read_one_line,
            args=(process.stdout,),
            name="verity-mcp-stdout-reader",
            daemon=True,
        )
        self._reader_thread = reader
        reader.start()
        try:
            message = self._messages.get(timeout=self._timeout_seconds)
        except queue.Empty as exc:
            raise TimeoutError("MCP server did not respond before the request timeout") from exc
        if isinstance(message, BaseException):
            raise RuntimeError("could not read MCP server output") from message
        if not message:
            raise RuntimeError("MCP server closed stdout without a response")
        if len(message) > self._max_message_bytes:
            raise ValueError("MCP server response exceeds the configured message-size limit")
        if not message.endswith(b"\n"):
            raise ValueError("MCP stdio response must end with a newline")
        return message[:-1]

    def _exchange(self, request: dict[str, Any]) -> dict[str, Any]:
        process = self._process
        if process is None or process.stdin is None:
            raise RuntimeError("MCP server process did not expose stdin")
        encoded = json.dumps(
            request, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8") + b"\n"
        if len(encoded) > self._max_message_bytes:
            raise ValueError("MCP request exceeds the configured message-size limit")
        process.stdin.write(encoded)
        process.stdin.flush()
        raw_response = self._receive_line()
        try:
            response = json.loads(raw_response.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("MCP server returned invalid UTF-8 JSON") from exc
        if not isinstance(response, dict):
            raise ValueError("MCP server response must be a JSON object")
        if "method" in response:
            raise ValueError("MCP server sent an unsupported server-to-client request or notification")
        return response

    def _send_notification(self, notification: dict[str, Any]) -> None:
        process = self._process
        if process is None or process.stdin is None:
            raise RuntimeError("MCP server process did not expose stdin")
        encoded = json.dumps(
            notification, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8") + b"\n"
        if len(encoded) > self._max_message_bytes:
            raise ValueError("MCP notification exceeds the configured message-size limit")
        process.stdin.write(encoded)
        process.stdin.flush()

    def _new_sibling_client(self) -> "StdioMCPClient":
        """Create a fresh process instance for a legacy handshake after probing."""
        return StdioMCPClient(
            command=self._command,
            env=self._env,
            cwd=self._cwd,
            timeout_seconds=self._timeout_seconds,
            max_message_bytes=self._max_message_bytes,
        )

    def _discover_legacy(self) -> dict[str, Any]:
        """Run the legacy initialize lifecycle in a fresh process."""
        self._start()
        try:
            initialize_id = "verity-legacy-initialize-1"
            initialize_response = self._exchange(
                build_legacy_initialize_request(initialize_id)
            )
            initialization = parse_legacy_initialize_response(
                initialize_response, expected_id=initialize_id
            )
            self._send_notification(build_legacy_initialized_notification())

            tools: dict[str, Any] = {
                "tools": [],
                "next_cursor": None,
                "ttl_ms": 0,
                "cache_scope": "private",
                "tools_are_untrusted": True,
            }
            if "tools" in initialization["capabilities"]:
                list_id = "verity-legacy-tools-list-1"
                tools_response = self._exchange(
                    build_legacy_list_tools_request(list_id)
                )
                tools = parse_legacy_tools_list_response(
                    tools_response, expected_id=list_id
                )
            return {**initialization, **tools}
        finally:
            self.close()

    def discover(self) -> dict[str, Any]:
        """Discover a modern or legacy MCP server and list tool definitions only."""
        if self._closed:
            raise RuntimeError("MCP stdio client is closed")
        self._start()
        try:
            discovery_response = self._exchange(
                build_discover_request(_REQUEST_ID)
            )

            if "error" in discovery_response:
                error = discovery_response["error"]
                if not isinstance(error, dict) or type(error.get("code")) is not int:
                    raise ValueError("MCP discovery returned a malformed JSON-RPC error")
                if error["code"] == -32022:
                    raise ValueError(
                        "MCP server is modern but does not support this client's protocol version"
                    )
                if error["code"] == -32601:
                    self.close()
                    return self._new_sibling_client()._discover_legacy()
                raise ValueError(f"MCP discovery failed with JSON-RPC code {error['code']}")

            discovery = parse_discover_response(
                discovery_response, expected_id=_REQUEST_ID
            )
            if MCP_PROTOCOL_VERSION not in discovery["supported_versions"]:
                raise ValueError(
                    "MCP server does not advertise the protocol version supported by this client"
                )

            tools: dict[str, Any] = {
                "tools": [],
                "next_cursor": None,
                "ttl_ms": 0,
                "cache_scope": "private",
                "tools_are_untrusted": True,
            }
            if "tools" in discovery["capabilities"]:
                list_id = "verity-tools-list-1"
                tools_response = self._exchange(build_list_tools_request(list_id))
                tools = parse_list_tools_response(
                    tools_response, expected_id=list_id
                )
            return {**discovery, "protocol_era": "modern", "protocol_version": MCP_PROTOCOL_VERSION, **tools}
        finally:
            self.close()

    def open_session(self) -> "StdioMCPClient":
        """Start one MCP process and retain its protocol session for sequential calls."""
        if self._closed:
            raise RuntimeError("MCP stdio client is closed")
        self._start()
        try:
            discovery_response = self._exchange(build_discover_request(_REQUEST_ID))
            if "error" in discovery_response:
                error = discovery_response["error"]
                if not isinstance(error, dict) or type(error.get("code")) is not int:
                    raise ValueError("MCP discovery returned a malformed JSON-RPC error")
                if error["code"] == -32022:
                    raise ValueError("MCP server is modern but does not support this client's protocol version")
                if error["code"] != -32601:
                    raise ValueError(f"MCP discovery failed with JSON-RPC code {error['code']}")
                self.close()
                legacy = self._new_sibling_client()
                legacy._start()
                try:
                    initialize_id = "verity-legacy-initialize-1"
                    initialization = parse_legacy_initialize_response(
                        legacy._exchange(build_legacy_initialize_request(initialize_id)),
                        expected_id=initialize_id,
                    )
                    if "tools" not in initialization["capabilities"]:
                        raise ValueError("legacy MCP server does not advertise tools")
                    legacy._send_notification(build_legacy_initialized_notification())
                    legacy._session_tools = legacy._list_tools_for_call(legacy=True, max_pages=5)
                    legacy._session_legacy = True
                    legacy._session_ready = True
                    return legacy
                except BaseException:
                    legacy.close()
                    raise

            discovery = parse_discover_response(
                discovery_response, expected_id=_REQUEST_ID
            )
            if MCP_PROTOCOL_VERSION not in discovery["supported_versions"]:
                raise ValueError("MCP server does not advertise the protocol version supported by this client")
            if "tools" not in discovery["capabilities"]:
                raise ValueError("MCP server does not advertise tools")
            self._session_tools = self._list_tools_for_call(legacy=False, max_pages=5)
            self._session_legacy = False
            self._session_ready = True
            return self
        except BaseException:
            self.close()
            raise

    def openai_tool_definitions(self, allowed_tools: Any) -> list[dict[str, Any]]:
        """Return OpenAI function schemas for the exact allowlisted session tools."""
        if not self._session_ready or self._process is None or self._process.poll() is not None:
            raise RuntimeError("MCP workflow session is not open")
        if (
            not isinstance(allowed_tools, list)
            or not allowed_tools
            or any(not isinstance(name, str) or not name for name in allowed_tools)
            or len(set(allowed_tools)) != len(allowed_tools)
        ):
            raise ValueError("agent MCP tools require a non-empty unique allowlist")
        definitions = []
        for name in allowed_tools:
            tool = next((item for item in self._session_tools if item["name"] == name), None)
            if tool is None:
                raise ValueError("allowlisted tool was not advertised by the MCP server")
            schema = tool.get("input_schema")
            if not isinstance(schema, dict):
                raise ValueError("MCP tool has no usable input schema")
            schema_validation = validate_tool_arguments(schema, {})
            if schema_validation["complete"] is not True:
                raise ValueError("MCP tool schema contains constraints that cannot be fully enforced")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
                raise ValueError("MCP tool name is not supported by OpenAI function calling")
            description = tool.get("description") or ""
            if not isinstance(description, str):
                raise ValueError("MCP tool description must be text")
            definition = {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description[:4096],
                    "parameters": schema,
                },
            }
            encoded = json.dumps(definition, ensure_ascii=False, allow_nan=False).encode("utf-8")
            if len(encoded) > 64 * 1024:
                raise ValueError("MCP tool schema exceeds the 64 KiB limit")
            definitions.append(definition)
        return definitions

    def call_tool_in_session(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        allowlisted_tools: Any,
        user_confirmed: bool,
        allow_incomplete_schema_validation: bool = False,
    ) -> dict[str, Any]:
        """Call one discovered tool without restarting the open MCP server process."""
        if not self._session_ready or self._process is None or self._process.poll() is not None:
            raise RuntimeError("MCP workflow session is not open")
        self._tool_call_sequence += 1
        request = self._build_tool_call(
            tool_name,
            arguments,
            self._session_tools,
            allowlisted_tools=allowlisted_tools,
            user_confirmed=user_confirmed,
            allow_incomplete_schema_validation=allow_incomplete_schema_validation,
            legacy=self._session_legacy,
            request_id=f"verity-tool-call-{self._tool_call_sequence}",
        )
        response = self._exchange(request)
        return parse_tool_call_response(response, expected_id=request["id"])

    def _list_tools_for_call(
        self, *, legacy: bool, max_pages: int = 20
    ) -> list[dict[str, Any]]:
        """Read bounded tool-list pages without invoking any tool."""
        if type(max_pages) is not int or not 1 <= max_pages <= 20:
            raise ValueError("MCP tool-list page limit must be from 1 to 20")
        collected: list[dict[str, Any]] = []
        seen_names: set[str] = set()
        seen_cursors: set[str] = set()
        cursor: str | None = None
        for page_number in range(max_pages):
            request_id = f"verity-{'legacy-' if legacy else ''}tools-list-{page_number + 1}"
            request = (
                build_legacy_list_tools_request(request_id, cursor=cursor)
                if legacy
                else build_list_tools_request(request_id, cursor=cursor)
            )
            response = self._exchange(request)
            parsed = (
                parse_legacy_tools_list_response(response, expected_id=request_id)
                if legacy
                else parse_list_tools_response(response, expected_id=request_id)
            )
            for tool in parsed["tools"]:
                name = tool["name"]
                if name in seen_names:
                    raise ValueError("MCP tools/list contains a duplicate name across pages")
                seen_names.add(name)
                collected.append(tool)
            if len(collected) > 1000:
                raise ValueError("MCP server advertised more than 1000 tools")
            cursor = parsed["next_cursor"]
            if cursor is None:
                return collected
            if cursor in seen_cursors:
                raise ValueError("MCP tools/list returned a repeated pagination cursor")
            seen_cursors.add(cursor)
        raise ValueError(f"MCP tools/list exceeded the {max_pages}-page limit")

    @staticmethod
    def _build_tool_call(
        tool_name: str,
        arguments: dict[str, Any],
        tools: list[dict[str, Any]],
        *,
        allowlisted_tools: Any,
        user_confirmed: bool,
        allow_incomplete_schema_validation: bool,
        legacy: bool,
        request_id: str = "verity-tool-call-1",
    ) -> dict[str, Any]:
        tool = next((item for item in tools if item["name"] == tool_name), None)
        if tool is None:
            raise ValueError("requested tool was not advertised by the MCP server")
        builder = build_legacy_tool_call_request if legacy else build_tool_call_request
        return builder(
            request_id,
            tool_name,
            arguments,
            input_schema=tool["input_schema"],
            allowlisted_tools=allowlisted_tools,
            user_confirmed=user_confirmed,
            allow_incomplete_schema_validation=allow_incomplete_schema_validation,
        )

    def _call_tool_legacy_session(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        allowlisted_tools: Any,
        user_confirmed: bool,
        allow_incomplete_schema_validation: bool,
    ) -> dict[str, Any]:
        """Execute one explicitly authorized tool call using the legacy handshake."""
        self._start()
        try:
            initialize_id = "verity-legacy-initialize-1"
            initialization_response = self._exchange(
                build_legacy_initialize_request(initialize_id)
            )
            initialization = parse_legacy_initialize_response(
                initialization_response, expected_id=initialize_id
            )
            if "tools" not in initialization["capabilities"]:
                raise ValueError("legacy MCP server does not advertise tools")
            self._send_notification(build_legacy_initialized_notification())
            tools = self._list_tools_for_call(legacy=True)
            request = self._build_tool_call(
                tool_name,
                arguments,
                tools,
                allowlisted_tools=allowlisted_tools,
                user_confirmed=user_confirmed,
                allow_incomplete_schema_validation=allow_incomplete_schema_validation,
                legacy=True,
            )
            response = self._exchange(request)
            return parse_tool_call_response(response, expected_id=request["id"])
        finally:
            self.close()

    def call_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        allowlisted_tools: Any,
        user_confirmed: bool,
        allow_incomplete_schema_validation: bool = False,
    ) -> dict[str, Any]:
        """Execute one authorized tool call using a short-lived MCP session."""
        session = self.open_session()
        try:
            return session.call_tool_in_session(
                tool_name,
                arguments,
                allowlisted_tools=allowlisted_tools,
                user_confirmed=user_confirmed,
                allow_incomplete_schema_validation=allow_incomplete_schema_validation,
            )
        finally:
            session.close()

    def close(self) -> None:
        """Close stdin and stop the child process; safe to call repeatedly."""
        if self._closed:
            return
        self._closed = True
        process = self._process
        if process is None:
            self._session_ready = False
            self._session_tools = []
            return
        if process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
        if process.poll() is None:
            try:
                process.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=1.0)
        reader = self._reader_thread
        if reader is not None:
            reader.join(timeout=0.25)
        if process.stdout is not None:
            process.stdout.close()
        self._reader_thread = None
        self._process = None
        self._session_ready = False
        self._session_tools = []

    def __enter__(self) -> "StdioMCPClient":
        if self._closed:
            raise RuntimeError("MCP stdio client is closed")
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()
