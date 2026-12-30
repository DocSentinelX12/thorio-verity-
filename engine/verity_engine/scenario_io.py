"""Portable scenario file input helpers."""

import json
from pathlib import Path
from typing import Any

from .runner import validate_scenario

_MAX_SCENARIO_BYTES = 1024 * 1024


def load_scenario(path: str | Path) -> dict[str, Any]:
    """Load and validate a UTF-8 JSON scenario file up to one MiB."""
    scenario_path = Path(path)
    if scenario_path.stat().st_size > _MAX_SCENARIO_BYTES:
        raise ValueError("scenario file exceeds the 1 MiB size limit")
    raw = scenario_path.read_bytes()
    if len(raw) > _MAX_SCENARIO_BYTES:
        raise ValueError("scenario file exceeds the 1 MiB size limit")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("scenario file must contain valid UTF-8 JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("scenario file must contain a JSON object")
    return validate_scenario(data)
