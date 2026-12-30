"""Pure, side-effect-free MCP discovery message helpers.

This module validates protocol envelopes and extracts a privacy-conscious
summary. It does not open processes, make network requests, list tools, or call
tools. Transport code must be a separate, explicitly invoked layer.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from .mcp_schema import validate_tool_arguments

MCP_PROTOCOL_VERSION = "2026-07-28"
CLIENT_NAME = "Thorio Verity"
CLIENT_VERSION = "0.1.0"
_VERSION_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MAX_VERSIONS = 32
_MAX_CAPABILITIES_BYTES = 64 * 1024


def _is_protocol_version(value: Any) -> bool:
    if not isinstance(value, str) or not _VERSION_PATTERN.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def build_discover_request(request_id: str | int) -> dict[str, Any]:
    """Build a modern server/discover request; never invokes the server."""
    if isinstance(request_id, bool) or not isinstance(request_id, (str, int)):
        raise ValueError("request_id must be a string or integer")
    if isinstance(request_id, str) and (not request_id or len(request_id) > 128):
        raise ValueError("string request_id must contain 1 to 128 characters")
    if isinstance(request_id, int) and abs(request_id) > 2**53 - 1:
        raise ValueError("integer request_id exceeds the safe JSON integer range")
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "server/discover",
        "params": {
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": MCP_PROTOCOL_VERSION,
                "io.modelcontextprotocol/clientInfo": {
                    "name": CLIENT_NAME,
                    "version": CLIENT_VERSION,
                },
                "io.modelcontextprotocol/clientCapabilities": {},
            }
        },
    }


def _valid_request_id(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return abs(value) <= 2**53 - 1
    return isinstance(value, str) and 0 < len(value) <= 128


def parse_discover_response(
    response: dict[str, Any],
    *,
    expected_id: str | int,
) -> dict[str, Any]:
    """Validate a discovery response and return only bounded, non-secret fields."""
    if not isinstance(response, dict):
        raise ValueError("MCP response must be an object")
    if response.get("jsonrpc") != "2.0":
        raise ValueError("MCP response must use JSON-RPC 2.0")
    response_id = response.get("id")
    if (
        not _valid_request_id(expected_id)
        or not _valid_request_id(response_id)
        or type(response_id) is not type(expected_id)
        or response_id != expected_id
    ):
        raise ValueError("MCP response id does not match the discovery request")
    if "error" in response:
        error = response["error"]
        if not isinstance(error, dict) or type(error.get("code")) is not int:
            raise ValueError("MCP server returned a malformed JSON-RPC error")
        raise ValueError(f"MCP discovery failed with JSON-RPC code {error['code']}")
    if set(response) - {"jsonrpc", "id", "result"}:
        raise ValueError("MCP response contains unsupported top-level fields")

    result = response.get("result")
    if not isinstance(result, dict):
        raise ValueError("MCP discovery result must be an object")
    if result.get("resultType") != "complete":
        raise ValueError("partial MCP discovery results are not supported")
    versions = result.get("supportedVersions")
    if (
        not isinstance(versions, list)
        or not versions
        or len(versions) > _MAX_VERSIONS
        or any(not _is_protocol_version(v) for v in versions)
        or len(set(versions)) != len(versions)
    ):
        raise ValueError("MCP supportedVersions must be a unique list of valid date versions")

    capabilities = result.get("capabilities")
    if not isinstance(capabilities, dict):
        raise ValueError("MCP capabilities must be an object")
    # Bound the serialized summary before returning it to UI or storage.
    import json
    try:
        capability_bytes = json.dumps(
            capabilities, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("MCP capabilities must contain JSON-compatible values") from exc
    if len(capability_bytes) > _MAX_CAPABILITIES_BYTES:
        raise ValueError("MCP capabilities exceed the maximum supported size")

    ttl_ms = result.get("ttlMs")
    cache_scope = result.get("cacheScope")
    if type(ttl_ms) is not int or ttl_ms < 0:
        raise ValueError("MCP discovery ttlMs must be a non-negative integer")
    if not isinstance(cache_scope, str) or cache_scope not in {"public", "private"}:
        raise ValueError("MCP discovery cacheScope must be public or private")

    metadata = result.get("_meta", {})
    if not isinstance(metadata, dict):
        raise ValueError("MCP result metadata must be an object")
    server_info = metadata.get("io.modelcontextprotocol/serverInfo")
    if server_info is None:
        safe_server_info = None
    elif (
        isinstance(server_info, dict)
        and isinstance(server_info.get("name"), str)
        and isinstance(server_info.get("version"), str)
        and 0 < len(server_info["name"]) <= 120
        and 0 < len(server_info["version"]) <= 80
    ):
        safe_server_info = {
            "name": server_info["name"],
            "version": server_info["version"],
        }
    else:
        raise ValueError("MCP serverInfo must contain bounded name and version strings")

    return {
        "protocol": "MCP",
        "supported_versions": list(versions),
        "capabilities": capabilities,
        "server_info": safe_server_info,
        "ttl_ms": ttl_ms,
        "cache_scope": cache_scope,
    }


_TOOL_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
_MAX_TOOLS = 100
_MAX_TOOL_SCHEMA_BYTES = 128 * 1024
_MAX_TOOL_DESCRIPTION_LENGTH = 4000


def build_list_tools_request(
    request_id: str | int,
    *,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Build a read-only tools/list request; it never invokes a tool."""
    request = build_discover_request(request_id)
    request["method"] = "tools/list"
    if cursor is not None:
        if not isinstance(cursor, str) or not cursor or len(cursor) > 1024:
            raise ValueError("tools/list cursor must be a non-empty string of at most 1024 characters")
        request["params"]["cursor"] = cursor
    return request


