"""Pure, side-effect-free MCP discovery message helpers.

This module validates protocol envelopes and extracts a privacy-conscious
summary. It does not open processes, make network requests, list tools, or call
tools. Transport code must be a separate, explicitly invoked layer.
"""

from __future__ import annotations

import re
from typing import Any

MCP_PROTOCOL_VERSION = "2026-07-28"
CLIENT_NAME = "Thorio Verity"
CLIENT_VERSION = "0.1.0"
_VERSION_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MAX_VERSIONS = 32
_MAX_CAPABILITIES_BYTES = 64 * 1024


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
    if not _valid_request_id(expected_id) or response.get("id") != expected_id:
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
        or any(not isinstance(v, str) or not _VERSION_PATTERN.fullmatch(v) for v in versions)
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
    except (TypeError, ValueError) as exc:
        raise ValueError("MCP capabilities must contain JSON-compatible values") from exc
    if len(capability_bytes) > _MAX_CAPABILITIES_BYTES:
        raise ValueError("MCP capabilities exceed the maximum supported size")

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
    }
