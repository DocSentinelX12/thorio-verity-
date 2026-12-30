"""Bounded standard-library validation for common MCP JSON Schema inputs.

This is intentionally a documented subset of JSON Schema 2020-12. Unsupported
assertion keywords produce an indeterminate result, never a false pass.
"""

from __future__ import annotations

import json
import math
from typing import Any

_SUPPORTED_ASSERTIONS = {
    "type",
    "required",
    "properties",
    "additionalProperties",
    "enum",
    "const",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
    "minItems",
    "maxItems",
    "minProperties",
    "maxProperties",
    "items",
}
_ANNOTATIONS = {
    "$schema",
    "$id",
    "$anchor",
    "$comment",
    "title",
    "description",
    "default",
    "examples",
    "deprecated",
    "readOnly",
    "writeOnly",
    "format",
}
_ALLOWED_TYPES = {"object", "array", "string", "integer", "number", "boolean", "null"}
_MAX_SCHEMA_BYTES = 128 * 1024
_MAX_ARGUMENT_BYTES = 64 * 1024
_MAX_DEPTH = 16
_MAX_NODES = 1000
_MAX_ERRORS = 50


def _json_size(value: Any) -> int:
    return len(
        json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    )


def validate_tool_arguments(
    input_schema: dict[str, Any],
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Validate tool arguments against a safe subset of JSON Schema.

    Returns valid=True/False when fully understood. Returns valid=None when
    unsupported schema keywords prevent a complete determination.
    """
    errors: list[dict[str, str]] = []
    unsupported: set[str] = set()
    nodes = [0]
    schema_complete = [True]
    schema_complete = [True]

    def add_error(path: str, keyword: str, message: str) -> None:
        if keyword in {"schema", "complexity"}:
            schema_complete[0] = False
        if len(errors) < _MAX_ERRORS:
            errors.append({"path": path, "keyword": keyword, "message": message})

    try:
        if not isinstance(input_schema, dict) or input_schema.get("type") != "object":
            raise ValueError("input_schema must be an object schema")
        if not isinstance(arguments, dict):
            raise ValueError("arguments must be an object")
        if _json_size(input_schema) > _MAX_SCHEMA_BYTES:
            raise ValueError("input schema exceeds the 128 KiB size limit")
        if _json_size(arguments) > _MAX_ARGUMENT_BYTES:
            raise ValueError("tool arguments exceed the 64 KiB size limit")
    except (TypeError, ValueError, RecursionError) as exc:
        return {
            "valid": False,
            "complete": False,
            "errors": [{"path": "$", "keyword": "input", "message": str(exc)}],
            "unsupported_keywords": [],
        }

    def validate(schema: Any, value: Any, path: str, depth: int) -> None:
        nodes[0] += 1
        if depth > _MAX_DEPTH or nodes[0] > _MAX_NODES:
            add_error(path, "complexity", "schema validation exceeded its structural limits")
            return
        if not isinstance(schema, dict):
            add_error(path, "schema", "subschema must be an object")
            return

        for key in schema:
            if key not in _SUPPORTED_ASSERTIONS and key not in _ANNOTATIONS:
                unsupported.add(key)

        declared_type = schema.get("type")
        if declared_type is not None:
            if isinstance(declared_type, str):
                declared_types = [declared_type]
            elif (
                isinstance(declared_type, list)
                and declared_type
                and all(isinstance(item, str) for item in declared_type)
            ):
                declared_types = declared_type
            else:
                add_error(path, "schema", "type must be a valid type name or non-empty list")
                return
            if any(item not in _ALLOWED_TYPES for item in declared_types):
                add_error(path, "schema", "type contains an unsupported JSON Schema type")
                return
            if not any(_matches_type(value, item) for item in declared_types):
                add_error(path, "type", f"value does not match type {declared_type!r}")
                return

        if "enum" in schema:
            choices = schema["enum"]
            if not isinstance(choices, list) or not choices:
                add_error(path, "schema", "enum must be a non-empty array")
            elif not any(_json_equal(value, choice) for choice in choices):
                add_error(path, "enum", "value is not one of the allowed enum values")
        if "const" in schema and not _json_equal(value, schema["const"]):
            add_error(path, "const", "value does not match the required constant")

        if isinstance(value, str):
            _check_integer_bound(schema, "minLength", len(value), path, add_error)
            _check_integer_bound(schema, "maxLength", len(value), path, add_error, upper=True)

        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if not math.isfinite(float(value)):
                add_error(path, "number", "number must be finite")
            _check_numeric_bound(schema, "minimum", value, path, add_error)
            _check_numeric_bound(schema, "maximum", value, path, add_error, upper=True)

        if isinstance(value, list):
            _check_integer_bound(schema, "minItems", len(value), path, add_error)
            _check_integer_bound(schema, "maxItems", len(value), path, add_error, upper=True)
            item_schema = schema.get("items")
            if item_schema is not None:
                if not isinstance(item_schema, dict):
                    add_error(path, "schema", "items must be an object schema")
                else:
                    for index, item in enumerate(value):
                        validate(item_schema, item, f"{path}[{index}]", depth + 1)

        if isinstance(value, dict):
            _check_integer_bound(schema, "minProperties", len(value), path, add_error)
            _check_integer_bound(schema, "maxProperties", len(value), path, add_error, upper=True)
            required = schema.get("required", [])
            if not isinstance(required, list) or any(not isinstance(item, str) for item in required):
                add_error(path, "schema", "required must be an array of property names")
            else:
                for name in required:
                    if name not in value:
                        add_error(path, "required", f"missing required property {name!r}")
            properties = schema.get("properties", {})
            if not isinstance(properties, dict) or any(not isinstance(key, str) for key in properties):
                add_error(path, "schema", "properties must be an object keyed by property names")
                properties = {}
            additional = schema.get("additionalProperties", True)
            if not isinstance(additional, (bool, dict)):
                add_error(path, "schema", "additionalProperties must be a boolean or schema")
            elif isinstance(additional, dict):
                unsupported.add("additionalProperties")
            for name, child_value in value.items():
                if name in properties:
                    validate(properties[name], child_value, f"{path}.{name}", depth + 1)
                elif additional is False:
                    add_error(f"{path}.{name}", "additionalProperties", "property is not allowed")

    validate(input_schema, arguments, "$", 0)
    complete = not unsupported and schema_complete[0]
    valid: bool | None = False if errors else (True if complete else None)
    return {
        "valid": valid,
        "complete": complete,
        "errors": errors,
        "unsupported_keywords": sorted(unsupported),
    }


def _matches_type(value: Any, declared_type: str) -> bool:
    if declared_type == "object":
        return isinstance(value, dict)
    if declared_type == "array":
        return isinstance(value, list)
    if declared_type == "string":
        return isinstance(value, str)
    if declared_type == "integer":
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
            and float(value).is_integer()
        )
    if declared_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if declared_type == "boolean":
        return type(value) is bool
    return value is None


def _json_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    return type(left) is type(right) and left == right


def _check_integer_bound(
    schema: dict[str, Any],
    keyword: str,
    actual: int,
    path: str,
    add_error: Any,
    *,
    upper: bool = False,
) -> None:
    if keyword not in schema:
        return
    bound = schema[keyword]
    if type(bound) is not int or bound < 0:
        add_error(path, "schema", f"{keyword} must be a non-negative integer")
    elif (actual > bound) if upper else (actual < bound):
        add_error(path, keyword, f"value violates {keyword}={bound}")


def _check_numeric_bound(
    schema: dict[str, Any],
    keyword: str,
    actual: int | float,
    path: str,
    add_error: Any,
    *,
    upper: bool = False,
) -> None:
    if keyword not in schema:
        return
    bound = schema[keyword]
    if isinstance(bound, bool) or not isinstance(bound, (int, float)) or not math.isfinite(float(bound)):
        add_error(path, "schema", f"{keyword} must be a finite number")
    elif (actual > bound) if upper else (actual < bound):
        add_error(path, keyword, f"value violates {keyword}={bound}")