def parse_list_tools_response(
    response: dict[str, Any],
    *,
    expected_id: str | int,
) -> dict[str, Any]:
    """Validate a tools/list page and return bounded tool definitions as untrusted data."""
    if not isinstance(response, dict):
        raise ValueError("MCP tools/list response must be an object")
    response_id = response.get("id")
    if (
        response.get("jsonrpc") != "2.0"
        or not _valid_request_id(expected_id)
        or not _valid_request_id(response_id)
        or type(response_id) is not type(expected_id)
        or response_id != expected_id
    ):
        raise ValueError("MCP tools/list response envelope is invalid")
    if "error" in response:
        error = response["error"]
        if not isinstance(error, dict) or type(error.get("code")) is not int:
            raise ValueError("MCP tools/list returned a malformed JSON-RPC error")
        raise ValueError(f"MCP tools/list failed with JSON-RPC code {error['code']}")
    if set(response) - {"jsonrpc", "id", "result"}:
        raise ValueError("MCP tools/list response contains unsupported top-level fields")
    result = response.get("result")
    if not isinstance(result, dict) or result.get("resultType") != "complete":
        raise ValueError("MCP tools/list result must be complete")
    ttl_ms = result.get("ttlMs")
    cache_scope = result.get("cacheScope")
    if type(ttl_ms) is not int or ttl_ms < 0:
        raise ValueError("MCP tools/list ttlMs must be a non-negative integer")
    if not isinstance(cache_scope, str) or cache_scope not in {"public", "private"}:
        raise ValueError("MCP tools/list cacheScope must be public or private")
    tools = result.get("tools")
    if not isinstance(tools, list) or len(tools) > _MAX_TOOLS:
        raise ValueError("MCP tools/list must contain at most 100 tool definitions")

    import json
    safe_tools = []
    seen_names: set[str] = set()
    for index, tool in enumerate(tools):
        if not isinstance(tool, dict):
            raise ValueError(f"MCP tool definition {index} must be an object")
        name = tool.get("name")
        schema = tool.get("inputSchema")
        if not isinstance(name, str) or not _TOOL_NAME_PATTERN.fullmatch(name):
            raise ValueError(f"MCP tool definition {index} has an invalid name")
        if name in seen_names:
            raise ValueError("MCP tools/list contains duplicate tool names")
        seen_names.add(name)
        if not isinstance(schema, dict) or schema.get("type") != "object":
            raise ValueError(f"MCP tool {name!r} inputSchema must be an object schema")
        try:
            schema_bytes = json.dumps(
                schema, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError(f"MCP tool {name!r} inputSchema is not valid JSON data") from exc
        if len(schema_bytes) > _MAX_TOOL_SCHEMA_BYTES:
            raise ValueError(f"MCP tool {name!r} inputSchema exceeds the size limit")

        title = tool.get("title")
        description = tool.get("description")
        if title is not None and (
            not isinstance(title, str) or len(title) > 256
        ):
            raise ValueError(f"MCP tool {name!r} title is invalid")
        if description is not None and (
            not isinstance(description, str) or len(description) > _MAX_TOOL_DESCRIPTION_LENGTH
        ):
            raise ValueError(f"MCP tool {name!r} description is invalid")
        safe_tool = {"name": name, "input_schema": schema}
        if title is not None:
            safe_tool["title"] = title
        if description is not None:
            safe_tool["description"] = description
        safe_tools.append(safe_tool)

    next_cursor = result.get("nextCursor")
    if next_cursor is not None and (
        not isinstance(next_cursor, str) or not next_cursor or len(next_cursor) > 1024
    ):
        raise ValueError("MCP tools/list nextCursor is invalid")
    return {
        "tools": safe_tools,
        "next_cursor": next_cursor,
        "ttl_ms": ttl_ms,
        "cache_scope": cache_scope,
        "tools_are_untrusted": True,
    }

_MAX_TOOL_RESULT_BLOCKS = 100
_MAX_TOOL_TEXT_BYTES = 512 * 1024
_MAX_STRUCTURED_RESULT_BYTES = 512 * 1024


def parse_tool_call_response(
    response: dict[str, Any],
    *,
    expected_id: str | int,
) -> dict[str, Any]:
    """Validate a tools/call result and return bounded, privacy-conscious output.

    Text blocks are retained for the user. Image, audio, resource, and extension
    blocks are represented by type only; their potentially large or sensitive
    payloads are not copied into the desktop bridge response.
    """
    if not isinstance(response, dict):
        raise ValueError("MCP tools/call response must be an object")
    response_id = response.get("id")
    if (
        response.get("jsonrpc") != "2.0"
        or not _valid_request_id(expected_id)
        or not _valid_request_id(response_id)
        or type(response_id) is not type(expected_id)
        or response_id != expected_id
    ):
        raise ValueError("MCP tools/call response envelope is invalid")
    if set(response) - {"jsonrpc", "id", "result", "error"}:
        raise ValueError("MCP tools/call response contains unsupported top-level fields")
    if "error" in response:
        error = response["error"]
        if (
            not isinstance(error, dict)
            or type(error.get("code")) is not int
            or not isinstance(error.get("message"), str)
            or len(error["message"]) > 2000
        ):
            raise ValueError("MCP tools/call returned a malformed JSON-RPC error")
        raise ValueError(f"MCP tools/call failed with JSON-RPC code {error['code']}")

    result = response.get("result")
    if not isinstance(result, dict):
        raise ValueError("MCP tools/call result must be an object")
    result_type = result.get("resultType", "complete")
    if result_type != "complete":
        raise ValueError("MCP tools/call returned an unsupported incomplete result")
    content = result.get("content")
    if not isinstance(content, list) or len(content) > _MAX_TOOL_RESULT_BLOCKS:
        raise ValueError("MCP tools/call content must be a list of at most 100 blocks")

    is_error = result.get("isError", False)
    if type(is_error) is not bool:
        raise ValueError("MCP tools/call isError must be a boolean")

    safe_content = []
    total_text_bytes = 0
    for index, block in enumerate(content):
        if not isinstance(block, dict):
            raise ValueError(f"MCP tool result content[{index}] must be an object")
        block_type = block.get("type")
        if not isinstance(block_type, str) or not 1 <= len(block_type) <= 64:
            raise ValueError(f"MCP tool result content[{index}] has an invalid type")
        if block_type == "text":
            text = block.get("text")
            if not isinstance(text, str):
                raise ValueError(f"MCP tool result content[{index}].text must be a string")
            try:
                total_text_bytes += len(text.encode("utf-8"))
            except UnicodeEncodeError as exc:
                raise ValueError("MCP tool text output contains invalid Unicode") from exc
            if total_text_bytes > _MAX_TOOL_TEXT_BYTES:
                raise ValueError("MCP tool text output exceeds the 512 KiB limit")
            safe_content.append({"type": "text", "text": text})
        else:
            safe_content.append({"type": block_type})

    structured_content = result.get("structuredContent")
    if "structuredContent" in result:
        try:
            encoded = json.dumps(
                structured_content,
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError("MCP structuredContent must be JSON-compatible") from exc
        if len(encoded) > _MAX_STRUCTURED_RESULT_BYTES:
            raise ValueError("MCP structuredContent exceeds the 512 KiB limit")

    return {
        "result_type": "complete",
        "is_error": is_error,
        "content": safe_content,
        "structured_content": structured_content,
    }


LEGACY_PROTOCOL_VERSIONS = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)


def build_legacy_initialize_request(
    request_id: str | int,
    *,
    protocol_version: str = "2025-11-25",
) -> dict[str, Any]:
    """Build the handshake-era initialize request for a known legacy revision."""
    if not _valid_request_id(request_id):
        raise ValueError("legacy initialize request_id is invalid")
    if protocol_version not in LEGACY_PROTOCOL_VERSIONS:
        raise ValueError("unsupported legacy MCP protocol version")
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "initialize",
        "params": {
            "protocolVersion": protocol_version,
            "capabilities": {},
            "clientInfo": {"name": CLIENT_NAME, "version": CLIENT_VERSION},
        },
    }


