"""
Persistent application settings — operators, machines, departments.
Stored as JSON in ~/.config/starshots/settings.json.
"""

from __future__ import annotations

import json
from pathlib import Path

_CONFIG_DIR  = Path.home() / ".config" / "starshots"
_CONFIG_FILE = _CONFIG_DIR / "settings.json"

_DEFAULTS: dict = {
    "operators":   ["Howard W. Salmon, PhD, AUS, DABR, RSO."],
    "machines":    [],
    "departments": ["Radiation Oncology Physics"],
}


def load() -> dict:
    if _CONFIG_FILE.exists():
        try:
            with open(_CONFIG_FILE, encoding="utf-8") as fh:
                data = json.load(fh)
            for key, val in _DEFAULTS.items():
                if key not in data:
                    data[key] = list(val)
            return data
        except Exception:
            pass
    return {k: list(v) for k, v in _DEFAULTS.items()}


def save(data: dict) -> None:
    _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(_CONFIG_FILE, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
