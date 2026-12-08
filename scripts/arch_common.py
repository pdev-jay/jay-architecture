#!/usr/bin/env python3
"""Shared constants and helpers for jay-architecture plugin hooks (R19)."""

from __future__ import annotations

import json
import re
from pathlib import Path

FORBIDDEN_DIRS = {
    "utils", "helpers", "common", "misc", "shared",
    "ports", "interfaces", "models", "adapters", "extensions",
}

DOMAIN_FORBIDDEN_RE = re.compile(
    r"\b(async|await|suspend|Promise|UserDefaults|URLSession|CBCentralManager|CLLocationManager)\b"
    r"|new\s+Date\s*\(\s*\)|Date\.now\s*\(\s*\)|\bDate\s*\(\s*\)|\bfetch\s*\("
)

CONCURRENCY_SILENCE_RE = re.compile(
    r"@unchecked\s+Sendable|nonisolated\s*\(\s*unsafe\s*\)|\bTask\.detached\b|\bGlobalScope\b|\brunBlocking\b"
)

IGNORE_MARKER_RE = re.compile(r"(?://|#)\s*arch-ignore\s*:\s*(.+)", re.I)
TEST_FILE_RE = re.compile(r"(?:\.test\.|\.spec\.|Tests?\.swift$|Test\.kt$|_test\.py$|Preview\.swift$)")


def load_config(root: Path) -> dict:
    cfg_path = root / ".arch-check.json"
    if not cfg_path.exists():
        return {}
    try:
        data = json.loads(cfg_path.read_text(errors="ignore"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}