def build_legacy_initialized_notification() -> dict[str, Any]:
    """Build the required legacy post-initialize notification."""
    return {"jsonrpc": "2.0", "method": "notifications/initialized"}


def build_legacy_list_tools_request(
    request_id: str | int,
    *,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Build a handshake-era tools/list request without modern per-request metadata."""
    if not _valid_request_id(request_id):
        raise ValueError("legacy tools/list request_id is invalid")
    params: dict[str, Any] = {}
    if cursor is not None:
        if not isinstance(cursor, str) or not cursor or len(cursor) > 1024:
            raise ValueError("legacy tools/list cursor must be a non-empty string of at most 1024 characters")
        params["cursor"] = cursor
    return {"jsonrpc": "2.0", "id": request_id, "method": "tools/list", "params": params}


def parse_legacy_initialize_response(
    response: dict[str, Any],
    *,
    expected_id: str | int,
) -> dict[str, Any]:
    """Validate the legacy initialize response and extract its negotiated version."""
    if not isinstance(response, dict) or response.get("jsonrpc") != "2.0":
        raise ValueError("legacy MCP initialize response must be a JSON-RPC 2.0 object")
    response_id = response.get("id")
    if (
        not _valid_request_id(expected_id)
        or not _valid_request_id(response_id)
        or type(response_id) is not type(expected_id)
        or response_id != expected_id
    ):
        raise ValueError("legacy MCP initialize response id does not match")
    if "error" in response:
        error = response["error"]
        if not isinstance(error, dict) or type(error.get("code")) is not int:
            raise ValueError("legacy MCP initialize returned a malformed error")
        raise ValueError(f"legacy MCP initialize failed with JSON-RPC code {error['code']}")
    if set(response) - {"jsonrpc", "id", "result"}:
        raise ValueError("legacy MCP initialize response has unsupported fields")
    result = response.get("result")
    if not isinstance(result, dict):
        raise ValueError("legacy MCP initialize result must be an object")
    version = result.get("protocolVersion")
    if version not in LEGACY_PROTOCOL_VERSIONS:
        raise ValueError("legacy MCP server selected an unsupported protocol version")
    capabilities = result.get("capabilities")
    if not isinstance(capabilities, dict):
        raise ValueError("legacy MCP server capabilities must be an object")
    server_info = result.get("serverInfo")
    if (
        not isinstance(server_info, dict)
        or not isinstance(server_info.get("name"), str)
        or not isinstance(server_info.get("version"), str)
        or not 0 < len(server_info["name"]) <= 120
        or not 0 < len(server_info["version"]) <= 80
    ):
        raise ValueError("legacy MCP serverInfo must contain bounded name and version strings")
    return {
        "protocol": "MCP",
        "protocol_era": "legacy",
        "protocol_version": version,
        "capabilities": capabilities,
        "server_info": {
            "name": server_info["name"],
            "version": server_info["version"],
        },
    }


def parse_legacy_tools_list_response(
    response: dict[str, Any],
    *,
    expected_id: str | int,
) -> dict[str, Any]:
    """Validate legacy tools/list data using the shared bounded tool parser."""
    if not isinstance(response, dict) or response.get("jsonrpc") != "2.0":
        raise ValueError("legacy MCP tools/list response must be a JSON-RPC 2.0 object")
    response_id = response.get("id")
    if (
        not _valid_request_id(expected_id)
        or not _valid_request_id(response_id)
        or type(response_id) is not type(expected_id)
        or response_id != expected_id
    ):
        raise ValueError("legacy MCP tools/list response id does not match")
    if "error" in response:
        error = response["error"]
        if not isinstance(error, dict) or type(error.get("code")) is not int:
            raise ValueError("legacy MCP tools/list returned a malformed error")
        raise ValueError(f"legacy MCP tools/list failed with JSON-RPC code {error['code']}")
    result = response.get("result")
    if not isinstance(result, dict):
        raise ValueError("legacy MCP tools/list result must be an object")
    synthetic = {
        "jsonrpc": "2.0",
        "id": expected_id,
        "result": {
            "resultType": "complete",
            "tools": result.get("tools"),
            "nextCursor": result.get("nextCursor"),
            "ttlMs": 0,
            "cacheScope": "private",
        },
    }
    return parse_list_tools_response(synthetic, expected_id=expected_id)


_MAX_TOOL_ARGUMENT_BYTES = 64 * 1024


def _authorize_tool_call_request(
    request_id: str | int,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    input_schema: dict[str, Any],
    allowlisted_tools: Any,
    user_confirmed: bool,
    allow_incomplete_schema_validation: bool = False,
) -> dict[str, Any]:
    """Enforce exact tool allowlisting and per-call confirmation before building a request."""
    if not _valid_request_id(request_id):
        raise ValueError("tool-call request_id is invalid")
    if not isinstance(tool_name, str) or not _TOOL_NAME_PATTERN.fullmatch(tool_name):
        raise ValueError("tool-call name is invalid")
    if not isinstance(allowlisted_tools, (set, frozenset, list, tuple)):
        raise ValueError("allowlisted_tools must be an explicit set, list, or tuple")
    if any(
        not isinstance(name, str) or not _TOOL_NAME_PATTERN.fullmatch(name)
        for name in allowlisted_tools
    ):
        raise ValueError("allowlisted_tools contains an invalid tool name")
    if tool_name not in allowlisted_tools:
        raise PermissionError("tool is not allowlisted for this connection")
    if user_confirmed is not True:
        raise PermissionError("each MCP tool call requires explicit user confirmation")
    if not isinstance(arguments, dict):
        raise ValueError("tool-call arguments must be an object")
    if type(allow_incomplete_schema_validation) is not bool:
        raise ValueError("allow_incomplete_schema_validation must be a boolean")
    schema_result = validate_tool_arguments(input_schema, arguments)
    if schema_result["valid"] is False:
        raise ValueError("tool-call arguments do not match the discovered input schema")
    if schema_result["valid"] is None and not allow_incomplete_schema_validation:
        raise PermissionError(
            "input schema contains unsupported constraints; explicit validation override is required"
        )
    import json
    def check_json_value(value: Any, *, depth: int = 0, budget: list[int] | None = None) -> None:
        if budget is None:
            budget = [0]
        budget[0] += 1
        if depth > 32 or budget[0] > 10000:
            raise ValueError("tool-call arguments exceed structural limits")
        if value is None or isinstance(value, (str, bool, int)):
            return
        if isinstance(value, float):
            import math
            if not math.isfinite(value):
                raise ValueError("tool-call arguments must not contain non-finite numbers")
            return
        if isinstance(value, list):
            for item in value:
                check_json_value(item, depth=depth + 1, budget=budget)
            return
        if isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, str):
                    raise ValueError("tool-call argument object keys must be strings")
                check_json_value(item, depth=depth + 1, budget=budget)
            return
        raise ValueError("tool-call arguments must contain JSON-compatible values")

    check_json_value(arguments)
    try:
        encoded_arguments = json.dumps(
            arguments, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("tool-call arguments must contain JSON-compatible values") from exc
    if len(encoded_arguments) > _MAX_TOOL_ARGUMENT_BYTES:
        raise ValueError("tool-call arguments exceed the 64 KiB size limit")
    return {"name": tool_name, "arguments": arguments}


def build_tool_call_request(
    request_id: str | int,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    input_schema: dict[str, Any],
    allowlisted_tools: Any,
    user_confirmed: bool,
    allow_incomplete_schema_validation: bool = False,
) -> dict[str, Any]:
    """Build a modern tools/call request only after schema validation and approval.

    This function constructs a message only. It does not send the request or
    execute the remote tool.
    """
    authorized = _authorize_tool_call_request(
        request_id,
        tool_name,
        arguments,
        input_schema=input_schema,
        allowlisted_tools=allowlisted_tools,
        user_confirmed=user_confirmed,
        allow_incomplete_schema_validation=allow_incomplete_schema_validation,
    )
    request = build_discover_request(request_id)
    request["method"] = "tools/call"
    request["params"].update(authorized)
    return request


def build_legacy_tool_call_request(
    request_id: str | int,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    input_schema: dict[str, Any],
    allowlisted_tools: Any,
    user_confirmed: bool,
    allow_incomplete_schema_validation: bool = False,
) -> dict[str, Any]:
    """Build a legacy tools/call request only after schema validation and approval.

    This function constructs a message only. It does not send the request or
    execute the remote tool.
    """
    authorized = _authorize_tool_call_request(
        request_id,
        tool_name,
        arguments,
        input_schema=input_schema,
        allowlisted_tools=allowlisted_tools,
        user_confirmed=user_confirmed,
        allow_incomplete_schema_validation=allow_incomplete_schema_validation,
    )
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/call",
        "params": authorized,
    }
